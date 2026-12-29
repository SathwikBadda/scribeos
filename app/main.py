"""ScribeOS API. Stateless: consultations live in the doctor's browser, never on this server."""
import json
import logging
import os
import re
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env.local")

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.responses import JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from . import checks, drugs, llm, report, slip, stt  # noqa: E402
from .schemas import Facts, Line, Medicine  # noqa: E402

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("scribe")
app = FastAPI(title="ScribeOS", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

MAX_AUDIO = 4_400_000   # Vercel rejects bodies over 4.5 MB
MAX_SECONDS = 15 * 60
MAX_CHARS = 20_000
LANGUAGES = {"unknown", "en-IN", "hi-IN", "te-IN", "ta-IN", "kn-IN", "ml-IN", "mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN", "ur-IN"}
EXTENSIONS = {"webm", "mp4", "m4a", "mp3", "wav", "ogg", "opus", "aac", "flac", "amr"}

# Second line of defence only: memory is per server instance. The shared limit is the Vercel firewall rule in the README.
_calls: dict[str, deque] = defaultdict(deque)
LIMIT, WINDOW = int(os.getenv("CALLS_PER_10_MIN", "60")), 600


def throttle(request: Request) -> None:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    q, now = _calls[ip], time.time()
    while q and q[0] < now - WINDOW:
        q.popleft()
    if len(q) >= LIMIT:
        raise HTTPException(429, "Too many requests from this network. Wait a few minutes, or use a saved sample.")
    q.append(now)
    if len(_calls) > 5000:
        _calls.clear()


@app.exception_handler(llm.LLMError)
@app.exception_handler(stt.STTError)
async def friendly(_: Request, e: Exception):
    return JSONResponse({"detail": str(e)}, status_code=503)


class Transcript(BaseModel):
    lines: list[Line] = Field(max_length=600)


class Note(Transcript):
    facts: Facts


class SpokenIn(BaseModel):
    words: str = Field(min_length=1, max_length=1500)
    line_id: str = Field(pattern=r"^V\d{1,3}$")
    medicines: list[Medicine] = Field(max_length=40)


class SlipIn(BaseModel):
    facts: Facts
    lang: str = "en"


Short = Annotated[str, Field(max_length=200)]


class ReportIn(Note):
    patient: dict[Short, Short] = {}
    doctor: dict[Short, Short] = {}
    visited: datetime             # with the browser's own time zone, so the printed time matches the clinic's clock
    signed: datetime | None = None
    unresolved: list[Annotated[str, Field(max_length=400)]] = Field(default=[], max_length=60)


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CHARS)


def _usable(lines: list[Line]) -> None:
    size = sum(len(l.text) for l in lines)
    if size < 3:
        raise HTTPException(422, "Nothing was heard. Check the microphone, or paste the conversation.")
    if size > MAX_CHARS:
        raise HTTPException(413, "This conversation is too long for the demo.")


def _review(facts: Facts, lines: list[Line]) -> dict:
    return {"facts": facts, "issues": checks.check(facts, lines),
            "left_out": checks.left_out(facts, lines), "generics": checks.generics(facts)}


@app.get("/api/health")
def health():
    return {"ok": True, "ai": bool(os.getenv("GROQ_API_KEY")),
            "speech": bool(os.getenv("SARVAM_API_KEY") or os.getenv("GROQ_API_KEY"))}


@app.get("/api/drugs")
def drug_names():
    return [{"name": d.name, "generic": d.generic, "strengths": d.labels()} for d in drugs.all_drugs()]


@app.post("/api/transcribe", dependencies=[Depends(throttle)])
async def transcribe(file: Annotated[UploadFile, File()], seconds: Annotated[float, Form()] = 0,
                     language: Annotated[str, Form()] = "unknown", keyterms: Annotated[str, Form()] = "[]"):
    ext = (file.filename or "").rsplit(".", 1)[-1].lower()
    if ext not in EXTENSIONS:
        raise HTTPException(415, "Use an audio file: mp3, m4a, wav, webm, ogg, aac or flac.")
    if language not in LANGUAGES:
        raise HTTPException(422, "Unknown language.")
    if seconds > MAX_SECONDS:
        raise HTTPException(413, "Recordings can be up to 15 minutes.")
    audio = await file.read(MAX_AUDIO + 1)
    if len(audio) > MAX_AUDIO:
        raise HTTPException(413, "This file is over 4 MB. Use mp3 or m4a, or a shorter clip.")
    if len(audio) < 1000:
        raise HTTPException(422, "The recording is empty. Check the microphone and try again.")
    try:
        mine = json.loads(keyterms)
        mine = [t for t in mine if isinstance(t, str)][:25] if isinstance(mine, list) else []
    except json.JSONDecodeError:
        mine = []
    name = f"visit.{ext}"
    terms = drugs.keyterms(mine)   # the doctor's own medicines first, then common ones
    try:
        if 0 < seconds <= stt.SHORT_SECONDS:
            lines = await stt.short(audio, name, language, terms)
        else:
            return {"job": await stt.start_batch(audio, name, language, terms)}
    except stt.STTError:
        if not os.getenv("GROQ_API_KEY"):
            raise
        log.warning("sarvam failed, using groq")
        lines = await stt.groq(audio, name, language, terms)
        _usable(lines)
        return {"lines": lines, "backup": True}
    _usable(lines)
    return {"lines": lines}


@app.get("/api/transcribe/{job}")
async def transcribe_status(job: str):
    if not re.fullmatch(r"[\w-]{8,80}(~[\w-]{8,80})?", job):
        raise HTTPException(404, "Unknown recording.")
    lines = await stt.listen_twice_result(job)
    if lines is None:
        return {"job": job}
    _usable(lines)
    return {"lines": lines}


@app.post("/api/lines")
def lines_from_text(body: TextIn):
    lines = stt.split_text(body.text)
    _usable(lines)
    return {"lines": lines}


@app.post("/api/extract", dependencies=[Depends(throttle)])
async def extract(body: Transcript):
    _usable(body.lines)
    facts = checks.tidy(await llm.extract(body.lines), body.lines)
    return _review(facts, body.lines)


@app.post("/api/check")
def recheck(body: Note):
    return _review(body.facts, body.lines)


@app.post("/api/verify", dependencies=[Depends(throttle)])
async def verify(body: Note):
    _usable(body.lines)
    return {"issues": await llm.verify(body.facts, body.lines)}


@app.post("/api/fix", dependencies=[Depends(throttle)])
async def fix(body: SpokenIn):
    return await llm.spoken_fix(body.words, body.line_id, body.medicines)


@app.post("/api/slip")
def patient_slip(body: SlipIn):
    s = slip.build(body.facts, body.lang)
    return {"slip": s, "text": slip.as_text(s)}


@app.post("/api/report", dependencies=[Depends(throttle)])
def visit_report(body: ReportIn):
    if sum(len(l.text) for l in body.lines) > MAX_CHARS:
        raise HTTPException(413, "This conversation is too long for the demo.")
    pdf = report.build(body.facts, body.lines, body.patient, body.doctor, body.signed, body.visited, body.unresolved)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="visit.pdf"'})


app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "web", html=True), name="web")
