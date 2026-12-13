"""Idempotency for interrupted sends. No transcript or user text is persisted."""
import asyncio
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future

from fastapi import HTTPException
import economy

# The app runs with a single worker. Keep one short window of answered requests,
# never a shared semantic cache of other users' questions.
_lock = threading.Lock()
_pending = {}
_recent = OrderedDict()


def _conflict():
    raise HTTPException(409, "Запрос с таким номером уже использован. Отправь новый вопрос.")


def _expire(key, timestamp):
    with _lock:
        item = _recent.get(key)
        if item and item[0] == timestamp:
            _recent.pop(key, None)


async def once(client_id, run):
    turn = economy.current.get()
    if not client_id or not turn:
        return await run()
    key = economy.digest("retry", turn.sid, client_id)
    now = time.monotonic()
    with _lock:
        while _recent and next(iter(_recent.values()))[0] <= now - 90:
            _recent.popitem(last=False)
        if key in _recent:
            _, fingerprint, answer = _recent[key]
            if fingerprint != turn.fingerprint:
                _conflict()
            turn.hits += 1
            return answer
        producer = key not in _pending
        if producer:
            _pending[key] = (turn.fingerprint, Future())
        fingerprint, future = _pending[key]
        if fingerprint != turn.fingerprint:
            _conflict()
    if not producer:
        value = await asyncio.shield(asyncio.wrap_future(future))
        if value is None:
            raise HTTPException(503, "Первый запрос прервался. Попробуй ещё раз.")
        turn.hits += 1
        return value
    try:
        answer = await run()
        stamp = time.monotonic()
        with _lock:
            _recent[key] = (stamp, fingerprint, answer)
            if len(_recent) > 160:
                _recent.popitem(last=False)
        asyncio.get_running_loop().call_later(90, _expire, key, stamp)
        future.set_result(answer)
        return answer
    finally:
        with _lock:
            _pending.pop(key, None)
        if not future.done():
            future.set_result(None)
