"""Import one student's finished test totals. No workbook execution or persistence."""
import csv
from io import BytesIO, StringIO
import re
from typing import Literal
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

router = APIRouter(prefix="/api/v1/scores", tags=["career"])
LIMIT = 256 * 1024
SCHEMA = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
HEADER = {
    "logic": "logic", "логика": "logic", "логическая секция": "logic",
    "numeric": "numeric", "числа": "numeric", "числовая секция": "numeric",
    "работа с числами": "numeric",
}
SHAPE = "Нужны два столбца «Логика» и «Числа» и одна строка с баллами одного человека."
FORMAT = "Выбери CSV в UTF-8 или XLSX без макросов, формул и дополнительных листов."
RANGE = "Проверь баллы. Логика от 0 до 10, числа от 0 до 12. Допустимо до двух знаков после запятой."


class Scores(BaseModel):
    logic: float = Field(ge=0, le=10)
    numeric: float = Field(ge=0, le=12)


def reject(message=SHAPE):
    raise HTTPException(422, message)


def _xml(archive: ZipFile, path: str):
    data = archive.read(path).decode("utf-8-sig")
    if "<!" in data or "\0" in data:
        reject(FORMAT)
    return ET.fromstring(data)


def _xlsx(raw):
    with ZipFile(BytesIO(raw)) as archive:
        files = archive.infolist()
        paths = {f.filename for f in files}
        if (len(files) > 80 or len(paths) != len(files) or sum(f.file_size for f in files) > 2_000_000
                or any(f.flag_bits & 1 or f.compress_type not in (0, 8) for f in files)
                or any(p.endswith(".bin") or p.startswith(("xl/externalLinks/", "xl/macrosheets/")) for p in paths)):
            reject(FORMAT)
        book = _xml(archive, "xl/workbook.xml")
        sheets = book.findall(f"{SCHEMA}sheets/{SCHEMA}sheet")
        sheet_files = [name for name in paths if re.fullmatch(r"xl/worksheets/[^/]+\.xml", name)]
        if (len(sheets) != 1 or sheets[0].get("state", "visible") != "visible" or len(sheet_files) != 1):
            reject(FORMAT)
        sheet = _xml(archive, sheet_files[0])
        if sheet.find(f".//{SCHEMA}f") is not None or sheet.find(f".//{SCHEMA}mergeCell") is not None:
            reject(FORMAT)
        # Reject ambiguous sheets before decoding any of the shared strings.
        rows = sheet.findall(f"{SCHEMA}sheetData/{SCHEMA}row")
        if len(rows) != 2 or any(r.get("hidden", "0") not in {"0", "false"} for r in rows):
            reject()
        groups = [row.findall(f"{SCHEMA}c") for row in rows]
        for number, cells in enumerate(groups, 1):
            if [c.get("r") for c in cells] != [f"A{number}", f"B{number}"]:
                reject()
        shared = []
        if "xl/sharedStrings.xml" in paths:
            strings = _xml(archive, "xl/sharedStrings.xml")
            for item in strings.findall(f"{SCHEMA}si"):
                if len(shared) >= 4:
                    reject()
                shared.append("".join(node.text or "" for node in item.iter(f"{SCHEMA}t")))
        result = []
        for cells in groups:
            values = []
            for cell in cells:
                kind = cell.get("t", "n")
                value = cell.findtext(f"{SCHEMA}v", "")
                if kind == "inlineStr":
                    value = "".join(node.text or "" for node in cell.iter(f"{SCHEMA}t"))
                elif kind == "s":
                    if not value.isdecimal() or int(value) >= len(shared):
                        reject()
                    value = shared[int(value)]
                elif kind not in ("str", "n"):
                    reject()
                values.append(value)
            result.append(values)
        return result


def _csv(raw):
    text = raw.decode("utf-8-sig").strip()
    if not text:
        reject()
    first = text.splitlines()[0]
    delimiters = [x for x in (";", ",", "\t") if first.count(x) == 1]
    if len(delimiters) != 1:
        reject()
    reader = csv.reader(StringIO(text), delimiter=delimiters[0], strict=True)
    records = [next(reader, []), next(reader, [])]
    if next(reader, None) is not None or any(len(row) != 2 for row in records):
        reject()
    return records


def parse_scores(raw: bytes, fmt: str):
    try:
        labels, values = _xlsx(raw) if fmt == "xlsx" else _csv(raw)
        fields = [HEADER.get(label.strip().casefold()) for label in labels]
        if set(fields) != {"logic", "numeric"}:
            reject()
        scores = {}
        for field, cell in zip(fields, values):
            value = cell.strip().replace(",", ".")
            if not re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,2})?", value):
                reject(RANGE)
            scores[field] = float(value)
        if scores["logic"] > 10 or scores["numeric"] > 12:
            reject(RANGE)
        return Scores(**scores)
    except HTTPException:
        raise
    except Exception:
        # Never include cell contents, input paths or low-level parser errors.
        raise HTTPException(422, FORMAT) from None


@router.post("/import", response_model=Scores)
async def import_scores(request: Request, response: Response, format: Literal["csv", "xlsx"]):
    """Тело запроса — содержимое одного файла, без multipart. До 256 КБ."""
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > LIMIT:
            raise HTTPException(413, "Файл больше 256 КБ. Оставь только одну строку с баллами.")
        raw.extend(chunk)
    response.headers["Cache-Control"] = "no-store"
    return await run_in_threadpool(parse_scores, bytes(raw), format)
