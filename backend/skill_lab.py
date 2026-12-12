"""Six independent exercises per signed track, with explanations and explicit confirmation."""
import hashlib
import hmac
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StrictInt

from catalogue import BY_ID
from routes import Export, resolve, signed, sign
from skill_lab_bank import ROLE

router = APIRouter(prefix="/api/v1/skills", tags=["career"])


class Attempt(Export):
    selected: list[StrictInt] = Field(default_factory=list, max_length=6)
    proof: str = Field(default="", max_length=64)
    answer: StrictInt | None = Field(default=None, ge=0, le=1)
    action: Literal["show", "answer", "apply"] = "show"


def exercises(track):
    role = BY_ID[int(track["id"])]
    skill = track["skills"][0]["name"]
    return [
        (f"Какую задачу предусматривает профиль «{role.title}»?",
         role.work.capitalize(), BY_ID[24 if role.group != "content" else 31].work.capitalize(),
         "Сверь задачу с описанием выбранного направления. " + role.step),
        ROLE[role.id],
        (f"В твоём плане есть навык «{skill}». Требуется показать применение на конкретном примере. Что взять на разбор?",
         "Условие задачи, своё решение и проверенный результат", "Только список просмотренных занятий",
         "Просмотр материала не демонстрирует выполнение задачи."),
        ("Для проверки продукта команда собрала 20 отзывов. В пяти упомянута одна и та же проблема. Какая доля отзывов её упоминает?",
         "25%", "20%", "5 / 20 = 0,25. Это доля отзывов в выборке, а не доля всех пользователей."),
        ("После изменения процесса доля успешных попыток выросла с 40% до 50%. Какой относительный прирост зафиксирован?",
         "25%", "10%", "Рост на 10 процентных пунктов равен 10 / 40 × 100 = 25% относительно начального значения."),
        ("В первой группе выполнены 8 из 10 задач, во второй — 9 из 30. Какую долю задач выполнили в двух группах вместе?",
         "42,5%", "55%", "17 из 40 = 42,5%. Среднее двух процентов искажает результат при разных размерах групп."),
    ]


def _proof(data, selected):
    return sign({"type": "lab-v1", "plan": data.plan["signature"], "role": data.track_id, "choices": selected})


def evaluate(data, track):
    selected = list(data.selected)
    if any(x not in (0, 1) for x in selected) or (selected and not hmac.compare_digest(
            data.proof.encode(), _proof(data, selected).encode())):
        raise HTTPException(409, "Ответы не соответствуют этой версии карты.")
    if data.action == "answer":
        if data.answer is None or len(selected) == 6:
            raise HTTPException(422, "Задание недоступно.")
        selected.append(data.answer)
    elif data.answer is not None or data.action == "apply" and len(selected) != 6:
        raise HTTPException(422, "Сначала закончи проверку.")
    tasks = exercises(track)
    # Stable shuffling for this signed track, independent of the option text.
    seed = hashlib.sha256((data.plan["signature"] + data.track_id).encode()).digest()
    attempt = {"selected": selected, "proof": _proof(data, selected), "review": [], "next": None}
    for i, (prompt, good, bad, why) in enumerate(tasks):
        correct = (1 + seed[0] % 62) >> i & 1
        q = {"level": i // 2 + 1, "prompt": prompt, "options": [bad, good] if correct else [good, bad]}
        if i == len(selected):
            attempt["next"] = q
            break
        attempt["review"].append({**q, "choice": selected[i], "right": correct, "why": why})
    if len(selected) == 6:
        mistakes = [i for i, a in enumerate(attempt["review"]) if a["choice"] != a["right"]]
        step = next((s for s in track["steps"] if s["id"] not in data.done), None)
        practice = step["description"] if step else track["next"]
        focus = ("Разбери требования к роли.", "Потренируйся объяснять решение и проверять доли.",
                 "Сравни относительный прирост и общий итог на примере двух групп.")
        intro = focus[mistakes[0] // 2] if mistakes else "Все задачи решены. Применяй знания на самостоятельном примере."
        attempt["result"] = {"score": 6-len(mistakes), "total": 6, "advice": intro + " " + practice}
    return attempt


@router.post("/lab")
def lab(data: Attempt, request: Request):
    snapshot, track, _ = resolve(request, data)
    if track.get("lab"):
        raise HTTPException(409, "Итог уже учтён в этой карте.")
    attempt = evaluate(data, track)
    if data.action == "apply":
        track["lab"] = attempt["result"]
        track["labReview"] = attempt["review"]
        from calibration import refresh_practice
        refresh_practice(snapshot.get("portrait",{}),snapshot["tracks"])
        snapshot["version"] = snapshot.get("version", 1) + 1
        return {"plan": signed(snapshot)}
    return attempt
