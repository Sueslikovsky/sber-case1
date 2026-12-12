"""Regression coverage for catalogue gaps, preferences, and the school path."""

from copy import deepcopy

import pytest

from interview import Answer, Education, Interview, interview, rank
import trajectory as t


def student(text, **kwargs):
    return Interview(answers=[Answer(id="interest", text=text)], finish=True, **kwargs)


@pytest.mark.parametrize("text,first,excluded", [
    ("Искать закономерности в данных", 3, {30}),
    ("Анализировать трудовые договоры и законы", 30, set()),
    ("Не хочу писать код, но люблю интервью с кандидатами", 8, {14}),
    ("Не люблю аналитику, хочу графический дизайн", 18, {2, 3, 4, 17, 35}),
    ("Важно договориться с клиентами", 1, {30}),
    ("Хочу проектировать права доступа к базам данных", 20, {30}),
    ("Работать в Linux", 6, {16}),
    ("Решил перейти в веб-разработку", 10, set()),
    ("Сейчас пишу на Python, хочу перейти в дизайн", 16, set()),
    ("Девушкам не стоит программировать. Хочу писать код на Java", 9, set()),
    ("Родители считают, что мужчины должны работать в продажах. Нравится Python", 14, {1, 23}),
    ("Нравится программировать на Swift для iOS", 28, {14}),
])
def test_intent_overlaps(text, first, excluded):
    req = student(text)
    ranked, _, _ = rank(req)
    assert ranked[0] == first
    assert excluded.isdisjoint(ranked)


def test_declined_role_is_omitted_from_alternatives():
    req = student("Хочу создавать графические макеты, не люблю программировать")
    assert not {6, 9, 10, 14, 27, 28}.intersection(int(x.id) for x in interview(req).roles)


def test_no_topic_from_contact_or_personal_attributes():
    req = student("Женщина, 19 лет, python@example.org")
    assert rank(req)[0] == []
    assert all("мало данных" in x.why for x in interview(req).roles)


def test_finance_and_related_concepts():
    assert rank(student("Сравниваю доходы, расходы и выручку"))[0][0] == 36
    assert t.search_catalog("Виртуальное окружение Python")[0]["id"] == "dev-205"
    assert t.search_catalog("Видео про стадии выгорания")[0]["id"] == "dev-459"
    assert t.search_catalog("Видео про стадии выгорания") == t.search_catalog("Видео про стадию выгорания")
    assert t.search_catalog("придуманный навык фываожэ") == []
    assert "Анализ данных" in t.search_catalog("Искать закономерности в данных")[0]["title"]


@pytest.mark.parametrize("year,subject,expected", [
    ("5 класс", "Информатика", "14"),
    ("9 класс", "Литература", "24"),
    ("10 класс", "Математика", "3"),
    ("11 класс", "Обществознание", "30"),
])
def test_school_interview_path(year, subject, expected):
    req = Interview(education=Education(year=year, area=subject))
    for name in ("goal", "interest", "experience", "behavior", "values"):
        q = interview(req).question
        assert q.id == name
        assert all(w not in q.text.lower() for w in ("стаж", "опыт работы", "трудоустро"))
        text = {"interest": subject, "experience": "Создать сайт на Python", "behavior": "Пока нет примера"}.get(name)
        req.answers.append(Answer(id=q.id, text=text or q.examples[0]))
    result = interview(req)
    assert result.question is None and result.roles[0].id == expected
    assert result.profile[2].label == "Идея проекта"
    assert "python" not in t._experience(req)[0]


def test_catalogue_search_checks_topic_kind_and_id():
    records = t.search_catalog("Покажи материалы по SQL и Excel", limit=3)
    assert len(records) == 3
    assert {word for word in ("SQL", "Excel") if any(word in r["title"] for r in records)} == {"SQL", "Excel"}
    assert all(t.catalog_item(r["id"]) == r for r in records)
    assert t.search_catalog("вакансия в отделе продаж") == []
    assert t.search_catalog("python", kind="Бесплатная стажировка") == []
    assert t.search_catalog("SQL", limit=0) == []
    video = t.search_catalog("видео про кредитную историю", limit=1)
    assert video and video[0]["kind"] == "Видео"
    assert video[0] not in t.search_catalog("кредитная история", exclude=[video[0]["id"]])


def test_full_corpus_reserve_only_when_primary_items_missing(monkeypatch):
    req = student("Хочу освоить Power Query в Excel")
    initial = next(track for track in tracks_for(req) if track["id"] == "2")
    excel = next(s for s in initial["steps"] if s["skill"] == "Excel")
    assert excel["match"] == "curated"
    for row in t.PRACTICE["excel"]["rows"]:
        monkeypatch.delitem(t.CATALOG, f"dev-{row}")
    after = next(track for track in tracks_for(req) if track["id"] == "2")
    reserve = next(s for s in after["steps"] if s["skill"] == "Excel")
    assert reserve["match"] == "search"
    assert reserve["id"] == "dev-91"
    assert t.catalog_item(reserve["id"]) == t.material_for_skill("Excel", "Power Query")
    assert all(task["skill"] == step["skill"] for task, step in zip(after["scene"], after["steps"]))


def tracks_for(req):
    return t.build_plan(req, interview(req))["tracks"]


def test_empty_catalogue_keeps_roles_and_non_catalogue_practice(monkeypatch):
    monkeypatch.setattr(t, "CATALOG", {})
    tracks = tracks_for(student("Анализ данных"))
    assert len(tracks) == 2
    for track in tracks:
        assert track["steps"] == [] and len(track["scene"]) == 3
        assert all(s["status"] == "Нет материала" and s["practice"] for s in track["skills"])
        assert all("url" not in s for s in track["skills"])
    assert t.search_catalog("Excel") == [] and t.material_for_skill("Excel") is None


def test_runtime_catalogue_and_invalid_link(monkeypatch):
    fresh = deepcopy(t.CATALOG["dev-91"])
    fresh.update(id="dev-922", url="/api/v1/catalog/dev-922")
    monkeypatch.setattr(t, "CATALOG", {fresh["id"]: fresh})
    assert t.material_for_skill("Excel") == fresh
    assert t.search_catalog("Power Query") == [fresh]
    fresh["url"] = "https://example.org"
    assert t.material_for_skill("Excel") is None
    assert t.search_catalog("Power Query") == []
    assert t.catalog_item("dev-922") is None
