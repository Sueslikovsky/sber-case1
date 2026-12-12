"""Offline Telegram flow against the real ASGI service and fake Bot API."""
import asyncio
from datetime import date
import json
import shutil
import subprocess

import httpx
import pytest

import events
import main
from pulse_bot import Bot
from pulse_bot_transport import COMMANDS, Profile, Telegram, TelegramError, decode_ogg


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("PULSE_EVENTS_PATH", raising=False)
    monkeypatch.delenv("PULSE_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setattr(events, "today", lambda: date(2026, 12, 12))
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(main.app.state.coach, "local", "")


class FakeTelegram:
    def __init__(self):
        self.messages = []
        self.files = []
        self.callbacks = []

    async def call(self, method, **args):
        assert method == "answerCallbackQuery"
        self.callbacks.append(args)

    async def send(self, chat_id, text, buttons=()):
        assert len(text) <= 4096
        assert all(len(entry["callback_data"].encode()) <= 64 for row in buttons for entry in row)
        self.messages.append((chat_id, text, buttons))

    async def document(self, chat_id, filename, content, mime):
        self.files.append((chat_id, filename, content, mime))

    async def voice(self, voice):
        return bytes(32000)


class Chat(Bot):
    async def say(self, text, chat=1, **fields):
        await self.handle({"message": {"chat": {"id": chat, "type": "private"},
                                       "from": {"id": chat}, "text": text, **fields}})

    def button(self, action):
        return next(key for key, value in self.sessions[1].buttons.items() if value == action)

    async def press(self, action, chat=1):
        callback = action if isinstance(action, str) else self.button(action)
        await self.handle({"callback_query": {"id": "evt", "data": callback, "from": {"id": chat},
                            "message": {"chat": {"id": chat, "type": "private"}}}})

    async def complete(self):
        for text in ("/start", "Подходит ли мне аналитика", "Найти причину в цифрах",
                     "Сводные таблицы в Excel", "С помощью графика", "Учиться у наставника"):
            await self.say(text)
        assert self.sessions[1].review
        await self.press(("build",))
        assert len(self.sessions[1].plan["tracks"]) == 2


def scenario(fn):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url="http://testserver") as client:
            await fn(Chat(FakeTelegram(), client, "https://pulse.example"))
    asyncio.run(run())


def test_interview_privacy_back_stale_callbacks_and_forget():
    async def run(bot):
        await bot.say("/start", chat=2, **{"from": {"id": 3}})
        assert not bot.sessions
        await bot.say("/start")
        await bot.say("/start", chat=2)
        token = bot.button(("answer", "Подходит ли мне аналитика"))
        await bot.press(token, chat=2)
        assert not bot.sessions[2].answers
        await bot.say("Моя почта person@example.org")
        assert not bot.sessions[1].answers and "Убери" in bot.telegram.messages[-1][1]
        await bot.press(token)
        await bot.press(token)
        assert len(bot.sessions[1].answers) == 1
        await bot.say("/back")
        assert bot.sessions[1].question["id"] == "goal"
        await bot.say("/forget")
        assert 1 not in bot.sessions
        bot.sessions[2].updated -= 86401
        bot.expire()
        assert not bot.sessions
    scenario(run)


def test_two_roles_fixed_choices_adjust_and_portable_files():
    async def run(bot):
        await bot.complete()
        s = bot.sessions[1]
        for t in s.plan["tracks"]:
            key = t["id"]
            await bot.say("/map")
            await bot.press(("select", key))
            assert s.selected == key
            assert "https://pulse.example/api/v1/catalog/" in bot.telegram.messages[-1][1]
            await bot.press(("scene",))
            stale = bot.button(("choose", 1))
            await bot.press(("choose", 0))
            await bot.press(stale)
            assert s.played[key] == [0] and "устарела" in bot.telegram.callbacks[-1]["text"]
            await bot.say("2")
            await bot.say("1")
            assert not s.trying and s.played[key] == [0, 1, 0]
            old = s.plan["signature"]
            await bot.press(("adjust",))
            assert old == s.plan["signature"] and s.proposal
            await bot.press(("accept",))
            assert old != s.plan["signature"] and s.played[key] == [0, 1, 0]
            await bot.say("/try")
            assert "Результат" in bot.telegram.messages[-1][1]
        await bot.say("/steps")
        await bot.press(("pdf",))
        await bot.press(("pptx",))
        await bot.press(("calendar",))
        files = [x[2] for x in bot.telegram.files]
        assert len(files) == 3 and files[0].startswith(b"%PDF") and files[1].startswith(b"PK")
        assert b"BEGIN:VCALENDAR" in files[2]
        await bot.press(("resume",))
        assert bot.telegram.files[-1][1] == "pulse-resume.pdf"
        assert bot.telegram.files[-1][2].startswith(b"%PDF")
        await bot.say("/refresh")
        assert all(len(x) == 3 for x in s.played.values())
    scenario(run)


