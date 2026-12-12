"""A signing key shared across app restarts, kept outside public files and archives."""
import os
from pathlib import Path
import secrets


def signing_key():
    configured = os.environ.get("PULSE_SIGNING_KEY")
    if configured:
        return configured.encode()
    home = Path(__file__).resolve().parent / ".runtime"
    home.mkdir(mode=0o700, exist_ok=True)
    file = home / "signing.key"
    if not file.exists():
        temp = home / ("signing-" + secrets.token_hex(10) + ".key")
        with temp.open("xb") as fp:
            os.chmod(temp, 0o600)
            fp.write(secrets.token_bytes(32))
        try:
            # Publish atomically, including if two workers start at the same time.
            os.link(temp, file)
        except FileExistsError:
            pass
        finally:
            temp.unlink(missing_ok=True)
    value = file.read_bytes()
    if len(value) != 32:
        raise RuntimeError("Некорректный ключ подписи карт. Восстановите файл signing.key.")
    return value
