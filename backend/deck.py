"""Editable 16:9 slides built from a verified career snapshot, with no network calls."""
from io import BytesIO

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Pt
from reportlab.pdfbase.pdfmetrics import stringWidth

from events import today
from handout import B, F, fonts, lock

INK, GREEN, MUTED = "123B33", "00724D", "45685E"
WHITE, MINT, HAZE = "FFFFFF", "8DF0BC", "F1F8F3"
WIDTH, HEIGHT = 960, 540


def _lines(value, width, size, bold, count):
    """Wrap by font metrics, including long unbroken words. Keep source text in notes."""
    face = B if bold else F
    text = " ".join(str(value).split())
    available = width * .91

    def fits(s):
        return stringWidth(s, face, size) <= available

    lines = []
    for _ in range(count):
        if fits(text):
            lines.append(text)
            break
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if fits(text[:mid]):
                lo = mid
            else:
                hi = mid - 1
        end = text.rfind(" ", 0, lo + 1)
        if end < 1:
            end = max(1, lo)
        line = text[:end].rstrip()
        if len(lines) == count - 1:
            while line and not fits(line + "…"):
                line = line[:-1]
            line = line.rstrip() + "…"
        lines.append(line)
        text = text[end:].lstrip()
    return lines


def _text(slide, name, x, y, width, value, size, *, bold=False, color=INK,
          lines=1, link=None, right=False):
    if not value:
        return
    leading = size * 1.27
    shape = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(leading * lines + 2))
    shape.name = name
    frame = shape.text_frame
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.word_wrap = False  # Explicit line breaks avoid theme-dependent reflow.
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    for i, line in enumerate(_lines(value, width, size, bold, lines)):
        para = frame.add_paragraph() if i else frame.paragraphs[0]
        para.space_after = para.space_before = Pt(0)
        para.line_spacing = Pt(leading)
        para.alignment = PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT
        run = para.add_run()
        run.text = line
        if link:
            run.hyperlink.address = link
            run.font.underline = True
        run.font.name = "Arial"
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)


def _page(deck, tag, dark):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor.from_string(INK if dark else HAZE)
    accent, fg = (MINT, WHITE) if dark else (GREEN, INK)
    _text(slide, "Пульс", 46, 26, 160, "Пульс", 20, bold=True, color=accent)
    _text(slide, "Раздел", 250, 29, 664, tag, 14, bold=True, color=accent, right=True)
    _text(slide, "Дата", 46, 498, 660, "Карта развития   /   " + today().strftime("%d.%m.%Y"),
          12, color=fg)
    _text(slide, "Страница", 800, 498, 114, f"{len(deck.slides):02d}", 12,
          bold=True, color=accent, right=True)
    return slide


def _portrait(deck, track, selected, done, event, full_url):
    tag = "Выбранное направление" if selected else "Для сравнения"
    slide = _page(deck, tag, True)
    _text(slide, "Должность", 46, 77, 868, track["title"], 32, bold=True, color=WHITE, lines=2)
    _text(slide, "Основание", 46, 167, 858, track.get("why"), 17, color=WHITE, lines=3)
    _text(slide, "Навыки", 46, 258, 590, "Что стоит проверить", 19, color=MINT, bold=True)
    _text(slide, "Выполнено", 670, 261, 244,
          (f"{len(done)} из {len(track['steps'])} выполнено" if track["steps"] else "Нужны материалы"),
          14, color=MINT, bold=True, right=True)
    notes = [track["title"], track.get("why", "")]
    for j, skill in enumerate(track.get("skills", [])[:3], 1):
        y = 287 + (j - 1) * 36
        _text(slide, f"Навык {j}", 46, y, 517, skill["name"], 15, bold=True, color=WHITE)
        _text(slide, f"Статус {j}", 580, y, 334, skill["status"], 15, color=WHITE, right=True)
        notes.append(f"{skill['name']} — {skill['status']}. {skill.get('evidence', '')}")
    if event:
        _text(slide, "Дата события", 46, 404, 864, event.get("label") or event.get("start"),
              15, color=MINT, bold=True)
        _text(slide, "Название события", 46, 432, 640, event["title"], 16, lines=2, color=WHITE)
        # Hyperlinks may use a viewer's default blue, so use a separate pale slide for the click target.
        _text(slide, "Навигация", 717, 436, 197, "Ссылка далее →", 13, color=MINT, right=True)
        notes += [event["title"], event.get("description", ""), full_url(event["url"])]
    else:
        _text(slide, "Расписание", 46, 425, 856, "В расписании пока нет подходящего события.",
              16, color=MINT)
    slide.notes_slide.notes_text_frame.text = "\n\n".join(notes)


