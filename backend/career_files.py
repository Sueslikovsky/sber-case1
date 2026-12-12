"""Consultant exports and private resume import. Only a fixed vocabulary leaves the parser."""
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from interview import normalize
from trajectory import PRACTICE, catalog_item
from routes import Export, resolve

router=APIRouter(prefix="/api/v1",tags=["career"])
LIMIT=3*1024*1024


@router.get("/mentor/avatar.jpg",include_in_schema=False)
def avatar():
    return FileResponse(Path(__file__).with_name("telegram-avatar.jpg"),media_type="image/jpeg")


@router.post("/exports/map.pptx")
def deck(data:Export,request:Request):
    from deck import make_pptx
    snapshot,t,url=resolve(request,data)
    if data.program_id:
        from routes import admission_choice
        snapshot["admission"]=admission_choice(t,data.program_id)
    return Response(make_pptx(snapshot,t["id"],data.done,url),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition":'attachment; filename="pulse-map.pptx"',"Cache-Control":"no-store"})


def read_skills(raw:bytes,ext:str):
    if ext==".pdf":
        from pypdf import PdfReader
        pdf=PdfReader(BytesIO(raw))
        if pdf.is_encrypted or len(pdf.pages)>12:
            raise ValueError()
        text="\n".join((p.extract_text() or "")[:12000] for p in pdf.pages)
    elif ext==".docx":
        from docx import Document
        with ZipFile(BytesIO(raw)) as z:
            if len(z.infolist())>300 or sum(i.file_size for i in z.infolist())>12*1024*1024:
                raise ValueError()
        doc=Document(BytesIO(raw))
        text="\n".join([p.text for p in doc.paragraphs]+[c.text for table in doc.tables for r in table.rows for c in r.cells])
    else:
        text=raw.decode("utf-8-sig")
    text=normalize(text[:70000])
    found=[]
    for case in PRACTICE.values():
        for term in [case["name"], *case["terms"]]:
            if len(term)>=2 and re.search(r"(?<!\w)"+re.escape(normalize(term))+r"(?!\w)",text):
                found.append(case["name"])
                break
    return list(dict.fromkeys(found))[:12]


@router.post("/resume/skills")
async def resume(request:Request):
    ext="."+request.query_params.get("format","").lower()
    if ext not in (".pdf",".docx",".txt"):
        raise HTTPException(415,"Подходит PDF, DOCX или TXT.")
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>LIMIT:
            raise HTTPException(413,"Допустим размер до 3 МБ.")
        raw.extend(chunk)
    try:
        found=await run_in_threadpool(read_skills,bytes(raw),ext)
    except Exception:
        raise HTTPException(422,"Не удалось прочитать файл. Подойдёт текстовый PDF без пароля, DOCX или TXT.") from None
    return {"skills":found}
