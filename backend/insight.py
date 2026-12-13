"""Small, reversible observations shared by onboarding, comparisons and coaching."""
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

import calibration
import trajectory
from interview import (LABELS, NO_DATA, Fact, is_school, normalize, clauses, AVOID,
                       delegated_copy, NO_EXPERIENCE)
from routes import Export, resolve, signed

router = APIRouter(prefix="/api/v1/plan", tags=["career"])

INTENT = re.compile(r"\b(?:хочу|планирую|интересу|нравит|мечтаю|освоить|хотелось|научиться|буду|хотел[аи]? бы|собираюсь)")
KNOWN = re.compile(r"\b(?:программировал|программирую|написал|писал|пишу|разработал|построил|строю|собрал|создал|работа[лю]|дела[лю]|проводил|умею|использовал|использую|настроил|реша[лю]|применя[лю]|владею|знаю|реализовал)")
DOUBT = re.compile(r"\b(?:не уверен|затрудняюсь|сложно (?:ответить|сказать)|трудно сказать|не помню)")
NEGATIVE = re.compile(r"\b(?:не (?:уме|зна|работ|проб|дела|изуч|польз|писа|пиш|владе|получ|использ|знаком|осво|разбира)|нет опыта|без опыта|опыта (?:пока )?нет|никогда|с нуля)")
GOALS = (("стажир", "Стажировка"), ("смен|перейти", "Смена направления"),
         ("работ", "Первая работа"), ("поступ", "Поступление"), ("проект", "Идея проекта"),
         ("професс|направлен", "Выбор направления"))
VALUES = (("наставн|обратн", "Поддержка наставника"), ("самостоят|тишин", "Самостоятельность"),
          ("гибк|совмещ", "Гибкий график"), ("практик", "Практика"),
          ("команд|вместе", "Совместная работа"), ("польз", "Польза для людей"))


# Ambiguous keywords can help retrieval, but by themselves they do not prove a skill.
_AMBIGUOUS = {
    "invest":{"проект"}, "ml":{"модел"}, "vision":{"компьютерн"},
    "lead":{"организ"}, "logic":{"провер","сравн"}, "critical":{"провер","сравн"},
    "risk":{"сценари"}, "feedback":{"обратн"}, "privacy":{"персональн"},
    "log":{"событи"}, "search":{"подбор"}, "hardware":{"электрон"},
    "team":{"вместе"}, "system":{"процесс"}, "report":{"вывод"},
}
_SPECIFIC = {
    "invest":r"оцен\w* (?:бизнес|проект)|инвестиц",
    "ml":r"модел\w* (?:машинн|предсказ|классиф|регресс)|обуч\w* модел",
    "feedback":r"обратн\w* связ", "hardware":r"электрон\w* (?:плат|схем)",
    "vision":r"компьютерн\w* зрени", "search":r"подбор\w* (?:персонал|людей|кандидат)",
    "privacy":r"персональн\w* данн", "logic":r"провер\w* (?:связ|логи)|сравн\w* (?:услови|вывод)",
}


def mentions(key, case, part):
    exceptions=_AMBIGUOUS.get(key,set())
    return (any(trajectory._has_term(part, normalize(token))
                for token in (case["name"], *case["terms"]) if token not in exceptions)
            or key in _SPECIFIC and bool(re.search(_SPECIFIC[key],part)))


def evidence_parts(answer, school):
    """Split mixed statements once, including «пока не умею» referring to the previous clause."""
    last = []
    for part in clauses(answer.text):
        if delegated_copy(part) or DOUBT.search(part):
            last = []
            continue
        keys = [k for k, case in trajectory.PRACTICE.items() if mentions(k,case,part)]
        keys.sort(key=lambda k: normalize(trajectory.PRACTICE[k]["name"]) not in part)
        if NEGATIVE.search(part) or NO_EXPERIENCE.search(part):
            if not keys and re.fullmatch(r"(?:(?:это|пока|я|но|еще) )*(?:не умею|не знаю|не пробовал[аи]?|нет опыта|опыта (?:пока )?нет|с нуля)", part):
                keys = last
            kind = "missing"
        elif AVOID.search(part):
            last = []
            continue
        elif INTENT.search(part) or (school and answer.id == "experience"):
            kind = "interest"
        elif answer.id in ("experience", "behavior") or KNOWN.search(part):
            kind = "example"
        else:
            kind = "interest"
        for key in keys:
            yield key, kind
        last = keys