def test_followup_requires_confirmation_and_preserves_steps():
    async def run(bot):
        await bot.complete()
        s = bot.sessions[1]
        await bot.say("Почему вторая роль?")
        assert s.plan["tracks"][1]["title"] in bot.telegram.messages[-1][1]
        await bot.say("/steps")
        sid = s.track["steps"][0]["id"]
        await bot.press(("toggle", sid))
        assert s.done[s.selected] == [sid]
        await bot.say("Осталось 2 часа в неделю")
        assert not s.track.get("hours") and s.proposal
        await bot.press(("reject",))
        assert not s.track.get("hours") and not s.proposal
        await bot.say("У меня 1 час в неделю")
        await bot.press(("accept",))
        assert s.track["hours"] == 1 and s.done[s.selected] == [sid]
        assert "Неделя" in bot.telegram.messages[-1][1]
        await bot.say("/feed")
        assert "Подборка" in bot.telegram.messages[-1][1]
        await bot.say("/reset")
        await bot.press(("new",))
        assert not bot.sessions[1].answers and bot.sessions[1].question["id"] == "goal"
    scenario(run)


def test_empty_catalog_and_schedule(monkeypatch):
    import trajectory
    monkeypatch.setattr(trajectory, "CATALOG", {})
    monkeypatch.setattr(events, "schedule", lambda *args: [])
    async def run(bot):
        await bot.complete()
        await bot.say("/steps")
        assert "в каталоге пока нет" in bot.telegram.messages[-1][1]
        await bot.say("/try")
        assert "1 из 3" in bot.telegram.messages[-1][1]
        assert "3. " in bot.telegram.messages[-1][1]
        await bot.say("/calendar")
        assert "Нет предстоящего события" in bot.telegram.messages[-1][1]
        assert not bot.telegram.files
    scenario(run)


def test_voice_waits_for_confirmation(monkeypatch):
    import voice
    monkeypatch.setattr(voice, "recognize", lambda pcm: ("Хочу заниматься аналитикой", "test"))
    async def run(bot):
        await bot.say("/start")
        await bot.say("", voice={"file_id": "test"})
        assert not bot.sessions[1].answers
        await bot.press(("dictated",))
        assert bot.sessions[1].answers[0]["text"] == "Хочу заниматься аналитикой"
    scenario(run)


def test_skills_results_and_paused_feed():
    async def run(bot):
        await bot.complete()
        s = bot.sessions[1]
        await bot.say("/skills")
        for choice in (1, 0, 1):
            await bot.press(("skills", choice))
        assert s.proposal and "communication" not in s.track
        await bot.press(("accept",))
        assert s.track["communication"] == 3 and s.track["exercise"]
        await bot.say("Пауза")
        await bot.press(("accept",))
        await bot.say("/feed")
        assert "на паузе" in bot.telegram.messages[-1][1]
        await bot.say("Возобновить план")
        await bot.press(("accept",))
        await bot.say("Покажи мероприятия")
        assert "https://" in bot.telegram.messages[-1][1]
    scenario(run)


