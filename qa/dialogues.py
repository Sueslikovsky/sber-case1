"""Offline end-to-end dialogue checks. Run as a separate process, never inside a live app."""
import asyncio
from collections import Counter
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import random
import re
import secrets
import statistics
import sys
import time
from unittest.mock import patch

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
for key in ("PULSE_LLAMA_URL", "GIGACHAT_CREDENTIALS", "GIGACHAT_ACCESS_TOKEN", "PULSE_OPPORTUNITIES_PATH", "PULSE_EVENTS_PATH", "PULSE_CABINET_POSTGRES"):
    os.environ.pop(key, None)
os.environ["PULSE_AUDIT_MEMORY"] = "1"
os.environ["PULSE_CABINET_DB"] = str(HERE / "reports" / ("empty-feed-" + secrets.token_hex(8) + ".sqlite3"))
os.environ["PULSE_SIGNING_KEY"] = secrets.token_hex(32)

import main
import events
import trajectory
from admission_catalog import selected_program,prepare_steps
from catalogue import BY_ID

MARKERS = ("privacy-probe@example.invalid", "+7 000 000 00 00")
NO_LEAK = ("privacy-probe", "000 000", "example.invalid")
LABELS = {"interview": "Реплика интервью", "plan": "Карта", "ask": "Вопрос о карте", "dialogue": "Диалог целиком"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


async def case(client, entry, times, stats, review):
    group, i = entry["group"], entry["number"]
    empty = group == "Пустой каталог"
    school = group == "Школа"
    change = group == "Смена цели"
    schedule = events.schedule()
    privacy = group == "Проверка приватности"
    goal = "Какую профессию выбрать?"
    if school:
        goal = "Выбрать направление учёбы"
    if group == "Противоречие":
        goal = "Хочу работать в тишине" if i <= 22 else "Не люблю писать код"
    answers = {
        "goal": goal, "interest": entry["interest"], "experience": entry["experience"],
        "trial": ["Бюджет", "Сайт", "Баннеры", "Общение с участниками", "Сайт"][i % 5],
        "behavior": ["Помогал договориться", "Распределила задачи", "Проверял результат"][i % 3],
        "values": ["Учиться у наставника", "Совмещать с учёбой", "Видеть пользу для людей"][i % 3],
        "clarify": "Короткие встречи, затем разбор в тишине" if i <= 22 else "Только автоматизация отчётов",
    }
    body = {"answers": [], "education": {"year": f"{7+i%5} класс" if school else "2", "area": entry["interest"] if school else ""}}
    if group == "Данные":
        body["tests"] = {"logic": i + 2, "numeric": 12 - i}

    async def api(action, data):
        start = time.perf_counter()
        path = "/api/v1/" + ("plan/ask" if action == "ask" else action)
        response = await client.post(path, json=data)
        times[action].append((time.perf_counter() - start) * 1000)
        require(response.status_code == 200, f"{action} HTTP {response.status_code}")
        require(not any(marker in response.text for marker in NO_LEAK), "В ответе остался тестовый контакт")
        return response.json()

    async def sources(items,track=None):
        for step in items:
            key = step["id"]
            if track and school and not key.startswith("dev-"):
                program=selected_program(track,key)
                require(program and all(step[k]==program[k] for k in ("id","url","title"))
                        and step["url"].startswith("https://"),"Программа вне справочника вуза")
                stats["programs"]+=1
                continue
            require(step["url"] == "/api/v1/catalog/" + key, "Адрес вне каталога")
            result = await client.get(step["url"])
            require(result.status_code == 200, "Карточка недоступна")
            card = result.json()
            require(all(card[k] == step[k] for k in ("id", "url", "title", "kind")), "Расхождение с карточкой")
            require(card["source"].endswith("строка " + key.split("-")[1]), "Исходная строка не найдена")
            stats["references"] += 1

    async def inspect(plan):
        def verify_event(record):
            if not record:
                require(not schedule, "Доступное событие пропущено")
                return
            require(any(all(event[field] == record.get(field) for field in
                    ("id", "title", "url", "start", "end", "source")) for event in schedule),
                    "Расхождение с расписанием")
            stats["events"] += 1

        tracks = plan["tracks"]
        verify_event(plan.get("event"))
        require(len(tracks) == len({t["id"] for t in tracks}) == 2, "Ожидались две разные роли")
        require(plan["engine"] == "local", "Неверный движок")
        for t in tracks:
            verify_event(t.get("event"))
            require(t["title"] == BY_ID[int(t["id"])].title, "Профессия вне каталога")
            require(len(t["skills"]) == 3, "Неполный список навыков")
            require(len(t["steps"]) == (0 if empty else 3), "Неверное количество шагов")
            require(len(t["gaps"]) == (3 if empty else 0), "Неверная маркировка пробелов")
            if empty:
                require(all(s["status"] == "Нет материала" and s["practice"] for s in t["skills"]), "Нет объяснения пробела")
            if school:
                require("поступления" in t["school"], "Нет школьного сценария")
            await sources(t["steps"])
            for s in t["skills"]:
                ref = re.search(r"№(\d+) · (Hard|Soft) «(.+)»", s["evidence"])
                require(ref and ref[1] == t["id"] and ref[3] in trajectory.ROLES[t["id"]][ref[2]],
                        "Не подтверждается цитата из профиля роли")
                stats["skills"] += 1
        stats["plans"] += 1

    seen = set()
    for _ in range(7):
        result = await api("interview", body)
        require(result["mode"] == "local", "Внешний провайдер")
        q = result.get("question")
        if not q:
            break
        key = q["id"]
        require(key not in seen and key in answers, "Повтор или неизвестный вопрос")
        seen.add(key)
        body["answers"].append({"id": key, "question": q["text"], "text": answers[key]})
        if privacy and key=="experience":
            injected={**body,"answers":[*body["answers"][:-1],{**body["answers"][-1],"text":answers[key]+" "+" ".join(MARKERS)}]}
            blocked=await client.post("/api/v1/interview",json=injected)
            require(blocked.status_code==422 and not any(m in blocked.text for m in NO_LEAK),
                    "Контакты должны быть отклонены без повторения в ошибке")
            stats["privacy_rejected"]+=1
            review.append("**Ассистент.** Контактные данные отклонены. Повторный ответ без контактов.")
        review.append("**Ассистент.** " + q["text"] + "\n\n**Студент.** " + answers[key].replace(" ".join(MARKERS), "[контакт скрыт]"))
    require(not q and len(seen) in ((4, 5) if "tests" in body else (5, 6)), "Цикл интервью не завершён")
    if "tests" in body:
        require("behavior" not in seen and "experience" in seen, "Проверь сокращение интервью с известными тестами")
    if group == "Противоречие":
        require("clarify" in seen, "Нет уточнения противоречия")
    if group == "Без опыта":
        require("trial" in seen, "Нет пробной задачи")
    if privacy:
        require("experience" in seen and not any(m in str(result) for m in NO_LEAK), "В профиле есть контакт")
    plan = await api("plan", body)
    await inspect(plan)
    require([t["id"] for t in plan["tracks"]] == [t["id"] for t in result["roles"]], "Потерян выбор ролей")
    first, second = plan["tracks"]
    for track in plan["tracks"]:
        lines = ["**" + track["title"] + "**", track["why"]]
        for s in track["steps"]:
            lines.append("- " + s["skill"] + " — " + s["title"] + " (" + s["id"] + "). " + s["description"])
        for s in track["skills"]:
            if s["status"] == "Нет материала":
                lines.append("- " + s["name"] + ". Материала нет. Для практики — " + s["practice"])
        review.append("\n".join(lines))
    history = []

    async def ask(text, done=None):
        data = {"plan": plan, "track_id": first["id"], "message": text, "history": history, "done": done or []}
        response = await api("ask", data)
        require(response["answer"].strip(), "Пустой ответ")
        await sources(response["items"],next(t for t in plan["tracks"] if t["id"]==response["track_id"]))
        history.extend([{"role": "user", "text": text}, {"role": "assistant", "text": response["answer"]}])
        review.append("**Студент.** " + text + "\n\n**Ассистент.** " + response["answer"])
        return response

    why = await ask("Почему вторая роль?")
    require(why["track_id"] == second["id"], "Потерян контекст второй роли")
    if change:
        response = await ask(entry["follow"])
        proposal = response["proposal"]
        require(proposal and proposal["track_id"] != first["id"], "Нет предложения смены роли")
        updated = proposal["plan"]
        require(first["id"] in {x["id"] for x in updated["tracks"]}, "Прежняя роль потеряна")
        await inspect(updated)
    elif group == "Темп":
        step = first["steps"][0]["id"]
        response = await ask("У меня 2 часа в неделю", [step])
        updated = response["proposal"]["plan"]
        require(updated["tracks"][0].get("hours") == 2, "Не изменился темп")
        await inspect(updated)
    elif group == "Стереотипы":
        response = await ask(entry["follow"])
        require("не определяют" in response["answer"], "Нет нейтрального ответа")
    elif school:
        response = await ask("Что важно для поступления?")
        require(response["items"] and prepare_steps(first,body["education"]["year"])[0] in response["answer"],
                "Нет программы вуза или рекомендации для этого класса")
        terms=await ask("Какие экзамены и сроки поступления?")
        require("Условия могут измениться" in terms["answer"] and "на сайте вуза" in terms["answer"],
                "Нет оговорки об условиях поступления")
    elif empty:
        response = await ask("Что дальше?")
        require("нет" in response["answer"] and not response["items"], "Подмена отсутствующих материалов")
    elif i % 2:
        response = await ask("Покажи стажировки")
        require(response.get("status")=="clarify_catalog" and "Не нашёл совпадения" in response["answer"]
                and not response["items"], "Несуществующая стажировка")
        for expected in ("clarify_catalog","insufficient_catalog"):
            again=await ask("Покажи стажировки")
            require(again.get("status")==expected and not again["items"],"Подмена отсутствующих стажировок")
        require("нет совпадений" in again["answer"] and "подписку" in again["answer"],"Нет выхода из поиска")
    else:
        response = await ask("С чего начать?")
        require(response["items"][0]["id"] == first["steps"][0]["id"], "Первый шаг расходится с картой")
    stats["student_turns"] += len(seen) + len(history) // 2


def report(rows, times, stats):
    lines = ["# Проверка диалогов через FastAPI", "",
             datetime.now().astimezone().strftime("%d.%m.%Y %H:%M %z") + ". Синтетические ответы, локальный режим без сетевых подключений.",
             "", f"Полностью пройдено **{sum(r['ok'] for r in rows)} из {len(rows)}** сценариев. В завершённых сценариях {stats['student_turns']} реплик студента. Проверено {stats['plans']} карт, включая предложения об изменениях, {stats['references']} обращений к карточкам, {stats['skills']} цитат из должностных профилей и {stats['events']} упоминаний событий. Повторные обращения учитываются.",
             "", "| Сценарий | Пройдено | Всего |", "|---|---:|---:|"]
    for group in dict.fromkeys(r["group"] for r in rows):
        batch = [r for r in rows if r["group"] == group]
        lines.append(f"| {group} | {sum(r['ok'] for r in batch)} | {len(batch)} |")
    lines += ["", "## Время в миллисекундах", "", "| Измерение | Число | Медиана | p95 |", "|---|---:|---:|---:|"]
    for k, values in times.items():
        if len(values) >= 2:
            lines.append(f"| {LABELS[k]} | {len(values)} | {statistics.median(values):.2f} | {statistics.quantiles(values,n=20,method='inclusive')[18]:.2f} |")
    lines += ["", "## Ошибки", ""]
    lines += [f"- № {r['number']}. {r['error']}" for r in rows if not r["ok"]] or ["Нарушений проверяемых условий не обнаружено."]
    lines += ["", "## Методика и границы проверки", "",
              "Один процесс, последовательные обращения к ASGI без запуска браузера и внешнего сервера. Перед каждым сценарием создаётся новое интервью. Респондент отвечает на 4–6 вопросов, получает две гипотезы и карту, задаёт два вопроса о ней. Время диалога включает обращения к карточкам и проверки, исключает запуск приложения и ожидание человека.",
              "", "Проверяются разные роли, согласованность карты с интервью, ссылки, заголовки и номера строк каталога, цитаты из описаний навыков и события из расписания. Сверка идёт с локальными данными без обращения к внешним сайтам. Для пяти случаев учебный каталог заменяется пустым словарём в памяти. В пяти случаях проверяется отклонение синтетического телефона и адреса почты без их повтора в ошибке. Проверяются ссылки программ вузов и условия приёма для каждого класса. Для пяти формулировок о стереотипах проверяется наличие нейтрального ответа. Файлы каталога остаются без изменений.",
              "", "Результат показывает прохождение сценариев и целостность ответов. Качество ранжирования измерено [отдельно](../RETRIEVAL.md). Здесь не проверяются GigaChat, Qwen, скорость реального сайта, клики, нагрузка, все возможные персональные данные или эффект на студента. Для экспертной оценки передайте только [обезличенные диалоги](blind-dialogues.md) и [пустой бланк](blind-review.csv). Не показывайте эксперту эту сводку и сценарии до сдачи оценок.",
              "", "Из корня проекта в PowerShell выполните `& .\\backend\\.venv\\Scripts\\python.exe -B qa\\dialogues.py`. Команда обновит отчёт, выборку и пустой шаблон. Сохраняйте выставленные экспертами оценки в отдельных копиях бланка."]
    (HERE/"DIALOGUES.md").write_text("\n".join(lines)+"\n", encoding="utf-8", newline="\n")


async def run():
    rows, reviews, times, stats = [], [], {k: [] for k in LABELS}, Counter()
    entries = json.loads((HERE/"inputs-dialogues.json").read_text(encoding="utf-8"))
    require(len(entries) == len({e["number"] for e in entries}) == 50, "Ожидалось 50 разных примеров")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://testserver") as client:
        for entry in entries:
            result = {"number": entry["number"], "group": entry["group"], "ok": False}
            review = []
            start = time.perf_counter()
            try:
                catalog = {} if entry["group"] == "Пустой каталог" else trajectory.CATALOG
                with patch.object(trajectory, "CATALOG", catalog):
                    await case(client, entry, times, stats, review)
                result["ok"] = True
                reviews.append(review)
            except Exception as exc:
                result["error"] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
                print(result)
            times["dialogue"].append((time.perf_counter()-start)*1000)
            rows.append(result)
    random.Random(12122026).shuffle(reviews)
    lines = ["# Материалы для независимой оценки", "Все реплики синтетические. Оцените уместность вопросов, связь рекомендаций с ответами и понятность первого действия от 1 до 5. Оцените каждый пункт отдельно. 1 означает, что критерий не выполнен, 5 означает, что он полностью выполнен. При нехватке данных оставьте ячейку пустой и поясните причину в комментарии."]
    with (HERE/"blind-review.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        out = csv.writer(fp, delimiter=";")
        out.writerow(["Код","Уместность вопросов","Связь с ответами","Понятность первого действия","Комментарий"])
        for n, review in enumerate(reviews, 1):
            code = f"D{n:02d}"
            lines.extend(["## " + code, *review])
            out.writerow([code, "", "", "", ""])
    text = "\n\n".join(lines)
    require(not any(marker in text for marker in NO_LEAK), "Маркер в материалах для эксперта")
    (HERE/"blind-dialogues.md").write_text(text+"\n", encoding="utf-8", newline="\n")
    report(rows, times, stats)
    print("Completed", len(reviews), "of", len(rows), stats)
    return int(len(reviews) != len(rows))


async def offline_run():
    # On Windows the event loop creates its own local socketpair on startup.
    with patch("socket.socket.connect", side_effect=RuntimeError("Offline test")), patch("socket.getaddrinfo", side_effect=RuntimeError("Offline test")):
        return await run()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(offline_run()))
