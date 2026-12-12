"""Document confirmation belongs only to a concrete, current booking."""
import asyncio
from datetime import date
import json
from pathlib import Path

import httpx
import pytest

import events
import main

BASE = "/api/v1/cabinet"
FEED = Path(__file__).with_name("events-document-demo.json")
DAY = date(2026, 12, 12)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    path = tmp_path / "demo.json"
    path.write_bytes(FEED.read_bytes())
    monkeypatch.setenv("PULSE_EVENTS_PATH", str(path))
    monkeypatch.setenv("PULSE_CABINET_DB", str(tmp_path / "test.sqlite"))
    monkeypatch.delenv("PULSE_CABINET_POSTGRES", raising=False)
    monkeypatch.delenv("PULSE_OPPORTUNITIES_PATH", raising=False)
    monkeypatch.setattr(events, "today", lambda: DAY)
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(main.app.state.coach, "local", "")
    return path


def call(path, payload=None, token=None, code=200):
    async def perform():
        async with httpx.AsyncClient(base_url="http://testserver", transport=httpx.ASGITransport(app=main.app)) as client:
            return await client.request("POST" if payload is not None else "GET", "/api/v1" + path,
                headers={"Authorization": "Bearer " + token} if token else {}, json=payload)
    response = asyncio.run(perform())
    assert response.status_code == code, response.text[:240]
    assert "private-value" not in response.text
    return response.json()


def student(role):
    # No document field at interview, plan creation or cabinet creation.
    data = {"answers": [{"id":"interest", "text":"Анализировать данные"}], "finish": True}
    assert call("/interview", data)["roles"][0]["id"] == "3"
    plan = call("/plan", data)
    entry = call("/cabinet/create", {"consent":True})
    token = entry["token"]
    assert entry["state"]["event"] is None
    journey = {"plan": plan, "selected": role, "done": {}, "played": {}}
    state = call("/cabinet/versions", {"version": 0, "journey":journey}, token)
    return token, state["event"]


def test_on_site_confirmation_then_ticket_cancel_and_rejoin():
    token, event = student("2")
    assert event["id"] == "demo-visit" and event["document_required"] is True
    assert event["document_label"] == "Студенческий билет (демо)"
    action = {"action":"join", "id": event["id"]}
    for params in ({}, {"document_confirmed":False}):
        message = call("/cabinet/events", {**action, **params}, token, 422)
        assert "возьмёшь документ" in message["detail"]
    assert not call("/cabinet/me", token=token)["events"]
    success = call("/cabinet/events", {**action,"document_confirmed":True}, token)
    record = success["state"]["events"][0]
    assert record["status"] == "joined" and not any("document" in key for key in record)
    assert call("/cabinet/events", {**action, "action":"ticket"}, token)["ticket"]["code"]
    assert call("/cabinet/events", {**action, "action":"cancel"}, token)["state"]["events"][0]["status"] == "cancelled"
    call("/cabinet/events", action, token, 422)


@pytest.mark.parametrize("extra", [
    {"document_confirmed":1}, {"document_confirmed":"true"}, {"document_confirmed":None},
    {"document_confirmed":True,"passport":"private-value"}, {"document_required":False},
    {"document_confirmed":True,"scan":"private-value"}, {"document_number":"private-value"},
])
def test_no_extra_documents_or_client_override(extra):
    token, event = student("2")
    call("/cabinet/events", {"action":"join","id":event["id"],**extra}, token, 422)
    assert not call("/cabinet/me", token=token)["events"]


def test_online_without_document():
    token, event = student("3")
    assert event["id"] == "demo-online" and event["document_required"] is False
    assert "document_label" not in event
    request = {"action":"join", "id":event["id"]}
    call("/cabinet/events", {**request,"document_confirmed":True}, token, 422)
    call("/cabinet/events", {**request,"id":"demo-visit","document_confirmed":True}, token, 409)
    joined = call("/cabinet/events", request, token)
    assert joined["state"]["events"][0]["status"] == "joined"
    call("/cabinet/events", {**request,"action":"ticket","document_confirmed":True}, token, 422)
    call("/cabinet/events", {**request,"action":"cancel","document_confirmed":True}, token, 422)


@pytest.mark.parametrize("change", ["new_requirement","removed","label","duplicate"])
def test_changed_schedule_needs_refresh(isolated, change):
    token, event = student("3" if change == "new_requirement" else "2")
    rows = json.loads(isolated.read_text(encoding="utf-8"))
    if change == "new_requirement":
        rows[1]["document_required"] = True
    elif change == "removed":
        rows.pop(0)
    elif change == "label":
        rows[0]["document_label"] = "Приглашение"
    else:
        rows.append(rows[0].copy())
    isolated.write_text(json.dumps(rows),encoding="utf-8")
    call("/cabinet/events",{"action":"join","id":event["id"],"document_confirmed":event["document_required"]},token,409)
    assert not call("/cabinet/me",token=token)["events"]


def test_feed_strict_types_and_label(isolated):
    event = json.loads(isolated.read_text(encoding="utf-8"))[0]
    for fields in ({"document_required":"true"}, {"document_label": "скан паспорта"}, {"document_label":"введи номер"}, {"document_label":"Документ 1234"}):
        isolated.write_text(json.dumps([{**event,**fields}]),encoding="utf-8")
        assert events.schedule() == []
    isolated.write_text(json.dumps([{**event,"document_required":False,"document_number":"private-value"}]),encoding="utf-8")
    offer = events.nearest()
    assert "document_label" not in offer and "private-value" not in str(offer)


def test_regular_schedule_does_not_invent_requirements(monkeypatch):
    monkeypatch.delenv("PULSE_EVENTS_PATH", raising=False)
    schedule = events.schedule()
    assert schedule and not any(e["document_required"] for e in schedule)
