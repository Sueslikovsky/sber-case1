"""Narrow, expiring capabilities for Telegram checkmarks and course completion receipts."""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import os
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, StrictBool, StrictInt

import cabinet_store as store
from cabinet import student, account, now, append_version, auth, no_store
from cabinet_store import latest, chosen, archive, tenant, test_hr_session
from interview import Strict
from routes import Export, resolve

router=APIRouter(prefix="/api/v1",tags=["progress"],dependencies=[Depends(no_store)])
DAY=86400
TABLE="""CREATE TABLE IF NOT EXISTS pulse_progress_grants (
    tenant TEXT NOT NULL, digest TEXT NOT NULL, owner TEXT NOT NULL, expiry BIGINT NOT NULL,
    PRIMARY KEY (tenant,digest),
    FOREIGN KEY (tenant,owner) REFERENCES pulse_accounts(tenant,owner) ON DELETE CASCADE)"""


def init_lms_key():
    if os.getenv("PULSE_LMS_KEY"):
        return
    store.HOME.mkdir(mode=0o700,parents=True,exist_ok=True)
    try:
        fd=os.open(store.HOME/"lms.key",os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:
        return
    with os.fdopen(fd,"w",encoding="ascii") as f:
        f.write("lms-"+secrets.token_urlsafe(32))


def lms_key():
    if "PULSE_LMS_KEY" in os.environ:
        return os.environ["PULSE_LMS_KEY"]
    try:
        return (store.HOME/"lms.key").read_text(encoding="ascii").strip()
    except (OSError,UnicodeError):
        return ""


def lms(token:str=Depends(auth)):
    secret=lms_key()
    if (len(secret)<28 or test_hr_session.get() or not hmac.compare_digest(token.encode(),secret.encode())
            or store.hr_allowed(token) or store.hr_allowed(token,demo=True)):
        raise HTTPException(403,"Нужен отдельный ключ учебной платформы.")


def register(db,owner):
    if db.postgres:
        db.execute("SELECT pg_advisory_xact_lock(83891249)")
    db.execute(TABLE)
    db.execute("DELETE FROM pulse_progress_grants WHERE tenant=? AND expiry<=?",(tenant(),int(time.time())))
    key=secrets.token_urlsafe(32)
    digest=sha256(key.encode()).hexdigest()
    expiry=int(time.time())+DAY
    db.execute("INSERT INTO pulse_progress_grants(tenant,digest,owner,expiry) VALUES (?,?,?,?)",
               (tenant(),digest,owner,expiry))
    return key,{"digest":digest,"expiry":expiry}


def by_grant(db,key):
    digest=sha256(key.encode()).hexdigest()
    exists=db.execute("SELECT to_regclass('pulse_progress_grants')").fetchone()[0] if db.postgres else db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pulse_progress_grants'").fetchone()
    row=exists and db.execute("""SELECT owner FROM pulse_progress_grants WHERE tenant=? AND digest=? AND expiry>?""",
                              (tenant(),digest,int(time.time()))).fetchone()
    if not row:
        raise HTTPException(410,"Доступ истёк. Запроси новое подключение в кабинете.")
    return row[0],account(db,row[0]),digest


class Selection(Strict):
    signature:str=Field(pattern=r"^[a-f0-9]{64}$")
    track:str=Field(pattern=r"^\d{1,3}$")


class Check(Strict):
    step:str=Field(min_length=1,max_length=128)
    checked:StrictBool
    revision:StrictInt=Field(ge=1)


class WebCheck(Check,Selection):
    pass


class BotCheck(Strict):
    grant:str=Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    change:Check|None=None


class Course(Selection):
    step:str=Field(min_length=1,max_length=128)


class Receipt(Strict):
    enrollment:str=Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    material_id:str=Field(min_length=1,max_length=128)
    event_id:str=Field(pattern=r"^[A-Za-z0-9_.-]{8,96}$")


def match(a,signature,role):
    j=latest(a)
    return bool(j and j["plan"]["signature"]==signature and j.get("selected")==role and chosen(j))


def ensure(a,signature,role):
    if not match(a,signature,role):
        raise HTTPException(409,"Сначала сохрани эту карту и выбранное направление в кабинете.")


def state(a):
    j=latest(a)
    t=chosen(j)
    done=j["done"].get(t["id"],[])
    active=a.get("progress_link",{}).get("expiry",0)>time.time()
    sources={k:v for k,v in a.get("progress_sources",{}).items() if k in done}
    linked={k:x["expiry"] for k,x in a.get("course_links",{}).items() if x["expiry"]>time.time() and not x.get("event")}
    return {"matched":True,"revision":a["versions"][0]["version"],"done":done,
            "telegram":active,"sources":sources,"courses":linked,"course_enabled":len(lms_key())>=28}


def check_step(a,step):
    track=chosen(latest(a))
    found=next((x for x in track["steps"] if x["id"]==step),None)
    if not found:
        raise HTTPException(422,"В этой карте нет такого шага.")
    return found


def update(db,owner,a,step,checked,source,revision=None):
    check_step(a,step)
    j=deepcopy(latest(a))
    done=j["done"].setdefault(j["selected"],[])
    if revision is not None and revision!=a["versions"][0]["version"] and (step in done)!=checked:
        raise HTTPException(409,"Прогресс изменился на другом устройстве. Проверь отметки и повтори.")
    if checked and step not in done:
        done.append(step)
    elif not checked and step in done:
        done.remove(step)
    sources=a.setdefault("progress_sources",{})
    if checked and (source=="partner" or step not in sources):
        sources[step]=source
    if not checked:
        sources.pop(step,None)
    append_version(a,j)
    db.put(owner,a)
    return state(a)


def prepare_transfer(data:Export,owner):
    with archive() as db:
        a=account(db,owner)
        ensure(a,data.plan["signature"],data.track_id)
        if set(data.done)!=set(state(a)["done"]):
            raise HTTPException(409,"Сохрани отметки в кабинете перед подключением.")
        return owner,a.get("sync_epoch","")


def activate(transfer,link):
    owner,epoch=link
    with archive() as db:
        a=account(db,owner)
        ensure(a,transfer.plan["signature"],transfer.track_id)
        if epoch!=a.get("sync_epoch",""):
            raise HTTPException(410,"Подключение отменено.")
        key,grant=register(db,owner)
        a["progress_link"]=grant
        a["sync_epoch"]=secrets.token_hex(16)
        db.put(owner,a)
        return {"grant":key, "revision":state(a)["revision"],"done":state(a)["done"]}


@router.post("/cabinet/progress")
def read(data:Selection,owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        return state(a) if match(a,data.signature,data.track) else {"matched":False}


@router.post("/cabinet/progress/check")
def website(data:WebCheck,owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        ensure(a,data.signature,data.track)
        if not state(a)["telegram"]:
            raise HTTPException(409,"Связь с Telegram отключена.")
        return update(db,owner,a,data.step,data.checked,"site",data.revision)


@router.delete("/cabinet/progress/telegram")
def unlink(owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        a.pop("progress_link",None)
        a["sync_epoch"]=secrets.token_hex(16)
        db.put(owner,a)
    return {"ok":True}


@router.post("/telegram/progress",include_in_schema=False)
def worker(data:BotCheck,request:Request):
    if not request.client or request.client.host not in ("127.0.0.1","::1") or test_hr_session.get():
        raise HTTPException(403,"Доступно только локальному боту.")
    with archive() as db:
        owner,a,digest=by_grant(db,data.grant)
        if digest!=a.get("progress_link",{}).get("digest"):
            raise HTTPException(410,"Подключение отключено. Получи новый код на сайте.")
        if data.change:
            x=data.change
            update(db,owner,a,x.step,x.checked,"telegram",x.revision)
        row=state(a)
        return {"revision":row["revision"],"done":row["done"]}


@router.post("/cabinet/progress/course")
def course_link(data:Course,owner:str=Depends(student)):
    if test_hr_session.get() or len(lms_key())<28:
        raise HTTPException(409,"Нет подключения учебной платформы.")
    with archive() as db:
        a=account(db,owner)
        ensure(a,data.signature,data.track)
        check_step(a,data.step)
        if data.step in state(a)["done"]:
            raise HTTPException(409,"Этот шаг уже выполнен.")
        key,grant=register(db,owner)
        a.setdefault("course_links",{})[data.step]=grant
        db.put(owner,a)
    return {"enrollment":key,"material_id":data.step,"expires":grant["expiry"]}


@router.post("/cabinet/progress/revoke-course")
def revoke(data:Course,owner:str=Depends(student)):
    with archive() as db:
        a=account(db,owner)
        ensure(a,data.signature,data.track)
        a.get("course_links",{}).pop(data.step,None)
        db.put(owner,a)
    return {"ok":True}


@router.post("/integrations/learning/completed",dependencies=[Depends(lms)])
def complete(data:Receipt):
    """No personal identifiers or arbitrary text accepted. Only the exact consented step."""
    with archive() as db:
        owner,a,digest=by_grant(db,data.enrollment)
        grant=a.get("course_links",{}).get(data.material_id)
        if not grant or grant["digest"]!=digest:
            raise HTTPException(410,"Привязка шага больше не действует.")
        identity=sha256(data.event_id.encode()).hexdigest()
        if grant.get("event"):
            if grant["event"]!=identity:
                raise HTTPException(409,"Завершение уже подтверждено.")
            return {"recorded":True,"duplicate":True}
        item=check_step(a,data.material_id)
        if len(a.get("portfolio",[]))>=30:
            raise HTTPException(409,"В портфолио нет свободного места для подтверждения.")
        grant["event"]=identity
        a.setdefault("portfolio",[]).insert(0,{
            "id":secrets.token_hex(8),"revision":1,"kind":"Курс","title":item["title"],
            "summary":"Учебная платформа подтвердила завершение шага по теме «"+item["skill"]+"».",
            "skills":[item["skill"]],"shared":False,"verified":True,"url":item["url"],
            "when":datetime.now(timezone.utc).date().isoformat(),"updated":now()
        })
        update(db,owner,a,data.material_id,True,"partner")
    return {"recorded":True,"duplicate":False}
