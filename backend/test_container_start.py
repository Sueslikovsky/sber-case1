"""Verify Compose secret handling without reading machine credentials."""
import os

import pytest

from container_start import FILES, load_secrets


def test_container_imports_only_mounted_secret_files(tmp_path, monkeypatch):
    for name in FILES.values():
        monkeypatch.setenv(name, "")
    (tmp_path / "postgres_password").write_text("test password #1\n", encoding="utf-8")
    (tmp_path / "gigachat_access_token").write_text("test token", encoding="utf-8")
    (tmp_path / "gigachat_credentials").write_text("", encoding="utf-8")
    (tmp_path / "unexpected").write_text("TEST=unexpected", encoding="utf-8")
    load_secrets(tmp_path)
    assert os.environ["PULSE_DB_PASSWORD"] == "test password #1"
    assert os.environ["GIGACHAT_ACCESS_TOKEN"] == "test token"
    assert os.environ["GIGACHAT_CREDENTIALS"] == ""
    assert os.environ["PULSE_TELEGRAM_TOKEN"] == ""


def test_malformed_secret_does_not_echo_contents(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_TELEGRAM_TOKEN", "")
    (tmp_path / "telegram_token").write_text("private\nvalue\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        load_secrets(tmp_path)
    assert "private" not in str(exc.value)
    assert os.environ["PULSE_TELEGRAM_TOKEN"] == ""
