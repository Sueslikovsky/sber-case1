from datetime import date
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

import admission_catalog as directory
import events
import main
from catalogue import BY_ID

api = TestClient(main.app)
endpoint = "/api/v1/plan/admission"


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(main.app.state.coach, "local", "")
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(events, "today", lambda: date(2026, 12, 13))
    monkeypatch.delenv("PULSE_CABINET_POSTGRES", raising=False)
    monkeypatch.delenv("PULSE_EVENTS_PATH", raising=False)
    monkeypatch.setenv("PULSE_CABINET_DB", str(tmp_path / "admission.db"))


def plan(year="10 класс"):
    request = {
        "answers": [{"id": "interest", "text": "Мне интересно программировать на Python"},
                    {"id": "experience", "text": "Разработал калькулятор для школьного проекта"}],
        "education": {"year": year},
    }
    response = api.post("/api/v1/plan", json=request)
    assert response.status_code == 200, response.text
    snapshot = response.json()
    return {"plan": snapshot, "track_id": snapshot["tracks"][0]["id"]}


def test_source_and_link_integrity():
    rows = directory._directory()
    assert len(rows) == len({p["url"] for p in rows}) == len({p["id"] for p in rows}) >= 100
    assert len({p["city"] for p in rows}) >= 7
    assert len({p["university"] for p in rows}) >= 8
    assert sum(1 for p in rows if p["partner"]) >= 15
    allowed = {"hse.ru", "itmo.ru", "mipt.ru", "urfu.ru", "spbstu.ru", "spbu.ru", "innopolis.university",
               "mephi.ru", "student.sber.ru", "www.gosuslugi.ru"}
    for p in rows:
        assert p["level"] in {"Бакалавриат", "Специалитет"}
        assert set(p["groups"]).issubset({role.group for role in BY_ID.values()})
        assert all(p[k].strip() for k in ("title", "id", "university", "city"))
        for field in ("url", "admission", "source"):
            link = urlsplit(p[field])
            assert link.scheme == "https" and not link.username and not link.password
            assert any(link.hostname == domain or link.hostname.endswith("." + domain) for domain in allowed)


@pytest.mark.parametrize("role", BY_ID.values(), ids=lambda r: str(r.id))
def test_all_tracks_have_specific_programs(role):
    track = {"id": str(role.id), "school_area": role.title}
    choices = directory.programs_for(track)
    assert len(choices) >= 3
    assert len({p["city"] for p in choices[:3]}) >= 2
    for p in choices[:3]:
        assert directory.selected_program(track, p["id"]) == p
        assert p["reason"] and "groups" not in p
    assert not directory.programs_for({"id": track["id"]})
    assert directory.prepare_steps(track, "8 класс")[0] != directory.prepare_steps(track, "11 класс")[0]
    assert "программу" in directory.prepare_steps(track, "11 класс")[2]


def test_school_api_filters_and_verifies_selection():
    request = plan()
    response = api.post(endpoint, json=request)
    assert response.status_code == 200
    choices = response.json()
    assert choices["selected"] is None
    assert len(choices["preparation"]) == 3
    assert any(p["id"] == "urfu-se" and p["city"] == "Екатеринбург" for p in choices["programs"])
    chosen = choices["programs"][0]
    result = api.post(endpoint, json={**request, "program_id": chosen["id"]})
    assert result.status_code == 200 and result.json()["selected"] == chosen
    if event := choices["event"]:
        assert event["url"].startswith("https://")
        assert event["id"] == request["plan"]["tracks"][0]["event"]["id"]
    for invalid in ("hse-msk-law", "", "a" * 65, "https://example.com/"):
        assert api.post(endpoint, json={**request, "program_id": invalid}).status_code == 422
    assert api.post(endpoint, json={**request, "url": "https://example.com/"}).status_code == 422
    request["plan"]["tracks"][0]["school_area"] = "Новый профиль"
    assert api.post(endpoint, json=request).status_code == 409


def test_adult_and_past_events(monkeypatch):
    assert api.post(endpoint, json=plan("3")).status_code == 422
    request = plan()
    monkeypatch.setattr(events, "today", lambda: date(2090, 1, 1))
    assert api.post(endpoint, json=request).json()["event"] is None


def test_short_questions_retain_choice_but_allow_other_cities():
    request = plan()

    def ask(message, program_id=None, previous=""):
        history = [{"role": "assistant", "text": previous}] if previous else []
        res = api.post("/api/v1/plan/ask", json={**request, "message": message,
                                                 "program_id": program_id, "history": history})
        assert res.status_code == 200
        return res.json()

    first = ask("Куда поступить?")
    assert len(first["items"]) == 3
    assert "поступления" in first["answer"]
    assert ask("В какой вуз лучше поступить?")["items"] == first["items"]
    next_page = ask("Что ещё?", previous=first["answer"])
    assert next_page["items"] and not any(p in first["items"] for p in next_page["items"])
    chosen = ask("Куда поступить?", "urfu-se")
    assert [p["id"] for p in chosen["items"]] == ["urfu-se"]
    assert "УрФУ" in chosen["answer"]
    second = ask("Какие ещё варианты?", "urfu-se", chosen["answer"])
    assert second["items"] and not any(p["id"] == "urfu-se" for p in second["items"])
    city = ask("А в Петербурге?", "urfu-se", chosen["answer"])
    assert city["items"] and all("Санкт-Петербург" in p["reason"] for p in city["items"])
    assert not ask("Какие вузы есть в Казани?")["items"]
    assert not ask("А в Архангельске?", previous=first["answer"])["items"]
    assert not ask("Как поступить в колледж?")["items"]
    assert "условия" in ask("Какие ЕГЭ сдавать?", "urfu-se")["answer"].lower()
    assert directory.school_answer({"id": "14", "school_area": "Разработка"}, "10 класс",
                                   "покажи еще материалы", previous=first["answer"]) is None
