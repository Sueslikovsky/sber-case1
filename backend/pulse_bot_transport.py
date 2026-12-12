"""Telegram transport. Keep the token inside this process, never send it to Pulse."""
import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import httpx

API = "https://api.telegram.org"
COMMANDS = {
    "start": "Начать или продолжить беседу",
    "link": "Получить копию карты с сайта",
    "alerts": "Подписки на события и вакансии",
    "app": "Открыть мини-приложение с подписками",
    "practice": "Пройти пробное собеседование",
    "map": "Сравнить направления",
    "skills": "Проверить навыки общения",
    "try": "Примерить выбранную роль",
    "steps": "Открыть план и отметить прогресс",
    "feed": "Подборка на сегодня",
    "pdf": "Скачать карту с материалами",
    "resume": "Получить учебное резюме без контактов",
    "pptx": "Скачать редактируемую презентацию",
    "calendar": "Добавить событие в календарь",
    "refresh": "Заново собрать карту по ответам",
    "back": "Исправить последний ответ интервью",
    "reset": "Начать заново",
    "forget": "Забыть данные в памяти бота",
    "help": "Помощь и конфиденциальность",
}
DEFAULTS = {
    "name": "Пульс · Карьерный наставник",
    "short_description": "Подберём профессию по интересам. Примерь две роли и собери план обучения с материалами и событиями.",
    "description": (
        "Расскажи, что тебе нравится и какие задачи уже получались. Я предложу направления, "
        "дам попробовать рабочие ситуации и помогу наметить первые шаги.\n\n"
        "Вопросы можно задавать текстом и голосом. Карту можно забрать в PDF, а ближайшее "
        "событие добавить в календарь.\n\nДля начала нажми «Старт». ФИО, документы и контакты не нужны."
    ),
}


@dataclass
class Profile:
    texts: dict
    avatar: Path
    commands: list

    @classmethod
    def load(cls):
        texts = {}
        for key, limit in (("name", 64), ("short_description", 120), ("description", 512)):
            var = "PULSE_TELEGRAM_" + key.upper()
            value = (os.getenv(var) or DEFAULTS[key]).strip()
            if not 0 < len(value) <= limit:
                raise ValueError(f"{var} должно содержать от 1 до {limit} символов.")
            texts[key] = value
        avatar = Path(os.getenv("PULSE_TELEGRAM_AVATAR", Path(__file__).with_name("telegram-avatar.jpg")))
        commands = [{"command": name, "description": desc} for name, desc in COMMANDS.items()]
        return cls(texts, avatar, commands)

    def photograph(self):
        if not self.avatar.is_file() or self.avatar.stat().st_size > 10_000_000:
            raise ValueError("Для аватара нужен доступный JPG до 10 МБ.")
        data = self.avatar.read_bytes()
        if not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
            raise ValueError("Проверь формат аватара. Нужен JPG.")
        return data


class TelegramError(Exception):
    """No upstream URL, request, response body or token in printed exceptions."""

    def __init__(self, method, code=0, retry_after=0):
        self.code = code
        self.retry_after = retry_after
        super().__init__(f"Telegram · {method} · {code or 'ошибка подключения'}")


class Telegram:
    def __init__(self, client: httpx.AsyncClient, token: str):
        if not re.fullmatch(r"[0-9]+:[\w-]{20,}", token, re.ASCII):
            raise ValueError("Проверь PULSE_TELEGRAM_TOKEN в .env. Нужен полный токен от @BotFather.")
        self.client = client
        self._token = token

    async def call(self, method, *, files=None, **data):
        body = {"data": data, "files": files} if files else {"json": data}
        try:
            response = await self.client.post(f"{API}/bot{self._token}/{method}", **body)
            payload = response.json()
            if not payload.get("ok"):
                raise TelegramError(method, payload.get("error_code", response.status_code),
                                    payload.get("parameters", {}).get("retry_after", 0))
            return payload["result"]
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            raise TelegramError(method) from None

    async def configure(self, profile):
        jpg = profile.photograph()
        await self.call("setMyName", name=profile.texts["name"])
        await self.call("setMyShortDescription", short_description=profile.texts["short_description"])
        await self.call("setMyDescription", description=profile.texts["description"])
        await self.call("setMyCommands", commands=profile.commands, scope={"type": "all_private_chats"})
        await self.call("setChatMenuButton", menu_button={"type": "commands"})
        await self.call("setMyProfilePhoto",
                        photo=json.dumps({"type": "static", "photo": "attach://avatar"}),
                        files={"avatar": ("pulse.jpg", jpg, "image/jpeg")})

    async def send(self, chat_id, text, buttons=()):
        payload = {"chat_id": chat_id, "text": text[:3900], "link_preview_options": {"is_disabled": True}}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        await self.call("sendMessage", **payload)

    async def document(self, chat_id, filename, content, mime):
        await self.call("sendDocument", chat_id=str(chat_id), files={"document": (filename, content, mime)})

    async def voice(self, voice):
        """Limit untrusted audio size, duration, input format and decoding time."""
        if not shutil.which("ffmpeg"):
            raise ValueError("На сервере нет FFmpeg. Пока ответь текстом или нажми кнопку.")
        limit = 2_000_000
        if voice.get("duration", 31) > 30 or voice.get("file_size", 0) > limit:
            raise ValueError("Запиши голосовое сообщение до 30 секунд и до 2 МБ.")
        info = await self.call("getFile", file_id=voice["file_id"])
        path = info.get("file_path", "")
        if not re.fullmatch(r"[\w/-]+\.(?:ogg|oga|opus)", path, re.ASCII):
            raise ValueError("Ожидается голосовое сообщение Telegram.")
        raw = bytearray()
        try:
            async with self.client.stream("GET", f"{API}/file/bot{self._token}/{path}") as audio:
                audio.raise_for_status()
                async for part in audio.aiter_bytes(65536):
                    if len(raw) + len(part) > limit:
                        raise ValueError("Слишком большая запись. Сократи сообщение.")
                    raw.extend(part)
        except httpx.HTTPError:
            raise TelegramError("getFile") from None
        return await asyncio.to_thread(decode_ogg, bytes(raw))


def decode_ogg(audio):
    try:
        proc = subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "pipe",
             "-f", "ogg", "-i", "pipe:0", "-vn", "-t", "30.1", "-ac", "1",
             "-ar", "16000", "-f", "s16le", "pipe:1"],
            input=audio, capture_output=True, timeout=9, check=True,
            env={key: val for key, val in os.environ.items()
                 if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}},
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Не удалось разобрать запись. Повтори или ответь текстом.") from None
    if not 8000 <= len(proc.stdout) <= 960000:
        raise ValueError("Запиши фразу длительностью от секунды до 30 секунд.")
    return proc.stdout
