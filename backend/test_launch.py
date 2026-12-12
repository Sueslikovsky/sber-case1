"""Local launcher and cloud connectors. No credentials, real accounts or external I/O."""
import argparse
import asyncio
from contextlib import contextmanager
import importlib.util
import os
import sys

import httpx
import pytest

import gigachat
import pulse_bot
from coach import Coach
from pulse_env import KEYS, ROOT, read_config, settings


spec = importlib.util.spec_from_file_location("launcher", ROOT / "start.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    for name in KEYS | {"PULSE_LLAMA_URL", "PULSE_CABINET_POSTGRES", "PGPASSWORD"}:
        monkeypatch.delenv(name, raising=False)


def test_make_an_env_once_and_keep_secrets(tmp_path):
    path = tmp_path / ".env"
    (tmp_path / ".env.example").write_text("PULSE_DATABASE_MODE=postgres\nPULSE_DB_PASSWORD=\n"
        "PULSE_TELEGRAM_TOKEN=1234:abc\nGIGACHAT_CREDENTIALS='fake+test=='\n", encoding="utf-8-sig")
    config = settings(path, initialize=True)
    assert len(config["PULSE_DB_PASSWORD"])==64
    assert settings(path,initialize=True)==config
    assert config["GIGACHAT_CREDENTIALS"]=="fake+test=="
    assert config["PULSE_TELEGRAM_TOKEN"]=="1234:abc"
    assert config["PULSE_DB_PASSWORD"] not in (tmp_path/".env.example").read_text()


def test_literal_env_and_safe_errors(tmp_path,monkeypatch):
    path=tmp_path/".env"
    path.write_text('GIGACHAT_ACCESS_TOKEN="Bearer x.y-z" # test\nPULSE_PORT=9876\n'
                    'PYTHONPATH=fake\nGIGACHAT_CA_BUNDLE=C:\\new\\test.pem\n',encoding="utf-8-sig")
    monkeypatch.setenv("PULSE_PORT","9999")
    assert settings(path)=={"GIGACHAT_ACCESS_TOKEN":"Bearer x.y-z","PULSE_PORT":"9999",
                            "GIGACHAT_CA_BUNDLE":r"C:\new\test.pem"}
    for case in ["bad secret","PULSE_PORT=secret\nPULSE_PORT=secret", 'GIGACHAT_CREDENTIALS="secret']:
        path.write_text(case,encoding="utf-8")
        with pytest.raises(ValueError) as err:
            read_config(path)
        assert "secret" not in str(err.value)


def test_local_disabled_and_explicit_sqlite(monkeypatch):
    monkeypatch.setenv("PULSE_LLAMA_URL","http://127.0.0.1:8000")
    env=launcher.service_env({"PULSE_NO_MODEL":"1","PULSE_DATABASE_MODE":"sqlite"})
    with launcher.language_model(env) as web:
        assert "PULSE_LLAMA_URL" not in web
        assert "PULSE_CABINET_POSTGRES" not in web
    with pytest.raises(ValueError):
        launcher.service_env({"PULSE_DATABASE_MODE":"typo"})


def test_default_host_ports(monkeypatch):
    monkeypatch.setattr(launcher,"settings",lambda **kw:{})
    probed=[]
    monkeypatch.setattr(launcher,"health",lambda url: probed.append(url) or {"mode":"local"})
    monkeypatch.setattr(sys,"argv",["start.py","--check"])
    assert launcher.main()==0 and probed==["http://127.0.0.1:8784/"]
    env=launcher.service_env({"PULSE_DATABASE_MODE":"postgres","PULSE_DB_PASSWORD":"test-only"})
    assert "port=55433" in env["PULSE_CABINET_POSTGRES"]


def test_demo_ignores_external_db_and_does_not_read_config(monkeypatch, tmp_path):
    monkeypatch.setenv("PULSE_CABINET_POSTGRES", "not-a-real-connection")
    monkeypatch.setenv("PULSE_TELEGRAM_TOKEN", "bot-test")
    monkeypatch.setenv("GIGACHAT_CREDENTIALS","test")
    monkeypatch.setattr(launcher, "settings", lambda **kw: pytest.fail("demo must not read .env"))
    monkeypatch.setattr(launcher, "health", lambda url: None)
    monkeypatch.setattr(launcher, "prepare_python", lambda: None)
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    (tmp_path/"frontend/dist").mkdir(parents=True)
    (tmp_path/"frontend/dist/index.html").touch()
    monkeypatch.setattr(launcher, "start_postgres", lambda *args: pytest.fail("demo uses SQLite"))
    monkeypatch.setattr(sys,"argv",["start.py","--all","--demo-documents","--no-browser"])
    def run(config,env,options,url):
        assert not options.all and url=="http://127.0.0.1:8794/"
        assert "PULSE_CABINET_POSTGRES" not in env
        assert "GIGACHAT_CREDENTIALS" not in env and "PULSE_TELEGRAM_TOKEN" not in env
        assert env["PULSE_CABINET_DB"].endswith("event-document-demo.sqlite3")
        assert env["PULSE_EVENTS_PATH"].endswith("events-document-demo.json")
        return "demo"
    monkeypatch.setattr(launcher, "run_site", run)
    class Socket:
        def __enter__(self): return self
        def __exit__(self, *exc): pass
        def bind(self,addr): assert addr==("127.0.0.1",8794)
    monkeypatch.setattr(launcher.socket,"socket",Socket)
    assert launcher.main()=="demo"


@pytest.mark.parametrize("with_bot",[True,False])
def test_one_launcher_couples_processes_and_separates_secrets(monkeypatch,with_bot,capsys):
    monkeypatch.setenv("PULSE_LLAMA_URL","http://127.0.0.1:7200")
    monkeypatch.setenv("PULSE_HR_TOKEN","private-hr")
    config={"GIGACHAT_CREDENTIALS":"private-auth","PULSE_DB_PASSWORD":"private-db",
            "PULSE_DATABASE_MODE":"postgres","PULSE_DB_PORT":"55433"}
    if with_bot:
        config["PULSE_TELEGRAM_TOKEN"]="private-bot"
    web=launcher.service_env(config)
    assert "private-db" not in web["PULSE_CABINET_POSTGRES"]
    assert "port=55433" in web["PULSE_CABINET_POSTGRES"]
    assert web["PULSE_DB_PASSWORD"]=="private-db"
    assert "PULSE_LLAMA_URL" not in web
    ready=[]
    closed=[]
    class Process:
        returncode=0
        def poll(self):
            return 0 if ready else None

    @contextmanager
    def spawn(args,env,cwd):
        assert "private" not in repr(args)
        is_bot="backend/pulse_bot.py" in args
        if is_bot:
            assert ready==["web"]
            assert env["PULSE_TELEGRAM_TOKEN"]=="private-bot"
            assert not any(k in env for k in ("GIGACHAT_CREDENTIALS","PULSE_DB_PASSWORD",
                        "PULSE_CABINET_POSTGRES","PULSE_HR_TOKEN"))
            assert args[-3:]==["run","--port","9876"]
            ready.append("bot")
        else:
            assert "PULSE_TELEGRAM_TOKEN" not in env
            assert env["GIGACHAT_CREDENTIALS"]=="private-auth"
            assert "main:app" in args
        yield Process()
        closed.append("bot" if is_bot else "web")

    def get_health(url):
        assert url=="http://127.0.0.1:9876/"
        ready.append("web")
        return {"mode":"gigachat","database":"postgres"}

    monkeypatch.setattr(launcher,"process",spawn)
    monkeypatch.setattr(launcher,"health",get_health)
    options=argparse.Namespace(port=9876,no_browser=True,all=True)
    launcher.run_site(config,web,options,"http://127.0.0.1:9876/")
    assert closed==(["bot","web"] if with_bot else ["web"])
    assert "private" not in capsys.readouterr().out


@pytest.mark.parametrize("temporary",[True,False])
def test_cloud_priority_and_auth_refresh(monkeypatch,temporary):
    calls=[]
    def mock(request):
        calls.append(str(request.url))
        if str(request.url)==gigachat.OAUTH:
            assert not temporary
            assert request.headers["Authorization"]=="Basic abc=="
            return httpx.Response(200,json={"access_token":"fake-token","expires_at":9999999999999})
        assert str(request.url)==gigachat.CHAT
        assert request.headers["Authorization"]=="Bearer fake-token"
        if calls.count(gigachat.CHAT)==1:
            return httpx.Response(401)
        return httpx.Response(200,json={"choices":[{"message":{"content":"1"},"finish_reason":"stop"}]})
    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:client(transport=httpx.MockTransport(mock),**kw))
    monkeypatch.setenv("PULSE_LLAMA_URL","http://127.0.0.1:8000")
    monkeypatch.setenv("GIGACHAT_ACCESS_TOKEN" if temporary else "GIGACHAT_CREDENTIALS",
                       "Bearer fake-token" if temporary else "Basic abc==")
    g=gigachat.GigaChat()
    assert g.status=="pending" and Coach(g).engine=="gigachat"
    async def run():
        assert await g.complete("test","test") is None
        assert g.status=="unauthorized"
        assert await g.complete("test","test")=="1"
        assert await g.complete("test","test")=="1"
    asyncio.run(run())
    assert calls.count(gigachat.OAUTH)==(0 if temporary else 2)
    assert g.status=="ok"


