"""Запуск локального демо из архива или папки разработки."""
import argparse
import os
import socket
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler
import venv
import webbrowser

ROOT = Path(__file__).resolve().parent
SERVER = ROOT / "backend"
VIRTUAL = SERVER / ".venv"
PYTHON = VIRTUAL / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
HTTP = build_opener(ProxyHandler({}))
sys.path.insert(0,str(SERVER))
from pulse_env import APP_KEYS, BOT_KEYS, child_env, port_number, settings


def health(url):
    try:
        with HTTP.open(url + "api/health", timeout=1) as res:
            info = json.load(res)
        if info.get("status") == "ok" and info.get("mode") in ("local", "gigachat", "qwen") and info.get("version") == "2.0":
            return info
    except (OSError, ValueError, AttributeError):
        pass
    return None


@contextmanager
def language_model(env):
    """Keep the local model on loopback. Shut it down together with the application."""
    if env.get("GIGACHAT_CREDENTIALS") or env.get("GIGACHAT_ACCESS_TOKEN") or env.get("PULSE_NO_MODEL","").lower() in ("1","true","yes"):
        env.pop("PULSE_LLAMA_URL",None)
        yield env
        return
    if env.get("PULSE_LLAMA_URL") or sys.platform!="win32":
        yield env
        return
    from model_setup import WEIGHTS, SERVER as LLAMA, MODEL_HASH, digest
    if not LLAMA.is_file() or digest(WEIGHTS)!=MODEL_HASH:
        print("Подбор по правилам. Для локальной Qwen запусти setup-qwen.cmd.")
        yield env
        return
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=str(sock.getsockname()[1])
    command=[str(LLAMA),"-m",str(WEIGHTS),"--host","127.0.0.1","--port",port,"-c","2048","-t","4",
             "-ngl","0","--parallel","1","--no-webui","--no-warmup","--log-disable"]
    url="http://127.0.0.1:"+port
    engine=subprocess.Popen(command,cwd=LLAMA.parent,creationflags=subprocess.CREATE_NO_WINDOW,env=child_env({},set()))
    try:
        for _ in range(75):
            if engine.poll() is not None:break
            try:
                with HTTP.open(url+"/health",timeout=1) as r:
                    if json.load(r).get("status")=="ok":
                        env["PULSE_LLAMA_URL"]=url
                        break
            except (OSError,ValueError):
                time.sleep(.2)
        if not env.get("PULSE_LLAMA_URL"):
            print("Не удалось запустить Qwen. Доступен подбор по правилам.")
        yield env
    finally:
        if engine.poll() is None:engine.terminate()
        engine.wait(timeout=10)


def prepare_python():
    if not PYTHON.is_file():
        venv.create(VIRTUAL, with_pip=True)
    env = child_env({},set())
    check = subprocess.run([str(PYTHON), "-c",
        "import uvicorn, main, vosk, sherpa_onnx, numpy, pptx, pypdf, docx, psycopg"],
        cwd=SERVER, env=env, stderr=subprocess.DEVNULL)
    if check.returncode:
        subprocess.run([str(PYTHON), "-m", "pip", "install", "-r", "requirements.txt"],
                       cwd=SERVER, env=env, check=True)