def observations(req):
    result = []
    school = is_school(req)
    for answer in req.answers:
        tag = answer.id
        text = normalize(answer.text)
        if NO_DATA.fullmatch(text) or DOUBT.fullmatch(text):
            result.append(Fact(id=tag, label=LABELS.get(tag, "Ответ"), value="Пока нет данных", source="Уточним позже"))
            continue
        grouped = {"example": [], "interest": [], "missing": []}
        for key, kind in evidence_parts(answer, school):
            name = trajectory.PRACTICE[key]["name"]
            if name not in grouped[kind]:
                grouped[kind].append(name)
        # One short line per type. The original response stays in the student's own tab.
        if tag in ("goal", "values"):
            for pattern, value in GOALS if tag == "goal" else VALUES:
                if re.search(pattern, text) and not AVOID.search(text):
                    result.append(Fact(id=tag, label=LABELS[tag], value=value, source="Твой ответ"))
                    break
        for category, label, source in (
            ("interest", "Интерес", "Идея проекта" if school and tag == "experience" else "Твой ответ"),
            ("example", "Есть опыт", "С твоих слов"),
            ("missing", "С нуля", "Нужна практика")
        ):
            if grouped[category]:
                result.append(Fact(id=tag, label=label, value=", ".join(grouped[category][:3]), source=source))
        if not result or result[-1].id != tag:
            axes = calibration.collect(answer.text)
            labels = [v for k, v in calibration.LABELS.items() if k in axes]
            result.append(Fact(id=tag, label=LABELS.get(tag, "Ответ"),
                               value=", ".join(labels[:2]) or "Ответ записан", source="Твой ответ"))
    return result


LOCKED = {"Решено на практике", "Разобрать ошибку", "Нет материала"}


def chat_signal(track, text):
    """Offer one reversible clarification for an explicit statement about oneself."""
    from interview import Answer
    phrase = normalize(text)
    if "?" in text or re.search(r"\b(?:как|почему|объясни|посоветуй|нужен ли|можно ли|если бы|найди|расскажи)\b", phrase):
        return
    if not (NEGATIVE.search(phrase) or KNOWN.search(phrase) or INTENT.search(phrase)):
        return
    by_name = {s["name"]:s for s in track["skills"] if s["status"] not in LOCKED}
    found = {}
    for key, kind in evidence_parts(Answer(id="interest",text=text), False):
        name = trajectory.PRACTICE[key]["name"]
        if name in by_name and (kind!="interest" or name not in found):
            found[name]=kind
    if not found:
        return
    name = next((s for s in found if s.casefold() in phrase), next(iter(found)))
    level, label = {
        "interest":("unknown","Интерес есть, опыт пока неясен"),
        "missing":("beginner","Хочешь начать с основ"),
        "example":("example","Есть опыт с твоих слов"),
    }[found[name]]
    if by_name[name].get("selfReport") != level and not (found[name]=="interest" and by_name[name]["status"]=="Есть пример"):
        return {"skill":name,"level":level,"label":label}


class Clarify(Export):
    skill: str = Field(min_length=1, max_length=120)
    level: Literal["example", "beginner", "unknown", "focus"]


@router.post("/clarify")
def clarify(data: Clarify, request: Request):
    """Return a preview. The current snapshot is not replaced until explicit acceptance."""
    from mentor import pace
    plan, current, _ = resolve(request, data)
    skill = next((s for s in current["skills"] if s["name"] == data.skill), None)
    if not skill:
        raise HTTPException(422, "Этого навыка нет в направлении.")
    if data.level == "focus" and not any(s["skill"] == data.skill and s["id"] not in data.done for s in current["steps"]):
        raise HTTPException(409, "Для этой темы нет незавершённых шагов.")
    label, note = {
        "example": ("Есть пример", "Опыт отмечен тобой. Уровень пока не проверен."),
        "beginner": ("Развить", "Ты хочешь начать с основ."),
        "unknown": ("Проверить", "Ты пока не знаешь свой уровень. Можно попробовать задачу."),
        "focus": ("", "Выбран приоритет для практики."),
    }[data.level]
    if data.level != "focus":
        if skill["status"] in LOCKED:
            raise HTTPException(409, "Эту тему уже проверили на практике или нет материала.")
        changed = False
        for track in plan["tracks"]:
            for item in track["skills"]:
                if item["name"] != data.skill or item["status"] in LOCKED:
                    continue
                source = item["evidence"].partition("Должностные.docx")[1:]
                item.update(status=label, evidence=(note + " " + "".join(source)).strip(), selfReport=data.level)
                changed = True
        if not changed:
            raise HTTPException(409, "Эту тему уже проверили на практике или нет материала.")
    before = [s["id"] for s in current["steps"]]
    if data.level != "unknown":
        todo = [s for s in current["steps"] if s["id"] not in data.done]
        todo.sort(key=lambda s: (s["skill"] == data.skill) == (data.level == "example"))
        pending = iter(todo)
        current["steps"] = [s if s["id"] in data.done else next(pending) for s in current["steps"]]
        if current.get("hours") and not current.get("paused"):
            pace(current, data.done, current["hours"], restart=False)
    first = next((s for s in current["steps"] if s["id"] not in data.done), None)
    reason = note + (" Следующий шаг — «" + first["title"] + "»." if first and
                     before != [s["id"] for s in current["steps"]] else " Порядок шагов останется прежним.")
    plan["version"] = plan.get("version", 1) + 1
    return {"plan": signed(plan), "reason": reason, "track_id": current["id"]}
