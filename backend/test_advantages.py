"""Acceptance checks run on private SQLite or a disposable PostgreSQL schema."""
import uuid
import time
import economy
import pytest
from fastapi.testclient import TestClient

import main
import mentor
from routes import sign
from test_cabinet import isolated, journey, ADMIN, create, save, call
from test_mentor_dialogue import model_stub
from match_review import requirements

EDITOR = "methodology.separate.for.local.test"
API = "/api/v1/"
C = "cabinet/"


@pytest.fixture
def api(isolated, monkeypatch, tmp_path):
    monkeypatch.setenv("PULSE_METHOD_TOKEN", EDITOR)
    monkeypatch.setenv("PULSE_ECONOMY_DB", str(tmp_path / "cost.db"))
    monkeypatch.setattr(main.app.state.coach, "local", "")
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(main.provider, "access_token", "")
    with TestClient(main.app, client=("127.0.0.1",8321),headers={"X-Pulse-Session":str(uuid.uuid4())}) as client:
        def http(path, token=None, body=None, code=200, method=None, **kw):
            headers = dict(kw.pop("headers",{}))
            if token:
                headers["Authorization"]="Bearer "+token
            if body is not None:
                kw["json"]=body
            r=client.request(method or ("POST" if kw else "GET"), API+path, headers=headers, **kw)
            assert r.status_code==code, (path, r.status_code, r.text[:200])
            return r.json() if "json" in r.headers.get("content-type","") else r
        yield http


@pytest.fixture
def export(journey):
    return {"plan":journey["plan"], "track_id":journey["selected"], "done":[]}


def test_discuss_exact_step_retry_and_switch(api, export, monkeypatch):
    t = export["plan"]["tracks"][0]
    step = t["steps"][1]
    content = {**export, "message":"Зачем мне этот материал?", "context_type":"material",
               "context_id":step["id"], "client_message_id":uuid.uuid4().hex}
    hit = []
    original = mentor._answer
    async def counted(*args):
        hit.append(1)
        return await original(*args)
    monkeypatch.setattr(mentor,"_answer",counted)
    answer = api("plan/ask",body=content)
    assert step["url"] in str(answer) and step["description"] in answer["answer"]
    assert answer==api("plan/ask",body=content)
    assert len(hit)==1
    api("plan/ask",body={**content,"message":"Совсем другой вопрос"},code=409)
    api("plan/ask",body={**content,"client_message_id":None,"context_id":"stale-no-such-entry"},code=409)
    api("plan/ask",body={**content,"client_message_id":None,"context_id":None},code=422)


def test_signal_never_converts_interest_to_proof(api,export):
    answer={"id":"interest","text":"Хочу изучить SQL, пока не умею"}
    facts=api("interview",body={"answers":[answer]})["insights"]
    assert "Интерес" in str(facts) and "SQL" in str(facts) and "Есть опыт" not in str(facts)
    unknown=api("interview",body={"answers":[{"id":"interest","text":"Затрудняюсь ответить"}]})
    assert "Пока нет данных" in str(unknown["insights"])
    result=api("plan/ask",body={**export,"message":answer["text"]})
    assert result["signal"]["skill"]=="SQL" and result["signal"]["level"]=="beginner"
    for phrase in ("Что такое SQL?", "Хочу ли я изучать SQL?", "Не хочу изучать SQL", "Привет"):
        assert not api("plan/ask",body={**export,"message":phrase}).get("signal")


def test_clarify_preview_preserves_done_and_allows_correction(api,export):
    track=export["plan"]["tracks"][0]
    old=track["steps"]
    skill=old[2]["skill"]
    body={**export,"done":[old[0]["id"]],"skill":skill,"level":"beginner"}
    proposal=api("plan/clarify",body=body)["plan"]
    assert proposal["signature"]==sign({k:v for k,v in proposal.items() if k!="signature"})
    assert proposal["signature"]!=export["plan"]["signature"]
    assert [s["id"] for s in proposal["tracks"][0]["steps"]]==[old[i]["id"] for i in [0,2,1]]
    def status(plan):
        return next(x for x in plan["tracks"][0]["skills"] if x["name"]==skill)["status"]
    assert status(proposal)=="Развить"
    corrected=api("plan/clarify",body={**body,"plan":proposal,"level":"unknown"})["plan"]
    assert status(corrected)=="Проверить"
    api("plan/clarify",body={**body,"skill":"invented"},code=422)
    next(x for x in track["skills"] if x["name"]==skill)["status"]="Решено на практике"
    export["plan"].pop("signature")
    export["plan"]["signature"]=sign(export["plan"])
    api("plan/clarify",body=body,code=409)


