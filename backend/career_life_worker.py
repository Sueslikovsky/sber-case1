"""Opt-in alerts for the private Telegram worker, isolated from the account store."""
from pathlib import Path
import asyncio
import os
import re
import secrets
import time

import httpx
from pulse_bot_transport import TelegramError

# This is the only shared directory between the web and bot containers.
# Neither the database credentials nor the Telegram token cross this boundary.
CHANNEL = Path(__file__).resolve().parent / ".runtime" / "notify" / "channel.key"
API = "/api/v1/cabinet/life/worker/"
CODE = r"news_[a-zA-Z0-9_-]{22}"


def heartbeat():
    CHANNEL.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    try:
        fd = os.open(CHANNEL,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        CHANNEL.touch()
    else:
        with os.fdopen(fd,"w",encoding="ascii") as f:
            f.write(secrets.token_hex(32))


def secret():
    try:
        if time.time()-CHANNEL.stat().st_mtime < 120:
            key=CHANNEL.read_text(encoding="ascii")
            if re.fullmatch(r"[a-f0-9]{64}",key):
                return key
    except (OSError, UnicodeError):
        pass
    return ""


async def call(bot, command, **data):
    key=secret()
    if not key:
        raise ValueError("Уведомления сейчас недоступны. Проверь подписки в кабинете.")
    res=await bot.api.post(API+command,json=data,headers={"X-Pulse-Worker":key},timeout=8)
    if res.status_code==410:
        raise ValueError("Этот код истёк или уже использован. Запроси новый на сайте.")
    res.raise_for_status()
    return res.json()


async def alerts(bot, chat, argument):
    if argument=="off":
        await call(bot,"unlink",chat=chat)
        return await bot.telegram.send(chat,"Уведомления в Telegram отключены. Подписки остались на сайте.")
    if not re.fullmatch(CODE,argument):
        return await bot.telegram.send(chat,"Открой подписки на сайте и получи команду с одноразовым кодом. Отключить — /alerts off.")
    await call(bot,"claim",chat=chat,code=argument)
    await bot.telegram.send(chat,"Буду присылать новые публикации по твоим подпискам. Отключить — /alerts off.")


async def deliver(bot):
    # The server consumes each notice atomically before Telegram can receive it.
    # An ambiguous transport failure must never send a duplicate. The website retains the notice.
    notices=await call(bot,"consume")
    for item in notices:
        try:
            await bot.telegram.send(item["chat"],item["text"]+"\n"+item["url"]+"\n\nОтключить — /alerts off")
        except TelegramError:
            continue


async def run(bot):
    await asyncio.sleep(1)
    while True:
        try:
            heartbeat()
            # Do not delay the bot's first getUpdates request or block conversations.
            await asyncio.sleep(25)
            await deliver(bot)
        except (OSError, ValueError, httpx.HTTPError):
            await asyncio.sleep(10)