def service_env(config):
    env = child_env(config,APP_KEYS)
    for key in ("PULSE_EVENTS_PATH","PULSE_OPPORTUNITIES_PATH","GIGACHAT_CA_BUNDLE"):
        if env.get(key):
            env[key] = str((ROOT / env[key]).resolve())
    if os.getenv("PULSE_LLAMA_URL"):
        env["PULSE_LLAMA_URL"] = os.environ["PULSE_LLAMA_URL"]
    if env.get("GIGACHAT_CREDENTIALS") or env.get("GIGACHAT_ACCESS_TOKEN"):
        env.pop("PULSE_LLAMA_URL",None)
        if env.get("GIGACHAT_CREDENTIALS"):
            env.pop("GIGACHAT_ACCESS_TOKEN",None)
    if os.getenv("PULSE_CABINET_POSTGRES"):
        env["PULSE_CABINET_POSTGRES"] = os.environ["PULSE_CABINET_POSTGRES"]
        if os.getenv("PGPASSWORD"):
            env["PGPASSWORD"] = os.environ["PGPASSWORD"]
        elif os.getenv("PULSE_DB_PASSWORD"):
            env["PULSE_DB_PASSWORD"] = os.environ["PULSE_DB_PASSWORD"]
    elif config.get("PULSE_DATABASE_MODE","sqlite") == "postgres":
        port = port_number(config,"PULSE_DB_PORT",55433)
        env["PULSE_CABINET_POSTGRES"] = f"host=127.0.0.1 port={port} dbname=pulse user=pulse"
        env["PULSE_DB_PASSWORD"] = config["PULSE_DB_PASSWORD"]
    elif config.get("PULSE_DATABASE_MODE","sqlite") != "sqlite":
        raise ValueError("В .env укажи PULSE_DATABASE_MODE=postgres или sqlite.")
    return env


