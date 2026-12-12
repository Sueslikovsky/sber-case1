"""The optional container mode must never poll with absent or rejected credentials."""
import asyncio
import logging

import httpx
import pytest

import pulse_bot
import pulse_env


ARGS = ["run", "--port", "8783", "--wait-for-token"]
TOKEN = "123456:" + "fake_token_for_an_offline_test"


def test_container_recovers_after_cold_start(monkeypatch):
    delays = []
    responses = iter([503,503,200])
    async def simulate(request):
        return httpx.Response(next(responses),json={"status":"ok","version":"2.0"})
    async def short_wait(delay):
        delays.append(delay)
    async def run():
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8783",transport=httpx.MockTransport(simulate)) as api:
            await pulse_bot.wait_for_app(api,True)
    monkeypatch.setattr(pulse_bot.asyncio,"sleep",short_wait)
    asyncio.run(run())
    assert delays == [1,2]


@pytest.fixture
def state(monkeypatch, tmp_path):
    target = tmp_path / "pulse-bot-state"
    target.write_text("ready", encoding="ascii")  # Left by a previous process.
    monkeypatch.setattr(pulse_bot, "STATE_FILE", target)
    monkeypatch.setattr(pulse_env, "settings", lambda: {})
    monkeypatch.delenv("PULSE_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("PULSE_PUBLIC_BASE_URL", raising=False)
    for name in ("httpx", "httpcore"):
        logger = logging.getLogger(name)
        monkeypatch.setattr(logger, "level", logger.level)
    return target


def fake_transport(monkeypatch, handler):
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **opts: client(transport=httpx.MockTransport(handler), **opts))


async def observe(state, *expected):
    task = asyncio.create_task(pulse_bot.main(ARGS))
    try:
        # The client yields to the event loop only at the first network wait or at idle.
        for _ in range(50):
            await asyncio.sleep(0)
            if task.done():
                await task
                pytest.fail("Container unexpectedly exited")
            if state.exists() and state.read_text(encoding="ascii") in expected:
                break
        assert state.read_text(encoding="ascii") in expected
        await asyncio.sleep(.01)
        assert not task.done()
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.parametrize("token", ["", "   "])
def test_wait_stays_idle_without_any_http_client(state, monkeypatch, capsys, token):
    monkeypatch.setenv("PULSE_TELEGRAM_TOKEN", token)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: pytest.fail("HTTP client constructed"))
    asyncio.run(observe(state, "waiting_token"))
    logs = capsys.readouterr().out
    assert "start-all.bat" in logs and "docker compose up -d --force-recreate telegram" in logs
    assert logs.count("PULSE_TELEGRAM_TOKEN") == 1
    assert "Запускаю @" not in logs


def test_rejected_format_is_terminal_and_does_not_log_secret(state, monkeypatch, capsys):
    monkeypatch.setenv("PULSE_TELEGRAM_TOKEN", "invalid-but-private")
    fake_transport(monkeypatch, lambda req: pytest.fail("Network with invalid token"))
    asyncio.run(observe(state, "error"))
    capture = capsys.readouterr()
    assert "invalid-but-private" not in capture.out + capture.err
    assert "PULSE_TELEGRAM_TOKEN" in capture.out


@pytest.mark.parametrize("failure,code", [("getMe", 401), ("getWebhookInfo", 403),
                                          ("getUpdates", 409), ("getUpdates", 401)])
def test_bad_credentials_or_conflict_stop_polling(state, monkeypatch, capsys, failure, code):
    monkeypatch.setenv("PULSE_TELEGRAM_TOKEN", TOKEN)
    calls = []

    async def api(request):
        name = request.url.path.split("/")[-1]
        calls.append(name)
        if name == "health":
            assert request.url.host == "127.0.0.1" and request.url.port == 8783
            return httpx.Response(200, json={"status": "ok", "version": "2.0"})
        if name == failure:
            return httpx.Response(code, json={"ok": False, "error_code": code, "description": TOKEN})
        result = {"username": "pulse_bot"} if name == "getMe" else {"url": ""}
        return httpx.Response(200, json={"ok": True, "result": result})

    fake_transport(monkeypatch, api)
    asyncio.run(observe(state, "error"))
    assert calls[-1] == failure and calls.count(failure) == 1
    capture = capsys.readouterr()
    assert TOKEN not in capture.out + capture.err


def test_ready_requires_valid_api_login_and_no_webhook(state, monkeypatch):
    monkeypatch.setenv("PULSE_TELEGRAM_TOKEN", TOKEN)
    calls = []

    async def api(request):
        name = request.url.path.split("/")[-1]
        calls.append((name, state.read_text(encoding="ascii")))
        if name == "health":
            return httpx.Response(200, json={"status": "ok", "version": "2.0"})
        if name == "getUpdates":
            await asyncio.Event().wait()
        result = {"username": "pulse_bot"} if name == "getMe" else {"url": ""}
        return httpx.Response(200, json={"ok": True, "result": result})

    fake_transport(monkeypatch, api)
    asyncio.run(observe(state, "ready"))
    assert calls == [("health", "starting"), ("getMe", "starting"), ("getWebhookInfo", "starting"),
                     ("getUpdates", "ready")]


@pytest.mark.parametrize("method", ["getMe","getWebhookInfo"])
def test_network_recovers_without_restarting_bot(monkeypatch,method):
    sleeps = []
    failures = iter([(0,0),(503,0),(429,10),None])
    class Client:
        async def call(self, operation):
            assert operation == method
            failure = next(failures)
            if failure:
                raise pulse_bot.TelegramError(operation,*failure)
            return {"ok":True}
    async def record(delay):
        sleeps.append(delay)
    monkeypatch.setattr(pulse_bot.asyncio,"sleep",record)
    assert asyncio.run(pulse_bot.startup_info(Client(),method,True)) == {"ok":True}
    assert sleeps == [1,2,10]


def test_normal_mode_does_not_create_or_remove_state(state, monkeypatch):
    fake_transport(monkeypatch, lambda req: pytest.fail("Unexpected network access"))
    with pytest.raises(ValueError, match="PULSE_TELEGRAM_TOKEN"):
        asyncio.run(pulse_bot.main(["run", "--port", "8783"]))
    assert state.read_text(encoding="ascii") == "ready"
    with pytest.raises(SystemExit):
        asyncio.run(pulse_bot.main(["configure", "--wait-for-token"]))
    assert state.read_text(encoding="ascii") == "ready"