def test_bot_reads_env_and_uses_same_api(tmp_path,monkeypatch,capsys):
    path=tmp_path/".env"
    token="12345:"+"a"*30
    path.write_text(f"PULSE_PORT=9890\nPULSE_TELEGRAM_TOKEN={token}\n",encoding="utf-8")
    monkeypatch.setattr("pulse_env.settings",lambda:settings(path))
    monkeypatch.setattr(sys,"argv",["pulse_bot.py","run"])
    calls=[]
    def mock(request):
        if request.url.host=="127.0.0.1":
            assert request.url.port==9890 and request.url.path=="/api/health"
            calls.append("health")
            return httpx.Response(200,json={"status":"ok","version":"2.0"})
        assert request.url.host=="api.telegram.org" and request.url.path==f"/bot{token}/getMe"
        calls.append("getMe")
        return httpx.Response(200,json={"ok":True,"result":{"username":"fake_bot"}})
    async def poll(bot, status=None):
        assert status is None
        calls.append("poll")
    monkeypatch.setattr(pulse_bot,"poll",poll)
    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:client(transport=httpx.MockTransport(mock),**kw))
    monkeypatch.setattr(pulse_bot.os,"environ",os.environ.copy())
    asyncio.run(pulse_bot.main())
    assert calls==["health","getMe","poll"]
    assert token not in capsys.readouterr().out
