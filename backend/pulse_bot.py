"""Opt-in Telegram client. No network activity on import, preview or demo."""
import argparse
import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import re
import secrets
import sys
import time
import uuid
from urllib.parse import urlsplit

import httpx

from interview import PRIVACY
from pulse_bot_transport import COMMANDS, Profile, Telegram, TelegramError
import career_life_worker

STATE_FILE = Path("/tmp/pulse-bot-state")
RESTART_HELP = (
    "После изменения .env повтори запуск start-all.bat или выполни "
    "docker compose up -d --force-recreate telegram."
)


def report_state(state):
    """Atomic replacement prevents health checks from observing an empty file."""
    tmp = STATE_FILE.with_name(STATE_FILE.name + "." + secrets.token_hex(8))
    with tmp.open("x", encoding="ascii") as output:
        output.write(state)
    tmp.replace(STATE_FILE)


async def wait_for_restart(state, message):
    report_state(state)
    print(f"{message} {RESTART_HELP}", flush=True)
    # Container secrets only change on recreation. No polling, requests or log spam.
    await asyncio.Event().wait()

HELP = (
    "Пульс · Карьерный наставник\n\n"
    "Выбирай варианты или отвечай своими словами. Можно записать голосовое до 30 секунд. "
    "Я покажу расшифровку и попрошу подтвердить её.\n\n"
    "После интервью спроси «Почему вторая роль?» или «У меня 2 часа в неделю». "
    "В примерке решения фиксируются.\n\n"
    + "\n".join(f"/{key} — {desc}" for key, desc in COMMANDS.items())
    + "\n\nБот работает в личном чате. Сообщения проходят через Telegram. "
    "Не присылай ФИО, документы, телефон или почту. Я храню ответы в памяти до перезапуска "
    "или 24 часов бездействия. /forget очищает память и отключает уведомления. "
    "При включении подписок сайт хранит номер чата до отключения. Историю можно удалить в Telegram."
)


@dataclass
class Session:
    dialog: str = field(default_factory=lambda:str(uuid.uuid4()))
    counted: bool = False
    updated: float = field(default_factory=time.monotonic)
    answers: list = field(default_factory=list)
    question: dict | None = None
    review: bool = False
    plan: dict | None = None
    selected: str = ""
    done: dict = field(default_factory=dict)
    played: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    proposal: dict | None = None
    buttons: dict = field(default_factory=dict)
    trying: bool = False
    dictated: str = ""
    incoming: dict | None = None
    sync: dict | None = None
    test: list = field(default_factory=list)
    test_questions: list = field(default_factory=list)
    practice_index: int | None = None
    practice_notes: list = field(default_factory=list)

    @property
    def track(self):
        return next(t for t in self.plan["tracks"] if t["id"] == self.selected)

    @property
    def event(self):
        return self.track.get("event", self.plan.get("event"))

    def payload(self):
        return {"plan": self.plan, "track_id": self.selected, "done": self.done.get(self.selected, [])}

    def use_plan(self, plan, selected=None):
        if not plan.get("tracks"):
            raise ValueError("Для карты пока не хватает данных. Уточни последний ответ через /back.")
        old = {t["id"]: t for t in (self.plan or {}).get("tracks", [])}
        for t in plan["tracks"]:
            key = t["id"]
            valid_steps = {step["id"] for step in t["steps"]}
            self.done[key] = [sid for sid in self.done.get(key, []) if sid in valid_steps]
            # A refreshed signed plan can shuffle A/B positions. Retain the actual decisions.
            previous = old.get(key, {}).get("scene", [])
            remapped = []
            for before, after, chosen in zip(previous, t["scene"], self.played.get(key, [])):
                if before["prompt"] != after["prompt"]:
                    break
                index = next((i for i, c in enumerate(after["choices"])
                              if c["text"] == before["choices"][chosen]["text"]), None)
                if index is None:
                    break
                remapped.append(index)
            self.played[key] = remapped
        if self.plan and self.plan.get("signature")!=plan.get("signature"):
            self.sync=None
        self.plan = plan
        self.practice_index = None
        self.practice_notes = []
        self.selected = next((t["id"] for t in plan["tracks"] if t["id"] == selected),
                             plan["tracks"][0]["id"])
        self.proposal = None
        self.review = False
        self.trying = False


