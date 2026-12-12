"""Short offline concurrency smoke test. Run as a standalone process."""
import asyncio
from collections import Counter
from datetime import datetime
import os
from pathlib import Path
import secrets
import statistics
import sys
import time
from unittest.mock import patch

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
for key in ("PULSE_LLAMA_URL", "GIGACHAT_CREDENTIALS", "PULSE_OPPORTUNITIES_PATH", "PULSE_EVENTS_PATH"):
    os.environ.pop(key, None)
os.environ["PULSE_SIGNING_KEY"] = secrets.token_hex(32)

SCENARIOS = [
    ("Искать закономерности в данных", "Работаю с таблицами и SQL"),
    ("Рисовать иллюстрации для сайтов", "Готовила баннеры"),
    ("Хочу изучать право и договоры", "Сравнивал документы"),
    ("Разрабатывать приложения на Kotlin", "Делал мобильное приложение"),
]
REPEATS = 2


async def run():
    from main import app
    assert app.state.coach.engine == "local"
    elapsed = {"interview": [], "plan": [], "plan/feed": [], "plan/ask": []}
    failures = Counter()
    active = peak = 0

    async def request(client, path, body, valid):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        start = time.perf_counter()
        try:
            response = await client.post("/api/v1/" + path, json=body)
            if response.status_code != 200:
                failures[path] += 1
                return None
            value = response.json()
            if not valid(value):
                failures[path] += 1
                return None
            return value
        except Exception as exc:
            print(path, type(exc).__name__)
            failures[path] += 1
            return None
        finally:
            elapsed[path].append((time.perf_counter()-start)*1000)
            active -= 1

    async def student(client, interest, experience):
        body = {"answers": [
            {"id": "goal", "text": "Как выбрать профессию?"},
            {"id": "interest", "text": interest},
            {"id": "experience", "text": experience},
            {"id": "behavior", "text": "Объясняю идеи на примере"},
            {"id": "values", "text": "Учиться у наставника"},
        ], "finish": True}
        for _ in range(REPEATS):
            result = await request(client, "interview", body,
                                   lambda v: v["mode"] == "local" and len(v["roles"]) == 2)
            plan = await request(client, "plan", body,
                                 lambda v: v["engine"] == "local" and v["signature"]
                                 and len(v["tracks"]) == 2
                                 and all(len(t["steps"]) == 3 for t in v["tracks"])
                                 and (not result or [s["id"] for s in result["roles"]] == [t["id"] for t in v["tracks"]]))
            if not plan:
                continue
            first, second = plan["tracks"]
            data = {"plan": plan, "track_id": first["id"], "done": []}
            await request(client, "plan/feed", data,
                          lambda v: all(isinstance(v[k], list) for k in ("materials", "opportunities", "events")))
            await request(client, "plan/ask", {**data, "message": "Почему вторая роль?"},
                          lambda v: v["track_id"] == second["id"] and bool(v["answer"].strip()))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver",
                                 trust_env=False) as client:
        start = time.perf_counter()
        await asyncio.gather(*(student(client, *s) for s in SCENARIOS))
        wall = (time.perf_counter() - start) * 1000

    count = sum(map(len, elapsed.values()))
    expected = REPEATS * len(SCENARIOS) * len(elapsed)
    report = [
        "# Короткая проверка параллельных запросов",
        "",
        f"{datetime.now().astimezone():%d.%m.%Y %H:%M %z} · Python {sys.version.split()[0]} · Пульс {app.version}",
        "",
        f"Выполнено запросов **{count} из {expected}**, ошибок **{sum(failures.values())}**. Пропущено {expected-count}. "
        f"Пик одновременных запросов — {peak}. Весь прогон занял {wall:.1f} мс.",
        "",
        "| Запрос POST | Вызовы | Медиана, мс | p95, мс | Ошибки |",
        "|---|---:|---:|---:|---:|",
    ]
    for path, values in elapsed.items():
        median = f"{statistics.median(values):.2f}" if values else "—"
        p95 = f"{statistics.quantiles(values, n=20, method='inclusive')[18]:.2f}" if len(values) > 1 else "—"
        report.append(f"| /api/v1/{path} | {len(values)} | {median} | {p95} | {failures[path]} |")
    report.extend([
        "", "## Методика", "",
        "Четыре асинхронных сценария в одном процессе. У каждого синтетического студента своя тема — данные, иллюстрации, право или мобильная разработка. Каждый дважды отправляет готовые ответы интервью, строит карту, получает ленту и спрашивает о второй роли. Измеряется финальная реплика интервью с пятью готовыми ответами. Аудио и экспорты исключены.",
        "",
        "Скрипт использует HTTPX с ASGITransport. Внешние подключения и разрешение сетевых имён заблокированы на время работы приложения. Включён локальный алгоритм без языковых моделей. Прогрева нет. Время вызова включает ожидание, сериализацию запроса, чтение JSON и проверку результата. Загрузка приложения исключена. Перцентиль вычисляется линейной интерполяцией между порядковыми статистиками.",
        "",
        "Ошибкой считается исключение, статус HTTP вне ожидаемого 200 или несоответствие ответа проверяемому контракту. Если карта не построена, зависимые вызовы пропускаются и учитываются отдельно.",
        "",
        "Это проверка одновременной работы нескольких сценариев на одном компьютере. Восемь измерений на маршрут недостаточны для оценки стабильности p95. Реальный HTTP-сервер, сеть, браузер, GigaChat и Qwen здесь не участвуют. Результат не характеризует производительность развёрнутого сервиса или его предельную нагрузку.",
        "",
        "## Повторный запуск", "",
        "В PowerShell из корня проекта с установленными серверными зависимостями выполните команду. Она обновит этот отчёт.",
        "", "~~~powershell", "& .\\backend\\.venv\\Scripts\\python.exe -B qa\\perf.py", "~~~", ""
    ])
    (HERE/"PERF.md").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report[:12]))
    return int(bool(failures.total()) or count != expected or peak < 3)


async def offline_run():
    with patch("socket.socket.connect", side_effect=RuntimeError("Offline test")), patch(
        "socket.getaddrinfo", side_effect=RuntimeError("Offline test")
    ):
        return await run()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(offline_run()))
