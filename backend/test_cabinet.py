"""Default SQLite tests, or an isolated local Postgres schema with PULSE_TEST_POSTGRES=1."""
import asyncio
import os
import secrets
from copy import deepcopy
from datetime import timedelta

from fastapi import FastAPI
import httpx
import pytest

import cabinet
import cabinet_store
import events
from interview import Answer, Interview, interview
from routes import sign
from trajectory import build_plan


BASE = "/api/v1/cabinet"
ADMIN = "testing.organizer.for.local.test"
APP = FastAPI()
APP.include_router(cabinet.router)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("PULSE_CABINET_DB", str(tmp_path / "test.sqlite"))
    monkeypatch.delenv("PULSE_CABINET_POSTGRES", raising=False)
    monkeypatch.setenv("PULSE_HR_TOKEN", ADMIN)
    monkeypatch.setenv("PULSE_CABINET_PARTNER", "campus-a")
    monkeypatch.delenv("PULSE_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("PULSE_OPPORTUNITIES_PATH", raising=False)
    if os.getenv("PULSE_TEST_POSTGRES") != "1":
        yield
        return

    # Never point the suite at a live account table. Use a new, random schema
    # per test and restrict the search_path to that schema on every connection.
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from pulse_env import settings, port_number

    config = settings()
    port = port_number(config, "PULSE_DB_PORT", 55433)
    if config.get("PULSE_DB_PASSWORD"):
        monkeypatch.setenv("PULSE_DB_PASSWORD", config["PULSE_DB_PASSWORD"])
    dsn = make_conninfo(host="127.0.0.1", dbname="pulse", user="pulse", port=port)
    schema = "pulse_test_" + secrets.token_hex(16)
    name = sql.Identifier(schema)
    with cabinet_store._postgres(dsn) as control:
        control.autocommit = True
        control.execute(sql.SQL("CREATE SCHEMA {}").format(name))
        try:
            monkeypatch.setenv("PULSE_CABINET_POSTGRES", make_conninfo(dsn, options="-csearch_path=" + schema))
            yield
        finally:
            # Only objects created by this fixture can exist under the random name.
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_publications").format(name))
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_evidence_files").format(name))
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_progress_grants").format(name))
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_methodology").format(name))
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_profile_links").format(name))
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_profiles").format(name))
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_profile_schema").format(name))
            control.execute(sql.SQL("DROP TABLE IF EXISTS {}.pulse_accounts").format(name))
            control.execute(sql.SQL("DROP SCHEMA {}").format(name))


def call(path, token=None, data=None, code=200, method=None):
    async def perform():
        async with httpx.AsyncClient(base_url="http://testserver", transport=httpx.ASGITransport(app=APP)) as client:
            return await client.request(method or ("POST" if data is not None else "GET"), BASE + path,
                headers={"Authorization": "Bearer " + token} if token else {}, json=data)
    resp = asyncio.run(perform())
    assert resp.status_code == code, resp.text[:200]
    if code == 200:
        assert resp.headers["Cache-Control"] == "no-store"
    return resp.json()


def create():
    return call("/create", data={"consent": True})["token"]


def test_parallel_first_archive_connections():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    start = Barrier(4)

    def open_account(_):
        start.wait(timeout=10)
        return create()

    with ThreadPoolExecutor(max_workers=4) as pool:
        keys = list(pool.map(open_account, range(4)))
    assert len(set(keys)) == 4
    for key in keys:
        call("/me", key)


@pytest.fixture
def journey():
    data = Interview(answers=[Answer(id="interest", text="Хочу анализировать данные с помощью SQL")], finish=True)
    plan = build_plan(data, interview(data))
    for track in plan["tracks"]:
        track["advice"] = "Наставник"
    plan["engine"] = "local"
    plan["event"] = {"id":"day", "label":"Завтра", "title":"День карьеры", "url":"https://example.org/day",
        "start":str(events.today()+timedelta(days=1)), "end":str(events.today()+timedelta(days=2))}
    plan["signature"] = sign(plan)
    return {"selected": plan["tracks"][0]["id"], "plan": plan, "done": {}, "played": {}}


def save(key, journey, version=0, code=200):
    return call("/versions", key, {"version":version,"journey":journey}, code)


def test_keys_and_isolation(journey, monkeypatch):
    call("/create", data={"consent":False}, code=422)
    key, second = create(), create()
    call("/me", code=401)
    call("/hr", key, code=403)
    call("/me", ADMIN, code=401)
    save(key, journey)
    call("/versions/1", second, code=404)
    assert call("/versions/1", key) == journey
    assert call("/hr", ADMIN)["candidates"] == []
    call("/preferences", key, {"share": True})
    monkeypatch.setenv("PULSE_CABINET_PARTNER", "campus-b")
    call("/me", key, code=401)
    assert call("/hr", ADMIN)["candidates"] == []
    monkeypatch.setenv("PULSE_CABINET_PARTNER", "campus-a")
    assert call("/me", key, method="DELETE") == {"removed":True}
    call("/me", key, code=401)
    assert call("/hr", ADMIN)["candidates"] == []


def test_reject_tampering_and_concurrent_save(journey):
    key = create()
    copy = deepcopy(journey)
    copy["plan"]["tracks"][0]["title"] = "Подмена"
    save(key, copy, code=409)
    role = journey["selected"]
    save(key, dict(journey, done={role:["invented"]}), code=422)
    save(key, dict(journey, played={role:[20]}), code=422)
    save(key, dict(journey, played={"unknown":[0]}), code=422)
    save(key, dict(journey, email="hidden@example.org"), code=422)
    assert save(key, journey)["version"] == 1
    save(key, journey, code=409)
    assert save(key, journey, 1)["version"] == 1
    updated = dict(journey, done={role:[journey["plan"]["tracks"][0]["steps"][0]["id"]]}, played={role:[0]})
    assert save(key, updated, 1)["version"] == 2
    assert call("/versions/1", key) == journey
    assert call("/versions/2", key) == updated


def test_hr_and_invites(journey):
    key = create()
    call("/preferences", key, {"share":True}, 409)
    save(key, journey)
    call("/preferences", key, {"share":True})
    who = call("/hr", ADMIN)["candidates"][0]
    assert "plan" not in who and "journey" not in who and "Наставник" not in str(who)
    assert key not in str(who)
    request = {"candidate":who["id"], "topic":"Собеседование"}
    call("/hr/invite", ADMIN, request)
    assert len(call("/hr/invite", ADMIN, request)["invites"]) == 1
    reply={"id":call("/me", key)["invites"][0]["id"], "answer":"accepted"}
    call("/reply",create(),reply,409)
    call("/reply",key,reply)
    call("/reply",key,reply,409)
    assert call("/hr", ADMIN)["candidates"][0]["invites"][0]["status"] == "accepted"
    call("/preferences", key, {"share":False})
    call("/hr/invite", ADMIN, request, 404)
    assert not call("/hr", ADMIN)["candidates"]


def test_booking_and_qr(journey, monkeypatch):
    key = create()
    save(key, journey)
    call("/events", key, {"id":"fake","action":"join"},409)
    action = lambda kind: call("/events", key, {"id":"day","action":kind})
    action("join")
    assert len(action("join")["state"]["events"]) == 1
    t = action("ticket")["ticket"]
    assert t["matrix"][0].startswith("1111111") and len(t["matrix"]) >= 21
    action("cancel")
    call("/hr/checkin", ADMIN, {"code":t["code"]},409)
    action("join")
    outdated=action("ticket")["ticket"]
    monkeypatch.setattr(cabinet,"time",type("clock",(),{"time":lambda:10**12}))
    call("/hr/checkin", ADMIN, {"code":outdated["code"]},409)
    t = action("ticket")["ticket"]
    call("/hr/checkin", key, {"code":t["code"]},403)
    assert call("/hr/checkin", ADMIN, {"code":t["code"]})["title"] == "День карьеры"
    call("/hr/checkin", ADMIN, {"code":t["code"]},409)
    assert call("/me", key)["events"][0]["status"] == "visited"
    call("/events", key, {"id":"day","action":"cancel"},409)


def test_subscriptions(journey,monkeypatch):
    key=create()
    p=journey["plan"]
    skill=p["tracks"][0]["skills"][0]
    skill["status"]="Нет материала"
    p.pop("signature")
    p["signature"]=sign(p)
    save(key,journey)
    monkeypatch.setattr(cabinet.trajectory,"material_for_skill",lambda name:None)
    follow={"name":skill["name"],"enabled":True}
    call("/follow",key,follow,409)
    call("/preferences",key,{"notify":True})
    assert call("/follow",key,follow)["follow"]==[skill["name"]]
    call("/events",key,{"id":"day","action":"join"})
    assert len(call("/me",key)["notes"])==2
    monkeypatch.setattr(cabinet.trajectory,"material_for_skill",lambda name:{"title":"Урок","url":"/api/v1/catalog/dev-8"})
    assert len(call("/me",key)["notes"])==3
    assert len(call("/me",key)["notes"])==3
    assert not call("/me",key)["follow"]
    assert not call("/preferences",key,{"notify":False})["notes"]
    assert not call("/me",key)["notes"]


@pytest.mark.parametrize("event", ["track", "global", "none"])
def test_empty_map_track_events_and_restore(journey, event):
    p = journey["plan"]
    t = p["tracks"][0]
    t["steps"] = []
    for skill in t["skills"]:
        skill["status"] = "Нет материала"
    if event == "track":
        t["event"] = {**p["event"], "id":"override", "title":"Только для этой роли"}
    elif event == "none":
        t["event"] = None
    p.pop("signature")
    p["signature"] = sign(p)
    key = create()
    view = save(key,journey)
    assert view["versions"][0]["total"] == 0
    assert view["gaps"] == [s["name"] for s in t["skills"]]
    assert view["event"] == t.get("event", p["event"])
    assert call("/versions/1",key) == journey
    if event != "global":
        call("/events",key,{"action":"join","id":"day"},409)
    if event == "track":
        assert call("/events",key,{"action":"join","id":"override"})["state"]["events"][0]["title"] == "Только для этой роли"


def test_plan_round_trip_browser(monkeypatch):
    """Whole numbers lose the trailing .0 when a JS client serializes a response."""
    import json
    from main import app
    from coach import Coach
    async def offline(*args, **kwargs):
        return None
    monkeypatch.setattr(Coach, "choose", offline)
    async def issue():
        async with httpx.AsyncClient(base_url="http://testserver", transport=httpx.ASGITransport(app=app)) as client:
            res = await client.post("/api/v1/plan", json={"answers":[{"id":"interest","text":"Анализ данных"}],
                                                         "tests":{"numeric":9,"logic":8}})
            assert res.status_code == 200
            return json.loads(res.content, parse_float=lambda x:int(float(x)) if float(x).is_integer() else float(x))
    plan = asyncio.run(issue())
    journey = {"plan":plan,"selected":plan["tracks"][0]["id"],"done":{},"played":{}}
    key = create()
    assert save(key,journey)["version"] == 1
    assert call("/versions/1",key) == journey


@pytest.fixture
def offers(tmp_path, monkeypatch, journey):
    import json
    track = journey["plan"]["tracks"][0]
    feed = tmp_path / "offers.json"
    monkeypatch.setenv("PULSE_OPPORTUNITIES_PATH", str(feed))
    today = events.today()
    common = {"kind": "course", "title": "Подготовка", "description": "Учебная заявка",
              "deadline": str(today), "url": "https://example.org/program"}
    feed.write_text(json.dumps([
        {**common, "id":"everybody"},
        {**common, "id":"skill", "kind":"internship", "skills":[track["skills"][0]["name"].lower()]},
        {**common, "id":"role", "kind":"vacancy", "roles":[int(track["id"])]},
        {**common, "id":"other", "roles":["Unrelated"]},
        {**common, "id":"past", "deadline":str(today-timedelta(days=1))},
        {**common, "id":"invalid", "deadline":"2029-25-91"},
        {**common, "id":"broken", "url":"javascript:alert(0)"},
        {**common, "id":"conflict"},
        {**common, "id":"conflict", "title":"Другой заголовок"},
    ]), encoding="utf-8")
    return feed


def test_offers_filtering_and_withdrawal(journey, offers):
    from opportunities import list_open
    assert len(list_open()) == 4
    key = create()
    cards = save(key,journey)["offers"]
    assert [r["id"] for r in cards] == ["role","skill","everybody"]
    action = lambda item: {"id":item,"action":"apply"}
    call("/applications",key,action("role"),409)
    call("/preferences",key,{"share":True})
    for bad in ["missing","past","other","conflict","broken"]:
        call("/applications",key,action(bad),409)
    call("/applications",key,action("role"))
    assert len(call("/applications",key,action("role"))["applications"]) == 1
    who = call("/hr",ADMIN)["candidates"][0]
    decision = {"candidate":who["id"], "id":"role", "submission":who["applications"][0]["submission"], "answer":"accepted"}
    call("/applications",key,{"id":"role","action":"cancel"})
    call("/hr/decision",ADMIN,decision,409)
    fresh=call("/applications",key,action("role"))["applications"][0]
    call("/hr/decision",ADMIN,decision,409)
    decision["submission"]=fresh["submission"]
    call("/hr/decision",key,decision,403)
    call("/hr/decision",ADMIN,decision)
    assert call("/me",key)["applications"][0]["status"] == "accepted"
    offers.write_text("invalid json",encoding="utf-8")
    assert not list_open()
    call("/applications",key,action("skill"),409)
    assert call("/applications",key,{"id":"role","action":"cancel"})["applications"][0]["status"]=="cancelled"


def test_no_catalog_by_default(journey):
    key=create()
    assert save(key,journey)["offers"] == []
    call("/preferences",key,{"share":True})
    call("/applications",key,{"id":"not-real","action":"apply"},409)
    call("/sandbox",code=404)


def test_private_project_and_revision(journey):
    a,b=create(),create()
    save(a,journey)
    call("/preferences",a,{"share":True})
    draft={"goal":"Дипломный макет","metric":"Метрика-флаг","notes":["Проверка","Личное",""],"step":1}
    old=call("/project",a,draft)["project"]
    call("/project",a,draft,409)
    assert call("/project",a)["project"] == old
    assert call("/project",b)["project"] is None
    assert call("/project",a)["project"]["step"] == 1
    for path,token in [("/me",a),("/versions/1",a),("/hr",ADMIN)]:
        public=str(call(path,token))
        assert all(text not in public for text in ("Дипломный макет","Метрика-флаг","Личное"))
    new=call("/project",a,{**draft,"step":2,"revision":old["revision"]})["project"]
    assert new["notes"] == draft["notes"] and new["step"] == 2
    call("/project",a,{"revision":old["revision"]},409,"DELETE")
    call("/project",a,{"revision":new["revision"]},method="DELETE")
    assert call("/project",a)["project"] is None
    assert call("/versions/1",a) == journey
    call("/project",a,{**draft,"step":3},422)
    call("/project",a,{**draft,"notes":["A"*1601,"",""]},422)


@pytest.mark.parametrize(("visits","actions","answer","ok"),[(150,30,"20",True),(70,21,"30 %",True),
    (70,21,"10",False),(3,1,"33,33",True),(1,0,"0",True),(20000,1,"0.01",True)])
def test_practice(visits,actions,answer,ok):
    result=call("/project/conversion",data={"visits":visits,"actions":actions,"answer":answer})
    assert result["correct"] is ok
    assert str(visits) in result["explanation"]


def test_practice_invalid():
    for visits,actions in [(0,0), (10,12), (1,-1)]:
        call("/project/conversion",data={"visits":visits,"actions":actions,"answer":"0"},code=422)
