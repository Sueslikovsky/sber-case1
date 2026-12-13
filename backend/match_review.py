"""Explain one vacancy against a signed snapshot. No network or generation."""
import re

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

import hr_catalog
import opportunities
import trajectory
from interview import normalize, PRIVACY, HEALTH, INJECTION, ABUSE
from routes import Export, resolve

router=APIRouter(prefix="/api/v1/plan",tags=["career"])


class Review(Export):
    text: str = Field(default="", max_length=4400)
    offer: str = Field(default="", max_length=128)


OPTIONAL = re.compile(r"(?:будет (?:большим )?плюсом|будет преимуществом|как плюс|необязательн|желательн|приветству|в идеале|плюсом будет|nice to have|опциональн|плюс[:\s])")
REQUIRED = re.compile(r"(?:обязател|требован|минимальн|требуетс|необходим|важн[оы]|мы жд[её]м|нам нуж|must have)")
SKIP = re.compile(r"(?:не требу|не нуж|необязателен опыт работы|обучим сами|необязательно знать .* заранее)")
SPLIT = re.compile(r"(?:[\n;•]+|[.!?](?=\s|$)|,\s*(?=(?:но |а )?(?:желательн|необязател|будет плюсом|обязател|приветству|важн|плюс\b|требу)|[^,.;\n]{1,60}\s+(?:будет (?:большим )?плюсом|будет преимуществом|не требу|необязател|желател)))", re.I)


def requirements(text, tags=()):
    found={}
    default="mentioned"
    for part in SPLIT.split(text):
        excerpt=" ".join(part.strip(" -–—*\t").split())
        if not excerpt:
            continue
        low=normalize(excerpt)
        if SKIP.search(low):
            continue
        level = "optional" if OPTIONAL.search(low) else "required" if REQUIRED.search(low) else None
        if not level and re.search(r"условия|обязанност|задачи|предлагаем",low):
            default="mentioned"
        if level and (":" in low or not hr_catalog.extract(low)):
            default=level
        for skill in hr_catalog.extract(low):
            if skill not in found or level=="required":
                found[skill]={"skill":skill,"level":level or default,"quote":excerpt[:220]}
    for skill in tags:
        if skill in hr_catalog.skill_bank():
            found.setdefault(skill,{"skill":skill,"level":"mentioned","quote":"Навык из карточки работодателя"})
    return sorted(found.values(),key=lambda x: ["required","mentioned","optional"].index(x["level"]))[:12]


def match(track, item):
    skill=item["skill"]
    s=next((x for x in track["skills"] if x["name"]==skill),None)
    step=next((x for x in track["steps"] if x["skill"]==skill),None)
    status=s["status"] if s else "Нет данных"
    if status=="Проверить":
        status="Нет данных"
    material=step or trajectory.material_for_skill(skill)
    return {**item,"status":status,"in_plan":bool(step),
            "material":{k:material[k] for k in ("id","url","title","kind")} if material else None}


def explanation(track, offer, portfolio=()):
    tags=offer.get("skills",[])
    for item in portfolio:
        tag=next((s for s in item.get("skills",[]) if s in tags),None)
        if tag:
            return f"В требованиях есть {tag}. Ты отметил этот навык в работе «{item['title']}»."
    solved=next((s["name"] for s in track["skills"] if s["name"] in tags and s["status"]=="Решено на практике"),None)
    if solved:
        return f"В примерке ты решил задачу по теме «{solved}». Она есть в требованиях."
    skill=next((s for s in track["skills"] if s["name"] in tags),None)
    if skill:
        name=skill["name"]
        return (f"Есть твой пример по теме «{name}»." if skill["status"]=="Есть пример" else
                f"В твоём плане и в требованиях есть «{name}».")
    if track["id"] in offer.get("roles",[]):
        return "Работодатель указал твоё направление."
    return "Открыто для разных направлений."


@router.post("/vacancy")
def review(data:Review, request:Request):
    snapshot,t,_=resolve(request,data)
    if bool(data.text)==bool(data.offer):
        raise HTTPException(422, "Выбери одно предложение или вставь его описание.")
    offer=None
    if data.offer:
        offer=next((item for item in opportunities.list_open(t) if item["id"]==data.offer),None)
        if not offer:
            raise HTTPException(409,"Приём заявок закрыт или предложение изменилось.")
        text=offer["description"]
    else:
        text=data.text
    if any(p.search(text) for p in (PRIVACY,HEALTH,INJECTION,ABUSE)) or re.search(r"@|(?:\d[ ()+-]*){7}|https?://",text,re.I):
        raise HTTPException(422,"Оставь только задачи и требования. Удали контакты, ссылки и личные данные.")
    reqs=requirements(text,offer["skills"] if offer else [])
    names={q["skill"] for q in reqs}
    roles=[{"id":r["id"], "name":r["title"], "overlap":[s["name"] for s in r["skills"] if s["name"] in names]}
           for r in snapshot["tracks"]]
    return {"requirements":[match(t,q) for q in reqs], "roles":roles,
            "title":offer["title"] if offer else "Требования из текста",
            "source":"partner" if offer else "student"}
