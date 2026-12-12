from copy import deepcopy
from io import BytesIO
from datetime import date
import json

import pytest
from docx import Document
from pypdf import PdfReader
from icalendar import Calendar
from fastapi.testclient import TestClient

import main
import trajectory
import events

api=TestClient(main.app)
prefix="/api/v1/"
request={"answers":[{"id":"interest","text":"Искать закономерности в данных"},
                    {"id":"experience","text":"Сводные таблицы в Excel, skryto@example.org"},
                    {"id":"values","text":"У наставника"}],"tests":{"logic":8,"numeric":9}}


@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.setattr(main.app.state.coach,"local","")
    monkeypatch.setattr(main.provider,"credentials","")
    monkeypatch.setattr(events,"today",lambda:date(2026,12,12))
    monkeypatch.delenv("PULSE_OPPORTUNITIES_PATH",raising=False)


def submit(path,body):
    response=api.post(prefix+path,json=body)
    assert response.status_code==200,response.text[:120] if response.status_code!=200 else ""
    return response


def payload():
    plan=submit("plan",request).json()
    return dict(plan=plan,track_id=plan["tracks"][0]["id"],done=[])


def ask(data,text,**extra):
    return submit("plan/ask",{**data,"message":text,**extra}).json()


def test_due_dates_rebase_after_a_break_only_on_request(monkeypatch):
    data=payload()
    data["done"]=[data["plan"]["tracks"][0]["steps"][1]["id"]]
    data["plan"]=ask(data,"Один час в неделю")["proposal"]["plan"]
    def dates(plan):
        return [s.get("due") for s in plan["tracks"][0]["steps"]]
    original=["2026-12-18",None,"2026-12-25"]
    assert dates(data["plan"])==original
    pdf=submit("exports/map.pdf",data)
    assert "18.12.2026" in PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    monkeypatch.setattr(events,"today",lambda:date(2026,12,22))
    after_test=submit("plan/adjust",{**data,"soft":[1,0,1]}).json()["proposal"]["plan"]
    assert dates(after_test)==original
    moved=ask(data,"Не успеваю")
    assert "сроков — 1" in moved["answer"]
    revised=["2026-12-28",None,"2027-01-04"]
    assert dates(moved["proposal"]["plan"])==revised
    assert dates(data["plan"])==original
    data["plan"]=ask(data,"Пауза")["proposal"]["plan"]
    assert dates(ask(data,"Возобновить план")["proposal"]["plan"])==revised
    assert dates(submit("plan/adjust",{**data,"hours":1}).json()["proposal"]["plan"])==revised


def test_explain_and_defend():
    data=payload()
    assert "skryto" not in str(data)
    other=data["plan"]["tracks"][1]
    result=ask(data,"Почему вторая роль?")
    assert result["track_id"]==other["id"] and other["title"] in result["answer"]
    assert ask(data,"Второй шаг")["items"][0]["id"]==data["plan"]["tracks"][0]["steps"][1]["id"]
    assert ask(data,"Два часа в неделю")["proposal"]["plan"]["tracks"][0]["hours"]==2
    assert "SQL" in ask(data,"Какие навыки ещё проверить?")["answer"]
    assert other["id"]!="30"
    assert "Убери" in ask(data,"skryto@example.org")["answer"]
    assert "не определяют" in ask(data,"Эта работа только для девушек?")["answer"]
    assert not ask(data,"Только стажировки")["items"]
    assert not ask(data,"Подбери курс по гиперсветовой телепортации")["items"]
    assert "совпадения" in ask(data,"Найди материал про несуществующийквантомузыкофон")["answer"]
    for row in ask(data,"Покажи видео про Python")["items"]:
        assert row["kind"]=="Видео" and row["id"] in trajectory.CATALOG
    data["plan"]["tracks"][1]["why"]="forged"
    for path in ["plan/ask","plan/adjust","plan/feed"]:
        extra={"message":"Почему?"} if path.endswith("ask") else {}
        assert api.post(prefix+path,json={**data,**extra}).status_code==409


@pytest.mark.parametrize("message",[
    "Что важно в этой профессии?", "Какими навыками нужно обладать?",
    "Расскажи о выбранной роли", "Чем занимается специалист?", "Что мне нужно знать?",
])
def test_role_questions_do_not_leak_unrelated_search_results(message,monkeypatch):
    data=payload()
    track=data["plan"]["tracks"][0]
    data["done"]=[track["steps"][0]["id"]]
    monkeypatch.setattr(trajectory,"search_catalog",lambda *a,**kw:pytest.fail("unexpected global search"))
    result=ask(data,message)
    assert result["track_id"]=="3" and track["title"] in result["answer"]
    assert all(skill["name"] in result["answer"] for skill in track["skills"])
    assert result["items"]==track["steps"][1:]
    assert result["proposal"] is None


def test_role_context_applies_to_school_and_second_track():
    plan=submit("plan",{**request,"education":{"year":"10 класс"}}).json()
    data={"plan":plan,"track_id":plan["tracks"][0]["id"],"done":[]}
    for i,message in enumerate(("Что важно в этой профессии?","Что нужно уметь во второй роли?")):
        result=ask(data,message)
        t=plan["tracks"][i]
        assert result["track_id"]==t["id"] and t["title"] in result["answer"]
        assert "школьном проекте" in result["answer"]
        assert result["items"]==t["steps"][:2]
    assert "поступления" in ask(data,"Что важно для поступления?")["answer"]
    assert not ask(data,"Что скажешь?")["items"]
    assert ask(data,"Найди материалы по этой профессии")["items"]==plan["tracks"][0]["steps"]


