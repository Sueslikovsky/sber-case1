"""Short-lived, one-use transfer of a signed map to a local Telegram worker."""
from hashlib import sha256
import asyncio
import os
import re
import secrets
from threading import Lock
from time import monotonic

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool
from cabinet import auth, student
import progress

from interview import Strict
from routes import Export, resolve

router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"])
TTL = 300
CAPACITY = 512
_lock = Lock()
_pending: dict[bytes, tuple[float, Export, tuple|None]] = {}


class Claim(Strict):
    code: str = Field(pattern=r"^tg_[A-Za-z0-9_-]{22}$")


class Transfer(Export):
    sync:StrictBool=False


def _digest(code):
    return sha256(code.encode("ascii")).digest()


def _remove(key):
    with _lock:
        return _pending.pop(key, None)


@router.post("/code")
async def issue(data: Transfer, request: Request):
    """Issue a one-use code. Only a signed map and the current checklist are transferable."""
    resolve(request, data)
    link=None
    if data.sync:
        owner=student(auth(request.headers.get("authorization","")))
        link=await run_in_threadpool(progress.prepare_transfer,data,owner)
    transfer=Export(**data.model_dump(exclude={"sync"}))
    now = monotonic()
    code = "tg_" + secrets.token_urlsafe(16)
    key = _digest(code)
    with _lock:
        for old in [k for k, (end, _, _) in _pending.items() if end <= now]:
            del _pending[old]
        if len(_pending) >= CAPACITY:
            raise HTTPException(429, "Много активных кодов. Повтори попытку через пять минут.")
        _pending[key] = (now + TTL, transfer, link)
    # Expire even if there is no further traffic. The callback never retains a plain code.
    asyncio.get_running_loop().call_later(TTL, _remove, key)
    username = os.environ.get("PULSE_TELEGRAM_USERNAME", "").strip().lstrip("@")
    if not re.fullmatch(r"[a-zA-Z0-9_]{2,29}bot", username, re.I | re.ASCII):
        username = None
    return {"code": code, "expires_in": TTL, "username": username}


@router.post("/cancel")
def cancel(data: Claim):
    _remove(_digest(data.code))
    return {"ok": True}


@router.post("/claim", include_in_schema=False)
def claim(data: Claim, request: Request):
    """Only the local worker may consume a hand-off. Do not mount this route on a public proxy."""
    if not request.client or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "Получение карты доступно локальному клиенту.")
    result = _remove(_digest(data.code))
    if not result or result[0] <= monotonic():
        raise HTTPException(410, "Срок кода истёк или код уже использован.")
    transfer = result[1]
    resolve(request, transfer)
    if result[2]:
        sync=progress.activate(transfer,result[2])
        return {**transfer.model_dump(),"done":sync["done"],"sync":sync}
    return transfer
