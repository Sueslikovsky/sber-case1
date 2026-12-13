"""Student-owned evidence and optional conversations. All attachments stay private."""
from datetime import date
import re
import secrets
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, StrictBool, StrictInt

from cabinet import account, no_store, now, student
from cabinet_store import archive, tenant
import events
import hr_catalog
from interview import Strict, PRIVACY, HEALTH, INJECTION, ABUSE, input_error

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"], dependencies=[Depends(no_store)])
MAX_BYTES = 10 * 1024 * 1024
MAX_ITEMS = 30
BLOBS = """CREATE TABLE IF NOT EXISTS pulse_evidence_files (
 tenant TEXT NOT NULL, owner TEXT NOT NULL, entry TEXT NOT NULL, contents BYTEA NOT NULL,
 PRIMARY KEY (tenant,owner,entry),
 FOREIGN KEY (tenant,owner) REFERENCES pulse_accounts(tenant,owner) ON DELETE CASCADE)"""
TYPES = {"application/pdf": ("pdf", b"%PDF-"), "image/png": ("png", b"\x89PNG\r\n\x1a\n"),
         "image/jpeg": ("jpg", b"\xff\xd8\xff")}
ID = r"^[a-f0-9]{16}$"


def files(db):
    if db.postgres:
        db.execute("SELECT pg_advisory_xact_lock(83891247)")
    db.execute(BLOBS)


def private_text(value):
    return any(p.search(value) for p in (PRIVACY, HEALTH, ABUSE, INJECTION)) or bool(re.search(
        r"[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]|(?:\d[\s()+-]*){7}|@|паспорт|снилс|"
        r"личн\w* ключ|мой телефон|пароль|(^|\s)bearer\s|https?://|www\.", value, re.I))


class Entry(Strict):
    id: str | None = Field(default=None, pattern=ID)
    revision: StrictInt = Field(default=0, ge=0)
    kind: Literal["Проект", "Диплом", "Сертификат", "Хакатон", "Олимпиада", "Стажировка", "Конференция", "Курс"]
    title: str = Field(min_length=3, max_length=100)
    summary: str = Field(min_length=5, max_length=500)
    when: date
    url: str = Field(default="", max_length=240)
    skills: list[str] = Field(default_factory=list, max_length=8)


class Edit(Strict):
    id: str = Field(pattern=ID)
    revision: StrictInt = Field(ge=1)
    action: Literal["share", "hide", "delete", "remove_file"]


def find(a, entry, revision=None):
    item = next((s for s in a.get("portfolio", []) if s["id"] == entry), None)
    if not item:
        raise HTTPException(404, "Запись не найдена. Обнови портфолио.")
    if revision is not None and item["revision"] != revision:
        raise HTTPException(409, "Запись изменена. Обнови портфолио.")
    return item


def checked_link(value):
    if not value:
        return ""
    # No tokens in query strings, local links or account credentials. Do not fetch the link.
    try:
        p = urlsplit(value)
        if (p.scheme == "https" and p.netloc in ("github.com", "gitverse.ru", "gitlab.com")
                and not (p.query or p.fragment)
                and re.fullmatch(r"/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+){1,5}/?", p.path)
                and not set(p.path.split("/")).intersection({".",".."})
                and not re.search(r"\s|[\x00-\x1f]", value)):
            return value
    except ValueError:
        pass
    raise HTTPException(422, "Добавь прямую HTTPS-ссылку на проект в GitHub, GitVerse или GitLab без параметров.")


def result(a):
    return {"items": a.get("portfolio", []), "skills": hr_catalog.skill_bank(), "sharing": a["share"]}


@router.get("/portfolio")
def read(owner: str = Depends(student)):
    with archive() as db:
        return result(account(db, owner))


@router.post("/portfolio")
def upsert(data: Entry, owner: str = Depends(student)):
    if data.when > events.today() or data.when.year < 1950:
        raise HTTPException(422, "Укажи дату уже завершённой работы.")
    if private_text(data.title+" "+data.summary) or input_error(data.title) or input_error(data.summary):
        raise HTTPException(422, "Опиши задачу и свой вклад без контактов, ссылок и личных данных.")
    if not set(data.skills).issubset(hr_catalog.skill_bank()):
        raise HTTPException(422, "Выбери навыки из каталога.")
    url = checked_link(data.url)
    with archive() as db:
        a = account(db, owner)
        entries = a.setdefault("portfolio", [])
        if data.id:
            item = find(a, data.id, data.revision)
            if item.get("verified"):
                raise HTTPException(409, "Запись партнёра нельзя редактировать.")
        else:
            if len(entries) >= MAX_ITEMS or data.revision:
                raise HTTPException(409, "В портфолио можно сохранить до 30 записей.")
            item = {"id": secrets.token_hex(8)}
            entries.insert(0, item)
        # Any change to the text revokes the existing publication. New preview is required.
        item.update(kind=data.kind, title=data.title, summary=data.summary, when=data.when.isoformat(),
                    url=url, skills=list(dict.fromkeys(data.skills)), shared=False,
                    revision=data.revision+1, updated=now())
        db.put(owner, a)
        return {**result(a), "saved":item["id"]}


@router.post("/portfolio/change")
def change(data: Edit, owner: str = Depends(student)):
    with archive() as db:
        a = account(db, owner)
        item = find(a, data.id, data.revision)
        if data.action in ("share", "hide"):
            if data.action == "share" and not a["share"]:
                raise HTTPException(409, "Сначала открой профиль работодателю в разделе «Доступ».")
            item.update(shared=data.action == "share")
        else:
            if item.get("file"):
                files(db)
                db.execute("DELETE FROM pulse_evidence_files WHERE tenant=? AND owner=? AND entry=?",
                           (tenant(), owner, data.id))
                item.pop("file")
            if data.action == "delete":
                a["portfolio"].remove(item)
        item.update(revision=item["revision"]+1, updated=now())
        db.put(owner, a)
        return result(a)


