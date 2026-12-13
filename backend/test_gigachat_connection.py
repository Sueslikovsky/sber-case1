import asyncio

import httpx
import pytest

import gigachat


def test_educational_word_and_arithmetic_do_not_trigger_contact_filters():
    ctx={"режим":"direct"}
    assert gigachat.valid_mentor_reply("Упорядочь числа по возрастанию и возьми среднее из двух центральных.",ctx)
    assert not gigachat.valid_mentor_reply("Для выбора мне нужен твой возраст.",ctx)
    assert not gigachat.valid_mentor_reply("Это зависит от возраста студента.",ctx)
    sample="Пример ввода 8, /, 0. Сработает проверка деления на ноль."
    ctx={"режим":"explain_code","упражнение":"calculator"}
    assert gigachat.valid_mentor_reply(sample,ctx)
    assert not gigachat.valid_mentor_reply(sample+" Открой example.org/guide",ctx)


def test_chart_percentage_is_not_an_employment_estimate():
    context = {"роль":"Аналитик данных","задача":"Покажи изменение показателя на графике.",
               "вопрос":"Как выполнить шаг?","навыки":["Визуализация данных"]}
    chart = "Построй график и подпиши вывод. Например, показатель снизился на 15%."
    assert gigachat.valid_mentor_reply(chart, context)
    assert not gigachat.valid_mentor_reply(chart+" Шанс трудоустройства 90%.", context)
    assert not gigachat.valid_mentor_reply(chart+" Вышли свой график на hr@example.com", context)
    assert not gigachat.valid_mentor_reply(chart, dict(context, задача="Создай макет баннера."))


@pytest.mark.parametrize("snippet", [
    "```sql\nSELECT * FROM orders LIMIT 5\n```", "`SELECT COUNT(*) FROM orders`",
    "Сравни **аналитика SQL/VBA** и аналитика данных.",
])
def test_mentor_sql_examples_are_plain_text(snippet):
    text = gigachat.plain_mentor_text(f"Выполни пример для аналитика данных. {snippet}\nПроверь результат вручную.")
    context = {"роль":"Аналитик данных","задача":"Запрос","вопрос":"Как решить задачу?","навыки":["SQL"]}
    assert "`" not in text and "**" not in text and "/" not in text
    assert gigachat.valid_mentor_reply(text, context)


@pytest.mark.parametrize("suffix", [
    "https://example.org", "user@example.org", "example.org/path", "example*org", "89001234567",
])
def test_sql_example_cannot_mask_contacts_or_links(suffix):
    text = gigachat.plain_mentor_text(f"Для аналитика данных пример `SELECT COUNT(*) FROM orders` {suffix}")
    context = {"роль":"Аналитик данных","задача":"Запрос","вопрос":"Как решить задачу?","навыки":["SQL"]}
    assert not gigachat.valid_mentor_reply(text, context)


def test_official_backup_only_for_failed_connection(monkeypatch):
    seen = []
    def transport(request):
        seen.append(str(request.url))
        if str(request.url) == gigachat.CHAT:
            raise httpx.ConnectTimeout("connect")
        return httpx.Response(200, json={})

    async def run():
        monkeypatch.setattr(gigachat, "LEGACY_END", float("inf"))
        provider = gigachat.GigaChat()
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            for _ in range(2):
                await provider._post_chat(client, "test", {})
            # Deadline takes precedence over the temporary route.
            monkeypatch.setattr(gigachat, "LEGACY_END", 0)
            with pytest.raises(httpx.ConnectTimeout):
                await provider._post_chat(client, "test", {})
    asyncio.run(run())
    assert seen == [gigachat.CHAT, gigachat.LEGACY_CHAT, gigachat.LEGACY_CHAT, gigachat.CHAT]


@pytest.mark.parametrize("failure", [httpx.ReadTimeout("read"), httpx.ConnectError("CERTIFICATE_VERIFY_FAILED"), 401, 429, 503])
def test_no_retry_after_dispatch_bad_tls_or_http_response(monkeypatch, failure):
    seen = []
    def transport(request):
        seen.append(str(request.url))
        if isinstance(failure, Exception):
            raise failure
        return httpx.Response(failure)

    async def run():
        monkeypatch.setattr(gigachat, "LEGACY_END", float("inf"))
        provider = gigachat.GigaChat()
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            if isinstance(failure, Exception):
                with pytest.raises(type(failure)):
                    await provider._post_chat(client, "test", {})
            else:
                response = await provider._post_chat(client, "test", {})
                assert response.status_code == failure
    asyncio.run(run())
    assert seen == [gigachat.CHAT]
