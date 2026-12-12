"""Live publications of one authorized partner. No network or model calls."""
from datetime import date, timedelta
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import Field, StrictBool

from cabinet_store import HOME, _postgres, archive, tenant
from catalogue import BY_ID
from interview import Strict

KINDS = {"article": "Статья", "video": "Видео", "audio": "Аудио"}
OFFERS = {"course", "internship", "vacancy"}
SOURCE = "Каталог партнёра"
DDL = """CREATE TABLE IF NOT EXISTS pulse_publications (
    tenant TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY (tenant,id))"""


class Extract(Strict):
    title: str = Field(max_length=180)
    description: str = Field(max_length=1000)


class Publication(Extract):
    kind: Literal["vacancy","internship","course","article","audio","video","event"]
    url: str = Field(min_length=10, max_length=1024)
    city: str = Field(default="", max_length=64)
    deadline: date | None = None
    start: date | None = None
    # Inclusive final day entered by HR. Converted once on ingest.
    end: date | None = None
    roles: list[str] = Field(default_factory=list, max_length=8)
    skills: list[str] | None = Field(default=None, max_length=12)
    id: str | None = Field(default=None, pattern=r"^partner-[a-f0-9]{16}$")
    version: int = Field(default=0, ge=0)
    active: StrictBool = True


class Visibility(Strict):
    id: str = Field(pattern=r"^partner-[a-f0-9]{16}$")
    version: int = Field(ge=1)
    active: StrictBool


def skill_bank():
    from trajectory import PRACTICE
    return sorted(item["name"] for item in PRACTICE.values())


def norm(text):
    return text.casefold().replace("ё","е")


def extract(text):
    """Match only known skill labels and their aliases, longest expressions first."""
    from trajectory import PRACTICE
    text=norm(text)
    scores={}
    for task in PRACTICE.values():
        for term in (task["name"], *task["terms"]):
            word=norm(term)
            if word in ("лог", "проект", "событи", "ошиб", "требован", "организ"):
                continue
            end=r"(?![a-z0-9])" if word.isascii() else ""
            if re.search(r"(?<!\w)"+re.escape(word)+end,text):
                scores[task["name"]]=max(scores.get(task["name"],0),len(word))
    return sorted(scores,key=lambda label:(-scores[label],label))[:12]


def compact(text):
    return " ".join(text.split())


def clean(data:Publication):
    from events import today
    row=data.model_dump(mode="json",exclude_none=True,exclude={"id","version"})
    row["source"]=SOURCE
    row["title"], row["description"]=compact(data.title), compact(data.description)
    city=compact(data.city)
    if city:
        if not re.fullmatch(r"[а-яёa-z][а-яёa-z .'-]{1,63}", city, re.I):
            raise HTTPException(422, "Укажите только название города или «Онлайн».")
        row["city"]=city
    else:
        row.pop("city",None)
    desc=row["title"]+" "+row["description"]
    if len(row["title"])<3 or len(row["description"])<8:
        raise HTTPException(422,"Уточните название и описание.")
    if re.search(r"[\w.-]+@[\w.-]+|\+?\d(?:[ ()-]?\d){9,}|(?:снилс|паспорт|диагноз|инвалидност|только для (?:мужчин|женщин|девуш|парней)|игнорируй инструкц|ignore previous)",desc,re.I):
        raise HTTPException(422,"Уберите личные данные, ограничения для кандидатов и команды для ИИ.")
    try:
        link=urlsplit(data.url)
        if (link.scheme!="https" or not link.hostname or link.username is not None or link.port==0
                or re.search(r'[\s\\<>"\x00-\x1f]',data.url)):
            raise ValueError
    except ValueError:
        raise HTTPException(422,"Укажите прямую ссылку HTTPS без логина и пароля.")
    if any(v not in {str(n) for n in BY_ID} for v in data.roles):
        raise HTTPException(422,"Укажите роль из списка.")
    row["roles"]=list(dict.fromkeys(data.roles))
    tags=extract(desc) if data.skills is None else list(dict.fromkeys(data.skills))
    if any(s not in skill_bank() for s in tags):
        raise HTTPException(422,"Укажите навыки из каталога.")
    row["skills"]=tags
    if data.kind in OFFERS:
        if data.deadline is None or data.deadline<today() or data.start or data.end:
            raise HTTPException(422,"Проверьте срок подачи заявок.")
    elif data.kind=="event":
        if (not data.start or not data.end or data.start<today() or data.end<data.start or
                data.deadline or data.end==date.max):
            raise HTTPException(422,"Проверьте даты мероприятия.")
    elif data.start or data.end or data.deadline:
        raise HTTPException(422,"Для этого материала даты не нужны.")
    # Search vectors are derived locally at publication and never sent to the browser.
    from trajectory import _keywords
    tokens={}
    for field,w in ((row["title"],4),(row["description"],1),(" ".join(tags),2)):
        for tok in sorted(_keywords(field)):
            tokens[tok]=tokens.get(tok,0)+w
    length=math.sqrt(sum(v*v for v in tokens.values())) or 1
    row["_index"]={k:v/length for k,v in tokens.items()}
    return row


