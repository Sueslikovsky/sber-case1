"""Synthetic users, an isolated ledger and an in-process model transport only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import time
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

import economy as e
import gigachat
import main
import trajectory


client=TestClient(main.app)
KEY="synthetic-organizer-for-economy"
admin={"Authorization":"Bearer "+KEY}
root="/api/v1/"
topic={"answers":[{"id":"goal","text":"Мне нравится аналитика данных"}]}


@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setenv("PULSE_ECONOMY_DB",str(tmp_path/"ledger.sqlite"))
    monkeypatch.setenv("PULSE_HR_TOKEN",KEY)
    monkeypatch.setenv("PULSE_SESSION_TOKEN_LIMIT","8000")
    monkeypatch.setenv("PULSE_PRICE_PER_1K","0")
    monkeypatch.setenv("PULSE_CACHE_TTL","300")
    monkeypatch.setattr(main.app.state.coach,"local","")
    monkeypatch.setattr(main.provider,"credentials","")
    monkeypatch.setattr(main.provider,"access_token","")
    monkeypatch.setattr(main.provider,"status","disabled")
    monkeypatch.setattr(e,"responses",e.Cache(512))
    monkeypatch.setattr(e,"retrieval",e.Cache(512))


def session():
    return {e.SESSION:str(uuid.uuid4())}


def test_hr_demo_does_not_read_live_dialogs(tmp_path, monkeypatch):
    import cabinet_store
    monkeypatch.setattr(cabinet_store,"HOME",tmp_path)
    cabinet_store.init_hr(demo=True)
    key=(tmp_path/"hr-test.txt").read_text()
    call(session())
    assert report()["dialogs"]==1
    result=client.get(root+"hr/economy",headers={"Authorization":"Bearer "+key})
    assert result.status_code==200 and result.json()["dialogs"]==0
    assert report()["dialogs"]==1


def report():
    result=client.get(root+"hr/economy?days=7",headers=admin)
    assert result.status_code==200
    assert "no-store" in result.headers["cache-control"]
    return result.json()


def call(headers,body=None,path="interview"):
    result=client.post(root+path,headers=headers,json=body if body is not None else {})
    assert result.status_code==200,result.text[:120]
    return result


def make_map(headers):
    plan=call(headers,topic,"plan").json()
    return dict(plan=plan,track_id=plan["tracks"][0]["id"])


def fake_cloud(monkeypatch,usage=120,status=200,answer=None):
    sent=[]
    def handler(request):
        assert str(request.url)==gigachat.CHAT
        body=json.loads(request.content)
        sent.append(body)
        question=body["messages"][0]["content"]==gigachat.SYSTEM
        reply=answer or ("Как это поможет в аналитике данных?" if question else "11")
        data={"choices":[{"message":{"content":reply},"finish_reason":"stop"}]}
        if usage is not None:
            data["usage"]=usage if isinstance(usage,dict) else {"total_tokens":usage}
        return httpx.Response(status,json=data)
    constructor=httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:constructor(transport=httpx.MockTransport(handler),**kw))
    monkeypatch.setattr(main.provider,"access_token","synthetic")
    return sent


def test_private_report_and_empty_state():
    assert client.get(root+"hr/economy").status_code==401
    assert client.get(root+"hr/economy",headers={"Authorization":"Bearer nope"}).status_code==403
    for invalid in ("0","366","q"):
        assert client.get(root+"hr/economy?days="+invalid,headers=admin).status_code==422
    r=report()
    assert r["dialogs"]==r["maps"]==r["tokens"]==0 and not r["daily"]
    assert r["cost_per_map"] is r["cost_all_per_map"] is r["tokens_per_map"] is None
    b=r["benchmark"]
    assert b["synthetic"] and b["same_replies"]
    assert b["turns"]==b["before_calls"]==b["after_calls"]+b["repeats"]
    assert 0 < b["after_chars"] < b["before_chars"]


def test_session_issued_and_not_logged(monkeypatch):
    result=call({})
    key=result.headers[e.SESSION]
    assert uuid.UUID(key).version==4
    headers={e.SESSION:key}
    call(headers,{"answers":[{"id":"goal","text":"Интересно составлять отчёты и картограммы"}]})
    with sqlite3.connect(e.db_path()) as db:
        raw="\n".join(db.iterdump())
    assert key not in raw and "картограммы" not in raw
    assert key not in str(report())
    assert report()["dialogs"]==1
    monkeypatch.setenv("PULSE_CABINET_PARTNER","another")
    assert report()["dialogs"]==0
    for invalid in ("fiction","",str(uuid.uuid1()),"private@sample.test"):
        bad=client.post(root+"interview",json={},headers={e.SESSION:invalid})
        assert bad.status_code==422 and "private" not in bad.text
    assert client.post(root+"interview",json={},headers=[(e.SESSION,key)]*2).status_code==422


def test_funnel_open_first_map_once_revised_or_other_session():
    h,h2=session(),session()
    call(h); call(h); call(h,topic); call(h,topic)
    assert report()["avg_messages"]==3
    call(h,{**topic,"finish":True})
    packet=make_map(h)
    assert report()["maps"]==0
    assert [s["count"] for s in report()["funnel"]]==[1,1,1,0,0]
    assert call(h,packet,"economy/choices").json()=={"recorded":True}
    assert call(h,packet,"economy/choices").json()=={"recorded":False}
    assert [s["count"] for s in report()["funnel"]]==[1,1,1,1,0]
    assert call(h2,packet,"economy/map").json()=={"recorded":False}
    fake={**packet,"plan":{**packet["plan"],"signature":"x"}}
    assert client.post(root+"economy/map",headers=h,json=fake).status_code==409
    updated=call(h,{**packet,"confirm":"system"},"plan/adjust").json()["proposal"]
    updated={k:updated[k] for k in ("plan","track_id")}
    assert call(h,updated,"economy/map").json()["recorded"] is True
    assert call(h,packet,"economy/map").json()["recorded"] is False
    assert call(h,packet,"economy/choices").json()["recorded"] is False
    call(h,{"reason":"restart"},"economy/exit")
    r=report()
    assert r["maps"]==r["dialogs"]==1 and r["conversion"]==1
    assert all(row["count"]==1 for row in r["funnel"])
    assert r["local_replies"]>0 and r["tokens"]==0 and r["abandoned"]==0


def test_departures_by_reason_idle_resumption_and_bad_event():
    a,b,c=session(),session(),session()
    call(a);call(b,topic);call(c,topic)
    call({},{"session":a[e.SESSION],"reason":"time"},"economy/exit")
    with e.tx() as db:
        db.execute("UPDATE dialogs SET last=last-1900 WHERE sid=?",(e.session_id(b[e.SESSION]),))
    r=report()
    assert (r["abandoned"],r["active"],r["dialogs"])==(2,1,3)
    assert [row["count"] for row in r["stops"]]==[1,1,0,0]
    assert {row["id"] for row in r["reasons"] if row["count"]}=={"time","unknown"}
    call(a)
    assert report()["abandoned"]==2
    call(a,topic)
    assert report()["abandoned"]==1
    for payload in ({"reason":"free text"},{"reason":"time","session":a[e.SESSION]}):
        assert client.post(root+"economy/exit",json=payload,headers=b).status_code==422


def test_real_transport_replay_and_accounting(monkeypatch):
    monkeypatch.setenv("PULSE_PRICE_PER_1K","10,5")
    sent=fake_cloud(monkeypatch)
    a,b=session(),session()
    call(a)
    assert not sent
    initial=call(a,topic)
    assert initial.json()["mode"]=="gigachat"
    assert initial.headers["X-Pulse-Tokens"]=="120"
    assert initial.headers["X-Pulse-Estimated"]=="0"
    assert initial.headers["X-Pulse-Token-Limit"]=="8000"
    assert initial.headers["X-Pulse-Remaining"]=="7880"
    again=call(a,topic)
    assert again.headers["X-Pulse-Economy"]=="cache"
    assert again.headers["X-Pulse-Tokens"]=="120"
    packet=make_map(a)
    assert call(a,topic,"plan").headers["X-Pulse-Economy"]=="cache"
    call(a,packet,"economy/map")
    monkeypatch.setenv("PULSE_CACHE_TTL","0")
    call(b,topic)
    call(b,{"reason":"irrelevant"},"economy/exit")
    r=report()
    assert len(sent)==3 and r["calls"]==3 and r["cache_hits"]==2
    assert len(r["hourly"])==24 and r["hourly"][-1]["hour"].endswith("+05:00")
    assert sum(x["calls"] for x in r["hourly"])==3
    assert sum(x["tokens"] for x in r["hourly"])==360
    assert {s["id"]:s["count"] for s in r["tasks"] if s["count"]}=={"interview":2,"plan":1}
    assert (r["dialogs"],r["maps"],r["conversion"])==(2,1,.5)
    assert r["tokens"]==r["provider_tokens"]==r["cloud_tokens"]==360
    assert r["pending_tokens"]==r["estimated_tokens"]==0
    assert r["cost"]==r["cost_all_per_map"]==3.78 and r["cost_per_map"]==2.52
    call(a,{**packet,"message":"Как попасть на собеседование?"},"plan/ask")
    end=report()
    assert len(sent)==4 and end["tokens"]==360 and end["after_map_tokens"]==120
    assert sum(x["tokens"] for x in end["hourly"])==480
    assert sum(x["count"] for x in end["tasks"])==4
    assert end["maps"]==1 and end["daily"][0]["tokens"]==360


@pytest.mark.parametrize("cap",[0,10])
def test_low_budget_falls_back_to_real_catalogue_before_network(monkeypatch,cap):
    monkeypatch.setenv("PULSE_SESSION_TOKEN_LIMIT",str(cap))
    sent=fake_cloud(monkeypatch)
    h=session()
    result=call(h,topic)
    assert result.headers["X-Pulse-Economy"]=="limit"
    assert result.headers["X-Pulse-Remaining"]==str(cap)
    assert result.json()["mode"]=="local" and result.json()["question"]
    packet=make_map(h)
    assert packet["plan"]["engine"]=="local"
    call(h,packet,"economy/map")
    assert report()["limited"]==2 and report()["calls"]==0 and not sent
    call(h,{**packet,"message":"Как попасть на собеседование?"},"plan/ask")
    assert len(sent)==1 and report()["after_map_calls"]==1


@pytest.mark.parametrize("usage,status,kind",[
    ({"completion_tokens":12,"prompt_tokens":55},200,"measured"),
    (None,200,"upper"), (None,429,"none"), (None,500,"upper"), ({"total_tokens":-1},200,"upper")
])
def test_usage_never_confused_with_estimate(monkeypatch,usage,status,kind):
    sent=fake_cloud(monkeypatch,usage,status)
    h=session()
    call(h,topic)
    result=report()
    assert len(sent)==1
    assert result["tokens"]==result["provider_tokens"]+result["estimated_tokens"]
    assert result["pending_tokens"]==0
    if kind=="measured":
        assert result["provider_tokens"]==67 and result["estimated_tokens"]==0
    if kind=="upper":
        assert 0 < result["tokens"]==result["estimated_tokens"]<=result["token_limit"]
    if kind=="none":
        assert result["tokens"]==0
    if status!=200:
        assert result["errors"]==1
        assert sum(x["errors"] for x in result["hourly"])==1


def test_refused_generation_charged_but_never_cached(monkeypatch):
    sent=fake_cloud(monkeypatch,answer="Какой у тебя паспорт?")
    h=session()
    assert call(h,topic).json()["mode"]=="local"
    assert call(h,topic).json()["mode"]=="local"
    r=report()
    assert r["errors"]==2 and r["tokens"]==240 and len(sent)==2 and r["cache_hits"]==0


def test_races_stop_at_limit_and_expired_reservations_are_settled(monkeypatch):
    monkeypatch.setenv("PULSE_SESSION_TOKEN_LIMIT","100")
    turn=e.Turn(e.session_id(str(uuid.uuid4())),"interview",time.time())
    with ThreadPoolExecutor(max_workers=8) as pool:
        tickets=list(pool.map(lambda _: e._reserve(turn,33,True),range(12)))
    assert sum(bool(t) for t in tickets)==3
    assert report()["pending_tokens"]==99
    with e.tx() as db:
        db.execute("UPDATE pending_calls SET began=began-120")
    assert report()["estimated_tokens"]==99 and report()["pending_tokens"]==0
    assert sum(h["tokens"] for h in report()["hourly"])==99
    assert e._reserve(turn,2,True)==""
    assert report()["over_budget"]==0


def test_missing_store_does_not_unblock_cloud(monkeypatch):
    sent=fake_cloud(monkeypatch)
    def unavailable(*a,**kw):
        raise sqlite3.OperationalError("private")
    monkeypatch.setattr(e,"tx",unavailable)
    answer=call(session(),topic)
    assert answer.json()["mode"]=="local" and not sent
    assert answer.headers["X-Pulse-Economy"]=="unavailable"
    assert client.get(root+"hr/economy",headers=admin).status_code==503


def test_search_cache_rechecks_catalog_and_format(monkeypatch):
    h=session()
    call(h)
    turn=e.Turn(e.session_id(h[e.SESSION]),"feed",time.time())
    token=e.current.set(turn)
    try:
        cards=trajectory.search_catalog("Python")
        assert cards and cards==trajectory.search_catalog("Python")
        assert turn.searches==2 and turn.search_hits==1
        trajectory.search_catalog("Python",kind="Видео")
        assert turn.search_hits==1
        key=cards[0]["id"]
        monkeypatch.delitem(trajectory.CATALOG,key)
        assert not any(c["id"]==key for c in trajectory.search_catalog("Python"))
        assert turn.search_hits==1
        assert "Python" not in repr(e.retrieval.items)
    finally:
        e.current.reset(token)


def test_ttl_expiry_and_bounded_lru(monkeypatch):
    clock=[100]
    monkeypatch.setattr(e.time,"monotonic",lambda:clock[0])
    c=e.Cache(2)
    c.put("a",1)
    c.put("b",2)
    assert c.get("a",5)==1
    c.put("c",3)
    assert c.get("b",5) is None
    clock[0]+=6
    assert c.get("a",5) is None


def test_telegram_map_is_counted_once_only_on_delivery(monkeypatch):
    import test_bot
    async def run(bot):
        await bot.complete()
        assert e.report(7)["maps"]==0
        for track in bot.sessions[1].plan["tracks"]:
            await bot.say("/map")
            await bot.press(("select",track["id"]))
        r=e.report(7)
        assert r["maps"]==r["dialogs"]==1
    test_bot.scenario(run)


def test_invalid_new_session_and_late_errors_never_inflate_or_reopen():
    h=session()
    assert client.post(root+"plan",headers=h,json={}).status_code==422
    assert client.post(root+"interview",headers=h,json={"invalid":"hi"}).status_code==422
    assert not report()["dialogs"]
    call(h); call(h,topic)
    packet=make_map(h)
    call(h,packet,"economy/choices")
    call(h,{"reason":"time"},"economy/exit")
    initial=report()
    assert initial["abandoned"]==1
    assert client.post(root+"interview",headers=h,json={"bad":True}).status_code==422
    assert client.post(root+"plan",headers=h,json={}).status_code==422
    call(h,topic,"plan")
    call(h,packet,"economy/choices")
    final=report()
    assert final["errors"]==2
    for k in ("dialogs","avg_messages","maps","abandoned","funnel","stops","reasons","avg_seconds"):
        assert initial[k]==final[k]


def test_simultaneous_retries_collapse_to_one_provider_call(monkeypatch):
    seen=[]
    async def generation():
        seen.append(1)
        await asyncio.sleep(.025)
        return "123"
    async def run():
        async def submit():
            turn=e.Turn(e.session_id(str(uuid.uuid4())),"interview",time.time())
            token=e.current.set(turn)
            try:
                assert await e.cached("common",generation,lambda s:s=="123")=="123"
                return turn.hits
            finally:
                e.current.reset(token)
        return sum(await asyncio.gather(*(submit() for _ in range(10))))
    assert asyncio.run(run())==9 and len(seen)==1


def test_late_model_overrun_is_visible_and_blocks_future_calls(monkeypatch):
    sent=fake_cloud(monkeypatch,usage=8001)
    monkeypatch.setenv("PULSE_CACHE_TTL","0")
    h=session()
    call(h,topic)
    assert call(h,topic).headers["X-Pulse-Economy"]=="limit"
    r=report()
    assert r["tokens"]==8001 and r["over_budget"]==1 and len(sent)==1


def test_local_qwen_is_separate_from_cloud_tokens(monkeypatch):
    monkeypatch.setattr(main.app.state.coach,"local","http://127.0.0.1:9888")
    monkeypatch.setenv("PULSE_PRICE_PER_1K","20")
    def handler(request):
        assert request.url.path=="/completion"
        return httpx.Response(200,json={"tokens_evaluated":15,"tokens_predicted":2,"content":"11"})
    constructor=httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:constructor(transport=httpx.MockTransport(handler),**kw))
    h=session()
    packet=make_map(h)
    call(h,packet,"economy/map")
    r=report()
    assert r["provider_tokens"]==17 and r["cloud_tokens"]==0 and r["cost_per_map"]==0


def test_call_hours_follow_request_time_when_dialog_started_yesterday(monkeypatch):
    sent=fake_cloud(monkeypatch)
    h=session()
    call(h,topic)
    with e.tx() as db:
        db.execute("UPDATE dialogs SET began=began-86400")
    today=e.report(1)
    assert len(sent)==1 and today["dialogs"]==today["calls"]==0
    assert sum(r["calls"] for r in today["hourly"])==1
    assert e.report(2)["calls"]==1


def test_cache_safety_by_partner_model_topic_and_local_only(monkeypatch):
    sent=fake_cloud(monkeypatch)
    assert call(session(),topic).json()["mode"]=="gigachat"
    assert call(session(),topic).headers["X-Pulse-Economy"]=="cache"
    assert len(sent)==1
    monkeypatch.setenv("PULSE_CABINET_PARTNER","other-campus")
    call(session(),topic)
    assert len(sent)==2
    monkeypatch.setenv("GIGACHAT_MODEL","other-model")
    call(session(),topic)
    assert len(sent)==3
    assert call(session(),{**topic,"minor":True}).json()["mode"]=="local"
    assert call(session(),{**topic,"minor":True},"plan").json()["engine"]=="local"
    assert call(session(),{**topic,"education":{"year":"10 класс"}},"plan").json()["engine"]=="local"
    monkeypatch.setenv("PULSE_SESSION_TOKEN_LIMIT","0")
    assert call(session(),topic).json()["mode"]=="local" and len(sent)==3


def test_report_date_window_is_in_yekaterinburg_and_resets_reliably(monkeypatch):
    now=e.datetime(2026,12,13,0,3,tzinfo=e.ZONE).timestamp()
    monkeypatch.setattr(e.time,"time",lambda:now)
    yesterday,today=session(),session()
    call(yesterday)
    with e.tx() as db:
        db.execute("UPDATE dialogs SET began=began-300,last=last-300")
    call(today)
    data=e.report(1)
    assert data["dialogs"]==1 and data["daily"][0]["date"]=="2026-12-13"
    assert [day["date"] for day in e.report(2)["daily"]]==["2026-12-12","2026-12-13"]
    e._prepare.cache_clear()
    assert e.report(2)["dialogs"]==2


def test_cancellation_leaves_accounted_estimate_and_no_stuck_reservation():
    async def cancel():
        turn=e.Turn(e.session_id(str(uuid.uuid4())),"interview",time.time())
        token=e.current.set(turn)
        try:
            with pytest.raises(asyncio.CancelledError):
                async with e.Charge("test",100,cloud=True) as bill:
                    bill.dispatched=True
                    raise asyncio.CancelledError
            e._finish(turn,False)
        finally:
            e.current.reset(token)
    asyncio.run(cancel())
    r=report()
    assert r["tokens"]==r["estimated_tokens"]==168 and r["pending_tokens"]==0
    assert r["errors"]==1


def test_period_and_interests_are_based_only_on_accepted_answers(monkeypatch):
    now=e.datetime(2026,12,13,0,3,tzinfo=e.ZONE).timestamp()
    monkeypatch.setattr(e.time,"time",lambda:now)
    a,b,c,d=session(),session(),session(),session()
    call(a)
    invalid={"answers":[{"id":"interest","text":""}]}
    for bad in (invalid,{"answers":[{"id":"interest","text":"идиот"}]}):
        assert client.post(root+"interview",json=bad,headers=a).status_code==422
    r=report()
    assert r["dialogs"]==1 and not r["interests"] and not r["maps"]
    assert [row["count"] for row in r["funnel"]]==[1,0,0,0,0]
    interest={"answers":[{"id":"interest","text":"Писать программы на Python"}]}
    call(b,interest)
    call(b,interest)
    packet=make_map(b)
    call(b,packet,"economy/map")
    call(c,interest,"plan")
    packet=make_map(d)
    call(d,packet,"economy/map")
    r=report()
    assert r["dialogs"]==4 and r["interests"]==2 and r["maps"]==2 and r["interest_maps"]==1
    assert r["interest_conversion"]==.5
    with e.tx() as db:
        db.execute("UPDATE dialogs SET began=began-300,last=last-300 WHERE sid=?",(e.session_id(b[e.SESSION]),))
    result=client.get(root+"hr/economy?days=7&start=2026-12-12&end=2026-12-12",headers=admin)
    assert result.status_code==200
    y=result.json()
    assert y["days"]==1 and y["dialogs"]==y["interests"]==y["maps"]==y["interest_maps"]==1
    assert y["start"]==y["end"]=="2026-12-12" and y["interest_conversion"]==1
    assert len(y["daily"])==1 and y["daily"][0]["date"]=="2026-12-12"
    assert e.report(1)["maps"]==1 and not e.report(1)["interest_maps"]


@pytest.mark.parametrize("query",["start=2026-12-01","end=2026-12-01","start=2026-12-12&end=2026-12-11",
                                  "start=2025-01-01&end=2026-06-30","start=2026-02-31&end=2026-03-01"])
def test_bad_intervals(query):
    assert client.get(root+"hr/economy?"+query,headers=admin).status_code==422


def test_previous_schema_upgrades_without_losing_dialogs():
    with sqlite3.connect(e.db_path()) as db:
        db.executescript(e.SCHEMA.replace(", interest INTEGER DEFAULT 0",""))
        db.execute("INSERT INTO dialogs(sid,org,began,last,mapped,stage) VALUES (?,?,?,?,?,?)",
                   ("existing",e.partner(),time.time(),time.time(),time.time(),5))
    r=report()
    assert r["dialogs"]==r["maps"]==1 and r["interests"]==0
