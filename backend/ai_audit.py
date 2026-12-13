"""Aggregate model-use audit. Only internal enum labels are accepted, never payloads."""
from collections import Counter
import sqlite3
import os
from pathlib import Path
from threading import Lock

_FIELDS = {
    "question": ("Переформулировка вопроса", ["тема из каталога", "шаблон вопроса", "готовые варианты"]),
    "followup": ("Выбор следующего вопроса", ["темы из каталога", "варианты вопроса"]),
    "steps": ("Приоритет материала", ["роли", "формат", "примеры из списка", "карточки материалов"]),
    "mentor": ("Ответ наставника", ["роль и навыки", "темы диалога из словаря", "учебная задача", "названия из каталога"]),
    "direct": ("Диалог с передачей текста", ["текущий вопрос с разрешения студента", "роль и учебная задача", "темы из словаря"]),
    "dialogue": ("Вопрос по правилам", []),
    "filter": ("Проверка ввода", []),
}
_STATUS = {
    "used": "Принято",
    "local": "Без внешней модели",
    "rejected": "Ввод отклонён",
    "filtered": "Личные сведения скрыты",
    "fallback": "Резервный режим",
    "unsafe": "Ответ отброшен",
    "timeout": "Нет ответа в срок",
}
_MEMORY = Counter()
_LOCK = Lock()


def _db():
    folder = Path(__file__).resolve().parent / ".runtime"
    folder.mkdir(mode=0o700, exist_ok=True)
    conn = sqlite3.connect(folder / "audit.sqlite3", timeout=0.15)
    conn.execute("CREATE TABLE IF NOT EXISTS calls (provider TEXT, task TEXT, status TEXT, n INTEGER,"
                 " PRIMARY KEY(provider,task,status))")
    return conn


def record(provider, task, status):
    if provider not in ("gigachat", "qwen", "local") or task not in _FIELDS or status not in _STATUS:
        return
    key = provider, task, status
    with _LOCK:
        # Keep test traffic and development measurements out of the installation.
        if "PYTEST_CURRENT_TEST" in os.environ or os.environ.get("PULSE_AUDIT_MEMORY") == "1":
            _MEMORY[key] += 1
            return
        try:
            db = _db()
            try:
                with db:
                    db.execute("INSERT INTO calls VALUES (?,?,?,1) ON CONFLICT(provider,task,status)"
                               " DO UPDATE SET n=n+1", key)
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            _MEMORY[key] += 1


def totals():
    with _LOCK:
        counts = _MEMORY.copy()
        if "PYTEST_CURRENT_TEST" not in os.environ and os.environ.get("PULSE_AUDIT_MEMORY") != "1":
            try:
                db = _db()
                try:
                    for p, t, s, n in db.execute("SELECT provider,task,status,n FROM calls"):
                        if p in ("gigachat","qwen","local") and t in _FIELDS and s in _STATUS:
                            counts[p,t,s] += n
                finally:
                    db.close()
            except (OSError,sqlite3.Error):
                pass
    rows = [{"provider":p,"task":_FIELDS[t][0],"fields":_FIELDS[t][1] if p!="local" else [],
             "status":_STATUS[s],"count":n} for (p,t,s),n in sorted(counts.items())]
    return {"total":sum(counts.values()),"rows":rows,
            "policy":"Счётчики всего сервиса. В журнале нет текстов, записей голоса, контактов и идентификаторов. Вызовы диктовки здесь не учитываются."}
