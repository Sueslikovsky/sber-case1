"""Evidence behind the five profile axes. This is a signal strength, never a hiring score.

Only finite categories, topic identifiers and test results enter a signed plan.
A change never needs the original interview text or causes a background LLM call.
"""
from __future__ import annotations

import re
from collections import defaultdict

from fastapi import HTTPException

from catalogue import BY_ID
from interview import (
    Answer, Interview, NO_EXPERIENCE, delegated_copy, input_error, is_school,
    normalize, positive_clauses, rank, clauses, AVOID, suggest, HEALTH, PRIVACY,
)

LABELS = {
    "logic":"Аналитика", "communication":"Общение", "code":"Технологии",
    "product":"Творчество", "system":"Системность",
}
PATTERNS = {
    "logic":r"математ|данн|сравн|измер|цифр(?!ов)|график|диаграм|аналит|статист|таблиц|расч[её]т|задачки|закономер|логик|excel|sql",
    "communication":r"общ[ае]|переговор|презентац|люд(?!б)|объясн|подписчик|интервью|команд|опрос|выступ|собесед|помог|диалог",
    "code":r"технолог|программи|писать код|кодить|пишу код|робот|сайт|информатик|приложени|python|java|swift|react|kotlin|скрипт|разработ|sql|typescript|android|linux|devops",
    "product":r"дизайн|сочин|рисов|цвет|макет|прототип|придум|реклам|творче|продукт|иллюстрац|истори[ию]|стать[июя]|контент|пост[ыо]|текст|интерфейс|редактор|блог|баннер|figma",
    "system":r"структур|процесс|организ|распредел|прав[оа]|закон(?!омерн)|ошибк|проверя|планир|детал|безопас|договор|стандарт|тестир|требован|систем|регламент|чек-лист",
}
AXIS_FOR_GROUP = {"data":"logic","finance":"logic","content":"product","design":"product",
                  "service":"communication","people":"communication","robot":"code","dev":"code",
                  "security":"system","qa":"system","systems":"system","law":"system"}
AXIS_FOR_SKILL={
    axis:key.split() for axis,key in {
        "logic":"excel sql viz stats market finance invest credit risk ml logic critical",
        "communication":"clients mail sales present lead team search hr empathy feedback argument",
        "code":"python etl spark git ci java api js web db mobile hardware vision debug performance",
        "product":"ux research prototype design copy smm marketing",
    }.items()
}
SKILL_AXIS={key:axis for axis,keys in AXIS_FOR_SKILL.items() for key in keys}
DESCRIPTIONS={
    "logic":"сравнивать числа и делать выводы",
    "communication":"объяснять идеи и понимать людей",
    "code":"создавать цифровые инструменты",
    "product":"придумывать и оформлять идеи",
    "system":"организовывать работу и проверять детали",
}
DEFAULTS={"logic":3,"communication":17,"code":14,"product":16,"system":35}
SIGNAL_TYPES = {"goal":("Цель",26),"interest":("Твой ответ",44),"trial":("Твой выбор",32),
                "clarify":("Уточнение",50),"experience":("Пример",34),
                "behavior":("Пример",26),"values":("Ценности",17),"subject":("Профиль",25)}


def collect(text):
    seen=set()
    for part in positive_clauses(text):
        if NO_EXPERIENCE.search(part) or delegated_copy(part):
            continue
        for key,pattern in PATTERNS.items():
            if re.search(r"\b(?:"+pattern+r")",part):
                seen.add(key)
    return seen


