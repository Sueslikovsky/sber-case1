"""A signed plan is the one source for the on-screen checklist, PDF and calendar."""
from io import BytesIO
from pathlib import Path
import os
import re
from threading import Lock

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import simpleSplit

from events import today

INK, GREEN, MUTED, EDGE, PALE = "#142621", "#087745", "#50635A", "#CFDED4", "#ECF8EF"
W,H = A4
F,B = "PulseText", "PulseBold"
lock = Lock()


def fonts():
    if F in pdfmetrics.getRegisteredFontNames():
        return
    base = Path(os.environ.get("WINDIR","C:/Windows")) / "Fonts"
    for folder,regular,bold in [
        (base,"arial.ttf","arialbd.ttf"),
        (Path("/usr/share/fonts/truetype/dejavu"),"DejaVuSans.ttf","DejaVuSans-Bold.ttf"),
        (Path("/System/Library/Fonts/Supplemental"),"Arial.ttf","Arial Bold.ttf"),
    ]:
        if (folder/regular).exists() and (folder/bold).exists():
            pdfmetrics.registerFont(TTFont(F,str(folder/regular)))
            pdfmetrics.registerFont(TTFont(B,str(folder/bold)))
            return
    raise RuntimeError("Для PDF нужен Arial или DejaVu Sans")


def make_pdf(plan, selected, done, full_url, lookup):
    with lock:
        fonts()
        return _render(plan, selected, done, full_url, lookup)