def test_transfer_signed_plan_once_and_preserve_selection(monkeypatch):
    import pulse_bot_link as link
    monkeypatch.setattr(link, "_pending", {})
    monkeypatch.setenv("PULSE_TELEGRAM_USERNAME", "@pulse_trial_bot")
    async def run(bot):
        await bot.complete()
        s = bot.sessions[1]
        await bot.press(("select", s.plan["tracks"][1]["id"]))
        await bot.press(("toggle", s.track["steps"][0]["id"]))
        response = await bot.post("telegram/code", s.payload())
        meta = response.json()
        assert response.headers["cache-control"] == "no-store"
        assert meta["expires_in"] == 300 and meta["username"] == "pulse_trial_bot"
        assert meta["code"].startswith("tg_") and len(meta["code"]) == 25
        assert len(link._pending) == 1 and meta["code"] not in str(link._pending)
        command = "/link " + meta["code"]
        await bot.say(command, chat=2)
        linked = bot.sessions[2]
        assert linked.payload() == s.payload() and not linked.answers
        assert not link._pending
        await bot.say(command, chat=3)
        assert "Код недействителен" in bot.telegram.messages[-1][1]
        assert not bot.sessions[3].plan
        await bot.say("/refresh", chat=2)
        assert "с сайта" in bot.telegram.messages[-1][1]
        assert linked.plan["signature"] == s.plan["signature"]
        await bot.say("/link cabinet_123456", chat=2)
        assert "ключ кабинета" in bot.telegram.messages[-1][1]
        data = (await bot.post("telegram/code", s.payload())).json()
        await bot.say("/link " + data["code"], chat=2)
        assert linked.incoming and linked is bot.sessions[2]
        action = next(k for k, v in linked.buttons.items() if v == ("import",))
        await bot.press(action, chat=2)
        assert linked is not bot.sessions[2]
    scenario(run)


def test_transfer_denies_tamper_cancelled_expired_and_remote(monkeypatch):
    import pulse_bot_link as link
    monkeypatch.setattr(link, "_pending", {})
    monkeypatch.setattr(link, "monotonic", lambda: 10)
    async def run(bot):
        await bot.complete()
        payload = bot.sessions[1].payload()
        invalid = {**payload, "plan": {**payload["plan"], "extra": "test"}}
        assert (await bot.api.post("/api/v1/telegram/code", json=invalid)).status_code == 409
        code = (await bot.post("telegram/code", payload)).json()["code"]
        claim = {"code": code}
        path = "/api/v1/telegram/claim"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app, client=("10.1.1.1", 123)),
                                     base_url="http://testserver") as remote:
            assert (await remote.post(path, json=claim)).status_code == 403
        assert link._pending
        await bot.post("telegram/cancel", claim)
        assert (await bot.api.post(path, json=claim)).status_code == 410
        code = (await bot.post("telegram/code", payload)).json()["code"]
        monkeypatch.setattr(link, "monotonic", lambda: 311)
        assert (await bot.api.post(path, json={"code": code})).status_code == 410
        assert not link._pending
    scenario(run)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg доступен опционально")
def test_decode_real_ogg_opus():
    raw = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                          "sine=frequency=440:duration=1", "-c:a", "libopus", "-f", "ogg", "pipe:1"],
                         check=True, capture_output=True, timeout=10).stdout
    assert 31990 < len(decode_ogg(raw)) < 32010


def test_profile_multipart_and_token_not_in_errors(monkeypatch):
    monkeypatch.setenv("PULSE_TELEGRAM_NAME", "Карьерный навигатор")
    monkeypatch.delenv("PULSE_TELEGRAM_AVATAR", raising=False)
    profile = Profile.load()
    token = "1234:" + "x" * 25
    methods = []
    def handler(request):
        method = request.url.path.split("/")[-1]
        methods.append(method)
        if method == "getMe":
            raise httpx.ReadTimeout(str(request.url))
        if method == "setMyProfilePhoto":
            assert request.headers["Content-Type"].startswith("multipart/form-data")
            assert b"attach://avatar" in request.content and profile.photograph() in request.content
        if method == "setMyCommands":
            assert {x["command"] for x in json.loads(request.content)["commands"]} == set(COMMANDS)
        if method == "setMyName":
            assert json.loads(request.content)["name"] == "Карьерный навигатор"
        return httpx.Response(200, json={"ok": True, "result": True})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            tg = Telegram(client, token)
            await tg.configure(profile)
            assert methods == ["setMyName", "setMyShortDescription", "setMyDescription",
                               "setMyCommands", "setChatMenuButton", "setMyProfilePhoto"]
            with pytest.raises(TelegramError) as err:
                await tg.call("getMe")
            assert token not in str(err.value)
            with pytest.raises(ValueError):
                Telegram(client, "")
    asyncio.run(run())