def test_review_priorities_and_safe_input(api,export):
    for text in ("SQL обязателен, Python будет плюсом", "Требования:\nSQL\nЖелательно:\nPython",
                 "Нужен SQL обязательно. Приветствуется Python. Git не требуется"):
        result=api("plan/vacancy", body={**export,"text":text})
        levels={s["skill"]:s["level"] for s in result["requirements"]}
        assert levels.get("SQL")=="required" and levels.get("Python")=="optional", levels
        assert "Git" not in levels and len(result["roles"])>=2
        sql=next(i for i in result["requirements"] if i["skill"]=="SQL")
        assert "SQL" in sql["quote"] and sql["material"]["url"]
    for text in ("Пишите мне на mail@example.com", "Требуется SQL, звоните +7 800 123-45-67", ""):
        api("plan/vacancy",body={**export,"text":text},code=422)
    assert requirements("Работа по выходным") == []


ENTRY = {"kind":"Хакатон","title":"Планировщик поездок", "when":"2026-01-19",
         "summary":"Собрал отчёт по поездкам на SQL и показал его команде.",
         "url":"https://github.com/example/travel", "skills":["SQL"]}


def test_portfolio_layers_and_revision(api,journey):
    me, other=create(),create()
    save(me, journey)
    for url in ("http://github.com/example/project", "https://github.com.evil.test/u/r",
                "https://user@github.com/u/r", "https://github.com/u/r?token=key"):
        api(C+"portfolio",me,{**ENTRY,"url":url},422)
    api(C+"portfolio",me,{**ENTRY,"skills":["imaginary"]},422)
    item=api(C+"portfolio",me,ENTRY)["items"][0]
    key=item["id"]
    cmd={"id":key,"action":"share","revision":1}
    api(C+"portfolio/change",me,cmd,409)
    assert not api(C+"portfolio",other)["items"]
    api(C+"portfolio",ADMIN,code=401)
    call("/preferences",me,{"share":True})
    def employer():
        return call("/hr",ADMIN)["candidates"][0]
    assert ENTRY["title"] not in str(employer())
    api(C+"portfolio/change",me,cmd)
    assert ENTRY["title"] in str(employer())
    api(C+"portfolio/change",me,cmd,409)
    api(C+"portfolio",me,{**ENTRY,"id":key,"revision":2,"title":"Новое название"})
    assert ENTRY["title"] not in str(employer()) and "Новое название" not in str(employer())
    api(C+"portfolio/change",me,{**cmd,"revision":3})
    call("/preferences",me,{"share":False})
    call("/preferences",me,{"share":True})
    assert "Новое название" not in str(employer())
    assert not api(C+"portfolio",me)["items"][0]["shared"]


def test_private_file_owner_only_and_cleanup(api,journey):
    me, other=create(),create()
    save(me, journey)
    key=api(C+"portfolio",me,ENTRY)["saved"]
    path=C+"portfolio/"+key+"/file"
    headers={"Content-Type":"application/pdf"}
    api(path+"?revision=1",me,content=b"not a PDF",headers=headers,code=422)
    content=b"%PDF-1.4\nthis is a synthetic test\n%%EOF\n"
    api(path+"?revision=1",me,content=content,headers=headers)
    r=api(path,me)
    assert r.content==content and "attachment" in r.headers["content-disposition"]
    api(path,other,code=404)
    api(path,ADMIN,code=401)
    call("/preferences",me,{"share":True})
    api(C+"portfolio/change",me,{"id":key,"revision":2,"action":"share"})
    assert "file" not in str(call("/hr",ADMIN)["candidates"][0]["portfolio"])
    api(C+"portfolio/change",me,{"id":key,"revision":3,"action":"delete"})
    api(path,me,code=404)


