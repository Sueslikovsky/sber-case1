"""Anonymous one-page student résumé. Only allow-listed signed career data is rendered."""
from io import BytesIO

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, StrictInt
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from catalogue import BY_ID
from events import today
from handout import B, F, EDGE, GREEN, H, INK, MUTED, PALE, W, fonts, lock
from routes import Export, resolve
from trajectory import catalog_item

router = APIRouter(prefix="/api/v1/exports", tags=["career"])


class Resume(Export):
    played: list[StrictInt] = Field(default_factory=list, max_length=3)


def _results(track, played):
    """Recompute scores from choices. An unplayed answer cannot earn a correct mark."""
    scenes = track["scene"]
    if len(played) > len(scenes):
        raise HTTPException(422, "В этой роли меньше заданий.")
    outcomes = {}
    for scene, choice in zip(scenes, played):
        if not 0 <= choice < len(scene["choices"]):
            raise HTTPException(422, "Проверь ответы примерки.")
        outcomes[scene["skill"]] = scene["choices"][choice]["correct"]
    # A signed plan can already include adopted results, e.g. after a Telegram hand-off.
    for skill in track["skills"]:
        if skill["status"] in ("Решено на практике", "Разобрать ошибку"):
            outcomes.setdefault(skill["name"], skill["status"] == "Решено на практике")
    return outcomes


def _render(track, done, results):
    role = BY_ID[int(track["id"])]
    stream = BytesIO()
    page = Canvas(stream, pagesize=(W, H), pageCompression=1)
    page.setTitle("Пульс · Учебное резюме")
    page.setAuthor("Пульс")
    page.setSubject("Обезличенный профиль кандидата")
    skills = track["skills"][:3]
    steps = track["steps"][:3]

    def text(x, y, value, size=11, face=F, color=INK, width=512, count=1):
        value = " ".join(str(value).split())
        rows = simpleSplit(value, face, size, width)
        page.setFont(face, size)
        page.setFillColor(HexColor(color))
        for i, row in enumerate(rows[:count]):
            if (i == count-1 and len(rows) > count) or page.stringWidth(row, face, size) > width:
                while row and page.stringWidth(row + "…", face, size) > width:
                    row = row[:-1]
                row = row.rstrip() + "…"
            page.drawString(x, H-y-i*size*1.25, row)

    def line(y):
        page.setStrokeColor(HexColor(EDGE))
        page.setLineWidth(.8)
        page.line(40, H-y, W-40, H-y)

    def heading(y, number, title):
        line(y-24)
        text(40, y, number, 11, B, GREEN, 28)
        text(74, y, title, 15, B, width=467)

    text(40, 47, "Пульс", 22, B, GREEN, 86)
    text(137, 45, "Учебное резюме", 12, B, INK, 200)
    text(431, 45, today().strftime("%d.%m.%Y"), 11, F, MUTED, 110)
    line(65)
    text(40, 97, "Желаемая роль", 11, B, GREEN)
    text(40, 128, role.title, 23, B, width=514, count=2)
    title_height = min(2, len(simpleSplit(role.title, B, 23, 514)))
    text(40, 148 + 25*(title_height - 1), "Цель — " + role.work + ".", 12, F, INK, count=2)

    heading(244, "01", "Что требуется для роли")
    text(40, 265, "Требования работодателя и сведения из интервью. Уровень навыков требует проверки.",
         10, F, MUTED)
    for i, skill in enumerate(skills):
        y = 292 + i*25
        text(40, y, skill["name"], 11, B, width=255)
        note = {"Есть пример": "В интервью приведён пример",
                "Развить": "Нужна практика",
                "Нет материала": "Нет материала в каталоге"}.get(skill["status"], "Уточнить на встрече")
        text(308, y, note, 10.5, F, MUTED, 246)

    heading(393, "02", "Решения в примерке роли")
    if results:
        correct = sum(results.values())
        text(40, 416, f"Дано ответов — {len(results)} из {len(track['scene'])}. Верных решений — {correct}.",
             11, B, GREEN)
        for i, (name, correct) in enumerate(results.items()):
            y = 443 + i*21
            text(40, y, name, 10.5, F, width=255)
            text(308, y, "Верное решение" if correct else "Разобрать ошибку", 10.5,
                 B, GREEN if correct else MUTED, 246)
    else:
        text(40, 425, "Ответов по этой роли пока нет.", 12, B)
        text(40, 452, "Можно пройти примерку и обсудить принятые решения с консультантом.",
             11, F, MUTED, count=2)

    heading(537, "03", "Учебные материалы")
    text(40, 559, "Выполнение отмечает сам студент. Данных о выдаче сертификатов нет.", 10, F, MUTED)
    if not steps:
        text(40, 589, "Подходящих материалов в каталоге пока нет.", 11, B, count=2)
    for i, step in enumerate(steps):
        checked = step["id"] in done
        y = 587 + i*37
        text(40, y, "Выполнено" if checked else "В плане", 10.5, B,
             GREEN if checked else MUTED, 108)
        text(150, y, catalog_item(step["id"])["title"], 10.5, F, width=404, count=2)

    page.setFillColor(HexColor(PALE))
    page.roundRect(40, H-761, W-80, 65, 12, fill=1, stroke=0)
    text(56, 717, "Следующий практический шаг", 11, B, GREEN)
    text(56, 737, role.step, 10.5, width=476, count=2)
    line(783)
    text(40, 803, "Профиль без контактов. Выполнение учебных заданий не подтверждает опыт работы.",
         10, F, MUTED)
    page.showPage()
    page.save()
    return stream.getvalue()


@router.post("/resume.pdf", response_class=Response,
             responses={200: {"content": {"application/pdf": {}}}})
def resume(data: Resume, request: Request):
    """Generate an anonymous résumé for the selected track, without free text or identity fields."""
    _, track, _ = resolve(request, data)
    results = _results(track, data.played)
    with lock:
        fonts()
        content = _render(track, set(data.done), results)
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="pulse-resume.pdf"', "Cache-Control": "no-store",
    })