def _render(plan, selected, done, full_url, lookup):
    out = BytesIO()
    c = Canvas(out, pagesize=A4, pageCompression=1)
    c.setTitle("Пульс · Карта карьерной траектории")
    c.setAuthor("Пульс для студентов")
    tracks = sorted(plan["tracks"], key=lambda t: t["id"] != selected)
    number=0
    def line(y):
        c.setStrokeColor(HexColor(EDGE))
        c.setLineWidth(0.65)
        c.line(38,H-y,W-38,H-y)

    def text(x,y,value,size=11,font=F,color=INK,width=510,limit=3,leading=1.27):
        clean = re.sub(r"\s+"," ",str(value)).strip()
        rows=simpleSplit(clean,font,size,width)
        if limit and len(rows)>limit:
            rows=rows[:limit]
            rows[-1]=rows[-1].rstrip()[:-2].strip()+"…"
        c.setFont(font,size)
        c.setFillColor(HexColor(color))
        for row in rows:
            c.drawString(x,H-y,row)
            y+=size*leading
        return y

    def link(url,x,y,w,h):
        c.linkURL(full_url(url),(x,H-y-h,x+w,H-y),relative=0,thickness=0)

    def head(section):
        nonlocal number
        number+=1
        text(38,46,"Пульс",21,B,GREEN)
        text(118,45,"для студентов",10,F,MUTED)
        text(362,44,section,10,B,GREEN,198)
        line(62)
        line(790)
        text(38,811,"Карта развития   /   "+today().strftime("%d.%m.%Y"),10,F,MUTED)
        text(528,811,str(number).zfill(2),10,B,GREEN)

    cards={}
    for i, t in enumerate(tracks):
        head("Выбранное направление" if i==0 else "Направление для сравнения")
        text(38,102,t["title"],23,B,INK,516,2,1.08)
        text(38,152,t["why"],11,F,MUTED,515,3)
        text(38,206,"Что стоит проверить",14,B)
        if t.get("lab"):
            text(352,206,f"Практикум · {t['lab']['score']} из {t['lab']['total']}",10,B,GREEN,205,1)
        for j,s in enumerate(t["skills"][:3]):
            y=229+j*34
            text(38,y,s["name"],10.5,B,INK,202,2)
            text(248,y,s["status"],10,B,GREEN,307,1)
            text(248,y+13,s["evidence"].split(" Должностные.docx")[0],9.3,F,MUTED,307,1)
        line(321)
        text(38,351,"Первые три шага" if len(t["steps"])==3 else "Доступные шаги",16,B)
        if t.get("hours"):
            text(292,350,f"До {t['hours']} ч в неделю",10,B,GREEN,245,1)
        for j,s in enumerate(t["steps"]):
            cards[s["id"]]=s
            y=382+98*j
            checked=s["id"] in done and i==0
            c.setFillColor(HexColor(GREEN if checked else PALE))
            c.roundRect(38,H-y-8,25,25,8,stroke=0,fill=1)
            text(47,y+1,str(j+1),11,B,"#FFFFFF" if checked else GREEN)
            text(76,y,s["title"],12,B,INK,478,2,1.15)
            text(76,y+30,s["description"],10.3,F,MUTED,478,2,1.2)
            week=f"Неделя {s['week']}   /   " if s.get("week") and not checked else ""
            if t.get("paused"):
                week="На паузе   /   "
            elif s.get("due"):
                week+="до "+".".join(reversed(s["due"].split("-")))+"   /   "
            text(76,y+58,("Выполнено   /   " if checked else week) + s["kind"]+"   ·   Открыть карточку",10,B,GREEN,310,1)
            link(s["url"],74,y+45,285,18)
            link(s["url"],74,y-14,482,30)
            text(408,y+58,"Аннотация в PDF",10,B,GREEN)
            c.linkRect("",s["id"],(405,H-y-62,552,H-y-44),relative=0,thickness=0)
            line(y+74)
        if len(t["steps"]) < 3:
            y=382+98*len(t["steps"])
            text(38,y,"В каталоге пока не хватает материалов",12,B,GREEN,514,1)
            text(38,y+24,"Самостоятельная практика. "+t["next"],10,F,MUTED,514,3)
        ev=t.get("event",plan["event"])
        if ev:
            text(38,684,ev["label"]+"   /   "+ev["source"],10,B,GREEN,515,1)
            text(38,709,ev["title"],13,B,INK,516,2,1.08)
            text(38,740,ev["description"],10,F,MUTED,515,2,1.15)
            text(38,774,"Открыть страницу организатора",10,B,GREEN)
            link(ev["url"],38,690,515,88)
        else:
            text(38,694,"В каталоге пока нет будущих событий.",11,F,MUTED)
        c.showPage()
    if program:=plan.get("admission"):
        head("Поступление")
        text(38,109,"Выбранная программа",21,B,INK)
        text(38,160,program["university"],15,B,GREEN,516,3)
        text(38,237,program["title"],18,B,INK,516,4)
        text(38,350,program["city"],12,F,MUTED,516,2)
        text(38,404,"Проверь условия приёма и сроки на сайте вуза.",12,F,INK,516,2)
        for i,(label,key) in enumerate([("Страница программы","url"),("Как поступить","admission")]):
            if program.get(key,"").startswith("https://"):
                text(38,471+i*53,label,13,B,GREEN)
                link(program[key],38,450+i*53,340,32)
        c.showPage()
    for j,s in enumerate(cards.values()):
        if j%2==0:
            head("Материалы каталога")
        row=lookup(s["id"])
        base=97+351*(j%2)
        c.bookmarkPage(s["id"],fit="FitH",top=H-base+24)
        text(38,base,row["kind"]+"   /   "+row["source"],10,B,GREEN,518,1)
        text(38,base+30,row["title"],16,B,INK,514,3,1.14)
        # Full source annotation kept inside the PDF, including when the demo is offline.
        size=11
        desc=" ".join(row["description"].split())
        while len(simpleSplit(desc,F,size,513))*size*1.25>210 and size>7:
            size-=.25
        text(38,base+87,desc,size,F,INK,513,0,1.25)
        text(38,base+308,"Открыть карточку материала",10,B,GREEN)
        link(row["url"],38,base+294,250,20)
        if j%2: c.showPage()
        else: line(base+329)
    c.save()
    return out.getvalue()
