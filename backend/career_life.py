"""Private results and publication alerts. Uses the cabinet's short account transactions."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import Field, StrictBool

import career_life_worker as worker
import events
import opportunities
from cabinet import Journey, account, no_store, now, organizer, student, validate
from cabinet_store import archive, chosen, latest, tenant, test_hr_session
from interview import ABUSE, HEALTH, INJECTION, PRIVACY, Strict

router=APIRouter(prefix="/api/v1/cabinet",tags=["career-life"],dependencies=[Depends(no_store)])
KINDS={"interview","internship","offer","job"}
LABEL={"event":"Событие","vacancy":"Вакансия","internship":"Стажировка"}
TOWN=r"[а-яёa-z][а-яёa-z .'-]{1,63}"


class Outcome(Strict):
    journey: Journey
    kind: Literal["interview","internship","offer","job"]


class Watch(Strict):
    kind: Literal["event","vacancy","internship","all"]
    city: str=Field(default="",max_length=64)
    query: str=Field(default="",max_length=80)
    consent: StrictBool


class Mark(Strict):
    ids: list[str]=Field(max_length=50)


class Chat(Strict):
    chat: int=Field(gt=0,lt=2**53,strict=True)


class Claim(Chat):
    code: str=Field(pattern=r"^news_[a-zA-Z0-9_-]{22}$")


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def school(a):
    plan=(latest(a) or {}).get("plan",{})
    return bool(a.get("minor") or plan.get("portrait",{}).get("grade") or plan.get("portrait",{}).get("minor"))


def state(a):
    return a.setdefault("life",{})


def map_key(j,track):
    # Revisions of the same role in a personal plan share one self-report per milestone.
    plan=j["plan"]
    identity=plan.get("portrait",{}).get("artSeed") or plan["signature"]
    return identity[:24]+":"+track["id"]


def norm(text):
    return " ".join(re.findall(r"[\w+#]+",text.casefold().replace("ё","е")))


def online(text):
    return bool(re.search(r"\b(?:онлайн|online|дистанционно|удален\w*|remote)\b",norm(text)))


def location(text):
    value=norm(text)
    if online(value):
        return "онлайн"
    return {"мск":"москва","спб":"санкт петербург","питер":"санкт петербург","екб":"екатеринбург"}.get(value,value)


def matches(watch,row):
    if watch["kind"] not in ("all",row["kind"]):
        return False
    city=location(watch["city"])
    text=norm(row["title"]+" "+row["description"])
    if city:
        actual=location(row.get("city",""))
        if actual and actual!=city:
            return False
        if not actual and not (" "+city+" " in " "+text+" " or city=="онлайн" and online(text)):
            return False
    skills=row.get("skills",[])
    words=(text+" "+(norm(" ".join(map(str,skills))) if isinstance(skills,list) else "")).split()
    return all(any(w==part or len(part)>=4 and w.startswith(part) for w in words)
               for part in norm(watch["query"]).split())


def catalog(db):
    jobs=[row for row in opportunities.list_open(db=db) if row["kind"] in LABEL]
    dates=[dict(row,kind="event") for row in events.schedule(db=db)]
    return {digest(r["kind"]+":"+r["id"])[:32]:r for r in jobs+dates
            if len(r["url"])<=2048 and not re.search(r"[\s\\\x00-\x1f]",r["url"])}


def stop(a):
    data=a.get("life",{})
    for k in ("watches","seen","news","alertChat","claim","expires"):
        data.pop(k,None)


def label(row):
    title=" ".join(row["title"].split())[:220]
    return " · ".join(filter(None,[LABEL[row["kind"]],row.get("city"),title]))


def refresh(a,db,items=None):
    """Deduplicate by source kind and stable item ID across overlapping subscriptions."""
    data=state(a)
    watches=data.get("watches",[])
    if not watches or not a["notify"]:
        return
    if items is None:
        items=catalog(db)
    restricted=school(a)
    if restricted:
        # If an adult archive switches to a school plan, never carry forward an
        # earlier Telegram consent or its queued messages into that context.
        detach(data)
    seen=set(data.get("seen",[]))
    news=data.setdefault("news",[])
    # Track live edits without redelivering an old post or retaining obsolete URLs.
    active=[]
    for notice in news:
        row=items.get(notice["id"])
        if not row or (restricted and row["kind"]!="event") or not any(matches(w,row) for w in watches):
            continue
        notice.update(text=label(row),url=row["url"])
        active.append(notice)
    news[:]=active
    for uid,row in items.items():
        if uid in seen or restricted and row["kind"]!="event":
            continue
        if not any(matches(w,row) for w in watches):
            continue
        seen.add(uid)
        news.insert(0,{"id":uid,"text":label(row),"url":row["url"],"when":now(),"unread":True})
        data["count"]=data.get("count",0)+1
        if data.get("alertChat") and not restricted:
            news[0]["pending"]=True
    data["seen"]=sorted(seen)
    del news[50:]


def public_news(a):
    return [{k:v for k,v in row.items() if k!="pending"} for row in a.get("life",{}).get("news",[])]


def view(a):
    data=state(a)
    return {"restricted":school(a),"watches":data.get("watches",[]),
            "outcomes":data.get("outcomes",[]),"news":public_news(a),
            "available":not test_hr_session.get() and bool(worker.secret()),"linked":bool(data.get("alertChat"))}


def save(db,owner,a):
    db.put(owner,a)
    return view(a)


@router.get("/life")
def get_state(owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        if a.get("life",{}).get("watches"):
            before=json.dumps(a["life"],ensure_ascii=False)
            refresh(a,db)
            if before!=json.dumps(a["life"],ensure_ascii=False):
                db.put(owner,a)
        return view(a)


@router.post("/life/outcomes")
def add_outcome(body:Outcome,owner:str=Depends(student)):
    j=validate(body.journey)
    track=chosen(j)
    if not track:
        raise HTTPException(422,"Сначала выбери направление.")
    with archive() as db:
        a=account(db,owner)
        portrait=j["plan"].get("portrait",{})
        if school(a) or portrait.get("grade") or portrait.get("minor") or track.get("school_area"):
            raise HTTPException(403,"Для школьной карты доступны подписки на события.")
        key=map_key(j,track)
        rows=state(a).setdefault("outcomes",[])
        if not any(row["map"]==key and row["kind"]==body.kind for row in rows):
            if len(rows)>=120:
                raise HTTPException(409,"Удали старую отметку, чтобы добавить новую.")
            rows.insert(0,{"id":secrets.token_hex(8),"kind":body.kind,"map":key,
                           "track":track["id"],"title":track["title"],"when":now()})
        return save(db,owner,a)


@router.delete("/life/outcomes/{uid}")
def remove_outcome(uid:str,owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        rows=state(a).get("outcomes",[])
        rows[:]=[r for r in rows if r["id"]!=uid]
        return save(db,owner,a)


@router.post("/life/watches")
def subscribe(body:Watch,owner:str=Depends(student)):
    city=" ".join(body.city.split())
    query=" ".join(body.query.split())
    if not body.consent:
        raise HTTPException(422,"Подтверди уведомления в кабинете.")
    if city and (not re.fullmatch(TOWN,city,re.I) or not norm(city)):
        raise HTTPException(422,"Введи город или выбери «Онлайн».")
    if query and (not norm(query) or any(p.search(query) for p in (ABUSE,HEALTH,PRIVACY,INJECTION))
                  or re.search(r"[@<>\x00-\x1f]|\d{7}",query)):
        raise HTTPException(422,"Укажи профессию или навык без личных данных.")
    with archive() as db:
        a=account(db,owner)
        if school(a) and body.kind!="event":
            raise HTTPException(403,"Для школьной карты доступны события.")
        data=state(a)
        watches=data.setdefault("watches",[])
        items=catalog(db)
        refresh(a,db,items)
        for w in watches:
            if w["kind"]==body.kind and location(w["city"])==location(city) and norm(w["query"])==norm(query):
                raise HTTPException(409,"Такая подписка уже есть.")
        if len(watches)>=12:
            raise HTTPException(409,"Уже 12 подписок. Удали одну, чтобы добавить новую.")
        a["notify"]=True
        watches.append({"id":secrets.token_hex(8),"kind":body.kind,"city":city,"query":query})
        # Baseline the current matching catalog, including items unseen by earlier filters.
        data["seen"]=sorted(set(data.get("seen",[]))|{uid for uid,row in items.items() if matches(watches[-1],row)})
        return save(db,owner,a)


@router.delete("/life/watches/{uid}")
def unsubscribe(uid:str,owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        data=state(a)
        watches=data.get("watches",[])
        watches[:]=[w for w in watches if w["id"]!=uid]
        if not watches:
            stop(a)
        else:
            items=catalog(db)
            data["news"]=[r for r in data.get("news",[]) if r["id"] in items and
                          any(matches(w,items[r["id"]]) for w in watches)]
        return save(db,owner,a)


@router.post("/life/read")
def mark_read(body:Mark,owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        for row in state(a).get("news",[]):
            if row["id"] in body.ids:
                row["unread"]=False
        return save(db,owner,a)


@router.get("/hr/outcomes",dependencies=[Depends(organizer)])
def totals():
    report={"participants":0,"totals":{key:0 for key in sorted(KINDS)},"subscriptions":0,"notifications":0}
    with archive() as db:
        # Project only the counters and self-reported marks, never chat IDs, search terms or student records.
        if db.postgres:
            fields="""state::jsonb->'life'->'outcomes',
                jsonb_array_length(state::jsonb->'life'->'watches'),state::jsonb->'life'->>'count'"""
        else:
            fields="""json_extract(state,'$.life.outcomes'),json_array_length(state,'$.life.watches'),
                json_extract(state,'$.life.count')"""
        records=db.execute("SELECT "+fields+" FROM pulse_accounts WHERE tenant=? AND state LIKE ?",(tenant(),'%"life":%'))
        for outcomes,watches,count in records:
            rows=(json.loads(outcomes) if isinstance(outcomes,str) else outcomes) or []
            report["participants"]+=int(bool(rows))
            for row in rows:
                report["totals"][row["kind"]]+=1
            report["subscriptions"]+=int(watches or 0)
            report["notifications"]+=int(count or 0)
    return report


def worker_access(request:Request,x_pulse_worker:str=Header(default="")):
    key=worker.secret()
    if (not key or not request.client or request.client.host not in ("127.0.0.1","::1")
            or not hmac.compare_digest(x_pulse_worker.encode(),key.encode())):
        raise HTTPException(403,"Нужен подключённый локальный бот.")


def detach(data):
    for k in ("claim","expires","alertChat"):
        data.pop(k,None)
    for n in data.get("news",[]):
        n.pop("pending",None)


@router.post("/life/link")
def issue(owner:str=Depends(student)):
    if test_hr_session.get():
        raise HTTPException(403,"В тестовом кабинете уведомления доступны только на сайте.")
    with archive() as db:
        a=account(db,owner)
        data=state(a)
        if school(a):
            raise HTTPException(403,"Для школьной карты уведомления доступны в кабинете.")
        if not worker.secret() or not data.get("watches"):
            raise HTTPException(409,"Нужен запущенный бот и хотя бы одна подписка.")
        if data.get("alertChat"):
            raise HTTPException(409,"Сначала отключи прежний чат.")
        code="news_"+secrets.token_urlsafe(16)
        data.update(claim=digest(code),expires=time.time()+300)
        db.put(owner,a)
        name=os.getenv("PULSE_TELEGRAM_USERNAME","").strip().lstrip("@")
        return {"code":code,"username":name if re.fullmatch(r"[a-z0-9_]{2,29}bot",name,re.I|re.ASCII) else None}


@router.delete("/life/link")
def revoke(owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        detach(state(a))
        return save(db,owner,a)


def find(db,marker):
    rows=db.execute("SELECT owner FROM pulse_accounts WHERE tenant=? AND state LIKE ? ORDER BY owner",
                    (tenant(),"%"+marker+"%")).fetchall()
    for (owner,) in rows:
        a=db.one(owner)
        if a:
            yield owner,a


@router.post("/life/worker/claim",dependencies=[Depends(worker_access)],include_in_schema=False)
def claim(body:Claim):
    marker=digest(body.code)
    with archive() as db:
        for owner,a in find(db,marker):
            data=state(a)
            if (not school(a) and a["notify"] and data.get("watches") and data.get("claim")==marker
                    and time.time()<data.get("expires",0)):
                refresh(a,db)
                detach(data)
                data["alertChat"]=body.chat
                db.put(owner,a)
                return {"linked":True}
    raise HTTPException(410,"Запроси новый код.")


@router.post("/life/worker/unlink",dependencies=[Depends(worker_access)],include_in_schema=False)
def unlink(body:Chat):
    with archive() as db:
        for owner,a in find(db,'"alertChat": '+str(body.chat)):
            if state(a).get("alertChat")==body.chat:
                detach(state(a))
                db.put(owner,a)
    return {"linked":False}


@router.post("/life/worker/consume",dependencies=[Depends(worker_access)],include_in_schema=False)
def consume():
    batch=[]
    with archive() as db:
        items=None
        for owner,a in find(db,'"alertChat":'):
            data=state(a)
            if not data.get("alertChat") or not a["notify"] or school(a) or not data.get("watches"):
                continue
            if items is None:
                items=catalog(db)
            before=json.dumps(data,ensure_ascii=False)
            refresh(a,db,items)
            for item in reversed(data.get("news",[])):
                if len(batch)<25 and item.pop("pending",False):
                    batch.append({"chat":data["alertChat"],"text":item["text"],"url":item["url"]})
            if json.dumps(data,ensure_ascii=False)!=before:
                db.put(owner,a)
            if len(batch)>=25:
                break
    return batch
