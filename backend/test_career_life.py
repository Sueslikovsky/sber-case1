"""Career actions on private, disposable archives. No calls to the Telegram network."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json

import httpx
import pytest
from fastapi import FastAPI

import cabinet
import career_life
import career_life_worker as worker
import events
from cabinet_store import archive,owner_id
from routes import sign
from pulse_bot_transport import Telegram, TelegramError
from test_bot import Chat, FakeTelegram
from test_cabinet import ADMIN,BASE,call,create,isolated,journey,save
from test_hr_live import publish

APP=FastAPI()
APP.include_router(cabinet.router)
APP.include_router(career_life.router)


@pytest.fixture(autouse=True)
def isolate_worker(monkeypatch,tmp_path):
    monkeypatch.setattr(worker,"CHANNEL",tmp_path/"notify"/"channel.key")
    monkeypatch.delenv("PULSE_TELEGRAM_USERNAME",raising=False)


def life(key,path="",body=None,status=200,method=None,*,address="127.0.0.1",secret=""):
    async def perform():
        transport=httpx.ASGITransport(app=APP,client=(address,8901))
        async with httpx.AsyncClient(base_url="http://testserver",transport=transport) as client:
            return await client.request(method or ("POST" if body is not None else "GET"),
                 BASE+("/life" if path!="/hr/outcomes" else "")+path,
                 headers={"Authorization":"Bearer "+key,"X-Pulse-Worker":secret},json=body)
    res=asyncio.run(perform())
    assert res.status_code==status,res.text[:200]
    if status==200:
        assert res.headers.get("Cache-Control")=="no-store"
    return res.json()


def watch(key,kind="all",city="",query="",status=200):
    return life(key,"/watches",dict(kind=kind,city=city,query=query,consent=True),status)


def report():
    return life(ADMIN,"/hr/outcomes")


def test_outcome_owner_signature_privacy_and_removal(journey,monkeypatch):
    key,second=create(),create()
    life(key,"/hr/outcomes",status=403)
    body={"journey":journey,"kind":"interview"}
    copy=deepcopy(body)
    copy["journey"]["plan"]["tracks"][0]["title"]="Подменили"
    life(key,"/outcomes",copy,409)
    life(key,"/outcomes",dict(body,journey=dict(journey,selected=None)),422)
    life(key,"/outcomes",dict(body,kind="other"),422)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _:life(key,"/outcomes",body),range(3)))
    for kind in ("internship","offer","job"):
        life(key,"/outcomes",dict(body,kind=kind))
    rows=life(key)["outcomes"]
    assert len(rows)==4 and not life(second)["outcomes"]
    assert report()=={"participants":1,"notifications":0,"subscriptions":0,
                      "totals":{"internship":1,"offer":1,"job":1,"interview":1}}
    save(key,journey)
    call("/preferences",key,{"share":True})
    assert "outcomes" not in str(call("/hr",ADMIN))
    with monkeypatch.context() as partner:
        partner.setenv("PULSE_CABINET_PARTNER","another")
        assert report()["participants"]==0
        life(key,status=401)
    for row in rows:
        path="/outcomes/"+row["id"]
        life(second,path,method="DELETE")
        assert report()["totals"][row["kind"]]==1
        life(key,path,method="DELETE")
    assert report()["participants"]==0


def test_new_items_only_and_concurrent_reads(journey):
    key=create()
    publish(city="Москва")
    watch(key,city="Москва",query="SQL")
    watch(key,kind="vacancy",query="аналитик",city="МСК")
    watch(key,city="москва",query="sql",status=409)
    assert not life(key)["news"]
    publish(city="Казань")
    publish(city="Москва",title="Практикант",description="Знакомство с проектами",skills=[])
    assert not life(key)["news"]
    item=publish(city="Москва")
    with ThreadPoolExecutor(max_workers=4) as pool:
        chunks=list(pool.map(lambda _:call("/me",key)["news"],range(4)))
    assert all(len(news)==1 and news[0]["unread"] for news in chunks)
    assert report()["notifications"]==1 and report()["subscriptions"]==2
    publish(id=item["id"],version=1,title="Аналитик SQL",city="Москва",url="https://example.org/revised")
    assert len(life(key)["news"])==1
    assert life(key)["news"][0]["url"]=="https://example.org/revised"
    assert not life(key,"/read",{"ids":[chunks[0][0]["id"]]})["news"][0]["unread"]
    assert not call("/me",key)["news"][0]["unread"]
    call("/hr/catalog/visibility",ADMIN,{"id":item["id"],"version":2,"active":False})
    assert not life(key)["news"]
    call("/hr/catalog/visibility",ADMIN,{"id":item["id"],"version":3,"active":True})
    assert not life(key)["news"]
    for row in life(key)["watches"]:
        life(key,"/watches/"+row["id"],method="DELETE")
    publish(city="Москва")
    assert not life(key)["news"] and report()["subscriptions"]==0
    call("/me",key,method="DELETE")
    assert report()["notifications"]==0


def test_opt_in_and_guardian(journey):
    worker.heartbeat()
    key=call("/create",data={"minor":True,"guardian":True,"consent":True})["token"]
    life(key,"/watches",{"kind":"event","consent":False},422)
    watch(key,"event",query="student@example.org",status=422)
    watch(key,"event",city="Номер 85000000000",status=422)
    watch(key,"vacancy",status=403)
    life(key,"/outcomes",{"journey":journey,"kind":"offer"},403)
    watch(key,"event",city="Онлайн")
    life(key,"/link",{},403)
    today=str(events.today())
    publish("event",title="Онлайн-школа",start=today,end=today)
    assert len(life(key)["news"])==1
    call("/guardian",key,{"agree":False})
    assert report()["subscriptions"]==0 and report()["notifications"]==0
    life(key,status=403)
    call("/guardian",key,{"agree":True})
    assert not life(key)["news"] and not life(key)["watches"]


def test_school_program_matches_selected_track(journey):
    from admission_catalog import programs_for
    key=create()
    worker.heartbeat()
    watch(key,"vacancy")
    claim={"chat":17,"code":life(key,"/link",{})["code"]}
    life("","/worker/claim",claim,secret=worker.secret())
    publish()
    assert life(key)["linked"] and life(key)["news"]
    plan=journey["plan"]
    plan.pop("signature")
    t=plan["tracks"][0]
    t["school_area"]="Аналитика"
    plan["portrait"]={"grade":"10 класс"}
    plan["signature"]=sign(plan)
    program=programs_for(t)[0]["id"]
    journey["admission"]={t["id"]:program}
    save(key,journey)
    assert not life(key)["linked"] and not life(key)["news"]
    assert life("","/worker/consume",{},secret=worker.secret())==[]
    assert call("/versions/1",key)["admission"]==journey["admission"]
    save(key,dict(journey,admission={t["id"]:"incorrect"}),1,422)
    save(key,dict(journey,admission={"hacked":program}),1,422)
    watch(key,"vacancy",status=403)


def test_telegram_offline_link_once_and_revoke(monkeypatch):
    key=create()
    watch(key,"vacancy",query="SQL")
    life(key,"/link",{},409)
    worker.heartbeat()
    secret=worker.secret()
    assert len(secret)==64
    code=life(key,"/link",{})["code"]
    claim={"chat":87,"code":code}
    with archive() as db:
        assert code not in json.dumps(db.one(owner_id(key)))
    life("","/worker/claim",claim,403)
    life("","/worker/claim",claim,403,secret=secret,address="192.0.2.3")
    with monkeypatch.context() as patch:
        now=career_life.time.time()
        patch.setattr(career_life.time,"time",lambda:now+301)
        patch.setattr(worker,"secret",lambda:secret)
        life("","/worker/claim",claim,410,secret=secret)
    async def offline():
        async with httpx.AsyncClient(base_url="http://testserver",transport=httpx.ASGITransport(app=APP)) as client:
            bot=Chat(FakeTelegram(),client)
            await bot.say("/alerts "+code,chat=87)
            return bot
    bot=asyncio.run(offline())
    assert "присылать" in bot.telegram.messages[-1][1]
    assert life(key)["linked"]
    life("","/worker/claim",dict(claim,chat=88),410,secret=secret)
    publish()
    news=life(key)["news"]
    assert len(news)==1 and "pending" not in news[0]
    async def polling():
        async with httpx.AsyncClient(base_url="http://testserver",transport=httpx.ASGITransport(app=APP)) as client:
            bot.api=client
            await worker.deliver(bot)
            await worker.deliver(bot)
            await bot.say("/alerts off",chat=87)
    asyncio.run(polling())
    assert len(bot.telegram.messages)==3
    assert bot.telegram.messages[1][0]==87 and news[0]["text"] in bot.telegram.messages[1][1]
    assert not life(key)["linked"] and life(key)["watches"]
    code=life(key,"/link",{})["code"]
    life(key,"/link",method="DELETE")
    life("","/worker/claim",{"code":code,"chat":87},410,secret=secret)
    call("/preferences",key,{"notify":False})
    assert not life(key)["news"] and not life(key)["watches"]


def test_telegram_mini_app_requires_https():
    sent=[]
    def offline(request):
        assert request.url.path.endswith("/sendMessage")
        sent.append(json.loads(request.content))
        return httpx.Response(200,json={"ok":True,"result":{}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(offline)) as client:
            telegram=Telegram(client,"1:"+"x"*32)
            for url in ("","http://127.0.0.1:8784","https://pulse.example/"):
                await Chat(telegram,client,url).say("/app")
    asyncio.run(run())
    assert len(sent)==3
    for msg in sent[:2]:
        assert "reply_markup" not in msg and "/alerts" in msg["text"]
    row=sent[-1]["reply_markup"]["inline_keyboard"][0]
    assert row==[{"text":"Мои подписки","web_app":{"url":"https://pulse.example/tg"}}]


def test_telegram_concurrent_delivery_and_ambiguous_network_failure():
    worker.heartbeat()
    secret=worker.secret()
    key=create()
    watch(key,kind="internship",city="Екб")
    watch(key,kind="all",city="Екатеринбург")
    claim={"chat":17,"code":life(key,"/link",{})["code"]}
    life("","/worker/claim",claim,secret=secret)
    publish("internship",city="Екатеринбург")
    consume=lambda _:life("","/worker/consume",{},secret=secret)
    with ThreadPoolExecutor(max_workers=4) as pool:
        batches=list(pool.map(consume,range(4)))
    assert sum(map(len,batches))==1

    publish("internship",city="Екб",title="Практикант SQL")
    class LostReceipt(FakeTelegram):
        async def send(self,*args):
            await super().send(*args)
            raise TelegramError("sendMessage")

    async def lost():
        async with httpx.AsyncClient(base_url="http://testserver",transport=httpx.ASGITransport(app=APP)) as client:
            bot=Chat(LostReceipt(),client)
            await worker.deliver(bot)
            await worker.deliver(bot)
            assert len(bot.telegram.messages)==1
            assert "Практикант SQL" in bot.telegram.messages[0][1]
    asyncio.run(lost())
    assert len(life(key)["news"])==2 and report()["notifications"]==2


def test_telegram_practice_uses_selected_role_and_resumes_plan(monkeypatch,tmp_path):
    import main
    monkeypatch.setenv("PULSE_ECONOMY_DB",str(tmp_path/"economy.sqlite"))
    monkeypatch.setenv("PULSE_AUDIT_MEMORY","1")
    monkeypatch.delenv("GIGACHAT_ACCESS_TOKEN",raising=False)
    monkeypatch.delenv("GIGACHAT_CREDENTIALS",raising=False)
    monkeypatch.setattr(main.provider,"credentials","")
    monkeypatch.setattr(main.provider,"access_token","")
    monkeypatch.setattr(main.app.state.coach,"local","")
    answers=[
        "В учебном проекте я сравнил статистику и получил результат для доклада.",
        "В курсовом проекте мне нравится искать причины ошибок в данных.",
        "Сначала проверю исходные данные и составлю список гипотез.",
        "Проверю результат на примере без ошибок и сравню с эталоном.",
        "Выслушаю коллег и сравню варианты по времени на выполнение задачи.",
        "В курсовом проекте я изменил формулы и сократил время расчёта на 20 процентов.",
    ]

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url="http://testserver") as client:
            bot=Chat(FakeTelegram(),client,"https://pulse.example")
            await bot.complete()
            state=bot.sessions[1]
            await bot.say("/practice")
            assert state.track["title"] in bot.telegram.messages[-1][1]
            await bot.press(("steps",))
            assert state.practice_index is None
            await bot.say("/practice")
            await bot.say("да")
            assert state.practice_index==0
            for position,answer in enumerate(answers):
                assert state.practice_index==position
                await bot.say(answer)
            assert state.practice_index is None and len(state.practice_notes)==6
            assert "Полных ответов" in bot.telegram.messages[-1][1]
            await bot.press(("practice",))
            assert state.practice_index==0 and not state.practice_notes
    asyncio.run(run())
