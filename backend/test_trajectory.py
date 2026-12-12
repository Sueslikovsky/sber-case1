"""Run from backend with python -m pytest -q test_trajectory.py."""

import json

import pytest

import trajectory as t
from catalogue import BY_ID
from interview import Answer, Interview, Result, Suggestion, TestResults as Scores, interview


def student(experience="", interest="", **kwargs):
    answers = [Answer(id=key, text=value) for key, value in
               (("interest", interest), ("experience", experience)) if value]
    return Interview(answers=answers, finish=True, **kwargs)


def one_track(req, role_id=3):
    role = BY_ID[role_id]
    result = Result(roles=[Suggestion(id=str(role_id), title=role.title, why="...", next=role.step)])
    return t.build_plan(req, result)["tracks"][0]


def test_catalogue_records_and_skill_sources():
    assert len(t.CATALOG) == 618
    assert {str(i) for i in BY_ID} == set(t.ROLES) == set(t.MATCHES)
    assert t.catalog_item("dev-3") is None
    assert t.catalog_item("https://example.org") is None
    for row in range(4, 622):
        key = f"dev-{row}"
        item = t.catalog_item(key)
        assert item["id"] == key and item["title"] and item["description"]
        assert item["kind"] in {"Статья", "Видео", "Аудио"}
        assert item["source"] == f"Контент_раздел_Развитие.xlsx · Лист1 · строка {row}"
        assert item["url"] == "/api/v1/catalog/" + key
    for role_id, skills in t.MATCHES.items():
        alternate = t.ALTERNATES.get(role_id, (None, {}))[1]
        for key, quote in {**skills, **alternate}.items():
            assert any(quote in t.ROLES[role_id][s] for s in ("Hard", "Soft"))
            assert all(f"dev-{n}" in t.CATALOG for n in t.PRACTICE[key]["rows"])


@pytest.mark.parametrize("role_id", BY_ID)
def test_all_role_paths(role_id):
    req = student("Сводные таблицы в Excel и SQL", "Интерфейсы")
    track = one_track(req, role_id)
    assert len(track["steps"]) == len(track["scene"]) == len(track["skills"]) == 3
    assert len({s["id"] for s in track["steps"]}) == 3
    for skill, step, task in zip(track["skills"], track["steps"], track["scene"]):
        assert f"№{role_id} " in skill["evidence"]
        assert skill["name"] == step["skill"]
        original = t.catalog_item(step["id"])
        for attr in ("id", "kind", "url", "title"):
            assert step[attr] == original[attr]
        lesson = next(x for x in t.PRACTICE.values() if x["name"] == skill["name"])
        assert task["prompt"].endswith(lesson["prompt"])
        assert int(step["id"].split("-")[1]) in lesson["rows"]
        assert len(task["choices"]) == len({c["text"] for c in task["choices"]}) == 3
        assert all(c["feedback"] for c in task["choices"])


def test_personalisation_intentions_and_denials_are_not_evidence():
    track = one_track(student("Хочу научиться SQL", "Интересна аналитика"))
    assert not any(s["status"] == "Есть пример" for s in track["skills"])
    req = student("Не знаю SQL, но строю графики в Tableau", tests=Scores(logic=7, numeric=10))
    track = one_track(req)
    assert track["skills"][0]["status"] == "Развить"
    assert track["skills"][0]["name"] == "SQL"
    assert track["skills"][-1]["status"] == "Есть пример"
    assert track["steps"][-1]["id"] == "dev-223"
    track = one_track(student("Excel", tests=Scores(logic=0, numeric=9)))
    assert "0/10" in track["skills"][0]["evidence"]
    assert "9/12" in track["skills"][1]["evidence"]
    assert track["skills"][-1]["name"] == "Excel"


def test_retrieval_changes_with_context():
    ids = []
    for interest in ("Tableau", "matplotlib"):
        track = one_track(student(interest=interest))
        ids.append(next(step["id"] for step in track["steps"] if step["skill"] == "Визуализация данных"))
    assert ids == ["dev-223", "dev-228"]


def test_test_scores_affect_practice_order_but_never_certify_skill():
    a = one_track(student(tests=Scores(logic=9, numeric=4)))
    b = one_track(student(tests=Scores(logic=3, numeric=11)))
    assert a["steps"][0]["skill"] == "Визуализация данных"
    assert b["steps"][0]["skill"] == "SQL"
    assert all(skill["status"] == "Проверить" for skill in a["skills"] + b["skills"])


def test_context_never_exhausts_a_later_step():
    for role_id, skills in t.MATCHES.items():
        for key in skills:
            for row in t.PRACTICE[key]["rows"]:
                title = t.CATALOG[f"dev-{row}"]["title"]
                track = one_track(student(title), int(role_id))
                assert len(track["steps"]) == 3
                assert track["scene"][0]["prompt"].startswith(t.SCENES[role_id])


def test_interview_contract_and_no_raw_answers():
    req = student("SQL private@example.org", "Аналитика")
    plan = t.build_plan(req, interview(req))
    assert len(plan["tracks"]) == 2 and plan["event"] is None
    assert "private" not in json.dumps(plan)
    assert t.build_plan(req, Result()) == {"tracks": [], "event": None}


def test_missing_record_is_explicit(monkeypatch):
    for n in t.PRACTICE["sql"]["rows"]:
        monkeypatch.delitem(t.CATALOG, f"dev-{n}")
    track = one_track(student())
    assert track["skills"][0]["status"] == "Нет материала"
    assert all(step["skill"] != "SQL" for step in track["steps"])
    assert len(track["steps"]) == 2 and len(track["scene"]) == 3