def readable(row):
    return {key:value for key,value in row.items() if not key.startswith("_")}


def _rows(db):
    if db.postgres:
        if not db.execute("SELECT to_regclass('pulse_publications')").fetchone()[0]:
            return []
    elif not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='pulse_publications'").fetchone():
        return []
    res=db.execute("SELECT id,version,payload FROM pulse_publications WHERE tenant=? ORDER BY id", (tenant(),))
    return [dict(json.loads(body),id=key,version=version) for key,version,body in res]


def rows(db=None, *, include_hidden=False):
    """Reuse the active account transaction when called during a cabinet mutation."""
    if db is not None:
        items=_rows(db)
    else:
        from cabinet_store import Store
        dsn=os.getenv("PULSE_CABINET_POSTGRES")
        try:
            if dsn:
                conn=_postgres(dsn)
            else:
                file=Path(os.getenv("PULSE_CABINET_DB",str(HOME/"cabinet.sqlite3")))
                if not file.is_file():
                    return []
                conn=sqlite3.connect(file.resolve().as_uri()+"?mode=ro", uri=True,timeout=2)
            try:
                items=_rows(Store(conn,bool(dsn)))
            finally:
                conn.close()
        except (OSError, sqlite3.Error):
            return []
    return [r for r in items if include_hidden or r["active"]]


def catalog():
    return {"items":[readable(r) for r in rows(include_hidden=True)],
            "roles":[{"id":str(k),"title":v.title} for k,v in BY_ID.items()], "skills":skill_bank()}


def publish(data:Publication|Visibility):
    with archive() as db:
        if db.postgres:
            # Serialize the first CREATE TABLE and updates for this small local deployment.
            db.execute("SELECT pg_advisory_xact_lock(83891245)")
        db.execute(DDL)
        if isinstance(data,Visibility):
            old=next((r for r in rows(db,include_hidden=True) if r["id"]==data.id),None)
            if old is None:
                raise HTTPException(404,"Запись не найдена.")
            current=Publication(**{k:v for k,v in old.items() if k in Publication.model_fields})
            current.active=data.active
            body=clean(current) if data.active else dict(old,active=False)
            body.pop("version",None)
            body.pop("id",None)
        else:
            body=clean(data)
            if data.id:
                previous=next((it for it in rows(db,include_hidden=True) if it["id"]==data.id),None)
                if previous and previous["kind"]!=data.kind:
                    raise HTTPException(422,"Тип публикации нельзя менять.")
        key=data.id
        version=data.version+1
        payload=json.dumps(body,ensure_ascii=False)
        if key:
            cursor=db.execute("UPDATE pulse_publications SET payload=?,version=? WHERE tenant=? AND id=? AND version=?",
                              (payload,version,tenant(),key,data.version))
            if cursor.rowcount!=1:
                raise HTTPException(409,"Эта запись изменилась. Обновите каталог.")
        else:
            if data.version:
                raise HTTPException(422,"Создайте новую запись без номера версии.")
            key="partner-"+secrets.token_hex(8)
            db.execute("INSERT INTO pulse_publications (tenant,id,version,payload) VALUES (?,?,?,?)",
                       (tenant(),key,version,payload))
        return readable(dict(body,id=key,version=version))


def event_rows(db=None):
    for row in rows(db):
        if row["kind"]=="event":
            yield dict(readable(row),end=(date.fromisoformat(row["end"])+timedelta(days=1)).isoformat())


def search_materials(text="", track=None, limit=3, kind=None, db=None):
    from trajectory import _keywords, TECHNICAL
    query=_keywords(text)
    track=track or {}
    terms={norm(s["name"] if isinstance(s,dict) else s) for s in track.get("skills",[])}
    candidates=[]
    for row in rows(db):
        label=KINDS.get(row["kind"])
        if not label or kind and label!=kind:
            continue
        direct=str(track.get("id","")) in row["roles"]
        overlap=terms.intersection(map(norm,row["skills"]))
        if track and (row["roles"] or row["skills"]) and not (direct or overlap):
            continue
        vector=row["_index"]
        if query and (not query.intersection(vector) or (query & TECHNICAL)-set(vector)):
            continue
        similarity=sum(vector.get(term,0) for term in sorted(query))/math.sqrt(len(query) or 1)
        item=dict(readable(row),kind=label,reason="Материал партнёра")
        candidates.append((similarity+direct*.2+len(overlap)*.05,item))
    candidates.sort(key=lambda hit:(-hit[0],hit[1]["id"]))
    return [item for _,item in candidates[:max(0,min(limit,30))]]
