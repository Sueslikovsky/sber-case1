"""Run against the isolated SQLite file or the fixture's temporary PostgreSQL schema."""
import json
from datetime import timedelta

from fastapi import FastAPI
import pytest

import events
import room_checkin as room
import test_cabinet as shared
from routes import sign
from test_cabinet import ADMIN, call, create, isolated, journey, save


@pytest.fixture
def hall(journey, tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(shared.cabinet.router)
    app.include_router(room.router)
    monkeypatch.setattr(shared, "APP", app)
    feed = tmp_path / "events.json"
    monkeypatch.setenv("PULSE_EVENTS_PATH", str(feed))
    monkeypatch.setattr(room, "clock", lambda: 102399)
    p = journey["plan"]
    e = p["event"]
    e.update(start=str(events.today()), end=str(events.today() + timedelta(days=1)),
             description="Программа", source="Сбер", label="Сегодня")
    feed.write_text(json.dumps([e]), encoding="utf-8")
    p.pop("signature")
    p["signature"] = sign(p)
    key = create()
    save(key, journey)
    call("/events", key, {"id":"day", "action":"join"})
    return key, feed, e


def test_hall(hall, monkeypatch):
    key, _, e = hall
    call("/hr/room", key, {"id":"day"}, 403)
    result = call("/hr/room", ADMIN, {"id":"day"})
    assert result["local"] and len(result["matrix"]) >= 21 and len(result["code"]) == 10
    code = {"code":result["code"].lower()}
    call("/room/confirm", None, code, 401)
    call("/room/confirm", create(), code, 409)
    ticket = call("/events", key, {"id":"day","action":"ticket"})["ticket"]
    assert call("/room/preview", key, code) == {"title":e["title"],"seconds":60,"confirmed":False}
    assert call("/me", key)["events"][0]["status"] == "joined"
    monkeypatch.setattr(room, "clock", lambda: 102399+59)
    assert call("/room/preview", key, code)["seconds"] == 1
    monkeypatch.setattr(room, "clock", lambda: 102399+60)
    call("/room/confirm", key, code, 409)
    monkeypatch.setattr(room, "clock", lambda: 102399+1024)
    call("/room/confirm", key, code, 409)
    fresh = {"code":call("/hr/room", ADMIN, {"id":"day"})["code"]}
    assert call("/room/confirm", key, fresh)["confirmed"]
    call("/room/confirm", key, fresh, 409)
    call("/hr/checkin", ADMIN, {"code":ticket["code"]},409)
    assert call("/me", key)["events"][0]["status"] == "visited"


def test_changes(hall, monkeypatch):
    key, feed, event = hall
    code = {"code":call("/hr/room", ADMIN, {"id":"day"})["code"]}
    with monkeypatch.context() as m:
        m.setenv("PULSE_CABINET_PARTNER", "campus-b")
        assert call("/hr/room", ADMIN, {"id":"day"})["code"] != code["code"]
    feed.write_text(json.dumps([dict(event,document_required=True)]), encoding="utf-8")
    call("/hr/room", ADMIN, {"id":"day"},409)
    call("/room/confirm", key, code,409)
    feed.write_text(json.dumps([dict(event,description="Перенос")]), encoding="utf-8")
    call("/room/confirm", key, code,409)
    feed.write_text(json.dumps([event]), encoding="utf-8")
    call("/events", key, {"id":"day","action":"cancel"})
    call("/room/confirm", key, code,409)


def test_published_event(hall, journey):
    from concurrent.futures import ThreadPoolExecutor
    _, _, event = hall
    post = call("/hr/catalog", ADMIN, {"kind":"event", "title":"Практикум SQL",
        "description":"Запросы к данным", "url":"https://example.org/sql",
        "start":event["start"], "end":event["start"]})
    published = next(e for e in events.schedule() if e["id"] == post["id"])
    p = journey["plan"]
    p["event"] = dict(published, label="Сегодня")
    p.pop("signature")
    p["signature"] = sign(p)
    keys = [create(), create()]
    for key in keys:
        save(key, journey)
        call("/events", key, {"id":post["id"], "action":"join"})
    code = {"code":call("/hr/room", ADMIN, {"id":post["id"]})["code"]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(pool.map(lambda key: call("/room/confirm", key, code)["confirmed"], keys))
    call("/hr/catalog/visibility", ADMIN, {"id":post["id"],"version":post["version"],"active":False})
    call("/hr/room", ADMIN, {"id":post["id"]}, 409)
