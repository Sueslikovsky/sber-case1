"""Synthetic files only. No test bank, answer keys or student records."""
import asyncio
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

import httpx
import pytest
from fastapi import FastAPI

import legacy_scores as scores

app = FastAPI()
app.include_router(scores.router)


def call(raw, fmt="csv"):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/api/v1/scores/import", params={"format": fmt}, content=raw)
    return asyncio.run(run())


def xlsx(a="<v>8</v>", b="<v>10</v>", *, extra="", hidden="", inline=False):
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns}><sheets><sheet name="Итоги"/></sheets></workbook>')
        if inline:
            labels = '<c r="A1" t="inlineStr"><is><t>Логика</t></is></c><c r="B1" t="inlineStr"><is><t>Числа</t></is></c>'
        else:
            labels = '<c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
            z.writestr("xl/sharedStrings.xml", f'<sst {ns}><si><t>logic</t></si><si><t>numeric</t></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>'
                   f'<row r="1">{labels}</row><row r="2" {hidden}><c r="A2">{a}</c><c r="B2">{b}</c></row>'
                   f'{extra}</sheetData></worksheet>')
    return buffer.getvalue()


@pytest.mark.parametrize("data,expected", [
    ("Логика;Числа\r\n0;12\r\n", {"logic": 0, "numeric": 12}),
    ("Числа;Логика\n9,5;10", {"logic": 10, "numeric": 9.5}),
    ("logic,numeric\n7.5,8", {"logic": 7.5, "numeric": 8}),
    ("Логическая секция\tЧисловая секция\n1\t2", {"logic": 1, "numeric": 2}),
])
def test_csv(data, expected):
    response = call(data.encode("utf-8-sig"))
    assert response.status_code == 200 and response.json() == expected
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("data", [
    "", "logic,numeric\n11,12", "logic,numeric\n10,13", "logic,numeric\n0,-4",
    "logic,numeric\n1.234,12", "logic,numeric\n5,NaN", "logic,numeric\n1,\n",
    "logic,numeric\n1,12\n2,10", "logic,logic\n3,5", "logic,numeric\n=2+2,7",
    "name,logic,numeric\nprivate@example.org,2,3", "Вопрос;Ключ\nТекст;A",
    "Логика;Числа\n;", "logic,numeric\n3,4,5",
])
def test_bad_csv(data):
    response = call(data.encode())
    assert response.status_code == 422 and "private@" not in response.text


@pytest.mark.parametrize("inline", [False, True])
def test_xlsx(inline):
    response = call(xlsx(inline=inline), "xlsx")
    assert response.status_code == 200
    assert response.json() == {"logic": 8, "numeric": 10}


@pytest.mark.parametrize("body", [
    b"not a workbook", xlsx(a="<f>4+4</f><v>8</v>"), xlsx(a="<v>11</v>"),
    xlsx(b="<v>12.01</v>"), xlsx(extra='<row r="3"><c r="A3"><v>5</v></c></row>'),
    xlsx(hidden='hidden="1"'), xlsx(extra="   " * 680_000),
])
def test_bad_xlsx(body):
    assert call(body, "xlsx").status_code == 422


def test_more_than_one_sheet():
    file = BytesIO(xlsx())
    with ZipFile(file, "a") as z:
        z.writestr("xl/worksheets/sheet2.xml", "unrelated")
    assert call(file.getvalue(), "xlsx").status_code == 422


def test_oversized():
    assert call(b"\0" * (scores.LIMIT + 1)).status_code == 413