@router.post("/portfolio/{entry}/file")
async def attach(entry: str, revision: int, request: Request, owner: str = Depends(student)):
    from starlette.concurrency import run_in_threadpool
    mime = request.headers.get("content-type","").split(";")[0].lower()
    if mime not in TYPES:
        raise HTTPException(415, "Подойдут PDF, PNG и JPEG.")
    ext, magic = TYPES[mime]
    def check():
        with archive() as db:
            find(account(db, owner), entry, revision)
    await run_in_threadpool(check)
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Файл больше 10 МБ.")
        buf.extend(chunk)
    if (len(buf)<16 or not buf.startswith(magic) or ext=="pdf" and b"%%EOF" not in buf[-1024:]
            or ext=="png" and b"IEND" not in buf[-16:] or ext=="jpg" and not buf.endswith(b"\xff\xd9")):
        raise HTTPException(422, "Проверь формат и содержимое файла.")
    def store():
        with archive() as db:
            a = account(db, owner)
            item = find(a, entry, revision)
            if item.get("verified"):
                raise HTTPException(409, "Вложения доступны для личных записей.")
            size = sum(x.get("file", {}).get("size", 0) for x in a["portfolio"] if x != item)
            if size + len(buf) > 3*MAX_BYTES:
                raise HTTPException(413, "Общий размер файлов превышает 30 МБ.")
            files(db)
            db.execute("""INSERT INTO pulse_evidence_files (tenant,owner,entry,contents) VALUES (?,?,?,?)
                          ON CONFLICT(tenant,owner,entry) DO UPDATE SET contents=excluded.contents""",
                       (tenant(),owner,entry,bytes(buf)))
            item.update(file={"ext":ext, "size":len(buf)},revision=revision+1,updated=now())
            db.put(owner, a)
            return result(a)
    return await run_in_threadpool(store)


@router.get("/portfolio/{entry}/file")
def download(entry: str, owner: str = Depends(student)):
    with archive() as db:
        item = find(account(db, owner), entry)
        if item.get("file"):
            files(db)
            row = db.execute("SELECT contents FROM pulse_evidence_files WHERE tenant=? AND owner=? AND entry=?",
                             (tenant(),owner,entry)).fetchone()
            if row:
                return Response(bytes(row[0]), media_type="application/octet-stream", headers={
                    "Content-Disposition": 'attachment; filename="pulse-'+entry+'.'+item['file']['ext']+'"',
                    "Cache-Control":"no-store", "X-Content-Type-Options":"nosniff"})
    raise HTTPException(404, "Вложения нет.")


class Line(Strict):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=1800)
    engine: Literal["gigachat", "local", "qwen"] | None = None
    fallback: StrictBool = False


class Conversation(Strict):
    version: StrictInt = Field(ge=1)
    track: str = Field(pattern=r"^\d{1,3}$")
    consent: StrictBool
    messages: list[Line] = Field(min_length=2, max_length=20)


@router.post("/conversations")
def save_dialogue(data: Conversation, owner: str = Depends(student)):
    if not data.consent:
        raise HTTPException(422, "Подтверди сохранение этой беседы.")
    if len(data.messages)%2 or any(line.role!=("user" if i%2==0 else "assistant")
                                   for i,line in enumerate(data.messages)):
        raise HTTPException(422, "Дождись ответа наставника.")
    if any(private_text(line.text) for line in data.messages):
        raise HTTPException(422, "Диалог содержит личные сведения или ссылки. Начни новую тему без них.")
    with archive() as db:
        a = account(db, owner)
        version = next((v for v in a["versions"] if v["version"]==data.version), None)
        if not version or not any(t["id"]==data.track for t in version["journey"]["plan"]["tracks"]):
            raise HTTPException(409, "Сначала сохрани эту карту в кабинете.")
        rows = a.setdefault("conversations", [])
        messages = [m.model_dump(exclude_none=True) for m in data.messages]
        saved = next((x for x in rows if x["version"]==data.version and x["track"]==data.track
                      and x["messages"]==messages), None)
        if not saved:
            saved = dict(id=secrets.token_hex(8), version=data.version, track=data.track,
                         messages=messages, when=now())
            rows.insert(0, saved)
            del rows[12:]
            db.put(owner, a)
        return {"id":saved["id"], "when":saved["when"]}


def history_rows(a):
    available = {v["version"]:v["journey"]["plan"] for v in a["versions"]}
    return [{"id":x["id"],"track":x["track"],"when":x["when"],"version":x["version"],
             "title":x["messages"][0]["text"][:74], "signature":available[x["version"]]["signature"]}
            for x in a.get("conversations",[]) if x["version"] in available]


@router.get("/conversations")
def list_conversations(owner: str = Depends(student)):
    with archive() as db:
        return history_rows(account(db,owner))


@router.get("/conversations/{key}")
def load_conversation(key: str, owner: str = Depends(student)):
    with archive() as db:
        a = account(db,owner)
        for x in a.get("conversations", []):
            if x["id"]==key:
                return x
        raise HTTPException(404, "Беседа удалена.")


@router.delete("/conversations/{key}")
def remove_conversation(key: str, owner: str = Depends(student)):
    with archive() as db:
        a = account(db,owner)
        a["conversations"]=[x for x in a.get("conversations",[]) if x["id"]!=key]
        db.put(owner,a)
        return history_rows(a)