def make_profile(req):
    points={key:[] for key in LABELS}
    ranked,blocked,_=rank(req)
    for tag,text in [("subject",req.education.area),*((a.id,a.text) for a in req.answers)]:
        source,weight=SIGNAL_TYPES.get(tag,("Твой ответ",22))
        if is_school(req) and tag=="experience":
            source,weight="Идея проекта",24
        for key in collect(text):
            points[key].append((source,weight))
    if req.tests:
        scores=[v/scale for v,scale in ((req.tests.logic,10),(req.tests.numeric,12)) if v is not None]
        if scores:
            points["logic"].append(("Тест способностей",round(27*sum(scores)/len(scores))))
    axes=[]
    for key,label in LABELS.items():
        evidence=points[key]
        source=" · ".join(dict.fromkeys(source for source,_ in evidence))
        note="Пока нет примера. Попробуй "+DESCRIPTIONS[key]+"."
        if evidence:
            note="В ответах есть интерес к задаче — "+DESCRIPTIONS[key]+"."
            if "Тест способностей" in source:
                note=("Есть и пример в ответах. " if len(evidence)>1 else "")+"Тест помогает выбрать сложность. Нужна проба на практике."
            elif all(s=="Профиль" for s,_ in evidence):
                note="В профиле есть связанная тема. Проверь, нравится ли "+DESCRIPTIONS[key]+"."
        if not evidence and ranked and AXIS_FOR_GROUP[BY_ID[ranked[0]].group]==key:
            note="Предположение по направлению «"+BY_ID[ranked[0]].title+"». Проверь на практике."
            source="Гипотеза"
            evidence=[(source,18)]
        axes.append({"id":key,"label":label,"source":source or "Нет данных",
                     "evidence":note,"value":min(92,sum(n for _,n in evidence))})
    return {"axes":axes,"minor":bool(req.minor),
            "excludedRoles":[str(i) for i in sorted(blocked)],"dismissed":[]}


def refresh_signals(portrait):
    portrait["signals"] = [DESCRIPTIONS[x["id"]].capitalize() for x in
                           sorted(portrait["axes"],key=lambda a:-a["value"]) if x["value"]>0][:3]


def revise(portrait, current, previous, correction, dismiss, confirm=None):
    """Update profile first, then return a ranked shortlist and a plain-language reason."""
    if confirm and (dismiss or correction or confirm not in LABELS):
        raise HTTPException(422,"Отправь одно изменение профиля за раз.")
    text=normalize(correction or "")
    if text:
        if HEALTH.search(text) or PRIVACY.search(text):
            raise HTTPException(422,"Убери личные сведения. Опиши только задачу или интерес.")
        if message:=input_error(text):
            raise HTTPException(422,message)
    req=Interview(answers=[Answer(id="clarify",text=text)] if text else [],
                  education={"year":portrait.get("grade") or ""},tests=portrait.get("tests") or None,
                  minor=portrait.get("minor",False),finish=True)
    ranked,excluded,evidence=rank(req)
    if not portrait.get("axes"):
        portrait.update(make_profile(req))
    if "axisBase" in portrait:
        portrait["axes"]=portrait.pop("axisBase")
    active={a["id"]:a for a in portrait["axes"]}
    ignored=set(portrait.get("dismissed",[]))
    rejected=set(int(n) for n in portrait.get("excludedRoles",[]))
    rejected.update(excluded)
    positive=collect(text)
    negative=set()
    for part in clauses(text):
        if AVOID.search(part):
            negative.update(i for i,pattern in PATTERNS.items() if re.search(r"\b(?:"+pattern+r")",part))
    # A specific role can be wrong while related occupations remain relevant.
    # For example, another person may write the copy for a joint design project.
    if excluded and not negative:
        for i in excluded:
            axis=AXIS_FOR_GROUP[BY_ID[i].group]
            row=active[axis]
            if axis not in positive:
                row.update(value=max(0,row["value"]-26),source="Твоя правка",
                           evidence="Снизили вес предположения о роли «"+BY_ID[i].title+"».")
    if ranked:
        positive.add(AXIS_FOR_GROUP[BY_ID[ranked[0]].group])
    rejected.difference_update(ranked)
    if dismiss:
        negative.add(dismiss)
        positive.discard(dismiss)
    if confirm:
        # A declaration of interest, never a successful exercise or verified skill.
        positive={confirm}
        ranked=[]
    if not (positive or negative or excluded):
        raise HTTPException(422,"Уточни занятие, например «Хочу рисовать интерфейсы» или «Не люблю писать код».")
    for key in negative-positive:
        ignored.add(key)
        active[key].update(value=0,source="Твоя правка",evidence="Эту тему исключили из предпочтений. Её можно добавить снова.")
    for key in positive:
        ignored.discard(key)
        active[key].update(value=max(active[key]["value"],65),source="Твоя правка",
                           evidence="В уточнении выбрана задача — "+DESCRIPTIONS[key]+".")
        if key==confirm:
            active[key].update(source="Твой выбор",evidence="Тебе интересны задачи, где нужно "+DESCRIPTIONS[key]+".")
    portrait["dismissed"]=sorted(ignored)
    portrait["excludedRoles"]=[str(i) for i in sorted(rejected)]
    refresh_signals(portrait)
    # A dismissal must survive further edits, without ruling out every profession.
    from methodology import archived
    unavailable = rejected | archived() | {i for i,role in BY_ID.items() if AXIS_FOR_GROUP[role.group] in ignored}
    if len(set(BY_ID)-unavailable)<2:
        raise HTTPException(422,"Осталось мало оснований для подбора. Добавь занятие, которое нравится.")
    if confirm:
        # Keep a matching role and its progress. Never resurrect an explicitly refused role.
        existing=[int(t["id"]) for t in previous if AXIS_FOR_GROUP[BY_ID[int(t["id"])].group]==confirm]
        ranked=list(dict.fromkeys(existing+[DEFAULTS[confirm]]+[i for i,r in BY_ID.items() if AXIS_FOR_GROUP[r.group]==confirm]))
        ranked=[i for i in ranked if i not in unavailable][:1]
    if not ranked:
        ranked.extend(DEFAULTS[k] for k in LABELS if k in positive)
    ordered=[current]+[x for x in previous if x["id"]!=current["id"]]
    priorities = list(dict.fromkeys([i for i in ranked if i not in unavailable]+
                          [int(t["id"]) for t in ordered if int(t["id"]) not in unavailable]))
    for i in priorities:
        evidence.setdefault(i,Answer(id="clarify",text="Уточнение"))
    suggestions=suggest(priorities,unavailable,evidence)
    changes=[]
    if excluded and not negative:
        changes.append("Исключили из подбора — "+", ".join(BY_ID[i].title for i in sorted(excluded))+".")
    if removed:=", ".join(label for key,label in LABELS.items() if key in negative-positive):
        changes.append("Убрали из предпочтений — "+removed.lower()+".")
    if added:=", ".join(label for key,label in LABELS.items() if key in positive):
        changes.append("Учли интерес — "+added.lower()+".")
    if suggestions[0].id==current["id"]:
        changes.append("Основная роль осталась прежней. "+current["next"])
    else:
        changes.append("Предлагаем начать с роли «"+suggestions[0].title+"».")
    return req,suggestions," ".join(changes)


