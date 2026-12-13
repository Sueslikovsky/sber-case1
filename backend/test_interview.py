import asyncio

import httpx
import pytest

import gigachat
import main
from catalogue import BY_ID
from interview import Answer, Interview, interview


def conversation(**answers):
    return Interview(answers=[Answer(id=k, text=v) for k, v in answers.items()])


def request(method, url, **kwargs):
    async def call():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)
    return asyncio.run(call())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(main.provider, "credentials", "")


@pytest.mark.parametrize("path", ["/.env","/.env.example","/%2eenv","/backend/.runtime/hr.key","/backend/.runtime/hr-test.txt"])
def test_hidden_paths_are_not_spa_routes(path):
    assert request("GET",path).status_code==404


def test_unavailable_database_is_not_healthy(monkeypatch):
    def broken(dsn):
        raise OSError("private DB connection details")
    monkeypatch.setenv("PULSE_CABINET_POSTGRES", "test")
    monkeypatch.setattr(main, "_postgres", broken)
    response=request("GET","/api/health")
    assert response.status_code==503
    assert response.json()=={"status":"unavailable","database":"postgres"}


def test_routes_and_answers():
    assert request("GET", "/api/health").json()["mode"] == "local"
    payload = {"education": {"area": "Экономика", "year": "3"}, "answers": [],
               "tests": {"logic": 8, "numeric": 9}}
    for _ in range(7):
        response = request("POST", "/api/interview", json=payload)
        assert response.status_code == 200
        data = response.json()
        q = data["question"]
        if q is None:
            break
        if q["id"] == "experience":
            assert "Тесты" in q["text"]
        payload["answers"].append(dict(id=q["id"], text=q["examples"][0], question=q["text"]))
    assert len(payload["answers"]) == 4
    assert [a["id"] for a in data["profile"]] == [a["id"] for a in payload["answers"]]
    assert len(data["roles"]) == 2
    assert data["roles"][0]["id"] == "3"
    payload["answers"][1]["text"] = "Хочу рисовать иллюстрации и баннеры"
    payload["finish"] = True
    assert request("POST", "/api/interview", json=payload).json()["roles"][0]["id"] == "18"


def test_validation_and_redaction():
    for payload in [
        {"email": "private@example.org"}, {"education": {"passport": "private"}},
        {"tests": {"logic": 11}}, {"answers": [{"id": "goal", "text": " "}]},
        {"answers": [{"id": "goal", "text": "private"}] * 2},
    ]:
        r = request("POST", "/api/interview", json=payload)
        assert r.status_code == 422 and "private" not in r.text
    r = conversation(goal="name@example.org и +7 900 111 22 33")
    r.finish = True
    value = interview(r).profile[0].value
    assert "900" not in value and "name@" not in value


def test_spa(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DIST", tmp_path.resolve())
    assert request("GET", "/").status_code == 503
    (tmp_path / "index.html").write_text("spa", encoding="utf-8")
    assert request("GET", "/").text == request("GET", "/review").text == "spa"
    for path in ["/api/not-found", "/missing.js", "/%2E%2E/test.txt"]:
        assert request("GET", path).status_code == 404


@pytest.mark.parametrize("text,expected", [
    ("Делать интерфейсы в Figma", 16), ("Искать причины в цифрах", 3),
    ("Проводить интервью", 17), ("Разработка на JavaScript", 10),
    ("Графический дизайн", 18), ("Управлять проектами", 7),
    ("Анализировать рынок", 11), ("Программировать на Python", 14),
    ("Найти ошибку", 15), ("Робототехника", 33), ("Практика юриста", 30),
])
def test_role(text, expected):
    r = conversation(goal="Ищу стажировку", interest=text)
    r.finish = True
    result = interview(r)
    assert result.roles[0].id == str(expected)
    assert len(set(s.id for s in result.roles)) == 2
    assert all(BY_ID[int(s.id)].title == s.title for s in result.roles)


def test_low_evidence_and_exclusions():
    r = conversation(goal="Не знаю", interest="Пока не знаю")
    assert interview(r).question.id == "trial"
    r.finish = True
    assert all("мало данных" in x.why for x in interview(r).roles)
    r = conversation(goal="Мне не нравится аналитика", interest="Дизайн")
    r.finish = True
    assert all("аналитик" not in x.title.lower() for x in interview(r).roles)


def test_explanations_link_only_to_curated_answers():
    r = conversation(goal="Подходит ли мне аналитика", interest="Изучить цифры",
                     experience="Сводные таблицы в Excel")
    r.finish = True
    data, reports = interview(r).roles
    assert "Изучить цифры" in data.why
    assert "Сводные таблицы в Excel" in reports.why
    r.answers[1].text = "В сессии с private@example.org я выясняю причины в цифрах"
    assert "интересам" in interview(r).roles[0].why
    assert "private" not in interview(r).roles[0].why


def test_incidental_keywords_arent_a_profession():
    r = conversation(goal="Сложный вопрос", interest="Не знаю",
                     behavior="Проверять результат", values="Видеть пользу для людей")
    r.finish = True
    assert all("мало данных" in x.why for x in interview(r).roles)
    r = conversation(goal="Подходит ли мне IT", interest="Пишу код на FastAPI")
    r.finish = True
    assert [x.id for x in interview(r).roles] == ["14", "10"]


def test_contradiction_and_resume():
    req = conversation(goal="Не люблю программировать", interest="Но мне нравится Python")
    assert interview(req).question.id == "clarify"
    req.answers.append(Answer(id="clarify", text="Только автоматизация отчётов"))
    assert interview(req).question.id == "experience"
    req = conversation(goal="Ищу работу с людьми", interest="Хочу работать в тишине")
    assert interview(req).question.id == "clarify"


def test_provider_without_raw_data_and_rejects_bad_output(monkeypatch):
    calls = []

    def handle(req):
        calls.append(req)
        if str(req.url) == gigachat.OAUTH:
            return httpx.Response(200, json={"access_token": "test-token", "expires_at": 9999999999999})
        assert str(req.url) == gigachat.CHAT
        assert req.headers["Authorization"] == "Bearer test-token"
        assert b"private" not in req.content
        text = "Что тебя привлекает в аналитике?" if len(calls) == 2 else "Пришли паспорт?"
        return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}]})

    original = httpx.AsyncClient
    monkeypatch.setattr(gigachat.httpx, "AsyncClient",
                        lambda **opts: original(**opts, transport=httpx.MockTransport(handle)))
    client = gigachat.GigaChat()
    client.credentials = "fake"
    req = conversation(goal="private@example.org private Аналитика")
    q = interview(req).question
    assert asyncio.run(client.rewrite(req, q)) == "Что тебя привлекает в аналитике?"
    assert asyncio.run(client.rewrite(req, q)) is None
    assert len(calls) == 3
