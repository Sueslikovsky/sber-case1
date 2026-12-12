"""One signed plan crosses the UI, handout, interview, and Telegram boundaries."""
from io import BytesIO

import pytest
from pptx import Presentation
from pypdf import PdfReader

import main
import opportunities
from test_admission import api, plan
from test_bot import scenario


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(main.app.state.coach, "local", "")
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(main.provider, "access_token", "")
    monkeypatch.delenv("PULSE_CABINET_POSTGRES", raising=False)
    monkeypatch.delenv("PULSE_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("PULSE_CABINET_DB", str(tmp_path / "practice.db"))


@pytest.mark.parametrize("ext", ["pdf", "pptx"])
def test_admission_in_consultant_export(ext):
    payload = plan()
    admission = api.post("/api/v1/plan/admission", json=payload).json()["programs"][0]
    endpoint = "/api/v1/exports/map." + ext
    response = api.post(endpoint, json={**payload, "program_id":admission["id"]})
    assert response.status_code == 200
    stream = BytesIO(response.content)
    if ext == "pdf":
        page = next(p for p in PdfReader(stream).pages if "Выбранная программа" in p.extract_text())
        text = page.extract_text()
        urls = {a.get_object()["/A"]["/URI"] for a in page.get("/Annots", [])}
    else:
        page = Presentation(stream).slides[-1]
        text = " ".join(s.text for s in page.shapes if s.has_text_frame)
        urls = {r.hyperlink.address for s in page.shapes if s.has_text_frame
                for p in s.text_frame.paragraphs for r in p.runs if r.hyperlink.address}
    assert admission["university"] in " ".join(text.split())
    assert admission["city"] in text
    assert {admission[k] for k in ("url","admission") if admission.get(k)} <= urls
    assert api.post(endpoint, json={**payload,"program_id":"bogus"}).status_code == 422


def test_practice_privacy_and_guidance(monkeypatch):
    endpoint = "/api/v1/plan/rehearse"
    adult, school = plan("3"), plan()
    sample = "В учебном проекте я люблю синюю морковь"
    calls = []

    async def coach(system, question, **kwargs):
        calls.append(question)
        return "Какую задачу ты решил самостоятельно?"

    monkeypatch.setattr(main.provider, "access_token", "test-token")
    monkeypatch.setattr(main.provider, "complete", coach)
    for position in range(6):
        result = api.post(endpoint, json={**school,"position":position,"answer":sample}).json()
        assert result["total"] == 6 and result["position"] == position
        assert result["feedback"]["engine"] == "local"
        if position == 0:
            assert "Личный вклад" in result["feedback"]["missing"]
        if position == 2:
            assert result["topic"] == school["plan"]["tracks"][0]["skills"][0]["name"]
    assert not calls
    adult["position"] = 0
    for bad in ["Да", "Моя почта example@example.org для проекта", "Это неважно, мой телефон 89001234567"]:
        assert api.post(endpoint, json={**adult, "answer":bad}).status_code == 422
    assert not calls
    assert api.post(endpoint, json={**adult, "answer":sample}).json()["feedback"]["engine"] == "gigachat"
    assert len(calls) == 1 and "морковь" not in calls[0]
    adult["plan"]["tracks"][0]["title"] = "Неверная роль"
    assert api.post(endpoint, json=adult).status_code == 409


def test_clarify_catalog_bound(monkeypatch):
    payload = plan("3")
    monkeypatch.setattr(opportunities, "list_open", lambda *_: [])
    history = []
    for user,expected in [("Найди стажировки","clarify_catalog"),("Казань","clarify_catalog"),
                          ("SQL","insufficient_catalog")]:
        result = api.post("/api/v1/plan/ask", json={**payload,"message":user,"history":history}).json()
        assert result.get("status") == expected, result["answer"]
        history.extend([{"role":"user","text":user},{"role":"assistant","text":result["answer"]}])
    result = api.post("/api/v1/plan/ask", json={**payload,"message":"Как попасть на собеседование?","history":history}).json()
    assert "резюме" in result["answer"]


def test_telegram_practice():
    async def run(bot):
        await bot.complete()
        await bot.say("/practice")
        await bot.say("Да")
        assert bot.sessions[1].practice_index == 0
        for position in range(6):
            assert bot.sessions[1].practice_index == position
            await bot.say("В школьном проекте я сравнил таблицы и сократил время анализа вдвое.")
        assert bot.sessions[1].practice_index is None
        assert "Полных ответов" in bot.telegram.messages[-1][1]
        await bot.say("/practice")
        await bot.press(("steps",))
        assert bot.sessions[1].practice_index is None
        async def send(chat, text, buttons=()):
            assert buttons[0][0]["web_app"]["url"] == "https://pulse.example/tg"
            bot.telegram.messages.append((chat,text,buttons))
        bot.telegram.send = send
        await bot.say("/app")
        assert "подписки" in bot.telegram.messages[-1][1]
    scenario(run)


def test_telegram_free_form_trial_keeps_confirmation():
    async def run(bot):
        await bot.complete()
        state=bot.sessions[1]
        await bot.say("Примерить роль")
        assert state.trying
        await bot.say("Второй вариант")
        assert not state.played[state.selected]
        await bot.press(("choose",1))
        assert state.played[state.selected]==[1]
        await bot.say("Стоп")
        assert not state.trying
        await bot.say("Проведи пробное собеседование")
        assert state.practice_index == 0
        await bot.say("К плану")
        assert state.practice_index is None
    scenario(run)
