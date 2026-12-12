from io import BytesIO
from itertools import combinations
from zipfile import ZipFile

from pptx import Presentation
from pptx.util import Pt

from deck import make_pptx, _lines
from handout import F
from reportlab.pdfbase.pdfmetrics import stringWidth


def item(role, index):
    return {"id": f"{role}-{index}", "title": "Сбор требований к данным " * 34,
            "url": f"/catalog/{role}/{index}", "description": "Оченьдлинноеслово" * 30, "week": index}


def track(role):
    return {"id": role, "title": role + " · Разработка аналитических инструментов",
            "why": "Интерес к анализу данных и построению прогнозов. " * 24,
            "hours": 3, "advice": "Проверь результат вместе с командой. " * 20,
            "steps": [item(role, i) for i in range(1, 4)], "skills": [
                {"name": "Обработка данных", "status": "Обсудить", "evidence": "Диалог"}
                for _ in range(3)]}


def full_url(url):
    return "https://pulse.example" + url if url.startswith("/") else url


def validate(plan):
    data = make_pptx(plan, "second", ["second-1"], full_url)
    assert ZipFile(BytesIO(data)).testzip() is None
    deck = Presentation(BytesIO(data))
    assert deck.slide_width * 9 == deck.slide_height * 16
    assert len(deck.slides) == 4
    contents, links = [], []
    for slide in deck.slides:
        for shape in slide.shapes:
            assert shape.has_text_frame
            assert shape.top >= 0 and shape.left >= 0
            assert shape.left + shape.width <= deck.slide_width
            assert shape.top + shape.height <= deck.slide_height
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    assert run.font.size >= Pt(12)
                    if run.hyperlink.address:
                        links.append(run.hyperlink.address)
        for a, b in combinations(slide.shapes, 2):
            assert (a.top + a.height <= b.top or b.top + b.height <= a.top or
                    a.left + a.width <= b.left or b.left + b.width <= a.left), (a.name, b.name)
        contents.append("\n".join(shape.text for shape in slide.shapes))
    assert "second" in contents[0]
    assert "first" in contents[2]
    assert all(len(lines) > 40 for lines in contents)
    return contents, links


def test_presentation_contains_all_links_and_the_selected_progress():
    a, b = track("first"), track("second")
    event = {"title": "Встреча", "label": "12.12.2026", "url": "https://example.org/event"}
    b["event"] = {**event, "url": "https://example.org/second"}
    contents, links = validate({"tracks": [a, b], "event": event})
    assert "Выполнено" in contents[1] and "Выполнено" not in contents[3]
    assert "До 3 ч" in contents[1] and "Неделя 2" in contents[1]
    expected = [full_url(step["url"]) for t in (a, b) for step in t["steps"]]
    assert sorted(links) == sorted(expected + [event["url"], b["event"]["url"]])
    for n in (12, 16, 24, 32):
        lines = _lines("Ш" * 999, 300, n, False, 2)
        assert len(lines) == 2 and lines[-1].endswith("…")
        assert all(stringWidth(line, F, n) <= 300 for line in lines)


def test_presentation_partial_plan_and_no_event():
    a, b = track("first"), track("second")
    a.update(steps=[], gaps=["Переговоры"], event=None)
    b.update(steps=b["steps"][:2], gaps=["SQL"])
    a["skills"][0]["practice"] = "Найди общий критерий решения."
    contents, links = validate({"tracks": [a, b], "event": None})
    assert "SQL" in contents[1] and "Переговоры" in contents[3]
    assert "Найди общий критерий" in contents[3]
    assert "нет подходящего события" in contents[2]
    assert len(links) == 2
