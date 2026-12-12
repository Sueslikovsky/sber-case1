"""Import the supplied Open XML files. No office applications or network needed.

    python scripts/prepare_catalog.py "./Кейс"

This snapshot has no public IDs, media URLs or event dates. IDs point to the
source row in this revision only. Fail explicitly on incompatible replacements.
"""

import argparse
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

OUT = Path(__file__).resolve().parents[1] / "backend" / "data"


def catalogue(path):
    with ZipFile(path) as archive:
        strings = ["".join(el.itertext()) for el in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
        root = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        book = ET.fromstring(archive.read("xl/workbook.xml"))
    if root.findall(".//{*}hyperlink") or len(book.findall(".//{*}sheet")) != 1:
        raise ValueError("Формат изменился, проверь ссылки и листы перед импортом.")
    sheet = book.find(".//{*}sheet").get("name")
    items = {}
    for row in root.findall(".//{*}row"):
        n = int(row.get("r"))
        cells = {}
        for cell in row:
            value = cell.findtext("{*}v")
            if value is not None:
                cells[cell.get("r").rstrip("0123456789")] = (
                    strings[int(value)] if cell.get("t") == "s" else value
                ).strip()
        if n == 3 and cells != dict(A="name", B="type", C="description", D="shortDescription"):
            raise ValueError("Проверь поля каталога.")
        if n < 4 or not cells:
            continue
        description = cells.get("C") or cells.get("D")
        if not description or cells.get("B") not in {"Статья", "Видео", "Аудио"} or not cells.get("A"):
            raise ValueError(f"Недостаточно данных в строке {n}")
        item_id = f"dev-{n}"
        items[item_id] = dict(id=item_id, title=cells["A"], kind=cells["B"],
                              description=description, source=f"{path.name} · {sheet} · строка {n}",
                              url=f"/api/v1/catalog/{item_id}")
    return items


def profiles(path):
    with ZipFile(path) as archive:
        document = ET.fromstring(archive.read("word/document.xml"))
    roles = {}
    for p in document.findall(".//{*}p"):
        line = "".join(t.text or "" for t in p.findall(".//{*}t")).strip()
        if m := re.match(r"^(\d+): (.+)", line):
            role_id, title = m.groups()
            roles[role_id] = {"title": title}
        for category in ("Hard", "Soft"):
            if m := re.search(category + r":\s*(.+?)(?:\s+Soft:|$)", line):
                roles[role_id][category] = m[1].strip()
    if set(roles) != {str(i) for i in range(1, 37)} or any(len(role) != 3 for role in roles.values()):
        raise ValueError("Ожидалось 36 профилей с двумя группами навыков.")
    return roles


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    src = parser.parse_args().folder
    items = catalogue(src / "Контент_раздел_Развитие.xlsx")
    roles = profiles(src / "Должностные.docx")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [("catalog", items), ("roles", roles)]:
        (OUT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(name, len(data))
