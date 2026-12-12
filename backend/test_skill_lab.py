from copy import deepcopy
import asyncio

from fastapi import FastAPI
import httpx
import pytest

from catalogue import BY_ID
from interview import Interview, Result, Suggestion
from routes import signed, sign
from skill_lab import router, exercises
import trajectory

app = FastAPI()
app.include_router(router)


def post(body, code=200):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            response = await client.post("/api/v1/skills/lab", json=body)
            assert response.status_code == code, response.text
            return response.json()
    return asyncio.run(run())


def fixture(role_id):
    role = BY_ID[role_id]
    hypothesis = Suggestion(id=str(role_id), title=role.title, why="...", next=role.step)
    plan = trajectory.build_plan(Interview(finish=True), Result(roles=[hypothesis]))
    return {"plan": signed({**plan, "version": 1}), "track_id": str(role_id)}


@pytest.mark.parametrize("role_id", BY_ID)
def test_all_roles(role_id):
    body = fixture(role_id)
    tasks = exercises(body["plan"]["tracks"][0])
    assert len({q for q, _, _, _ in tasks}) == 6
    assert all(q and yes != no and yes and no and note for q, yes, no, note in tasks)
    first = post(body)
    assert first["next"]["level"] == 1
    assert "right" not in first["next"]


def test_progress_scoring_and_confirmation():
    body = fixture(3)
    initial = deepcopy(body)
    data = post(body)
    answers = exercises(body["plan"]["tracks"][0])
    for i, (_, correct, _, _) in enumerate(answers):
        assert data["next"]["level"] == 1 + i // 2
        choice = data["next"]["options"].index(correct)
        if i in (0, 3):
            choice = 1-choice
        data = post({**body, "action": "answer", "answer": choice})
        last = data["review"][-1]
        assert last["choice"] == choice
        assert last["options"][last["right"]] == correct
        assert last["why"]
        body.update(selected=data["selected"], proof=data["proof"])
        assert post(body) == data
    assert data["result"]["score"] == 4 and data["next"] is None
    post({**body, "action": "answer", "answer": 1}, 422)
    result = post({**body, "action": "apply"})["plan"]
    assert result["signature"] == sign({k:v for k,v in result.items() if k != "signature"})
    assert result["version"] == 2
    track = result["tracks"][0]
    assert track["lab"]["score"] == 4 and track["lab"]["total"] == 6
    assert track["labReview"] == data["review"] and track["lab"]["advice"]
    assert track["steps"] == initial["plan"]["tracks"][0]["steps"]
    assert "lab" not in initial["plan"]["tracks"][0]
    post({**body, "plan": result}, 409)


def test_draft_is_bound_to_role_and_plan():
    body = fixture(1)
    post({**body, "action": "apply"}, 422)
    post({**body, "action": "answer", "answer": True}, 422)
    post({**body, "action": "answer", "answer": 2}, 422)
    first = post({**body, "action": "answer", "answer": 0})
    post({**body, "selected": [1], "proof": first["proof"]}, 409)
    post({**fixture(3), "selected": [0], "proof": first["proof"]}, 409)
    body["plan"]["tracks"][0]["lab"] = {"score": 6}
    post(body, 409)


def test_no_catalogue(monkeypatch):
    monkeypatch.setattr(trajectory, "CATALOG", {})
    body = fixture(3)
    for i in range(6):
        result = post({**body, "action":"answer", "answer":i%2})
        body.update(selected=result["selected"], proof=result["proof"])
    updated = post({**body, "action":"apply"})["plan"]["tracks"][0]
    assert updated["steps"] == []
    assert updated["lab"]["advice"] and "http" not in updated["lab"]["advice"]
