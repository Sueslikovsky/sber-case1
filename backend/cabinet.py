"""Opt-in student archives and a private organizer desk for one partner."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import time
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import Field, StrictBool, StrictInt, StrictStr

import events
import hr_catalog
import opportunities
import pilot
import trajectory
from cabinet_store import archive, chosen, demo_address, hr_allowed, issue_demo_pass, latest, owner_id, profile, summary, test_hr_session
from interview import Strict
from routes import base, sign


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"], dependencies=[Depends(no_store)])
STATUS = Literal["accepted", "declined"]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def auth(authorization: str = Header(default="")):
    kind, _, token = authorization.partition(" ")
    if kind.lower() != "bearer" or not 1 <= len(token) <= 256:
        raise HTTPException(401, "Укажи ключ доступа.")
    return token


def student(token: str = Depends(auth)):
    return owner_id(token)


async def organizer(token: str = Depends(auth)):
    # Bind the workspace to this request before FastAPI dispatches sync endpoints.
    demo = not hr_allowed(token)
    if demo and not hr_allowed(token, demo=True):
        raise HTTPException(403, "Проверь ключ организатора или настройки сервера.")
    context = test_hr_session.set(demo)
    try:
        yield
    finally:
        test_hr_session.reset(context)


def account(db, owner, *, allow_locked=False):
    data = db.one(owner)
    if not data:
        raise HTTPException(401, "Кабинет не найден. Проверь ключ доступа и партнёра.")
    if not allow_locked and data.get("minor") and not data.get("guardian"):
        raise HTTPException(403,"Нужно согласие законного представителя.")
    return data


class Consent(Strict):
    consent: Literal[True]
    minor: StrictBool = False
    guardian: StrictBool = False


class Guardian(Strict):
    agree: StrictBool


class Journey(Strict):
    plan: dict[str, Any]
    selected: str | None = None
    admission: dict[str, StrictStr] | None = Field(default=None, max_length=6)
    done: dict[str, list[StrictStr]] = Field(default_factory=dict, max_length=6)
    played: dict[str, list[StrictInt]] = Field(default_factory=dict, max_length=6)


class Save(Strict):
    version: int = Field(ge=0)
    journey: Journey


class Prefs(Strict):
    version: int | None = Field(default=None,ge=0)
    pilot_consent: StrictBool | None = None
    share: bool | None = None
    notify: bool | None = None
    work_format: Literal["", "Удалённо", "Гибрид", "В офисе"] | None = None


class EventAction(Strict):
    id: str = Field(max_length=128)
    action: Literal["join", "cancel", "ticket"]
    document_confirmed: StrictBool = False


class Follow(Strict):
    name: str = Field(min_length=1, max_length=160)
    enabled: bool


class ProjectRevision(Strict):
    revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{24}$")


class Project(ProjectRevision):
    goal: str = Field(min_length=1, max_length=240)
    metric: str = Field(min_length=1, max_length=120)
    step: int = Field(strict=True, ge=0, le=2)
    notes: list[str] = Field(min_length=3, max_length=3)


class Conversion(Strict):
    visits: int = Field(strict=True, ge=1, le=1000000)
    actions: int = Field(strict=True, ge=0, le=1000000)
    answer: str = Field(pattern=r"^\d{1,3}([.,]\d{1,2})?\s*%?$", max_length=12)


class Invite(Strict):
    candidate: str = Field(pattern=r"^[a-f0-9]{16}$")
    topic: Literal["Собеседование", "Разбор портфолио", "Знакомство с командой"]
    offer: str | None = Field(default=None, pattern=r"^partner-[a-f0-9]{16}$")


class Contact(Strict):
    id: str = Field(pattern=r"^[a-f0-9]{16}$")
    consent: StrictBool
    sber_demo: StrictBool = False


class Shortlist(Strict):
    candidate: str = Field(pattern=r"^[a-f0-9]{16}$")
    selected: StrictBool


class Filter(Strict):
    text: str = Field(default="",max_length=200)
    offer: str | None = Field(default=None,pattern=r"^partner-[a-f0-9]{16}$")


class Reply(Strict):
    id: str = Field(pattern=r"^[a-f0-9]{16}$")
    answer: STATUS


class Scan(Strict):
    code: str = Field(pattern=r"^[a-f0-9]{32}$")


class Application(Strict):
    id: str = Field(min_length=1, max_length=128)
    action: Literal["apply", "cancel"]


class Decision(Strict):
    candidate: str = Field(pattern=r"^[a-f0-9]{16}$")
    id: str = Field(min_length=1, max_length=128)
    submission: str = Field(pattern=r"^[a-f0-9]{16}$")
    answer: STATUS


def validate(j: Journey):
    plan = j.plan.copy()
    stamp = plan.pop("signature", None)
    if (len(json.dumps(plan)) > 512_000 or not isinstance(stamp, str)
            or not hmac.compare_digest(stamp.encode(), sign(plan).encode())):
        raise HTTPException(409, "Не удалось проверить карту. Обнови подбор перед сохранением.")
    tracks = {t["id"]: t for t in plan.get("tracks", [])}
    if not tracks or (j.selected is not None and j.selected not in tracks):
        raise HTTPException(422, "Выбери одно из направлений карты.")
    if (set(j.done) | set(j.played)) - set(tracks):
        raise HTTPException(422, "Этих направлений нет в карте.")
    if j.admission:
        from admission_catalog import selected_program
        for key, program_id in j.admission.items():
            if (key not in tracks or len(program_id)>64 or not tracks[key].get("school_area")
                    or not selected_program(tracks[key],program_id)):
                raise HTTPException(422, "Выбери программу заново в разделе «Вузы».")
    for key, t in tracks.items():
        done, answers = j.done.get(key, []), j.played.get(key, [])
        if len(done) != len(set(done)) or set(done) - {s["id"] for s in t["steps"]}:
            raise HTTPException(422, "Проверь пройденные шаги.")
        if len(answers) > len(t["scene"]) or any(
                n < 0 or n >= len(t["scene"][i]["choices"]) for i, n in enumerate(answers)):
            raise HTTPException(422, "Проверь ответы примерки.")
    return j.model_dump(exclude_none=True)


def offered(j):
    if not j or not (track := chosen(j)):
        return None
    return track.get("event", j["plan"].get("event"))


def gaps(j):
    if not j or not (track := chosen(j)):
        return []
    return [s["name"] for s in track["skills"] if s["status"] == "Нет материала"]


def notify(a, db=None):
    """Refresh the opt-in inbox on demand, once per resource or event."""
    if not a["notify"]:
        return
    if a.get("life",{}).get("watches"):
        from career_life import refresh
        refresh(a,db)
    def add(key, text, url=None):
        if not any(n["id"] == key for n in a["notes"]):
            a["notes"].insert(0, {"id": key, "text": text, "url": url, "when": now()})
    for booking in a["events"]:
        if booking["status"] == "joined" and 0 <= (date.fromisoformat(booking["start"]) - events.today()).days <= 2:
            add("soon-" + booking["id"], "Скоро начало · " + booking["title"], booking["url"])
    for name in a["follow"][:]:
        item = trajectory.material_for_skill(name) or next(iter(
            opportunities.search_materials(name,track=chosen(latest(a)),limit=1,db=db)),None)
        if item:
            add("item-" + name + item["url"], "Доступен материал по навыку «" + name + "» · " + item["title"], item["url"])
            a["follow"].remove(name)
    event = offered(latest(a))
    if event and date.fromisoformat(event["start"]) >= events.today():
        add("event-" + event["id"], "В календаре твоего направления · " + event["title"], event["url"])
    a["notes"] = a["notes"][:30]


def view(a, db=None):
    from match_review import explanation
    from career_life import public_news
    track = chosen(latest(a)) if latest(a) else None
    return {"id": a["id"], "share": a["share"], "notify": a["notify"],
            "pilot": "pilot" in a, "pilot_available": pilot.eligible(a),
            "work_format":a.get("work_format",""),
            "minor":a.get("minor",False), "guardian":a.get("guardian",False),
            "offers": [{**x, "reason":explanation(track,x,a.get("portfolio",[]))}
                       for x in opportunities.list_open(track,db=db)] if track else [],
            "applications": a.get("applications", []),
            "version": a["versions"][0]["version"] if a["versions"] else 0,
            "selected": track["id"] if track else None, "demo": test_hr_session.get(),
            "versions": [{"version": v["version"], "when": v["when"], **summary(v["journey"])}
                         for v in a["versions"]],
            "invites": a["invites"], "notes": a["notes"], "follow": a["follow"],
            "news":public_news(a),"has_watches":bool(a.get("life",{}).get("watches")),
            "gaps": gaps(latest(a)), "event": offered(latest(a)),
            "events": [{k: v for k, v in b.items() if k != "pass"} for b in a["events"]]}


def persist(db, owner, a):
    notify(a, db)
    db.put(owner, a)
    return view(a,db)


@router.get("/sandbox", include_in_schema=False)
def sandbox():
    """Prevent destructive browser checks from targeting a normal installation."""
    test_db = Path(__file__).resolve().parents[1] / "tmp" / "cabinet-qa.sqlite3"
    configured = os.getenv("PULSE_CABINET_DB")
    if (not configured or os.getenv("PULSE_CABINET_POSTGRES")
            or Path(configured).resolve() not in (test_db, test_db.with_name("cabinet-offers-qa.sqlite3"))):
        raise HTTPException(404)
    return {"isolated": True}


@router.post("/create")
def create(data: Consent):
    if data.minor and not data.guardian:
        raise HTTPException(403,"Для сохранения необходимо согласие законного представителя.")
    token = secrets.token_urlsafe(32)
    a = {"id": secrets.token_hex(8), "created": now(), "versions": [], "share": False, "notify": False,
         "minor":data.minor,"guardian":data.minor and data.guardian,
         "events": [], "notes": [], "invites": [], "follow": []}
    with archive() as db:
        db.add(owner_id(token), a)
    return {"token": token, "state": view(a)}


@router.get("/me")
def me(owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner,allow_locked=True)
        if a.get("minor") and not a.get("guardian"):
            return {"locked":True,"minor":True,"guardian":False}
        if a["notify"]:
            # A refresh often finds nothing. Avoid rewriting the entire learning archive.
            previous=json.dumps([a["notes"],a["follow"],a.get("life")],ensure_ascii=False)
            notify(a,db)
            if previous!=json.dumps([a["notes"],a["follow"],a.get("life")],ensure_ascii=False):
                db.put(owner,a)
        return view(a,db)


def hide(a):
    a.update(share=False,shortlisted=False)
    for item in a.get("portfolio", []):
        if item.get("shared"):
            item.update(shared=False, revision=item["revision"]+1)
    a.pop("shared_at",None)
    for invite in a["invites"]:
        invite.pop("demo_contact",None)


@router.post("/guardian")
def guardian(data:Guardian,owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner,allow_locked=True)
        if not a.get("minor"):
            raise HTTPException(409,"Этому кабинету не требуется согласие представителя.")
        a.update(guardian=data.agree,guardian_updated=now())
        if not data.agree:
            hide(a)
            a.update(notify=False,notes=[],follow=[])
            a.pop("life",None)
            a.pop("pilot",None)
            a.pop("progress_link",None)
            a.pop("course_links",None)
            a["sync_epoch"]=secrets.token_hex(16)
            for record in a["events"]:
                record.pop("pass",None)
            db.put(owner,a)
            return {"locked":True,"minor":True,"guardian":False}
        return persist(db,owner,a)


@router.delete("/me")
def delete(owner: str = Depends(student)):
    with archive() as db:
        account(db, owner,allow_locked=True)
        db.remove(owner)
    return {"removed": True}


def append_version(a,j):
    versions=a["versions"]
    previous=latest(a)
    if j==previous:
        return
    revision=versions[0]["version"]+1 if versions else 1
    versions.insert(0, {"journey":j, "version":revision, "when":now()})
    if previous:
        pilot.progress(a,previous,j)
    del versions[12:]
    if a.get("conversations"):
        keep={v["version"] for v in versions}
        a["conversations"]=[c for c in a["conversations"] if c["version"] in keep]
    if not chosen(j):
        hide(a)
    if not previous or j.get("selected")!=previous.get("selected") or j["plan"]["signature"]!=previous["plan"]["signature"]:
        a.pop("progress_link",None)
        a.pop("course_links",None)
        a.pop("progress_sources",None)
        a["sync_epoch"]=secrets.token_hex(16)


@router.post("/versions")
def save(data: Save, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        versions = a["versions"]
        if data.version != (versions[0]["version"] if versions else 0):
            raise HTTPException(409, "На другом устройстве сохранили новую версию. Обнови кабинет.")
        j = validate(data.journey)
        if j["plan"].get("portrait",{}).get("minor") and not (a.get("minor") and a.get("guardian")):
            raise HTTPException(403,"Открой отдельный кабинет с согласием законного представителя.")
        append_version(a,j)
        return persist(db, owner, a)


@router.get("/versions/{version}")
def restore(version: int, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        for v in a["versions"]:
            if v["version"] == version:
                return validate(Journey(**v["journey"]))
    raise HTTPException(404, "Версия уже недоступна.")


@router.post("/preferences")
def preferences(data: Prefs, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        if data.pilot_consent is not None:
            pilot.enroll(a, data.pilot_consent)
        if data.work_format is not None:
            a["work_format"]=data.work_format
        if data.share is not None:
            if data.share and data.version is not None and data.version != (a["versions"][0]["version"] if a["versions"] else 0):
                raise HTTPException(409, "Карта изменилась на другом устройстве. Обнови кабинет и проверь направление.")
            if data.share and (not latest(a) or not chosen(latest(a))):
                raise HTTPException(409, "Сохрани карту с выбранным направлением.")
            if not data.share:
                hide(a)
            else:
                if not a["share"]:
                    a["shared_at"] = now()
                a["share"]=True
        if data.notify is not None:
            a["notify"] = data.notify
            if not data.notify:
                a["notes"] = []
                a["follow"] = []
                from career_life import stop
                stop(a)
        return persist(db, owner, a)


@router.post("/pilot/visit")
def visit(owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        before = dict(a.get("pilot", {}))
        hint = pilot.visit(a)
        if before != a.get("pilot", {}):
            db.put(owner,a)
        return {"hint":hint}


@router.get("/hr/pilot",dependencies=[Depends(organizer)])
def pilot_metrics():
    with archive() as db:
        return {"groups":pilot.report(db)}


@router.post("/follow")
def follow(data: Follow, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        if data.enabled:
            if not a["notify"] or data.name not in gaps(latest(a)):
                raise HTTPException(409, "Разреши уведомления и выбери отсутствующий материал на карте.")
            if data.name not in a["follow"]:
                a["follow"].append(data.name)
        elif data.name in a["follow"]:
            a["follow"].remove(data.name)
        return persist(db, owner, a)


@router.post("/applications")
def apply(data: Application, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        records = a.setdefault("applications", [])
        existing = next((r for r in records if r["id"] == data.id), None)
        if data.action == "cancel":
            if not existing or existing["status"] not in ("pending", "accepted"):
                raise HTTPException(409, "Активной заявки нет.")
            existing.update(status="cancelled", when=now())
        else:
            if not profile(a):
                raise HTTPException(409, "Сохрани выбранную роль и разреши просмотр для HR.")
            target = next((r for r in opportunities.list_open(chosen(latest(a)),db=db) if r["id"] == data.id), None)
            if not target:
                raise HTTPException(409, "Предложение уже недоступно для этого направления.")
            if existing and existing["status"] != "cancelled":
                return view(a,db)
            if existing:
                records.remove(existing)
            records.insert(0, {**{k: target[k] for k in ("id", "kind", "url", "title", "deadline")},
                               "submission": secrets.token_hex(8), "status": "pending", "when": now()})
            pilot.visit(a,action=True)
        return persist(db, owner, a)


@router.get("/project")
def read_project(owner: str = Depends(student)):
    with archive() as db:
        return {"project": account(db, owner).get("project")}


def check_revision(a, revision):
    if revision != a.get("project", {}).get("revision"):
        raise HTTPException(409, "Проект изменился на другом устройстве. Открой последнюю версию.")


@router.post("/project")
def save_project(data: Project, owner: str = Depends(student)):
    if any(len(note) > 1600 for note in data.notes):
        raise HTTPException(422, "В каждом шаге доступно 1600 символов.")
    with archive() as db:
        a = account(db, owner)
        check_revision(a, data.revision)
        a["project"] = {**data.model_dump(), "revision": secrets.token_hex(12), "when": now()}
        db.put(owner, a)
        return {"project": a["project"]}


@router.delete("/project")
def delete_project(data: ProjectRevision, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        check_revision(a, data.revision)
        a.pop("project", None)
        db.put(owner, a)
        return {"project": None}


@router.post("/project/conversion")
def conversion(data: Conversion):
    """Stateless anonymous practice. No owner, model or ranking is involved."""
    if data.actions > data.visits:
        raise HTTPException(422, "Число заявок не может превышать число посетителей.")
    expected = (Decimal(data.actions * 100) / data.visits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    answer = Decimal(data.answer.rstrip("% ").replace(",", "."))
    value = format(expected, "f").rstrip("0").rstrip(".").replace(".", ",")
    return {"correct": answer == expected,
            "explanation": f"Доля заявок = {data.actions} ÷ {data.visits} × 100 = {value} %."}


@router.post("/hr/decision", dependencies=[Depends(organizer)])
def decide(data: Decision):
    with archive() as db:
        for owner, a in db.by_ref(data.candidate):
            if a["id"] != data.candidate or not profile(a):
                continue
            for record in a.get("applications", []):
                if (record["id"] == data.id and record["submission"] == data.submission
                        and record["status"] == "pending"):
                    record.update(status=data.answer, when=now())
                    db.put(owner, a)
                    return profile(a)
    raise HTTPException(409, "Заявка недоступна или её статус изменился.")


def qr(code, request):
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
    matrix = QRCode(None, QRErrorCorrectLevel.M)
    matrix.addData(base(request) + "/hr#checkin=" + code)
    matrix.make()
    return ["".join("1" if x else "0" for x in row) for row in matrix.modules]


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


@router.post("/events")
def event_action(data: EventAction, request: Request, owner: str = Depends(student)):
    if data.action != "join" and data.document_confirmed:
        raise HTTPException(422, "Подтверждение документа возможно только при записи.")
    with archive() as db:
        a = account(db, owner)
        record = next((e for e in a["events"] if e["id"] == data.id), None)
        if data.action == "join":
            event = offered(latest(a))
            if not event or event["id"] != data.id or date.fromisoformat(event["end"]) <= events.today():
                raise HTTPException(409, "Проверь актуальное событие на сохранённой карте.")
            # The signed saved map identifies the offer. Confirm the condition
            # against the current local source before accepting a new booking.
            schedule = events.schedule(on=date.fromisoformat(event["start"]),db=db)
            live = next((e for e in schedule if e["id"] == event["id"]), None)
            if "source" in event or live is not None:
                if not live or any(live[k] != event[k] for k in ("start", "end", "title", "url")) or (
                    events.document_condition(live) != events.document_condition(event)
                ):
                    raise HTTPException(409, "Условия события изменились. Обнови и сохрани карту.")
            required = event.get("document_required", False)
            if required and not data.document_confirmed:
                raise HTTPException(422, "Подтверди, что возьмёшь документ с собой. Номер и скан не нужны.")
            if not required and data.document_confirmed:
                raise HTTPException(422, "Для этого события документ не требуется.")
            if not record:
                record = {k: event[k] for k in ("id", "title", "url", "start", "end", "label")}
                a["events"].insert(0, record)
            if record.get("status") != "visited":
                if record.get("status") != "joined":
                    pilot.visit(a,action=True)
                record["status"] = "joined"
        elif not record or record["status"] != "joined":
            raise HTTPException(409, "Активной записи нет.")
        elif data.action == "cancel":
            record.update(status="cancelled")
            record.pop("pass", None)
            a["notes"] = [n for n in a["notes"] if n["id"] != "soon-" + data.id]
        else:
            if date.fromisoformat(record["end"]) <= events.today():
                raise HTTPException(409, "Событие завершилось.")
            token = secrets.token_hex(16)
            record["pass"] = {"digest": digest(token), "expires": time.time() + 300}
        state = persist(db, owner, a)
    if data.action == "ticket":
        return {"ticket": {"code": token, "matrix": qr(token, request)}, "state": state}
    return {"state": state}


@router.get("/hr", dependencies=[Depends(organizer)])
def candidates():
    with archive() as db:
        return {"candidates": list(db.public())}


@router.get("/hr/catalog", dependencies=[Depends(organizer)])
def list_catalog():
    catalog = hr_catalog.catalog()
    if test_hr_session.get():
        catalog["demo"] = True
    return catalog


@router.post("/hr/demo-student")
def demo_student(response: Response, token: str = Depends(auth)):
    access = issue_demo_pass(token)
    if not access:
        raise HTTPException(403,"Нужен ключ тестового работодателя.")
    response.headers["Cache-Control"]="no-store"
    return {"access": access}


@router.post("/hr/search", dependencies=[Depends(organizer)])
def search(data:Filter):
    from catalogue import BY_ID, PATTERNS
    with archive() as db:
        term=hr_catalog.norm(data.text).strip()
        if data.offer:
            offer=next((x for x in opportunities.list_open(db=db) if x["id"]==data.offer),None)
            if not offer:
                raise HTTPException(409,"Эта позиция закрыта. Обновите каталог.")
            roles=set(offer["roles"])
            skills=offer["skills"]
        else:
            skills=hr_catalog.extract(term)
            roles={str(n) for n,pattern in PATTERNS.items() if pattern.search(term)}
            roles.update(str(n) for n,role in BY_ID.items() if term and term in hr_catalog.norm(role.title))
        found=[]
        for candidate in db.public():
            solved=[name for name in skills if name in candidate["skills"]]
            practice=[name for name in skills if name in candidate["studying"]]
            examples={s for x in candidate.get("portfolio",[]) for s in x["skills"]}
            direct=candidate["role_id"] in roles
            if (roles or skills) and not (solved or practice or direct or examples.intersection(skills)):
                continue
            if term and not data.offer and not roles and not skills:
                if term not in candidate["id"] and term not in hr_catalog.norm(candidate["role"]):
                    continue
            found.append((len(solved),direct,len(practice),candidate))
        found.sort(key=lambda hit:(-hit[0],not hit[1],-hit[2],hit[3]["id"]))
        return {"skills":skills,"candidates":[hit[3] for hit in found]}


@router.post("/hr/catalog", dependencies=[Depends(organizer)])
def publish(data:hr_catalog.Publication):
    return hr_catalog.publish(data)


@router.post("/hr/catalog/visibility", dependencies=[Depends(organizer)])
def set_visibility(data:hr_catalog.Visibility):
    return hr_catalog.publish(data)


@router.post("/hr/catalog/skills", dependencies=[Depends(organizer)])
def detect(data:hr_catalog.Extract):
    return {"skills":hr_catalog.extract(data.title+" "+data.description)}


@router.post("/hr/shortlist", dependencies=[Depends(organizer)])
def shortlist(data:Shortlist):
    with archive() as db:
        for owner,a in db.by_ref(data.candidate):
            if a["id"]==data.candidate and profile(a):
                a["shortlisted"]=data.selected
                db.put(owner,a)
                return profile(a)
    raise HTTPException(404,"Профиль закрыт или удалён.")


@router.post("/hr/invite", dependencies=[Depends(organizer)])
def invite(data: Invite):
    with archive() as db:
        for owner, a in db.by_ref(data.candidate):
            if a["id"] != data.candidate or not profile(a):
                continue
            details={}
            if data.offer:
                offer=next((x for x in opportunities.list_open(db=db) if x["id"]==data.offer),None)
                if not offer:
                    raise HTTPException(409,"Это предложение уже закрыто.")
                details={"offer":data.offer,"title":offer["title"],"url":offer["url"]}
            if not any(i["topic"] == data.topic and i.get("offer")==data.offer for i in a["invites"]):
                a["invites"].insert(0, {"id": secrets.token_hex(8), "topic": data.topic,
                                        "when": now(), "status": "pending", **details})
                db.put(owner, a)
            return profile(a)
    raise HTTPException(404, "Профиль закрыт или удалён.")


@router.post("/reply")
def reply(data: Reply, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        for i in a["invites"]:
            if i["id"] == data.id and i["status"] == "pending":
                if data.answer=="accepted":
                    if not a["share"]:
                        raise HTTPException(409,"Сначала открой профиль работодателю во вкладке «Доступ».")
                    if i.get("offer") and not offer_active(i,db):
                        raise HTTPException(409,"Предложение изменилось или уже закрыто.")
                i["status"] = data.answer
                return persist(db, owner, a)
    raise HTTPException(409, "Открытого приглашения с таким номером нет.")


def offer_active(invite,db):
    return any(offer["id"]==invite["offer"] and offer["url"]==invite["url"]
               and offer["title"]==invite["title"] for offer in opportunities.list_open(db=db))


@router.post("/contact")
def contact(data:Contact, owner:str=Depends(student)):
    """Demonstrates unlocking per invitation. Never stores or invents a real address."""
    with archive() as db:
        a=account(db,owner)
        i=next((i for i in a["invites"] if i["id"]==data.id),None)
        if not i or i["status"]!="accepted":
            raise HTTPException(409,"Сначала прими приглашение.")
        if data.consent:
            if not a["share"] or not data.sber_demo:
                raise HTTPException(403,"Нужны открытый профиль и демонстрационное подключение Сбер ID.")
            if i.get("offer") and not offer_active(i,db):
                raise HTTPException(409,"Предложение изменилось или уже закрыто.")
            i["demo_contact"]=demo_address(i["id"])
        else:
            i.pop("demo_contact",None)
        return persist(db,owner,a)


@router.post("/hr/checkin", dependencies=[Depends(organizer)])
def checkin(data: Scan):
    key = digest(data.code)
    with archive() as db:
        for owner, a in db.by_ref(key):
            for record in a["events"]:
                ticket = record.get("pass", {})
                if ticket.get("digest") != key or record["status"] != "joined":
                    continue
                if ticket["expires"] < time.time() or date.fromisoformat(record["end"]) <= events.today():
                    raise HTTPException(409, "Срок пропуска истёк.")
                record.pop("pass")
                record.update(status="visited", when=now())
                db.put(owner, a)
                return {"title": record["title"], "when": record["when"]}
    raise HTTPException(409, "Пропуск закрыт, использован или относится к другой площадке.")


def seed_test_candidates():
    """Create anonymous fixtures only when the test workspace is first provisioned."""
    from interview import Answer, Interview, interview
    if not test_hr_session.get():
        raise RuntimeError("Требуется тестовый кабинет.")
    examples = [
        ("Анализ данных и SQL", "Гибрид", 2),
        ("Хочу создавать баннеры и иллюстрации", "Удалённо", 1),
        ("Мне интересно программировать на Python", "В офисе", 3),
    ]
    with archive() as db:
        for interest, work, solved in examples:
            owner = owner_id("test-profile:" + interest)
            if db.one(owner):
                continue
            req = Interview(answers=[Answer(id="interest", text=interest)], finish=True)
            plan = trajectory.build_plan(req, interview(req))
            track = plan["tracks"][0]
            role = track["id"]
            answers = [next(i for i, c in enumerate(s["choices"]) if c["correct"])
                       for s in track["scene"][:solved]]
            journey = {"plan": plan, "selected": role, "played": {role: answers},
                       "done": {role: [s["id"] for s in track["steps"][:solved]]}}
            stamp = now()
            db.add(owner, {"id": secrets.token_hex(8), "created": stamp, "share": True,
                           "work_format": work, "events": [], "invites": [], "notify": False,
                           "versions": [{"version": 1, "when": stamp, "journey": journey}]})


if __name__ == "__main__":
    import argparse
    from cabinet_store import init_hr
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--init-hr", action="store_true")
    mode.add_argument("--init-test-hr", action="store_true")
    options = parser.parse_args()
    if options.init_test_hr:
        test_hr_session.set(True)
        seed_test_candidates()
    init_hr(demo=options.init_test_hr)
