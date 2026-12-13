"""Examples for HR publishing, consent, anonymous profiles and the school pivot."""
from datetime import timedelta
import asyncio
import httpx
import pytest
import cabinet
import cabinet_store
import events
import main
import opportunities
from routes import sign
from test_cabinet import ADMIN, call, create, isolated, journey, save


def test_separate_test_employer(tmp_path, monkeypatch, journey):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(cabinet_store, "HOME", tmp_path)
    test_file = tmp_path / "hr-test.txt"
    call("/hr/catalog", "test-"+"0"*43, code=403)
    cabinet_store.init_hr(demo=True)
    key = test_file.read_text()
    cabinet_store.init_hr(demo=True)
    assert key == test_file.read_text()
    context = cabinet_store.test_hr_session.set(True)
    try:
        cabinet.seed_test_candidates()
        cabinet.seed_test_candidates()
    finally:
        cabinet_store.test_hr_session.reset(context)
    real = create()
    save(real,journey)
    call("/preferences",real,{"share":True})
    [a] = call("/hr",ADMIN)["candidates"]
    profiles = call("/hr",key)["candidates"]
    assert len(profiles) == 3 and a["id"] not in {p["id"] for p in profiles}
    call("/hr/shortlist",key,{"candidate":a["id"],"selected":True},404)
    call("/hr/invite",ADMIN,{"candidate":profiles[0]["id"],"topic":"Собеседование"},404)
    call("/hr/invite",key,{"candidate":profiles[0]["id"],"topic":"Собеседование"})
    assert not call("/me",real)["invites"]
    publish()
    assert call("/hr/catalog",key)["items"] == []
    call("/hr/catalog",key,{"kind":"article","title":"Тестовый материал","description":"Данные в SQL","url":"https://example.org/study"})
    assert call("/hr/catalog",ADMIN)["items"][0]["kind"] == "vacancy"
    def check(token):
        state=call("/hr/catalog",token)
        assert bool(state.get("demo")) == (token==key)
        return len(call("/hr/search",token,{"text":""})["candidates"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(check,[ADMIN,key]*3))==[1,3]*3
    test_file.unlink()
    call("/hr/catalog",key,code=403)
    call("/hr/catalog",ADMIN)


def publish(kind="vacancy", **patch):
    draft={"kind":kind,"title":"Аналитик данных","description":"Работа с SQL и Excel",
           "url":"https://example.org/program","roles":["3"]}
    if kind in opportunities.KINDS:
        draft["deadline"]=str(events.today()+timedelta(days=30))
    return call("/hr/catalog",ADMIN,{**draft,**patch})


def test_live_index_application_and_tenant(journey,monkeypatch):
    key=create()
    save(key,journey)
    call("/hr/catalog",key,code=403)
    result=call("/hr/catalog/skills",ADMIN,{"title":"Аналитик данных","description":"SQL, Excel, Python"})
    assert {"SQL","Excel","Python"}.issubset(result["skills"])
    call("/hr/catalog",ADMIN,{"kind":"article","title":"Материал","description":"Вместо ссылки","url":"javascript:alert(1)"},422)
    item=publish()
    assert "SQL" in item["skills"]
    assert item["id"] in [v["id"] for v in call("/me",key)["offers"]]
    state=call("/hr/catalog",ADMIN)
    assert state["items"]==[item] and "_index" not in str(state)
    call("/preferences",key,{"share":True, "work_format":"Гибрид"})
    call("/preferences",key,{"work_format":"Произвольные сведения"},422)
    who=call("/hr/search",ADMIN,{"offer":item["id"]})["candidates"][0]
    assert who["work_format"]=="Гибрид"
    assert who["skills"]==[] and "SQL" in who["studying"]
    assert not who["shortlisted"]
    assert call("/hr/shortlist",ADMIN,{"candidate":who["id"],"selected":True})["shortlisted"]
    call("/applications",key,{"id":item["id"],"action":"apply"})
    invite={"candidate":who["id"],"topic":"Собеседование","offer":item["id"]}
    pending=call("/hr/invite",ADMIN,invite)["invites"][0]
    assert pending["title"]==item["title"]
    visibility={"id":item["id"],"version":item["version"],"active":False}
    call("/hr/catalog/visibility",ADMIN,visibility)
    call("/hr/catalog/visibility",ADMIN,visibility,409)
    call("/hr/invite",ADMIN,invite,409)
    call("/reply",key,{"id":pending["id"],"answer":"accepted"},409)
    assert not call("/me",key)["offers"]
    updated=publish(id=item["id"],version=2,title="Практикант")
    assert updated["version"]==3 and call("/me",key)["offers"][0]["title"]=="Практикант"
    monkeypatch.setenv("PULSE_CABINET_PARTNER","another")
    assert not call("/hr/catalog",ADMIN)["items"]
    assert not opportunities.list_open()


def test_minor_guardian_and_contact(journey):
    call("/create",data={"consent":True,"minor":True},code=403)
    key=call("/create",data={"consent":True,"minor":True,"guardian":True})["token"]
    plan=journey["plan"]
    plan.pop("signature")
    plan["portrait"]={"minor":True,"axes":[{"id":"logic","value":33,"evidence":"Скрытый текст"}]}
    plan["signature"]=sign(plan)
    save(create(),journey,code=403)
    t=plan["tracks"][0]
    solved=next(i for i,choice in enumerate(t["scene"][0]["choices"]) if choice["correct"])
    journey["played"]={t["id"]:[solved]}
    save(key,journey)
    call("/preferences",key,{"share":True})
    p=call("/hr/search",ADMIN,{"text":"Найди аналитика со знанием SQL"})["candidates"][0]
    assert "Скрытый текст" not in str(p) and "minor" not in str(p) and "guardian" not in str(p)
    assert p["skills"]==[t["scene"][0]["skill"]]
    pending=call("/hr/invite",ADMIN,{"candidate":p["id"],"topic":"Собеседование"})["invites"][0]
    contact={"id":pending["id"],"consent":True}
    call("/contact",key,contact,409)
    call("/reply",key,{"id":pending["id"],"answer":"accepted"})
    assert "demo_contact" not in str(call("/hr",ADMIN))
    call("/contact",key,contact,403)
    call("/contact",key,{**contact,"sber_demo":True})
    assert "@example.invalid" in str(call("/hr",ADMIN))
    with pytest.MonkeyPatch.context() as partner:
        partner.setenv("PULSE_CABINET_PARTNER","another")
        assert not call("/hr",ADMIN)["candidates"]
        call("/me",key,code=401)
        call("/contact",key,{**contact,"sber_demo":True},401)
        call("/hr/invite",ADMIN,{"candidate":p["id"],"topic":"Собеседование"},404)
    call("/contact",key,{**contact,"consent":False})
    assert "@example.invalid" not in str(call("/hr",ADMIN))
    call("/contact",key,{**contact,"sber_demo":True})
    call("/guardian",key,{"agree":False})
    assert call("/me",key)=={"locked":True,"minor":True,"guardian":False}
    assert not call("/hr",ADMIN)["candidates"]
    call("/preferences",key,{"share":True},403)
    call("/versions/1",key,code=403)
    call("/contact",key,{**contact,"sber_demo":True},403)
    call("/project",key,code=403)
    save(key,journey,version=1,code=403)
    assert not call("/guardian",key,{"agree":True})["share"]
    call("/preferences",key,{"share":True})
    assert "demo_contact" not in str(call("/hr",ADMIN))
    call("/guardian",key,{"agree":False})
    assert call("/me",key,method="DELETE")=={"removed":True}


def test_published_material_in_feed_and_event(journey,monkeypatch):
    async def api(action,data):
        async with httpx.AsyncClient(base_url="http://testserver",transport=httpx.ASGITransport(app=main.app)) as client:
            response=await client.post("/api/v1/plan/"+action,json=data)
            assert response.status_code==200,response.text[:120]
            return response.json()
    monkeypatch.setattr(main.app.state.coach,"local","")
    monkeypatch.setattr(main.provider,"credentials","")
    monkeypatch.setattr(main.provider,"access_token","")
    t=journey["plan"]["tracks"][0]
    video=publish("video",title="Практикум SQL",description="Как построить простой SQL запрос")
    payload={"plan":journey["plan"],"track_id":t["id"],"done":[]}
    def cards():
        return asyncio.run(api("feed",payload))["materials"]
    def chat():
        return asyncio.run(api("ask",{**payload,"message":"Найди видео по SQL"}))["items"]
    assert cards()[0]["id"]==video["id"]
    assert any(v["id"]==video["id"] for v in chat())
    assert not opportunities.search_materials("Java",track=t)
    event=publish("event",title="Проверка данных",start=str(events.today()),end=str(events.today()))
    date=next(ev for ev in events.schedule() if ev["id"]==event["id"])
    assert date["end"]==str(events.today()+timedelta(days=1))
    for row in (video,event):
        call("/hr/catalog/visibility",ADMIN,{"id":row["id"],"version":row["version"],"active":False})
    assert not any(v["id"]==video["id"] for v in cards()+chat())
    assert not any(e["id"]==event["id"] for e in events.schedule())
