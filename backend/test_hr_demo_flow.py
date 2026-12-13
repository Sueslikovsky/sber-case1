"""Use the complete ASGI middleware stack and a temporary, two-tenant SQLite store."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import cabinet_store
import main
from test_cabinet import ADMIN, BASE, journey


DEMO = "test-employer-for-local-sqlite-only"
HEADER = "X-Pulse-Demo-Student"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(cabinet_store, "HOME", tmp_path)
    (tmp_path / "hr-test.txt").write_text(DEMO, encoding="ascii")
    monkeypatch.setenv("PULSE_HR_TOKEN", ADMIN)
    monkeypatch.setenv("PULSE_CABINET_PARTNER", "demo-flow-test")
    monkeypatch.setenv("PULSE_CABINET_DB", str(tmp_path / "cabinet.sqlite"))
    monkeypatch.delenv("PULSE_CABINET_POSTGRES", raising=False)
    monkeypatch.delenv("PULSE_OPPORTUNITIES_PATH", raising=False)
    with TestClient(main.app) as client:
        yield client


def auth(token):
    return {"Authorization": "Bearer " + token}


def post(api, path, headers, body=None, status=200):
    response = api.post(BASE + path, headers=headers, json=body)
    assert response.status_code == status, response.text[:160]
    if status == 200:
        assert response.headers["Cache-Control"] == "no-store"
        return response.json()


def student_pass(api):
    result = post(api, "/hr/demo-student", auth(DEMO))
    assert set(result) == {"access"} and DEMO not in result["access"]
    return result["access"]


def test_demo_pass_issuance_and_boundaries(api, tmp_path, monkeypatch):
    post(api, "/hr/demo-student", {}, status=401)
    post(api, "/hr/demo-student", auth(ADMIN), status=403)
    post(api, "/hr/demo-student", auth("unknown"), status=403)
    access = student_pass(api)
    demo = {HEADER: access}
    post(api, "/hr/demo-student", {**auth(DEMO), **demo}, status=403)
    post(api, "/hr/search", {**auth(ADMIN), **demo}, {}, 403)
    post(api, "/hr/search", auth(access), {}, 403)

    consent = {"consent": True}
    assert post(api, "/create", demo, consent)["state"]["demo"] is True
    modified = access[:-1] + ("0" if access[-1] != "0" else "1")
    for bad in ("", "invalid", modified):
        post(api, "/create", {HEADER: bad}, consent, 403)
    post(api, "/create", [(HEADER, access), (HEADER, access)], consent, 403)
    with monkeypatch.context() as patch:
        patch.setenv("PULSE_CABINET_PARTNER", "different-campus")
        post(api, "/create", demo, consent, 403)
    with monkeypatch.context() as patch:
        expires = int(access.split(".")[0])
        patch.setattr(cabinet_store, "time", SimpleNamespace(time=lambda: expires))
        post(api, "/create", demo, consent, 403)
    (tmp_path / "hr-test.txt").write_text("replacement-employer-for-test", encoding="ascii")
    post(api, "/create", demo, consent, 403)


def test_share_checks_latest_map_and_keeps_employers_separate(api, journey):
    def candidates(key):
        return post(api, "/hr/search", auth(key), {"text": ""})["candidates"]

    demo = {HEADER: student_pass(api)}
    real = post(api, "/create", {}, {"consent": True})
    test = post(api, "/create", demo, {"consent": True})
    assert real["state"]["demo"] is False and test["state"]["demo"] is True
    real_auth = auth(real["token"])
    test_auth = {**auth(test["token"]), **demo}
    assert api.get(BASE + "/me", headers=auth(test["token"])).status_code == 401
    assert api.get(BASE + "/me", headers={**real_auth, **demo}).status_code == 401

    for headers in (real_auth, test_auth):
        post(api, "/versions", headers, {"version": 0, "journey": {**journey, "selected": None}})
        post(api, "/preferences", headers, {"version": 1, "share": True}, 409)
        saved = post(api, "/versions", headers, {"version": 1, "journey": journey})
        assert saved["version"] == 2 and saved["selected"] == journey["selected"]
        post(api, "/preferences", headers, {"version": 1, "share": True}, 409)
    assert candidates(ADMIN) == candidates(DEMO) == []

    post(api, "/preferences", real_auth, {"version": 2, "share": True})
    assert not candidates(DEMO)
    post(api, "/preferences", test_auth, {"version": 2, "share": True})
    for employer, owner in ((ADMIN, real), (DEMO, test)):
        [visible] = candidates(employer)
        assert visible["id"] == owner["state"]["id"] and visible["shared_at"]
        assert visible["role_id"] == journey["selected"]

    # Revocation must still work from a tab displaying an older version.
    post(api, "/preferences", test_auth, {"version": 1, "share": False})
    assert not candidates(DEMO)
    assert [p["id"] for p in candidates(ADMIN)] == [real["state"]["id"]]
    post(api, "/preferences", real_auth, {"version": 1, "share": False})
    assert not candidates(ADMIN)
