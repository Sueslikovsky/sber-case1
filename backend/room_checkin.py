"""Stateless 60-second hall passes. Registration remains in the locked account."""
import base64
import hashlib
import hmac
import json
import time
from datetime import date
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel

import events
from cabinet import account, no_store, now, organizer, student
from cabinet_store import archive, tenant
from interview import Strict
from routes import SECRET, base

router = APIRouter(prefix="/api/v1/cabinet", tags=["attendance"], dependencies=[Depends(no_store)])
TTL = 60
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
FIELDS = ("id", "title", "url", "start", "end")


class Event(Strict):
    id: str = Field(min_length=1, max_length=160)


class Entry(Strict):
    code: str = Field(pattern=r"^[a-zA-Z2-7]{10}$")


def clock():
    return int(time.time())


def current(db):
    today = events.today().isoformat()
    return {e["id"]: e for e in events.schedule(on=date.min, db=db)
            if e["start"] <= today < e["end"] and not e.get("document_required")}


def signed(event, stamp):
    # The prefix encodes the low ten bits only. Authenticate the full instant
    # so the code does not become valid again after the prefix wraps.
    payload = json.dumps(["room-v1", tenant(), stamp, event], sort_keys=True, separators=(",", ":"))
    mac = hmac.new(SECRET, payload.encode(), hashlib.sha256).digest()[:5]
    return ALPHABET[(stamp >> 5) & 31] + ALPHABET[stamp & 31] + base64.b32encode(mac).decode()


@router.post("/hr/room", dependencies=[Depends(organizer)])
def issue(data: Event, request: Request):
    with archive() as db:
        event = current(db).get(data.id)
    if not event:
        raise HTTPException(409, "Общий QR доступен в дни открытого события без проверки документов.")
    code = signed(event, clock())
    url = base(request)
    qr = QRCode(None, QRErrorCorrectLevel.M)
    qr.addData(url + "/#attend=" + code)
    qr.make()
    return {"code": code, "title": event["title"], "seconds": TTL,
            "local": urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1", "testserver"},
            "matrix": ["".join("1" if bit else "0" for bit in row) for row in qr.modules]}


def check(owner, code, confirm):
    with archive() as db:
        data = account(db, owner)
        live = current(db)
        instant = clock()
        prefix = ALPHABET.index(code[0]) * 32 + ALPHABET.index(code[1])
        age = (instant - prefix) % 1024
        if age >= TTL:
            raise HTTPException(409, "Введи свежий код с экрана. Он меняется каждую минуту.")
        for record in data["events"]:
            event = live.get(record["id"])
            if not event or any(record.get(k) != event[k] for k in FIELDS):
                continue
            if not hmac.compare_digest(code, signed(event, instant - age)):
                continue
            if record["status"] == "visited":
                raise HTTPException(409, "Посещение уже отмечено.")
            if record["status"] != "joined":
                break
            if confirm:
                record.pop("pass", None)
                record.update(status="visited", when=now())
                db.put(owner, data)
            return {"title": event["title"], "seconds": TTL - age, "confirmed": confirm}
    raise HTTPException(409, "Проверь код на экране и действующую запись на это событие.")


@router.post("/room/preview")
def preview(data: Entry, owner: str = Depends(student)):
    return check(owner, data.code.upper(), False)


@router.post("/room/confirm")
def confirm(data: Entry, owner: str = Depends(student)):
    return check(owner, data.code.upper(), True)
