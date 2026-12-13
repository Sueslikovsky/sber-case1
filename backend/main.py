"""Serve /api and the built React app from the same origin."""

import asyncio
import os
from urllib.parse import urlsplit
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from gigachat import GigaChat
from interview import Interview, Result, interview, is_school, prepare
import ai_audit
import economy
from economy_api import router as economy_api
from admission import router as admission
from rehearsal import router as rehearsal_router
from room_checkin import router as room_checkin_router
from career_life import router as career_life_router
from coach import Coach
from routes import router as career
from mentor import router as mentor
from insight import router as insight
from match_review import router as match_review
from career_files import router as files
from cabinet import router as cabinet
from portfolio import router as portfolio
from method_api import router as method_router
import methodology
from starlette.concurrency import run_in_threadpool
from cabinet_store import _postgres, test_hr_session, valid_demo_pass
from pulse_bot_link import router as telegram
from progress import router as progress_router
from legacy_scores import router as scores
from resume_pdf import router as resume
from skill_lab import router as skill_lab
from voice import router as voice

app = FastAPI(title="Пульс · Карьерный ассистент", version="2.0", docs_url="/api/v1/docs", redoc_url=None)
DIST = (Path(__file__).resolve().parents[1] / "frontend" / "dist").resolve()
provider = GigaChat()
app.state.coach = Coach(provider)
app.include_router(career)
app.include_router(mentor)
app.include_router(insight)
app.include_router(match_review)
app.include_router(files)
app.include_router(cabinet)
app.include_router(portfolio)
app.include_router(progress_router)
app.include_router(method_router)
app.include_router(telegram)
app.include_router(scores)
app.include_router(resume)
app.include_router(skill_lab)
app.include_router(voice)
app.include_router(economy_api)
app.include_router(admission)
app.include_router(rehearsal_router)
app.include_router(room_checkin_router)
app.include_router(career_life_router)


@app.middleware("http")
async def framing(request:Request, call_next):
    demo=request.headers.getlist("X-Pulse-Demo-Student")
    if demo:
        if len(demo)!=1 or not valid_demo_pass(demo[0]):
            return JSONResponse(status_code=403,content={"detail":"Открой новую тестовую анкету из кабинета работодателя."})
        if request.url.path.startswith(("/api/v1/method","/api/v1/cabinet/hr","/api/v1/hr/","/api/v1/cabinet/life/worker","/api/v1/telegram/")):
            return JSONResponse(status_code=403,content={"detail":"В тестовой анкете этот раздел недоступен."})
    scope=test_hr_session.set(bool(demo))
    rules=None
    try:
        if request.url.path in economy.ENDPOINTS and request.method=="POST":
            rules=methodology.current.set(await run_in_threadpool(methodology.read))
        response=await economy.measure(request,call_next)
    finally:
        if rules is not None:
            methodology.current.reset(rules)
        test_hr_session.reset(scope)
    if "text/html" in response.headers.get("content-type",""):
        trusted=[]
        for origin in os.environ.get("PULSE_EMBED_ORIGINS","").split(","):
            part=urlsplit(origin.strip())
            if part.scheme in ("https","http") and part.netloc and not part.username and all(c not in part.netloc for c in "; *'"):
                trusted.append(f"{part.scheme}://{part.netloc}")
        hosts=" ".join(trusted) if request.url.path=="/embed" else ""
        response.headers["Content-Security-Policy"]=("frame-ancestors 'self' "+hosts).strip()
    response.headers["X-Content-Type-Options"]="nosniff"
    if request.method=="POST":response.headers["Cache-Control"]="no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, _exc: RequestValidationError):
    # Never echo the original answers or unrecognised personal details in errors.
    return JSONResponse(status_code=422, content={"detail": "Проверь данные профиля и ответы."})


@app.get("/api/health")
def health():
    if dsn := os.getenv("PULSE_CABINET_POSTGRES"):
        try:
            with _postgres(dsn) as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception:
            return JSONResponse(status_code=503, content={"status": "unavailable", "database": "postgres"})
    return {"status": "ok", "mode": app.state.coach.engine, "version": app.version,
            "database": "postgres" if os.getenv("PULSE_CABINET_POSTGRES") else "sqlite",
            "gigachat": provider.status}


@app.post("/api/v1/interview", response_model=Result,tags=["career"])
@app.post("/api/interview", response_model=Result,include_in_schema=False)
async def run_interview(payload: Interview) -> Result:
    payload = prepare(payload)
    result = interview(payload)
    economy.interview_stage(payload,result.question)
    if result.question and economy.simple_language() and not is_school(payload):
        simple={"goal":"Что хочешь выбрать или найти?", "interest":"Что тебе интересно делать?",
                "experience":"Что ты уже пробовал делать?", "behavior":"Чем ты помог команде?",
                "values":"Что для тебя важно в работе?"}
        if result.question.id in simple:
            result.question.text = simple[result.question.id]
    if not result.question or is_school(payload) or payload.minor:
        ai_audit.record("local","dialogue","local")
        return result
    if result.question and app.state.coach.local:
        if await app.state.coach.ask(payload, result.question):
            result.mode="qwen"
    elif provider.mode == "gigachat" and result.question and result.question.id != "goal":
        try:
            text = await asyncio.wait_for(provider.rewrite(payload, result.question), timeout=7)
        except TimeoutError:
            text = None
        if text:
            result.mode = "gigachat"
            result.question.text = text
    else:
        ai_audit.record("local","dialogue","local")
    return result


@app.get("/api/v1/ai/audit",tags=["career"])
def ai_usage():
    return ai_audit.totals()


@app.get("/{path:path}", include_in_schema=False)
async def frontend(path: str):
    if path == "api" or path.startswith("api/") or any(
        part.startswith(".") for part in path.replace("\\","/").split("/")
    ):
        raise HTTPException(404)
    candidate = (DIST / path).resolve()
    if not candidate.is_relative_to(DIST):
        raise HTTPException(404)
    if candidate.is_file():
        if candidate.suffix == ".ics":
            return FileResponse(candidate, media_type="text/calendar; charset=utf-8", filename=candidate.name)
        return FileResponse(candidate)
    if candidate.suffix or path.startswith("assets/"):
        raise HTTPException(404)
    index = DIST / "index.html"
    if not index.is_file():
        raise HTTPException(503, "Сначала собери клиент в frontend.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