def _materials(deck, track, done, event, full_url):
    hours = track.get("hours")
    tag = f"До {hours} ч в неделю" if hours else "Задания и материалы"
    slide = _page(deck, tag, False)
    _text(slide, "Должность", 46, 66, 868, track["title"], 24, bold=True, lines=2)
    notes = [track["title"]]
    tasks = track["steps"][:3]
    for j, step in enumerate(tasks, 1):
        top = 143 + (j - 1) * 102
        week = f"Неделя {step['week']}" if step.get("week") else f"Шаг {j}"
        label = "Выполнено" if step["id"] in done else week
        _text(slide, f"Порядок {j}", 46, top, 157, label, 15, bold=True, color=GREEN)
        _text(slide, f"Материал {j}", 46, top + 32, 157, "Открыть →", 14,
              bold=True, color=GREEN, link=full_url(step["url"]))
        _text(slide, f"Название {j}", 222, top, 692, step["title"], 17, bold=True, lines=2)
        _text(slide, f"Задание {j}", 222, top + 48, 692, step["description"], 14, color=MUTED, lines=2)
        notes += [f"{label} · {step['title']}\n{step['description']}\n{full_url(step['url'])}"]
    if len(tasks) < 3:
        top = 143 + len(tasks) * 102
        gaps = track.get("gaps", [])
        text = "В каталоге пока нет материала" + (f" по навыкам «{', '.join(gaps)}»." if gaps else ".")
        practice = [s["practice"] for s in track.get("skills", []) if s.get("practice")]
        _text(slide, "Пробел", 46, top, 157, "Нет материала", 14, color=MUTED, bold=True)
        _text(slide, "Пробелы в каталоге", 222, top, 692, text, 16, lines=2, bold=True)
        if practice:
            _text(slide, "Самостоятельно", 222, top + 46, 692,
                  "Самостоятельно можно попробовать следующее. " + practice[0],
                  14, color=MUTED, lines=2)
        notes += [text, *practice]
    if event:
        _text(slide, "Событие", 46, 460, 261, "Открыть событие →", 14,
              color=GREEN, link=full_url(event["url"]), bold=True)
    _text(slide, "Совет", 315, 460, 599, track.get("advice"), 12, color=MUTED, lines=2)
    slide.notes_slide.notes_text_frame.text = "\n\n".join(notes)


def make_pptx(plan, selected, done, full_url):
    """Build the same selected and alternate roles as the application and PDF."""
    with lock:
        fonts()
    deck = Presentation()
    deck.slide_width = Pt(WIDTH)
    deck.slide_height = Pt(HEIGHT)
    deck.core_properties.title = "Пульс · Карта развития"
    deck.core_properties.author = "Пульс для студентов"
    for track in sorted(plan["tracks"], key=lambda t: t["id"] != selected):
        active = track["id"] == selected
        checked = {step["id"] for step in track["steps"] if active and step["id"] in done}
        event = track.get("event", plan.get("event"))
        _portrait(deck, track, active, checked, event, full_url)
        _materials(deck, track, checked, event, full_url)
    if program:=plan.get("admission"):
        slide=_page(deck,"Поступление",False)
        _text(slide,"Вуз",46,82,868,program["university"],20,bold=True,lines=3,color=GREEN)
        _text(slide,"Программа",46,185,868,program["title"],25,bold=True,lines=4)
        _text(slide,"Город",46,355,868,program["city"],15,color=MUTED)
        for i,(label,key) in enumerate([("Страница программы","url"),("Как поступить","admission")]):
            if program.get(key,"").startswith("https://"):
                _text(slide,label,46+435*i,441,412,label,16,bold=True,color=GREEN,link=program[key])
    out = BytesIO()
    deck.save(out)
    return out.getvalue()
