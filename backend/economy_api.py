"""Only aggregate results can leave the private dialog store."""
import sqlite3
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from pydantic import Field

import economy
from cabinet import organizer
from interview import Strict
from routes import Export, resolve

router = APIRouter(prefix="/api/v1", tags=["economy"])


class Departure(Strict):
    reason: Literal["time","unclear","irrelevant","technical","other","restart"]
    session: str | None = Field(default=None,max_length=36)


def dialog(request, explicit=None):
    raw = request.headers.getlist(economy.SESSION)
    if len(raw) > 1 or (explicit and raw and raw[0] != explicit):
        raise HTTPException(422,"Проверь код диалога.")
    try:
        return economy.session_id(raw[0] if raw else explicit or "")
    except ValueError:
        raise HTTPException(422,"Проверь код диалога.") from None


def db_call(func,*args):
    try:
        return func(*args)
    except (OSError, sqlite3.Error):
        raise HTTPException(503,"Аналитика временно недоступна.") from None


@router.post("/economy/map")
@router.post("/economy/choices")
def shown(data:Export, request:Request):
    snapshot,_,_ = resolve(request,data)
    seed=snapshot.get("portrait",{}).get("artSeed")
    return {"recorded":db_call(economy.mark_open,dialog(request),seed,request.url.path.endswith("/map"))}


@router.post("/economy/exit")
def left(data:Departure, request:Request):
    db_call(economy.leave,dialog(request,data.session),data.reason)
    return {"ok":True}


@router.get("/hr/economy",dependencies=[Depends(organizer)])
def summary(response:Response, days:int=Query(default=30,ge=1,le=365),
            start:date | None=None, end:date | None=None):
    response.headers["Cache-Control"]="private, no-store"
    if (start is None) != (end is None):
        raise HTTPException(422,"Укажи обе даты отчёта.")
    if start and not 0 <= (end-start).days < 365:
        raise HTTPException(422,"Выбери от 1 до 365 дней в хронологическом порядке.")
    return db_call(economy.report,days,start,end)