def test_tempo_and_switch():
    data=payload()
    orig=deepcopy(data)
    done=data["done"]=[data["plan"]["tracks"][0]["steps"][1]["id"]]
    result=ask(data,"Один проект, 1 час в неделю")
    plan=result["proposal"]["plan"]
    assert data["plan"]==orig["plan"] and plan["version"]==2
    assert [s.get("week") for s in plan["tracks"][0]["steps"]]==[1,None,2]
    adjusted={**data,"plan":plan}
    assert submit("exports/map.pdf",adjusted).content.startswith(b"%PDF")
    prs=submit("exports/map.pptx",adjusted)
    assert prs.content.startswith(b"PK")
    ev=Calendar.from_ical(submit("exports/next.ics",adjusted).content).walk("VEVENT")[0]
    assert len(ev["X-PULSE-NEXT"])==2 and done[0] not in str(ev["X-PULSE-NEXT"])
    assert "2 из 3" in str(ev["DESCRIPTION"])
    moved=ask(adjusted,"Хочу стать дизайнером интерфейсов")["proposal"]
    assert moved["track_id"]=="16" and moved["plan"]["tracks"][0]==plan["tracks"][0]
    assert not ask(data,"0 часов")["proposal"]
    assert ask(data,"Пауза")["proposal"]["plan"]["tracks"][0]["paused"]


def test_skills_feedback():
    data=payload()
    t=data["plan"]["tracks"][0]
    indices=[next(i for i,c in enumerate(s["choices"]) if c["correct"]) for s in t["scene"]]
    indices[-1]=(indices[-1]+1)%3
    outcome=submit("plan/adjust",{**data,"played":indices,"soft":[1,0,1]}).json()
    new=outcome["proposal"]["plan"]["tracks"][0]
    assert new["steps"][0]["skill"]==t["scene"][-1]["skill"]
    assert new["communication"]==3 and len(outcome["feedback"])==3
    assert api.post(prefix+"plan/adjust",json={**data,"played":[7]}).status_code==422
    assert api.post(prefix+"plan/adjust",json={**data,"soft":[1]}).status_code==422


def test_catalog_empty(monkeypatch):
    monkeypatch.setattr(trajectory,"CATALOG",{})
    data=payload()
    assert all(t["gaps"] and not t["steps"] and len(t["scene"])==3 for t in data["plan"]["tracks"])
    assert not submit("plan/feed",data).json()["materials"]
    assert not ask(data,"Найди материал по SQL")["items"]
    doc=PdfReader(BytesIO(submit("exports/map.pdf",data).content))
    assert "не хватает материалов" in doc.pages[0].extract_text()
    assert submit("exports/map.pptx",data).content[:2]==b"PK"


def test_personal_event_and_offers(monkeypatch,tmp_path):
    a=events.nearest()
    b={**a,"start":"2026-12-17","id":"mine","title":"По роли","roles":["3"]}
    rows=[{**a,"roles":["16"],"skills":[]},b]
    filepath=tmp_path/"events.json"
    filepath.write_text(json.dumps(rows))
    monkeypatch.setenv("PULSE_EVENTS_PATH",str(filepath))
    offers=tmp_path/"offers.json"
    offers.write_text(json.dumps([{**b,"kind":"internship","deadline":"2027-01-02","roles":["3"]}]))
    monkeypatch.setenv("PULSE_OPPORTUNITIES_PATH",str(offers))
    data=payload()
    assert data["plan"]["event"]["id"]==a["id"]
    assert data["plan"]["tracks"][0]["event"]["id"]=="mine"
    assert "По роли" in submit("exports/next.ics",data).content.decode()
    assert ask(data,"Только стажировки")["items"][0]["id"]=="mine"
    result=submit("plan/feed",data).json()
    assert result["opportunities"][0]["id"]=="mine"
    assert len({x["id"] for x in result["materials"]})==len(result["materials"])
    assert all(x["id"] in trajectory.CATALOG for x in result["materials"])
    filepath.write_text("[]")
    assert api.post(prefix+"exports/next.ics",json=data).status_code==409


def test_resume_import():
    doc=Document()
    text="Сводные отчёты Excel и SQL · skryto@example.org"
    doc.add_paragraph(text)
    buf=BytesIO()
    doc.save(buf)
    for ext,raw in [("docx",buf.getvalue()),("txt",text.encode()),("pdf",submit("exports/map.pdf",payload()).content)]:
        res=api.post(prefix+"resume/skills?format="+ext,content=raw)
        assert res.status_code==200 and "skryto" not in res.text
        assert {"Excel","SQL"} & set(res.json()["skills"])
    assert api.post(prefix+"resume/skills?format=txt",content=b"1"*3_145_729).status_code==413
    assert api.post(prefix+"resume/skills?format=pdf",content=b"bad").status_code==422
    assert api.post(prefix+"resume/skills?format=exe",content=b"bad").status_code==415
