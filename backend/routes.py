"""Host-independent career plans. Signed client snapshots require no student database."""
from datetime import date
import hashlib
import math
import hmac
from html import escape
import json
import os
import re
import secrets
from pathlib import Path
from identity import signing_key
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import Field
from starlette.concurrency import run_in_threadpool

import events
import economy
from handout import make_pdf
from interview import Interview, Strict, interview, prepare
from trajectory import build_plan, catalog_item

router = APIRouter(prefix="/api/v1", tags=["career"])
SECRET = signing_key()
STUDENT_PDF=Path(__file__).resolve().parents[1]/"study"/"student.pdf"


class Export(Strict):
    plan: dict[str, Any]
    program_id: str | None = Field(default=None, max_length=64)
    track_id: str = Field(max_length=30)
    done: list[str] = Field(default_factory=list, max_length=3)


def sign(plan):
    def canonical(v):
        if isinstance(v,dict):
            return {k:canonical(value) for k,value in v.items()}
        if isinstance(v,list):
            return [canonical(value) for value in v]
        if isinstance(v,float):
            if not math.isfinite(v):
                raise HTTPException(422,"Проверь числовые значения в карте.")
            if v.is_integer():
                return int(v)
        return v
    data=json.dumps(canonical(plan), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hmac.new(SECRET,data.encode(),hashlib.sha256).hexdigest()


def base(request):
    configured=os.environ.get("PULSE_PUBLIC_BASE_URL","").rstrip("/")
    if configured:
        return configured
    host=urlsplit(str(request.base_url))
    if host.hostname in ("localhost","127.0.0.1","::1","testserver"):
        return str(request.base_url).rstrip("/")
    return "http://127.0.0.1:8765"


def resolve(request, data):
    plan=data.plan.copy()
    signature=plan.pop("signature",None)
    if not isinstance(signature,str) or not hmac.compare_digest(signature.encode(),sign(plan).encode()):
        raise HTTPException(409,"Карта устарела. Обнови подбор.")
    track=next((t for t in plan["tracks"] if t["id"]==data.track_id),None)
    if not track or set(data.done)-{s["id"] for s in track["steps"]}:
        raise HTTPException(422,"Проверь выбранный трек и шаги.")
    if any(not (live:=catalog_item(s["id"])) or any(s[field]!=live[field] for field in ("title","kind","url"))
           for t in plan["tracks"] for s in (*t["steps"],*t.get("continuation",[]))):
        raise HTTPException(409,"Состав каталога изменился. Обнови подбор.")
    def full_url(path):
        return base(request)+path if path.startswith("/") else path
    return plan,track,full_url


def upcoming(track=None):
    row=events.nearest(track=track)
    if not row:
        return None
    start=date.fromisoformat(row["start"])
    last=date.fromisoformat(row["end"])-events.timedelta(days=1)
    label=(start.strftime("%d.%m")+" – " if start!=last else "")+last.strftime("%d.%m.%Y")
    return {**row,"label":label}


def signed(snapshot):
    return {**snapshot, "signature":sign(snapshot)}


async def build_snapshot(payload,request):
    """Build two evidence-backed tracks. No student name, credentials or contacts required."""
    seeds=request.headers.getlist("X-Pulse-Art-Seed")
    if seeds and (len(seeds)!=1 or not re.fullmatch(r"[a-f0-9]{24}",seeds[0])):
        raise HTTPException(422,"Проверь код визуализации профиля.")
    if not payload.answers:
        raise HTTPException(422,"Нужен хотя бы один ответ для подбора.")
    payload=prepare(payload)
    result=interview(payload.model_copy(update={"finish": True}))
    snapshot=await run_in_threadpool(build_plan,payload,result)
    if not snapshot["tracks"]:
        raise HTTPException(422,"Пока не удалось подобрать роль. Уточни, чем хочешь заниматься.")
    snapshot["event"]=upcoming()
    snapshot["version"]=1
    from mentor import portrait
    snapshot["portrait"]=portrait(payload)
    snapshot["portrait"]["artSeed"]=seeds[0] if seeds else secrets.token_hex(12)
    decorate(snapshot,snapshot["portrait"])
    await request.app.state.coach.personalize(payload,snapshot)
    return snapshot


def decorate(snapshot,portrait_data):
    from mentor import FACULTY, school
    from catalogue import BY_ID
    for track in snapshot["tracks"]:
        track["event"]=upcoming(track)
        if track["event"]:
            track["event_reason"]=["По направлению","По навыкам","Общее расписание"][events.match(track["event"],track)]
        track["gaps"]=[s["name"] for s in track["skills"] if s["status"]=="Нет материала"]
        if portrait_data.get("grade"):
            track["school_area"]=FACULTY.get(BY_ID[int(track["id"])].group,track["title"])
            track["school"]=school(track)


@router.post("/plan")
async def plan(payload: Interview,request:Request):
    result=signed(await build_snapshot(payload,request))
    economy.proposed(result["portrait"]["artSeed"],payload.answers)
    return result


@router.post("/exports/map.pdf",response_class=Response,responses={200:{"content":{"application/pdf":{}}}})
def handout(data:Export,request:Request):
    """Return the same plan, both hypotheses and the original source annotations."""
    snapshot,track,url=resolve(request,data)
    if data.program_id:
        snapshot["admission"]=admission_choice(track,data.program_id)
    document=make_pdf(snapshot,track["id"],data.done,url,catalog_item)
    return Response(document,media_type="application/pdf",headers={
        "Content-Disposition":'attachment; filename="pulse-map.pdf"', "Cache-Control":"no-store"})


def admission_choice(track,program_id):
    from admission_catalog import selected_program
    chosen=selected_program(track,program_id) if track.get("school_area") else None
    if not chosen:
        raise HTTPException(422,"Выбери программу заново в разделе «Вузы».")
    return chosen


def calendar_data(data:Export,request:Request):
    snapshot,track,url=resolve(request,data)
    ev=track.get("event",snapshot["event"])
    if not ev or ev!=upcoming(track if "event" in track else None):
        raise HTTPException(409,"Расписание изменилось. Обнови карту.")
    return ev,track,url


@router.post("/exports/calendar-links")
def web_calendar(data:Export,request:Request):
    """Prefilled calendar drafts using the same signed plan as the iCalendar export."""
    ev,track,url=calendar_data(data,request)
    return events.calendar_links(ev,track,url,data.done)


@router.post("/exports/next.ics",response_class=Response,responses={200:{"content":{"text/calendar":{}}}})
def calendar(data:Export,request:Request):
    """Export the nearest verified date and the three steps in the selected order."""
    ev,track,url=calendar_data(data,request)
    return Response(events.make_calendar(ev,track,url,data.done),media_type="text/calendar; charset=utf-8",headers={
        "Content-Disposition":'attachment; filename="pulse-next.ics"', "Cache-Control":"no-store"})


@router.get("/events/nearest")
def nearest():
    return {"event":upcoming()}


@router.get("/guide.pdf")
def guide():
    return FileResponse(STUDENT_PDF,media_type="application/pdf")


@router.get("/catalog/{item_id}")
def card(item_id:str,request:Request):
    row=catalog_item(item_id)
    if row is None:
        raise HTTPException(404,"Записи нет в каталоге.")
    if "text/html" not in request.headers.get("accept",""):
        return row
    e={k:escape(v) for k,v in row.items()}
    return HTMLResponse(f"""<!doctype html><html lang="ru"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e["title"]} · Пульс</title><link rel="icon" href="/mark.svg">
<style>body{{margin:0;color:#142621;font:18px/1.6 Arial,sans-serif}}main{{max-width:740px;margin:6vh auto;padding:0 6vw}}
strong{{color:#087745;font-weight:600}}h1{{line-height:1.13;font-size:clamp(29px,4.4vw,47px);letter-spacing:-.04em}}
p{{overflow-wrap:anywhere;white-space:pre-line}}footer{{border-top:1px solid #dce4df;margin-top:3em;padding-top:1em;font-size:14px;color:#51655c}}
</style></head><body><main><strong>Пульс　 /　 {e["kind"]}　 /　 Аннотация</strong>
<h1>{e["title"]}</h1><p>{e["description"]}</p><footer>{e["source"]}<br>
Выгрузка содержит описание материала. Ссылки на полную версию в ней нет.</footer></main></body></html>""")
