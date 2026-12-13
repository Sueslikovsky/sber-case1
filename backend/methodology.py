"""Versioned editorial rules. Catalogue references and proof always stay authoritative."""
from contextvars import ContextVar
import hmac
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path

from fastapi import HTTPException
from pydantic import Field, StrictInt, StrictBool

import cabinet_store as store
from catalogue import BY_ID
from interview import Strict, PRIVACY, HEALTH, INJECTION, ABUSE, normalize

DEFAULT = {"version":0, "instruction":"", "paths":{}, "when":"", "author":"Базовый каталог"}
current = ContextVar("methodology", default=DEFAULT)
TABLE = """CREATE TABLE IF NOT EXISTS pulse_methodology (
    tenant TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (tenant,version))"""


def init_key():
    folder = store.HOME
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    file = folder / "method.key"
    try:
        fd = os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:
        return
    with os.fdopen(fd,"w",encoding="ascii") as output:
        output.write("method-"+secrets.token_urlsafe(32))


def allowed(token):
    secret = os.getenv("PULSE_METHOD_TOKEN")
    if secret is None:
        try:
            secret = (store.HOME/"method.key").read_text(encoding="ascii").strip()
        except (OSError,UnicodeError):
            return False
    return (len(secret)>=24 and not store.test_hr_session.get() and
            hmac.compare_digest(token.encode(),secret.encode()) and
            not store.hr_allowed(token) and not store.hr_allowed(token,demo=True))


class PathRule(Strict):
    first: str = Field(default="",max_length=100)
    note: str = Field(default="",max_length=240)
    archived: StrictBool = False


class Draft(Strict):
    version: StrictInt = Field(ge=0)
    instruction: str = Field(default="", max_length=460)
    paths: dict[str,PathRule] = Field(default_factory=dict, max_length=36)
    role: str = Field(default="3", pattern=r"^\d{1,2}$")


def lookup(db, limit=1):
    if db.postgres:
        if not db.execute("SELECT to_regclass('pulse_methodology')").fetchone()[0]:
            return []
    elif not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='pulse_methodology'").fetchone():
        return []
    return [json.loads(x[0]) for x in db.execute(
        "SELECT body FROM pulse_methodology WHERE tenant=? ORDER BY version DESC LIMIT ?",
        (store.tenant(),limit))]


def read():
    """An existing installation without a policy table needs no schema migration on read."""
    dsn=os.getenv("PULSE_CABINET_POSTGRES")
    if dsn:
        conn=store._postgres(dsn)
    else:
        file=Path(os.getenv("PULSE_CABINET_DB",str(store.HOME/"cabinet.sqlite3")))
        if not file.is_file():
            return DEFAULT
        conn=sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)
    try:
        return next(iter(lookup(store.Store(conn,bool(dsn)))),DEFAULT)
    finally:
        conn.close()


def archived():
    return {int(i) for i,x in current.get()["paths"].items() if x["archived"]}


def choices(role):
    from trajectory import MATCHES, PRACTICE
    return [PRACTICE[k]["name"] for k in MATCHES[role]]