def refresh_practice(portrait,tracks):
    """Recalculate from all saved evidence; repeated application cannot multiply points."""
    if not portrait.get("axes"):
        return
    from trajectory import _SKILL_IDS
    # Keep baseline sources separate. The same test applied twice stays a single signal.
    base={axis["id"]:axis.copy() for axis in portrait.setdefault("axisBase",[a.copy() for a in portrait["axes"]])}
    results=defaultdict(list)
    for track in tracks:
        for scene,choice in zip(track.get("scene",[]),track.get("attempt",[])):
            key=SKILL_AXIS.get(_SKILL_IDS.get(scene["skill"]),"system")
            results[key].append((scene["choices"][choice]["correct"],"Симуляция"))
        if "communication" in track:
            results["communication"].extend((i<track["communication"],"Мини-тест") for i in range(3))
        for i,row in enumerate(track.get("labReview",[])):
            key="logic" if i>=3 else AXIS_FOR_GROUP[BY_ID[int(track["id"])].group]
            results[key].append((row["choice"]==row["right"],"Практикум"))
    for key,items in results.items():
        if key in portrait.get("dismissed",[]):
            continue
        row=base[key]
        declared=row["source"]=="Твой выбор"
        passed=sum(correct for correct,_ in items)
        source=" · ".join(dict.fromkeys(tag for _,tag in items))
        row.update(value=min(100,max(0,row["value"]+12*passed-6*(len(items)-passed))),
                   source=source,evidence=f"Верно решено {passed} из {len(items)}. Это результат конкретных заданий.")
        if declared:
            row.update(source="Твой выбор · "+source,evidence="Интерес подтверждён тобой. "+row["evidence"])
    portrait["axes"]=list(base.values())
    refresh_signals(portrait)
