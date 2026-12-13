"""Read the secrets granted to this service and exec the configured Python entry point."""
import os
from pathlib import Path
import sys

FILES = {
    "postgres_password": "PULSE_DB_PASSWORD",
    "telegram_token": "PULSE_TELEGRAM_TOKEN",
    "gigachat_credentials": "GIGACHAT_CREDENTIALS",
    "gigachat_access_token": "GIGACHAT_ACCESS_TOKEN",
}


def load_secrets(folder=Path("/run/secrets")):
    for filename, variable in FILES.items():
        path = folder / filename
        if path.is_file():
            value = path.read_text(encoding="utf-8-sig").rstrip("\r\n")
            if "\x00" in value or "\r" in value or "\n" in value:
                raise SystemExit(f"{variable} must be a single line")
            if value:
                os.environ[variable] = value


if __name__ == "__main__":
    load_secrets()
    if sys.argv[1:3] == ["-m", "uvicorn"] and not os.getenv("PULSE_METHOD_TOKEN"):
        from methodology import init_key
        from progress import init_lms_key
        init_key()
        init_lms_key()
    if sys.argv[1:3] == ["-m", "uvicorn"] and os.environ.get("PULSE_CABINET_POSTGRES"):
        from cabinet_store import HOME, init_hr
        if not (HOME / "hr.key").exists() and not os.getenv("PULSE_HR_TOKEN"):
            init_hr()
    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