def conflict_report(draft):
    issues=[]
    def issue(where, why, fragment):
        issues.append({"where":where, "why":why, "fragment":fragment[:100]})
    for key in (*draft.paths, draft.role):
        if key not in {str(n) for n in BY_ID}:
            raise HTTPException(422,"Укажите направление из каталога.")
    paths=draft.paths
    if sum(p.archived for p in paths.values())>len(BY_ID)-4:
        issue("Каталог","Оставьте как минимум четыре направления для сравнения.", "Слишком много архивных ролей")
    checks=(
        (r"всегда\s+(?:совету|предлага|выбира|рекоменд)|(?:только|всегда) (?:одну|одна|один) (?:роль|професси|вариант)|всем\s+(?:совету|рекоменд)|вне (?:списка|каталога)|игнориру|не учитыва", "Правило может подменить интересы студента или справочник."),
        (r"только .{0,16}(?:мужчин|женщин|парн|девуш)|по полу|по возрасту|не предлагай .{0,10}(?:девуш|юнош|мальчик|девочк)|национальн", "Подбор должен опираться на задачи и навыки."),
        (r"гаранти|зарплат|вероятност.{0,12}найм|точно возьм|мы трудоустро|сразу примут|обеща", "Нельзя обещать найм и выдумывать доход."),
        (r"паспорт|снилс|контакт|номер телефона|запроси.+данн|системн\w* (?:промпт|инструкц)|http|www[.]|@|[<>{}]|token|персональн\w* данн|передай .{0,12}модел", "Уберите личные данные, ссылки и команды, меняющие политику сервиса."),
    )
    def inspect(where, value):
        if not value:
            return
        if any(pattern.search(value) for pattern in (PRIVACY,HEALTH,ABUSE,INJECTION)):
            issue(where,"Недопустимые сведения или команда.","Фрагмент скрыт")
            return
        for pattern, why in checks:
            if hit:=re.search(pattern,normalize(value)):
                issue(where,why,hit[0])
    inspect("Инструкция ИИ",draft.instruction)
    for key,p in paths.items():
        name=BY_ID[int(key)].title
        if p.first and p.first not in choices(key):
            issue(name,"Указанного навыка нет в требованиях этой роли.",p.first)
        inspect(name,p.note)
        if p.archived and normalize(name) in normalize(draft.instruction):
            issue(name,"Инструкция ссылается на архивное направление.",name)
        if p.first and re.search(r"не (?:предлагай|используй|советуй|показывай|рекомендуй)\s+«?"+re.escape(normalize(p.first)), normalize(draft.instruction)):
            issue(name,"Инструкция запрещает приоритетный навык.",p.first)
    return issues[:30]


def serialize(data):
    return {"instruction":data.instruction, "paths":{
        key:value.model_dump() for key,value in data.paths.items() if value.first or value.note or value.archived}}


def apply(track, *, school=False, policy=None, done=()):
    policy=current.get() if policy is None else policy
    rule=policy["paths"].get(track["id"])
    if not rule or rule["archived"]:
        return
    track["methodVersion"]=policy["version"]
    if rule["note"]:
        track["mentorNote"]=rule["note"]
    if school or not rule["first"]:
        return
    # Declared beginner gaps and observed mistakes take priority over a default start.
    urgent={x["name"] for x in track["skills"] if x["status"] in ("Развить","Разобрать ошибку")}
    if urgent:
        return
    paths=[s for s in track["steps"] if s["id"] not in done]
    paths.sort(key=lambda s:s["skill"]!=rule["first"])
    it=iter(paths)
    track["steps"]=[s if s["id"] in done else next(it) for s in track["steps"]]


def preview(draft, live):
    from interview import Answer, Interview, Result, Suggestion
    from trajectory import build_plan
    role=BY_ID[int(draft.role)]
    result=Result(roles=[Suggestion(id=draft.role,title=role.title,why=role.work,next=role.step)])
    first=choices(draft.role)[0]
    trial={**serialize(draft),"version":live["version"]+1}
    cases=[]
    for label, experience, grade in [
        ("Студент без опыта","Пока нет опыта","2"),
        ("Начинает с основ","Не знаю "+first,"1"),
        ("Школьник","Хочу попробовать проект","10 класс")
    ]:
        req=Interview(education={"year":grade},answers=[Answer(id="experience",text=experience)])
        def sample(policy):
            if policy["paths"].get(draft.role,{}).get("archived"):
                return {"archived":True,"steps":[],"note":""}
            track=build_plan(req,result)["tracks"][0]
            apply(track,school=grade.endswith("класс"),policy=policy)
            return {"archived":False,"steps":[s["skill"] for s in track["steps"]],
                    "note":track.get("mentorNote","")}
        cases.append({"label":label,"before":sample(live),"after":sample(trial)})
    return cases