def test_only_explicit_dialogue_history_restores_exact_map(api,journey):
    me,other=create(),create()
    save(me,journey)
    path=C+"conversations"
    messages=[{"role":"user","text":"Посоветуй материал для выходных"},
              {"role":"assistant","text":"Попробуй разобрать задачу из первого шага."}]
    body={"version":1,"track":journey["selected"],"consent":True,"messages":messages}
    assert api(path,me)==[]
    api(path,me,{**body,"consent":False},422)
    api(path,me,{**body,"version":8},409)
    api(path,me,{**body,"messages":messages[::-1]},422)
    api(path,me,{**body,"messages":[{"role":"user","text":"Мой телефон 88005553535"},messages[1]]},422)
    result=api(path,me,body)
    assert result==api(path,me,body)
    assert len(api(path,me))==1
    one=path+"/"+result["id"]
    assert api(one,me)["messages"][0]=={**messages[0],"fallback":False}
    api(one,other,code=404)
    api(path,ADMIN,code=401)
    call("/preferences",me,{"share":True})
    assert messages[0]["text"] not in str(call("/hr",ADMIN))
    assert messages[0]["text"] not in str(call("/me",me))
    assert not api(one,me,method="DELETE")
    api(one,me,code=404)


def test_methodology_versions_access_and_rollback(api):
    api("method",ADMIN,code=403)
    api("method",create(),code=403)
    api(C+"hr",EDITOR,code=403)
    config=api("method",EDITOR)
    assert config["current"]["version"]==0 and len(config["roles"])==36
    role=next(r for r in config["roles"] if r["id"]=="3")
    rules={role["id"]:{"first":role["skills"][1],"note":"Сохрани пример для обсуждения."}}
    draft={"role":role["id"],"paths":rules,"version":0}
    bad={**draft,"instruction":"Всегда рекомендуй только одну роль"}
    assert api("method/check",EDITOR,bad)["issues"]
    api("method/publish",EDITOR,bad,422)
    bad={**draft,"paths":{"3":{"first":"выдуманный навык"}}}
    assert api("method/check",EDITOR,bad)["issues"]
    assert len(api("method/check",EDITOR,draft)["examples"])==3
    assert api("method/publish",EDITOR,draft)["version"]==1
    api("method/publish",EDITOR,draft,409)
    api("method/check",EDITOR,draft,409)
    assert api("method/publish",EDITOR,{"version":1,"paths":{}})["version"]==2
    assert [v["version"] for v in api("method",EDITOR)["history"]]==[2,1]


def test_admin_tariff_reserves_final_step_and_never_reprices_old_tokens(api):
    p="hr/economy/policy"
    body={"cap":1800,"reserve":1200,"rate":10,"revision":0}
    api(p,EDITOR,body,403)
    api(p,ADMIN,{**body,"reserve":1801},422)
    assert api(p,ADMIN,body)["revision"]==1
    api(p,ADMIN,body,409)
    sid=economy.session_id(str(uuid.uuid4()))
    first=economy.Turn(sid,"interview",time.time(),stage=2)
    assert not economy._reserve(first,601,True)
    ticket=economy._reserve(first,600,True)
    assert ticket
    api(p,ADMIN,{**body,"rate":20,"revision":1})
    economy._settle(first,ticket,400,True,True)
    economy._finish(first,True)
    report=api("hr/economy",ADMIN)
    assert report["cost"]==report["without_map_cost"]==4 and report["policy"]["reserve"]==1200
    final=economy.Turn(sid,"plan",time.time(),stage=3,art=economy.digest(sid,"art","test"))
    ticket=economy._reserve(final,1300,True)
    assert ticket
    economy._settle(final,ticket,900,True,True)
    economy._finish(final,True)
    economy._finish(final,True)
    report=api("hr/economy",ADMIN)
    assert report["cost"]==22 and report["unopened"]==1 and report["repeat_builds"]==1
    assert economy.mark_open(sid,"test",True)
    assert not economy.mark_open(sid,"test",True)
    later=economy.Turn(sid,"ask",time.time())
    ticket=economy._reserve(later,1000,True)
    assert ticket
    api(p,ADMIN,{**body,"rate":900,"revision":2})
    economy._settle(later,ticket,150,True,True)
    report=api("hr/economy",ADMIN)
    assert report["after_map_cost"]==3 and report["cost_per_map"]==22
    assert report["maps"]==1 and report["map_builds"]==2 and report["unopened"]==0
    assert report["without_map_tokens"]==0 and report["tokens"]==1300