def start_postgres(config, env):
    if not os.getenv("PULSE_CABINET_POSTGRES"):
        print("Запускаю PostgreSQL в Docker…", flush=True)
        docker_env = child_env(config, {"PULSE_DB_PASSWORD", "PULSE_DB_PORT"})
        command = ["docker", "compose", "--env-file", ".env", "-f", "compose.database.yaml",
                   "up", "-d", "--wait", "--wait-timeout", "90", "postgres"]
        def run(args, timeout):
            try:
                return subprocess.run(args,cwd=ROOT,env=docker_env,stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL,timeout=timeout).returncode == 0
            except subprocess.TimeoutExpired:
                return False
            except FileNotFoundError:
                raise SystemExit("Не найден Docker. Установи Docker Desktop или выбери PULSE_DATABASE_MODE=sqlite в .env.")
        if not run(["docker","info","--format","{{.ServerVersion}}"],10):
            if sys.platform != "win32" or not run(["docker","desktop","start","--timeout","90"],100):
                raise SystemExit("Запусти Docker Desktop в режиме Linux-контейнеров и повтори запуск.")
        if not run(command, 300):
            raise SystemExit("Не удалось запустить PostgreSQL. Проверь Docker Desktop, порт PULSE_DB_PORT "
                             "и выполни docker compose -f compose.database.yaml up -d --wait postgres.")
    # Check credentials as the application user before advertising the HTTP server.
    probe = subprocess.run([str(PYTHON), "-c", "from cabinet_store import archive\n"
                            "with archive() as db: assert db.execute('SELECT 1').fetchone()[0] == 1"],
                           cwd=SERVER,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
    if probe.returncode:
        raise SystemExit("Нет соединения с PostgreSQL. Проверь адрес и исходный пароль существующей базы. "
                         "Смена PULSE_DB_PASSWORD в .env не обновляет пароль в томе.")
    print("PostgreSQL готов.", flush=True)


@contextmanager
def process(args, env, cwd):
    child = subprocess.Popen(args,env=env,cwd=cwd)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def run_site(config, env, options, url):
    command = [str(PYTHON), "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
               "--port", str(options.port), "--no-access-log"]
    with ExitStack() as stack:
        web_env = stack.enter_context(language_model(env))
        server = stack.enter_context(process(command, web_env, SERVER))
        for _ in range(150):
            if server.poll() is not None:
                raise SystemExit("Не удалось запустить Пульс. Проверь доступность порта.")
            state = health(url)
            if state:
                break
            time.sleep(.15)
        else:
            raise SystemExit("Нет ответа от FastAPI. Проверь сообщения выше.")
        print(f"Пульс работает {url} · {state['database']} · {state['mode']}",flush=True)
        if state["mode"]=="local":
            print("GigaChat не подключён. Доступен подбор по каталогу. Ключ можно добавить в .env.",flush=True)
        else:
            print("Проверить режим после первой беседы можно на " + url + "api/health",flush=True)
        bot = None
        if options.all:
            if config.get("PULSE_TELEGRAM_TOKEN"):
                bot_args = [str(PYTHON), "-u", "-B", "backend/pulse_bot.py", "run", "--port", str(options.port)]
                bot = stack.enter_context(process(bot_args, child_env(config,BOT_KEYS), ROOT))
                print("Подключаю Telegram к этому серверу…",flush=True)
            else:
                print("Telegram пропущен. Для запуска заполни PULSE_TELEGRAM_TOKEN в .env и перезапусти start-all.bat.",flush=True)
        print("Для остановки нажми Ctrl+C." + (" База в Docker останется запущенной." if state["database"]=="postgres" else ""),flush=True)
        if not options.no_browser:
            webbrowser.open(url)
        while server.poll() is None:
            if bot is not None and bot.poll() is not None:
                print("Бот остановлен. Сайт продолжает работать. Проверь токен и сообщения Telegram выше.",flush=True)
                bot = None
            time.sleep(.4)
        return server.returncode


def main():
    parser = argparse.ArgumentParser(description="Пульс для студентов")
    parser.add_argument("--all", action="store_true", help="Запустить Telegram вместе с сайтом")
    parser.add_argument("--demo-documents", action="store_true", help="Два учебных события в отдельной базе без бота и облака")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--check", action="store_true", help="Проверить уже запущенное приложение")
    parser.add_argument("--port", type=int, default=None)
    options = parser.parse_args()
    if sys.version_info < (3, 11):
        raise SystemExit("Установи Python 3.11 или новее.")
    if options.demo_documents:
        options.all = False
        config = {"PULSE_PORT":"8794", "PULSE_EVENTS_PATH":"backend/events-document-demo.json",
                  "PULSE_DATABASE_MODE":"sqlite", "PULSE_NO_MODEL":"1"}
    else:
        config = settings(initialize=not options.check)
    if options.port is None:
        options.port = port_number(config, "PULSE_PORT", 8784)
    if not 1024 <= options.port <= 65535:
        parser.error("Нужен порт от 1024 до 65535")
    url = f"http://127.0.0.1:{options.port}/"
    running = health(url)
    if running:
        print("Пульс уже работает",url,"·",running["mode"],"·",running.get("database","неизвестная БД"))
        if options.all and not options.check:
            raise SystemExit("Для запуска сайта и бота с актуальными ключами останови предыдущее окно через Ctrl+C. "
                             "Второй экземпляр бота не запущен.")
        if not (options.no_browser or options.check):
            webbrowser.open(url)
        return 0
    if options.check:
        raise SystemExit("Нет ответа от сервера Пульса.")
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1",options.port))
        except OSError:
            raise SystemExit("Порт занят. Закрой предыдущий запуск или измени PULSE_PORT в .env.")
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("В папке frontend выполни npm ci и npm run build.")
    env = service_env(config)
    if options.demo_documents:
        env.pop("PULSE_CABINET_POSTGRES",None)
        env.pop("PGPASSWORD",None)
        env.pop("PULSE_DB_PASSWORD",None)
        env["PULSE_CABINET_DB"] = str(ROOT / "tmp" / "event-document-demo.sqlite3")
        print("Проверка записи с документом. Выбери «Попробовать на примере» и направление «Аналитик SQL и VBA».")
    prepare_python()
    if env.get("PULSE_CABINET_POSTGRES"):
        start_postgres(config,env)
    return run_site(config, env, options, url)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nСайт и запущенный вместе с ним бот остановлены.")
    except UnicodeError:
        sys.exit("Сохрани файл .env в кодировке UTF-8.")
    except ValueError as exc:
        sys.exit(str(exc))
    except (OSError,subprocess.SubprocessError):
        sys.exit("Не удалось запустить сервисы. Проверь права на папку проекта, Python и Docker Desktop.")