class Bot:
    def __init__(self, telegram, api, public_url=""):
        self.telegram = telegram
        self.api = api
        self.public = public_url.rstrip("/")
        self.sessions: dict[int, Session] = {}

    def expire(self):
        cutoff = time.monotonic() - 86400
        for key in [key for key, s in self.sessions.items() if s.updated < cutoff]:
            del self.sessions[key]

    def public_link(self, path):
        if path.startswith("/") and not path.startswith("//") and self.public:
            return self.public + path
        return path if path.startswith("https://") else ""

    async def post(self, path, body, session=None):
        headers = {"X-Pulse-Session":session.dialog} if session else {}
        response = await self.api.post("/api/v1/" + path, json=body,headers=headers)
        if response.status_code == 409:
            raise ValueError("Карта или расписание изменились. Обнови карту командой /refresh.")
        response.raise_for_status()
        return response

    async def menu(self, chat, text, buttons):
        s = self.sessions[chat]
        actions = {}
        keyboard = []
        for label, action in buttons:
            key = secrets.token_urlsafe(9)
            actions[key] = action
            keyboard.append([{"text": label[:60], "callback_data": key}])
        await self.telegram.send(chat, text, keyboard)
        s.buttons = actions

    async def interview(self, chat, answers, greeting=""):
        s = self.sessions[chat]
        result = (await self.post("interview", {"answers": answers},s)).json()
        s.answers, s.question = answers, result.get("question")
        s.review = not s.question
        if s.question:
            await self.menu(chat, greeting + s.question["text"],
                            [(example, ("answer", example)) for example in s.question["examples"]])
        else:
            facts = "\n".join(f"• {f['label']} — {f['value'][:120]}" for f in result["profile"])
            await self.menu(chat, "Вот что я понял\n\n" + facts + "\n\nСобрать карту?",
                            [("Собрать карту", ("build",)), ("Исправить ответ", ("back",))])

    async def overview(self, chat):
        s = self.sessions[chat]
        tracks = s.plan["tracks"]
        options = [f"{i}. {t['title']}\n{t['why']}" for i, t in enumerate(tracks, 1)]
        await self.menu(chat,
                        "Твоя карта\n\n" + "\n\n".join(options) +
                        "\n\nОткрой направление, попробуй роль или задай вопрос по карте.",
                        [(t["title"], ("select", t["id"])) for t in tracks])
        if not s.counted and s.answers:
            try:
                await self.post("economy/choices",s.payload(),s)
            except (httpx.HTTPError,ValueError):
                pass

    async def sync_progress(self,s,step=None):
        if not s.sync or s.selected!=s.sync["track"]:
            return ""
        change={"step":step,"checked":step not in s.done[s.selected],"revision":s.sync["revision"]} if step else None
        res=await self.api.post("/api/v1/telegram/progress",json={"grant":s.sync["grant"],"change":change})
        if res.status_code in (401,403,410):
            s.sync=None
            return "Связь с кабинетом отключена. Для синхронизации запроси новый код на сайте."
        if res.status_code==409 and change:
            await self.sync_progress(s)
            return "На сайте изменились отметки. Проверь их и при необходимости повтори действие."
        res.raise_for_status()
        data=res.json()
        s.sync["revision"]=data["revision"]
        s.done[s.selected]=data["done"]
        return "Отметки связаны с сайтом." if not step else "Прогресс сохранён в кабинете."

    async def steps(self, chat, notice=""):
        s = self.sessions[chat]
        t = s.track
        if not notice:
            notice=await self.sync_progress(s)
        lines = [t["title"], notice, t.get("advice", "")]
        if t.get("hours"):
            lines.append(f"До {t['hours']} ч в неделю.")
        buttons = []
        for index, step in enumerate(t["steps"], 1):
            checked = step["id"] in s.done[s.selected]
            mark = "✓" if checked else str(index) + "."
            week = f"Неделя {step['week']} · " if step.get("week") and not checked else ""
            lines.append(f"{mark} {week}{step['title']}\n{step['description']}")
            link = self.public_link(step["url"])
            if link:
                lines[-1] += "\n" + link
            label = f"Снять отметку {index}" if checked else f"Выполнен шаг {index}"
            buttons.append((label, ("toggle", step["id"])))
        if len(t["steps"]) < 3:
            lines.append("Для части навыков в каталоге пока нет материала. Показываю только найденное.")
            for gap in t.get("skills", []):
                if gap.get("practice"):
                    lines.append(f"Самостоятельная практика · {gap['name']}\n{gap['practice']}")
        if t["scene"]:
            buttons.append(("Примерить роль", ("scene",)))
        if t.get("exercise"):
            lines.append(f"Практика общения\n{t['exercise']}")
        buttons.append(("Проверить навыки общения", ("skills",)))
        buttons.append(("Пробное собеседование", ("practice",)))
        buttons.append(("Подборка на сегодня", ("feed",)))
        buttons.append(("Скачать карту · PDF", ("pdf",)))
        buttons.append(("Учебное резюме · PDF", ("resume",)))
        buttons.append(("Презентация · PPTX", ("pptx",)))
        if s.event:
            lines.append(f"Ближайшее событие\n{s.event['title']} · {s.event.get('label') or s.event.get('start', '')}")
            link = self.public_link(s.event.get("url", ""))
            if link:
                lines[-1] += "\n" + link
            buttons.append(("В календарь · ICS", ("calendar",)))
        buttons.append(("Сравнить направления", ("map",)))
        lines.append("Можно спросить, почему выбран этот шаг или как изменить нагрузку.")
        await self.menu(chat, "\n\n".join(filter(None, lines)), buttons)
        if not s.counted and s.answers:
            try:
                await self.post("economy/map",s.payload(),s)
                s.counted = True
            except (httpx.HTTPError,ValueError):
                pass  # Delivery succeeded. Retry analytics only if the map is reopened.

    async def scene(self, chat, feedback=""):
        s = self.sessions[chat]
        t = s.track
        scenes = t["scene"]
        if not scenes:
            await self.telegram.send(chat, "Для этой роли ещё нет задач. Открой другую через /map.")
            return
        score = s.played.setdefault(s.selected, [])
        s.trying = len(score) < len(scenes)
        if not s.trying:
            correct = sum(scene["choices"][choice]["correct"] for scene, choice in zip(scenes, score))
            await self.menu(chat, feedback + f"Результат · {correct} из {len(scenes)}\n"
                            "Ответы зафиксированы. Можно учесть результат в карте или сравнить роли.",
                            [("Учесть результат в карте", ("adjust",)),
                             ("Открыть шаги", ("steps",)), ("Сравнить роли", ("map",))])
            return
        current = scenes[len(score)]
        title = f"{t['title']} · {len(score) + 1} из {len(scenes)}"
        options = [f"{i}. {c['text']}" for i, c in enumerate(current["choices"], 1)]
        buttons = [(f"Вариант {i + 1}", ("choose", i)) for i in range(len(options))]
        await self.menu(chat, feedback + title + "\n\n" + current["prompt"] + "\n\n" +
                        "\n".join(options), buttons + [("К плану", ("steps",))])

    async def export(self, chat, command):
        s = self.sessions[chat]
        if command == "calendar" and not s.event:
            raise ValueError("Нет предстоящего события для этого направления.")
        filename, mime = {
            "calendar": ("next.ics", "text/calendar"), "pdf": ("map.pdf", "application/pdf"),
            "resume": ("resume.pdf", "application/pdf"),
            "pptx": ("map.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
        }[command]
        payload = s.payload()
        if command == "resume":
            payload["played"] = s.played.get(s.selected, [])
        response = await self.post("exports/" + filename, payload)
        if not response.headers.get("content-type", "").startswith(mime):
            raise ValueError("Не удалось получить файл. Повтори команду позже.")
        await self.telegram.document(chat, "pulse-" + filename, response.content, mime)

    async def discuss(self, chat, text):
        s = self.sessions[chat]
        response = await self.post("plan/ask", {**s.payload(), "message": text, "history": s.history},s)
        result = response.json()
        answer = result["answer"]
        if result.get("action") in ("scene","rehearse"):
            action="scene" if result["action"]=="scene" else "practice"
            target=result["track_id"]
            if target == s.selected:
                return await self.action(chat,(action,))
            return await self.menu(chat,answer,[("Начать",("switch_try",target,action)),("К плану",("steps",))])
        s.history = (s.history + [{"role": "user", "text": text[:450]},
                                  {"role": "assistant", "text": answer[:450]}])[-4:]
        lines = [answer]
        for item in result.get("items", [])[:3]:
            link = self.public_link(item.get("url", ""))
            lines.append(item["title"] + ("\n" + link if link else ""))
        s.proposal = result.get("proposal")
        buttons = []
        if s.proposal:
            lines.append(s.proposal["label"] + "\nПрименить изменения?")
            buttons.extend([("Обновить план", ("accept",)), ("Оставить как есть", ("reject",))])
        else:
            target = result.get("track_id")
            if target != s.selected and any(t["id"] == target for t in s.plan["tracks"]):
                buttons.append(("Открыть это направление", ("select", target)))
        buttons += [("Мои шаги", ("steps",)), ("Сравнить роли", ("map",))]
        await self.menu(chat, "\n\n".join(lines), buttons)

    async def feed(self, chat, page=0):
        s = self.sessions[chat]
        data = (await self.post("plan/feed", s.payload(),s)).json()
        materials = data["materials"]
        rows = [f"Подборка · {s.track['title']}"]
        if s.track.get("paused"):
            rows.append("Ты на паузе. Чтобы продолжить, напиши «возобновить план».")
        for item in materials[page:page + 4]:
            rows.append(f"{item['reason']}\n{item['title']}\n{self.public_link(item['url'])}".strip())
        buttons = []
        if page + 4 < len(materials):
            buttons.append(("Ещё рекомендации", ("feed", page + 4)))
        else:
            for entry in data.get("opportunities", [])[:2]:
                rows.append(f"До {entry['deadline']} · {entry['title']}\n{self.public_link(entry['url'])}")
            for event in data["events"]:
                rows.append(f"{event['start']} · {event['title']}\n{self.public_link(event['url'])}")
        if len(rows) == 1:
            rows.append("Новых материалов и событий пока нет.")
        await self.menu(chat, "\n\n".join(rows), buttons + [("К плану", ("steps",))])

    async def skills(self, chat, choice=None):
        s = self.sessions[chat]
        if choice is None:
            response = await self.api.get("/api/v1/skills/quick")
            response.raise_for_status()
            s.test_questions = response.json()
            s.test = []
            s.trying = False
        else:
            s.test.append(choice)
        if len(s.test) < len(s.test_questions):
            task = s.test_questions[len(s.test)]
            labels = [f"{i}. {label}" for i, label in enumerate(task["options"], 1)]
            await self.menu(chat, f"Навыки общения · {len(s.test) + 1} из {len(s.test_questions)}\n\n"
                            + task["question"] + "\n\n" + "\n".join(labels),
                            [(f"Вариант {i+1}", ("skills", i)) for i in range(len(labels))]
                            + [("К плану", ("steps",))])
            return
        result = (await self.post("plan/adjust", {**s.payload(), "soft": s.test},s)).json()
        s.proposal = result["proposal"]
        rows = [("Верно. " if f["correct"] else "Можно лучше. ") + f["why"] for f in result["feedback"]]
        await self.menu(chat, "\n\n".join(rows) + "\n\nДобавить практику общения в карту?",
                        [("Добавить практику", ("accept",)), ("Оставить как есть", ("reject",))])

    async def link(self, chat, text):
        s = self.sessions[chat]
        parts = text.split()
        if len(parts) != 2 or not re.fullmatch(r"tg_[a-zA-Z0-9_-]{22}", parts[1]):
            raise ValueError("На сайте в карте выбери «Открыть в Telegram» и пришли сюда команду "
                             "с одноразовым кодом. Не присылай ключ кабинета.")
        response = await self.api.post("/api/v1/telegram/claim", json={"code": parts[1]})
        if response.status_code in {409, 410, 422}:
            raise ValueError("Код недействителен или карта устарела. Запроси новую команду на сайте.")
        response.raise_for_status()
        s.incoming = response.json()
        if s.plan or s.answers:
            detail=("Отметки выбранной роли будут видны на сайте." if s.incoming.get("sync") else
                    "Новые изменения в Telegram и на сайте сохраняются отдельно.")
            return await self.menu(chat, "Заменить текущую беседу копией карты с сайта? "
                                   "Старые ответы в памяти бота будут удалены. "+detail,
                                   [("Загрузить карту", ("import",)), ("Отменить", ("continue",))])
        await self.action(chat, ("import",))

    async def practice(self, chat, answer=None):
        state = self.sessions[chat]
        position = state.practice_index or 0
        body = {**state.payload(),"position":position,"answer":answer}
        try:
            data = (await self.post("plan/rehearse", body, state)).json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 422:
                return await self.telegram.send(chat, exc.response.json()["detail"])
            raise
        if answer is None:
            state.practice_index = position
            return await self.menu(chat, f"Вопрос {position+1} из 6 · {data['topic']}\n\n{data['question']}\n\n{data['hint']}",
                                   [("Вернуться к плану", ("steps",))])
        report=data["feedback"]
        state.practice_notes.append((data["topic"],report["missing"],report["hint"]))
        state.practice_index = position+1 if position<5 else None
        feedback = ("В ответе есть — "+", ".join(report["found"])+".\n" if report["found"] else "")+report["hint"]
        if state.practice_index is not None:
            await self.telegram.send(chat,feedback)
            return await self.practice(chat)
        gaps=[r for r in state.practice_notes if r[1]]
        first=state.track["steps"][:1]
        material=("Попробуй задание «"+first[0]["title"]+"».\n"+self.public_link(first[0]["url"])) if first else state.track["next"]
        text=f"{feedback}\n\nПолных ответов — {6-len(gaps)} из 6."
        if gaps:
            text+="\nПопробуй ещё раз · "+gaps[0][0]+"\n"+gaps[0][2]
        return await self.menu(chat,text+"\n\n"+material,[("Повторить",("practice",)),("К плану",("steps",))])

    async def answer(self, chat, text):
        s = self.sessions[chat]
        if not text or len(text) > 500:
            raise ValueError("Ответь текстом до 500 символов.")
        if PRIVACY.search(text):
            raise ValueError("Убери контактные данные и номера документов, затем повтори ответ.")
        if (s.trying or s.practice_index is not None) and re.fullmatch(r"(?:стоп|выйти|к плану|остановить)[.!]?",text,re.I):
            return await self.action(chat,("steps",))
        if s.question:
            q = s.question
            await self.interview(chat, s.answers + [{"id": q["id"], "question": q["text"], "text": text}])
        elif s.review:
            await self.telegram.send(chat, "Собери карту командой /map или уточни ответ через /back.")
        elif s.practice_index is not None:
            await self.practice(chat,text)
        elif s.trying:
            choices = s.track["scene"][len(s.played[s.selected])]["choices"]
            for i, choice in enumerate(choices):
                if text == str(i + 1) or text.casefold() == choice["text"].casefold():
                    return await self.action(chat, ("choose", i))
            response = await self.post("plan/interpret",{**s.payload(),"position":len(s.played[s.selected]),"message":text},s)
            index=response.json().get("choice")
            if index is None:
                return await self.telegram.send(chat, "Уточни один вариант словом или номером. К плану — /steps.")
            return await self.menu(chat,"Ты выбираешь «"+choices[index]["text"]+"»?",
                                   [("Подтвердить",("choose",index)),("К вариантам",("scene",))])
        elif s.plan:
            await self.discuss(chat, text)
        else:
            await self.telegram.send(chat, "Давай начнём с /start.")

    async def action(self, chat, action):
        s = self.sessions[chat]
        cmd, *args = action
        if cmd == "answer":
            return await self.answer(chat, args[0])
        if cmd == "dictated":
            return await self.answer(chat, s.dictated)
        if cmd == "import" and s.incoming:
            transfer = s.incoming
            linked = Session()
            linked.use_plan(transfer["plan"], transfer["track_id"])
            linked.done[linked.selected] = transfer["done"]
            if transfer.get("sync"):
                linked.sync={**transfer["sync"],"track":linked.selected}
            self.sessions[chat] = linked
            return await self.steps(chat)
        if cmd == "back" and not s.plan:
            return await self.interview(chat, s.answers[:-1])
        if (cmd == "build" and s.review) or (cmd == "refresh" and s.plan):
            if not s.answers:
                raise ValueError("Карта получена с сайта. Обнови её там и отправь новую команду /link.")
            result = await self.post("plan", {"answers": s.answers, "finish": True},s)
            s.use_plan(result.json(), s.selected)
            return await self.overview(chat)
        if cmd == "new":
            self.sessions[chat] = Session()
            return await self.interview(chat, [])
        if cmd == "continue":
            s.incoming = None
            return await self.resume(chat)
        if not s.plan:
            return await self.telegram.send(chat, "Продолжи интервью через /start.")
        if cmd == "switch_try":
            s.selected = args[0]
            cmd = args[1]
        if cmd == "practice":
            s.trying = False
            s.practice_index = 0
            s.practice_notes = []
            return await self.practice(chat)
        if cmd not in {"pdf","calendar","pptx","resume"}:
            s.practice_index = None
        if cmd == "choose" and s.trying:
            score = s.played[s.selected]
            chosen = s.track["scene"][len(score)]["choices"][args[0]]
            score.append(args[0])
            verdict = "Верно." if chosen["correct"] else "Можно лучше."
            return await self.scene(chat, f"{verdict} {chosen['feedback']}\n\n")
        if cmd == "scene":
            return await self.scene(chat)
        if cmd == "skills":
            return await self.skills(chat, *args)
        if cmd == "adjust":
            result = (await self.post("plan/adjust", {**s.payload(), "played": s.played[s.selected]},s)).json()
            s.proposal = result["proposal"]
            notice = ("Сначала потренируем навыки " + ", ".join(result["focus"]) +
                      "." if result["focus"] else "Отмечу решённые задачи в карте.")
            return await self.menu(chat, notice + " Подтверди изменение плана.",
                                   [("Применить изменения", ("accept",)), ("Отмена", ("reject",))])
        if cmd in {"calendar", "pdf", "pptx", "resume"}:
            return await self.export(chat, cmd)
        if cmd == "back":
            return await self.telegram.send(chat, "Для нового интервью используй /reset. Текущая карта — /map.")
        s.trying = False
        if cmd == "feed":
            return await self.feed(chat, *args)
        if cmd == "map":
            return await self.overview(chat)
        if cmd == "select":
            s.selected = args[0]
        if cmd == "toggle":
            if s.sync and s.sync["track"]==s.selected:
                return await self.steps(chat,await self.sync_progress(s,args[0]))
            done = s.done[s.selected]
            if args[0] in done:
                done.remove(args[0])
            else:
                done.append(args[0])
        if cmd == "accept" and s.proposal:
            s.use_plan(s.proposal["plan"], s.proposal["track_id"])
        s.proposal = None
        await self.steps(chat)

    async def resume(self, chat):
        s = self.sessions[chat]
        if s.plan:
            return await self.action(chat, ("map",))
        greeting = "" if s.answers else (
            "Привет! Я Пульс. Подберём направления и попробуем рабочие задачи.\n"
            "Отвечай текстом, голосом или кнопками. Не присылай ФИО, документы и контакты. "
            "О хранении данных — /help.\n\n"
        )
        await self.interview(chat, s.answers, greeting)

    async def handle(self, update):
        cb = update.get("callback_query")
        message = cb.get("message", {}) if cb else update.get("message", {})
        chat = message.get("chat", {}).get("id")
        sender = (cb or message).get("from", {})
        if not chat or message["chat"]["type"] != "private" or chat != sender.get("id") or sender.get("is_bot"):
            return
        text = message.get("text", "").strip()
        command = text.split(maxsplit=1)[0].split("@")[0].lower() if text.startswith("/") else ""
        if not cb and command == "/forget":
            self.sessions.pop(chat, None)
            if career_life_worker.secret():
                try:
                    await career_life_worker.call(self,"unlink",chat=chat)
                except (ValueError,httpx.HTTPError):
                    return await self.telegram.send(chat,"Очистил память бота. Проверь отключение уведомлений на сайте.")
            return await self.telegram.send(chat, "Удалил данные из памяти бота. История чата остаётся в Telegram.")
        s = self.sessions.setdefault(chat, Session())
        s.updated = time.monotonic()
        try:
            if cb:
                action = s.buttons.get(cb.get("data"))
                notice = {} if action else {"text": "Эта кнопка устарела. Продолжить — /start."}
                try:
                    await self.telegram.call("answerCallbackQuery", callback_query_id=cb["id"], **notice)
                except TelegramError:
                    pass  # Telegram may expire callbacks before a slow batch is processed.
                if action:
                    if action[0] not in {"pdf", "calendar", "pptx", "resume"}:
                        s.buttons = {}
                    await self.action(chat, action)
            elif command == "/reset":
                await self.menu(chat, "Забыть текущий план и ответы? Отменить удаление будет нельзя.",
                                [("Начать заново", ("new",)), ("Продолжить", ("continue",))])
            elif command == "/app":
                if not self.public.startswith("https://"):
                    return await self.telegram.send(chat,"Пока доступна веб-версия на компьютере. Подключить уведомления можно через /alerts.")
                await self.telegram.send(chat,"Открой подписки. Для входа используй ключ кабинета только в самом приложении.",
                                         [[{"text":"Мои подписки","web_app":{"url":self.public+"/tg"}}]])
            elif command == "/alerts" or (command=="/start" and text.partition(" ")[2].startswith("news_")):
                await career_life_worker.alerts(self,chat,text.partition(" ")[2].strip())
            elif command == "/start":
                await self.resume(chat)
            elif command == "/link":
                await self.link(chat, text)
            elif command and (command[1:] not in COMMANDS or command == "/help"):
                await self.telegram.send(chat, HELP)
            elif command:
                cmd = command[1:]
                if cmd == "map" and s.review:
                    cmd = "build"
                await self.action(chat, ("scene" if cmd == "try" else cmd,))
            elif "voice" in message and (s.question or s.plan):
                audio = await self.telegram.voice(message["voice"])
                result = await self.api.post("/api/v1/voice/transcribe", content=audio,
                                             headers={"Content-Type": "application/octet-stream"})
                if not result.is_success:
                    raise ValueError("Сейчас не могу распознать эту запись. Ответь текстом.")
                phrase = result.json()["text"].strip()
                if not phrase or len(phrase) > 500 or PRIVACY.search(phrase):
                    raise ValueError("Повтори короткую фразу без личных данных или напиши ответ.")
                s.dictated = phrase
                await self.menu(chat, f"Я услышал «{phrase}». Если есть ошибка, набери ответ текстом.",
                                [("Подтвердить", ("dictated",)), ("Отменить", ("continue",))])
            else:
                await self.answer(chat, text)
        except ValueError as exc:
            await self.telegram.send(chat, str(exc) if type(exc) is ValueError else "Повтори запрос через /start.")
        except httpx.HTTPError:
            await self.telegram.send(chat, "Сервис Пульса временно недоступен. Повтори запрос или нажми /start.")


async def startup_info(tg, method, retry):
    """Retry only read-only startup checks. Never replay a send or an update."""
    if method not in {"getMe", "getWebhookInfo"}:
        raise ValueError("Недопустимый запрос при подключении.")
    delay = 1
    while True:
        try:
            return await tg.call(method)
        except TelegramError as exc:
            if not retry or (exc.code not in (0, 408, 429) and not 500 <= exc.code < 600):
                raise
            if delay == 1:
                print("Жду подключения к Telegram. Попробую снова автоматически.", flush=True)
            await asyncio.sleep(max(delay, exc.retry_after))
            delay = min(delay * 2, 60)


async def poll(bot, status=None):
    tg = bot.telegram
    info = await startup_info(tg, "getWebhookInfo", status is not None)
    if info.get("url"):
        raise ValueError("У бота уже настроен webhook. Для этого клиента нужен отдельный бот без webhook.")
    if status:
        status("ready")
    offset, delay = 0, 1
    limit = asyncio.Semaphore(8)

    async def dispatch(batch):
        # Ordered per chat. A slow model call for one student should not block other chats.
        async with limit:
            for update in batch:
                try:
                    await bot.handle(update)
                except TelegramError as exc:
                    print(exc, file=sys.stderr)
                except Exception:
                    print("Не удалось обработать сообщение. Диалог можно продолжить через /start.", file=sys.stderr)

    alerts=asyncio.create_task(career_life_worker.run(bot))
    try:
        await poll_messages(bot,tg,status,offset,delay,dispatch)
    finally:
        alerts.cancel()
        await asyncio.gather(alerts,return_exceptions=True)


async def poll_messages(bot,tg,status,offset,delay,dispatch):
    while True:
        bot.expire()
        try:
            updates = await tg.call("getUpdates", offset=offset, timeout=25,
                                    allowed_updates=["message", "callback_query"])
        except TelegramError as exc:
            if 400 <= exc.code < 500 and exc.code not in (408, 429):
                raise
            if status and delay == 1:
                status("starting")
            print(exc, file=sys.stderr)
            await asyncio.sleep(max(delay, exc.retry_after))
            delay = min(delay * 2, 60)
            continue
        if status and delay > 1:
            status("ready")
        delay = 1
        groups = defaultdict(list)
        for update in updates:
            message = update.get("message") or update.get("callback_query", {}).get("message", {})
            groups[message.get("chat", {}).get("id")].append(update)
            offset = max(offset, update["update_id"] + 1)
        await asyncio.gather(*(dispatch(batch) for batch in groups.values()))


async def demo():
    """Run the actual interview and exports locally. No bot token and no Telegram requests."""
    for setting in ("GIGACHAT_CREDENTIALS", "GIGACHAT_ACCESS_TOKEN", "PULSE_LLAMA_URL", "PULSE_TELEGRAM_TOKEN"):
        os.environ.pop(setting, None)
    from main import app

    class Console:
        async def send(self, chat, text, buttons=()):
            print(text + "\n")

        async def document(self, chat, filename, content, mime):
            print(filename, len(content), "байт")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://127.0.0.1:8783") as client:
        bot = Bot(Console(), client)
        message = {"chat": {"id": 1, "type": "private"}, "from": {"id": 1}}
        for line in ("/start", "Подходит ли мне аналитика", "Найти причину в цифрах",
                     "Сводные таблицы в Excel", "С помощью графика", "Учиться у наставника",
                     "/map", "/steps", "Почему вторая роль?", "/try", "1", "2", "1",
                     "/pdf", "/pptx", "/calendar", "/resume"):
            print("› " + line)
            await bot.handle({"message": {**message, "text": line}})


async def main(argv=None):
    parser = argparse.ArgumentParser(description="Пульс · Telegram")
    parser.add_argument("mode", choices=["preview", "demo", "configure", "run"], nargs="?", default="preview")
    parser.add_argument("--port", type=int, default=None, metavar="PORT")
    parser.add_argument("--wait-for-token", action="store_true",
                        help="Для Docker. Без токена ждать перезапуска, без обращений к Telegram.")
    args = parser.parse_args(argv)
    if not args.wait_for_token:
        return await run(args)
    if args.mode != "run":
        parser.error("--wait-for-token доступен только с командой run")
    STATE_FILE.unlink(missing_ok=True)
    report_state("starting")
    try:
        await run(args)
    except TelegramError as exc:
        if exc.code in {401, 403, 404}:
            reason = "Telegram отклонил авторизацию. Проверь PULSE_TELEGRAM_TOKEN в .env."
        elif exc.code == 409:
            reason = "Telegram сообщает о конфликте. Проверь, что у бота нет другого обработчика."
        else:
            reason = f"Не удалось подключить бота. {exc}."
    except ValueError as exc:
        reason = str(exc) if type(exc) is ValueError else "Проверь настройки клиента Telegram."
    except Exception:
        reason = "Не удалось запустить клиента Telegram. Проверь его настройки."
    else:
        reason = "Обработчик Telegram остановился."
    await wait_for_restart("error", reason)


async def run(args):
    if args.mode == "demo":
        return await demo()
    from pulse_env import BOT_KEYS, port_number, settings
    config = settings()
    for key in BOT_KEYS:
        if config.get(key):
            os.environ[key] = config[key]
    if args.wait_for_token and not os.getenv("PULSE_TELEGRAM_TOKEN", "").strip():
        return await wait_for_restart(
            "waiting_token", "Бот не подключён. Заполни PULSE_TELEGRAM_TOKEN в .env токеном от @BotFather."
        )
    if args.port is None and config.get("PULSE_PORT"):
        args.port = port_number(config, "PULSE_PORT", 8784)
    if args.mode in {"preview", "configure"}:
        profile = Profile.load()
        print(*profile.texts.values(), sep="\n\n")
        print("\nАватар ·", profile.avatar.name, "·", len(profile.photograph()), "байт")
        print("\n".join(f"/{k} — {v}" for k, v in COMMANDS.items()))
        if args.mode == "preview":
            print("\nЭто предпросмотр. Настройки Telegram не изменены.")
            return

    if args.port is None:
        args.port=8783 if args.wait_for_token else 8784
        if args.mode=="run" and not args.wait_for_token:
            async with httpx.AsyncClient(timeout=2,trust_env=False) as probe:
                try:
                    if (await probe.get(f"http://127.0.0.1:{args.port}/api/health")).json().get("version")!="2.0":
                        args.port=8765
                except (httpx.HTTPError,ValueError,AttributeError):
                    args.port=8765
    if not 1024 <= args.port <= 65535:
        raise ValueError("Порт Пульса должен быть в диапазоне от 1024 до 65535.")
    public = os.getenv("PULSE_PUBLIC_BASE_URL", "").strip()
    if public:
        target = urlsplit(public)
        if (target.scheme != "https" or not target.hostname or target.username or
                target.password or target.query or target.fragment):
            raise ValueError("Для ссылок из Telegram укажи публичный адрес HTTPS без паролей и параметров.")
    elif args.mode == "run":
        print("PULSE_PUBLIC_BASE_URL не задан. Локальные ссылки в PDF и ICS работают на компьютере с Пульсом.")
    # HTTPX request logs contain the token as part of Telegram's URL.
    for logger in ("httpx", "httpcore"):
        logging.getLogger(logger).setLevel(logging.CRITICAL)
    async with httpx.AsyncClient(timeout=45, trust_env=False, follow_redirects=False) as remote:
        tg = Telegram(remote, os.getenv("PULSE_TELEGRAM_TOKEN", "").strip())
        if args.mode == "configure":
            await tg.configure(profile)
            print("Профиль, аватар и команды обновлены.")
            return
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{args.port}", timeout=45,
                                     trust_env=False) as api:
            await wait_for_app(api, args.wait_for_token)
            me = await startup_info(tg, "getMe", args.wait_for_token)
            print("Запускаю @" + me["username"] + ". Для остановки нажми Ctrl+C.", flush=True)
            await poll(Bot(tg, api, public), report_state if args.wait_for_token else None)


async def wait_for_app(api, container):
    # Docker Desktop restores existing containers without Compose's depends_on.
    delay = 1
    while True:
        try:
            response = await api.get("/api/health",timeout=5)
            response.raise_for_status()
            status = response.json()
            if status.get("status") == "ok" and status.get("version") == "2.0":
                return
        except (httpx.HTTPError, AttributeError, ValueError):
            pass
        if not container:
            raise ValueError("Сначала запусти Пульс через start.cmd и проверь порт.")
        if delay == 1:
            print("Ожидаю готовности сайта. Подключусь автоматически.",flush=True)
        await asyncio.sleep(delay)
        delay = min(delay * 2,10)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except (ValueError, TelegramError) as err:
        sys.exit(str(err) if type(err) in {ValueError, TelegramError} else "Проверь настройки клиента.")
    except Exception:
        sys.exit("Не удалось запустить клиент. Проверь окружение Python и настройки по TELEGRAM.md.")
