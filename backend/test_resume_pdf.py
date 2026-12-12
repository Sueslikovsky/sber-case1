import asyncio
from io import BytesIO

import httpx
import pytest
from pypdf import PdfReader

import main
import trajectory

PATH = "/api/v1/exports/resume.pdf"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(main.app.state.coach, "local", "")

    class Client:
        def post(self, path, **kwargs):
            async def submit():
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                             base_url="http://testserver") as api:
                    return await api.post(path, **kwargs)
            return asyncio.run(submit())

    return Client()


def request_data(api):
    result = api.post("/api/v1/plan", json={"education": {"area": "Тестоград"},
                                            "answers": [{"id": "interest", "text": "SQL и аналитика данных"},
                                                        {"id": "experience", "text": "Тестович +79990001122 private@example.net"}]})
    assert result.status_code == 200
    plan = result.json()
    return {"plan": plan, "track_id": plan["tracks"][1]["id"]}


def extract(response):
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert "pulse-resume.pdf" in response.headers["content-disposition"]
    doc = PdfReader(BytesIO(response.content))
    assert len(doc.pages) == 1
    page = doc.pages[0]
    assert "/Annots" not in page
    text = page.extract_text()
    for private in ("Тестоград", "Тестович", "9990001122", "private@example.net"):
        assert private not in text and private not in str(doc.metadata)
    return " ".join(text.split())


def test_resume_distinguishes_self_report_quiz_and_requirements(client):
    payload = request_data(client)
    track = payload["plan"]["tracks"][1]
    normal = extract(client.post(PATH, json=payload))
    assert track["title"] in normal and "Ответов по этой роли пока нет" in normal
    assert "Уровень навыков требует проверки" in normal
    assert "Выполнено" not in normal
    answers = [next(i for i, c in enumerate(scene["choices"]) if c["correct"] == (j == 0))
               for j, scene in enumerate(track["scene"])]
    payload.update(played=answers, done=[track["steps"][0]["id"]])
    text = extract(client.post(PATH, json=payload))
    assert "Верных решений — 1" in text
    assert text.count("Разобрать ошибку") == 2 and text.count("Выполнено") == 1
    assert "не подтверждает опыт работы" in text
    adopted = client.post("/api/v1/plan/adjust", json=payload).json()["proposal"]
    updated = extract(client.post(PATH, json={"plan": adopted["plan"], "track_id": track["id"]}))
    assert "Верных решений — 1" in updated


def test_resume_rejects_bad_answers_signature_and_unapproved_fields(client):
    payload = request_data(client)
    for extra in ({"played": [-1]}, {"played": [3]}, {"played": [True]}, {"played": [0] * 4},
                  {"played": ["1"]}, {"email": "private@example.net"}, {"done": ["outside"]}):
        assert client.post(PATH, json={**payload, **extra}).status_code == 422
    payload["plan"]["tracks"][1]["title"] = "Другая роль"
    assert client.post(PATH, json=payload).status_code == 409


def test_resume_empty_catalog(client, monkeypatch):
    monkeypatch.setattr(trajectory, "CATALOG", {})
    payload = request_data(client)
    assert "Подходящих материалов в каталоге пока нет" in extract(client.post(PATH, json=payload))
    assert client.post(PATH, json={**payload, "played": [2]}).status_code == 200
    assert client.post(PATH, json={**payload, "played": [3]}).status_code == 422
