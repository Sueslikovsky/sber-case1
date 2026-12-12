"""Configuration for the Windows launchers. Never load a file at import time."""
from pathlib import Path
import os
import re
import secrets

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".env"
BOT_KEYS = {
    "PULSE_TELEGRAM_TOKEN", "PULSE_TELEGRAM_NAME", "PULSE_TELEGRAM_DESCRIPTION",
    "PULSE_TELEGRAM_SHORT_DESCRIPTION", "PULSE_TELEGRAM_AVATAR", "PULSE_PUBLIC_BASE_URL", "PULSE_PORT",
}
APP_KEYS = {
    "GIGACHAT_CREDENTIALS", "GIGACHAT_ACCESS_TOKEN", "GIGACHAT_SCOPE", "GIGACHAT_MODEL",
    "GIGACHAT_CA_BUNDLE", "PULSE_TELEGRAM_USERNAME", "PULSE_PUBLIC_BASE_URL",
    "PULSE_NO_MODEL", "PULSE_EVENTS_PATH", "PULSE_OPPORTUNITIES_PATH", "PULSE_EMBED_ORIGINS",
    "PULSE_HR_TOKEN", "PULSE_CABINET_PARTNER",
    "PULSE_SESSION_TOKEN_LIMIT", "PULSE_PRICE_PER_1K", "PULSE_CACHE_TTL",
}
DB_KEYS = {"PULSE_DB_PORT", "PULSE_DATABASE_MODE", "PULSE_DB_PASSWORD"}
KEYS = APP_KEYS | BOT_KEYS | DB_KEYS


def read_config(path=CONFIG):
    """Literal KEY=value, with optional surrounding quotes. No shell expansion."""
    if not path.exists():
        return {}
    values = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[a-zA-Z_]\w*", key):
            raise ValueError(f"В строке {number} файла .env нужна запись ИМЯ=значение.")
        if key not in KEYS:
            continue
        if key in values:
            raise ValueError(f"В .env повторяется поле {key}.")
        value = value.strip()
        if value.startswith(("'", '"')):
            end = value.rfind(value[0])
            if end < 1 or not re.fullmatch(r"\s*(?:#.*)?", value[end+1:]):
                raise ValueError(f"Проверь кавычки в строке {number} файла .env.")
            value = value[1:end]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        if "\0" in value:
            raise ValueError(f"Недопустимый символ в строке {number} файла .env.")
        values[key] = value
    return values


def settings(path=CONFIG, *, initialize=False):
    """Use process overrides. Create a per-installation password on first launch."""
    if initialize and not path.exists():
        with path.open("x", encoding="utf-8") as output:
            output.write(path.with_name(".env.example").read_text(encoding="utf-8-sig"))
    config = read_config(path)
    config.update({k: os.environ[k] for k in KEYS if k in os.environ and (k!="PULSE_DB_PASSWORD" or os.environ[k])})
    if initialize and config.get("PULSE_DATABASE_MODE") == "postgres" and not config.get("PULSE_DB_PASSWORD"):
        password = secrets.token_hex(32)
        text = path.read_text(encoding="utf-8-sig")
        text, replaced = re.subn(r"(?m)^[ \t]*PULSE_DB_PASSWORD[ \t]*=.*$",
                                 "PULSE_DB_PASSWORD=" + password, text)
        if not replaced:
            text += "\nPULSE_DB_PASSWORD=" + password + "\n"
        tmp = path.with_name(".env." + secrets.token_hex(6))
        with tmp.open("x", encoding="utf-8") as output:
            output.write(text)
        tmp.replace(path)
        config["PULSE_DB_PASSWORD"] = password
    return config


def port_number(config, key, default):
    port = config.get(key) or str(default)
    if not re.fullmatch("[0-9]{1,5}", port) or not 1024 <= int(port) <= 65535:
        raise ValueError(f"Для {key} укажи порт от 1024 до 65535.")
    return int(port)


def child_env(config, allowed):
    # Do not forward the bot token to the API, or model/DB credentials to Telegram.
    env = {k:v for k,v in os.environ.items()
           if k not in KEYS and k not in {"PGPASSWORD", "PULSE_CABINET_POSTGRES", "PULSE_LLAMA_URL"}}
    env.update({k: v for k, v in config.items() if k in allowed and v})
    return env