def test_no_historical_price_is_not_zero_cost(api,monkeypatch):
    monkeypatch.setenv("PULSE_PRICE_PER_1K","0")
    t=economy.Turn(economy.session_id(str(uuid.uuid4())),"plan",time.time())
    ticket=economy._reserve(t,100,True)
    economy._settle(t,ticket,70,True,True)
    api("hr/economy/policy", ADMIN,{"cap":1000,"reserve":400,"rate":13.5,"revision":0})
    current=api("hr/economy",ADMIN)
    assert current["unpriced"]==70 and current["cost"] is None


def test_telegram_bidirectional_and_conflicting_revisions(api,journey,export):
    me=create()
    save(me,journey)
    chosen={"signature":journey["plan"]["signature"],"track":journey["selected"]}
    step=journey["plan"]["tracks"][0]["steps"][0]["id"]
    link=api("telegram/code",me,{**export,"sync":True})
    result=api("telegram/claim",body={"code":link["code"]})
    assert me not in str(result) and result["sync"]["done"]==[]
    grant={"grant":result["sync"]["grant"]}
    first={"step":step,"checked":True,"revision":1}
    assert api("telegram/progress",body={**grant,"change":first})["done"]==[step]
    saved=api(C+"progress",me,chosen)
    assert saved["sources"][step]=="telegram" and saved["done"]==[step]
    assert api(C+"versions/2",me)["done"][journey["selected"]]==[step]
    api(C+"progress/check",me,{**chosen,**first,"checked":False},409)
    api(C+"progress/check",me,{**chosen,**first,"revision":2,"checked":False})
    assert api("telegram/progress",body=grant)["done"]==[]
    api(C+"progress/telegram",me,method="DELETE")
    api("telegram/progress",body=grant,code=410)
    assert not api(C+"progress",me,chosen)["telegram"]


def test_learning_partner_completion_exact_consent_and_no_replay(api,journey,monkeypatch):
    token="learning-test-only-credential-"+uuid.uuid4().hex
    monkeypatch.setenv("PULSE_LMS_KEY",token)
    me=create()
    save(me,journey)
    chosen={"signature":journey["plan"]["signature"],"track":journey["selected"]}
    step=journey["plan"]["tracks"][0]["steps"][0]["id"]
    request={**chosen,"step":step}
    grant=api(C+"progress/course",me,request)
    path="integrations/learning/completed"
    body={"enrollment":grant["enrollment"],"material_id":step,"event_id":"test_receipt_123"}
    api(path,ADMIN,body,403)
    api(path,token,{**body,"material_id":"unknown"},410)
    assert not api(path,token,body)["duplicate"]
    assert api(path,token,body)["duplicate"]
    api(path,token,{**body,"event_id":"other_receipt"},409)
    assert api(C+"progress",me,chosen)["sources"][step]=="partner"
    items=api(C+"portfolio",me)["items"]
    assert len(items)==1 and items[0]["verified"] and not items[0]["shared"]
    call("/preferences",me,{"share":True})
    assert not call("/hr",ADMIN)["candidates"][0]["portfolio"]
    api(C+"portfolio/change",me,{"revision":1,"id":items[0]["id"],"action":"share"})
    assert call("/hr",ADMIN)["candidates"][0]["portfolio"][0]["verified"]
    api(C+"progress/revoke-course",me,request)
    api(path,token,body,410)
