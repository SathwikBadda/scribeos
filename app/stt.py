"""Speech to text. Long recordings use Sarvam batch (speaker labels); short ones use Sarvam REST (fast).
Groq Whisper is the fallback. Every path returns the same list of lines."""
import asyncio
import json
import logging
import mimetypes
import os
import re
import tempfile
from pathlib import Path

import httpx
from pydantic import ValidationError
from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from .schemas import Line

log = logging.getLogger("scribe.stt")
MODEL = os.getenv("SARVAM_MODEL", "saaras:v4")
SHORT_SECONDS = 28

# Computers disagree on these names (macOS calls .m4a "audio/mp4a-latm", which Sarvam rejects), so set them here.
AUDIO_TYPES = {"m4a": "audio/mp4", "mp4": "audio/mp4", "webm": "audio/webm", "ogg": "audio/ogg", "opus": "audio/opus", "mp3": "audio/mpeg", "wav": "audio/wav", "aac": "audio/aac", "flac": "audio/flac", "amr": "audio/amr"}
for _ext, _type in AUDIO_TYPES.items():
    mimetypes.add_type(_type, f".{_ext}")
_transport: httpx.AsyncBaseTransport | None = None  # replaced in tests


class STTError(Exception):
    """Safe to show to the doctor."""


def _sarvam() -> AsyncSarvamAI:
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        raise STTError("Speech is not set up on this server. Paste the conversation instead.")
    return AsyncSarvamAI(api_subscription_key=key, timeout=60.0)


def _explain(e: ApiError) -> STTError:
    log.error("sarvam status %s", e.status_code)
    if e.status_code in (402, 429):
        return STTError("The speech service is busy or out of credit. Your recording is saved; try again or paste text.")
    if e.status_code in (401, 403):
        return STTError("The speech service rejected the API key.")
    return STTError("The speech service could not read this recording. Your recording is saved; try again.")


def split_sentences(words: list[dict], pause: float = 0.8) -> list[Line]:
    """Make lines from timed words: break at sentence ends and at pauses."""
    lines, cur = [], []
    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > pause or re.search(r"[.?!।]$", cur[-1]["text"])):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    return [Line(id=f"L{i}", text=" ".join(w["text"] for w in ws), start=ws[0]["start"], end=ws[-1]["end"])
            for i, ws in enumerate(lines, 1)]


def split_text(text: str) -> list[Line]:
    """Pasted or untimed text. Understands 'Doctor: ...' labels."""
    rows = [r.strip() for r in text.splitlines() if r.strip()]
    if len(rows) == 1:
        rows = [s.strip() for s in re.split(r"(?<=[?!।])\s+|(?<=[^\d\s]{2}\.)\s+", rows[0]) if s.strip()]
    out = []
    for i, row in enumerate(rows, 1):
        m = re.match(r"^\s*([A-Za-z][\w .]{0,18}?)\s*:\s*(.+)$", row)
        out.append(Line(id=f"L{i}", speaker=m.group(1) if m else "", text=m.group(2) if m else row))
    return out


def _hints(keyterms: list[str]) -> dict:
    return {"keyterms": keyterms} if keyterms else {}


def compare(lines: list[Line], plain: list[Line]) -> list[Line]:
    """Attach what the unhinted listen heard at the same moment. Hints rescue names ("2 look" -> "Dolo") but can also
    swap one real medicine for another ("Glynase" -> "Glycomet"), which only a second listen reveals."""
    for l in lines:
        if l.start is None or l.end is None:
            continue
        l.alt = " ".join(p.text for p in plain if p.start is not None and min(l.end, p.end) - max(l.start, p.start) > 0.25)
    return lines


async def short(audio: bytes, filename: str, language: str, keyterms: list[str]) -> list[Line]:
    client = _sarvam()

    async def listen(terms: list[str]) -> list[Line]:
        r = await client.speech_to_text.transcribe(file=(filename, audio), model=MODEL, mode="codemix", language_code=language,
                                                   timestamp_granularity="word", **_hints(terms))
        words = [{"text": w.text, "start": w.start, "end": w.end} for w in (getattr(r, "words", None) or [])]
        return split_sentences(words) if words else split_text(r.transcript or "")

    try:
        hinted, plain = await asyncio.gather(listen(keyterms), listen([]), return_exceptions=True)
        if isinstance(hinted, BaseException):
            raise hinted
    except ApiError as e:
        raise _explain(e) from e
    except (httpx.HTTPError, ValidationError) as e:
        raise STTError("Could not reach the speech service. Your recording is saved; try again.") from e
    return hinted if isinstance(plain, BaseException) else compare(hinted, plain)


async def start_batch(audio: bytes, filename: str, language: str, keyterms: list[str]) -> str:
    """Starts two jobs, with and without hints. Returns "hinted~plain", or just "hinted" if the second could not start."""
    client = _sarvam()

    async def start(terms: list[str]) -> str:
        job = await client.speech_to_text_job.create_job(model=MODEL, mode="codemix", language_code=language, with_diarization=True, **_hints(terms))
        with tempfile.TemporaryDirectory() as d:  # removed as soon as the upload ends
            path = Path(d) / filename
            path.write_bytes(audio)
            await job.upload_files([str(path)])
        await job.start()
        return job.job_id

    try:
        hinted, plain = await asyncio.gather(start(keyterms), start([]), return_exceptions=True)
        if isinstance(hinted, BaseException):
            raise hinted
    except ApiError as e:
        raise _explain(e) from e
    except (httpx.HTTPError, RuntimeError, ValidationError) as e:
        raise STTError("Could not upload to the speech service. Your recording is saved; try again.") from e
    return hinted if isinstance(plain, BaseException) else f"{hinted}~{plain}"


async def listen_twice_result(jobs: str) -> list[Line] | None:
    hinted, _, plain = jobs.partition("~")
    lines = await batch_result(hinted)
    if lines is None or not plain:
        return lines
    try:
        second = await batch_result(plain)
    except STTError:
        return lines   # the second listen is a safety extra; never lose the visit over it
    return None if second is None else compare(lines, second)


async def batch_result(job_id: str) -> list[Line] | None:
    """None while it is still running."""
    client = _sarvam()
    try:
        job = await client.speech_to_text_job.get_job(job_id)
        status = await job.get_status()
        state = status.job_state.lower()
        if state == "failed":
            raise STTError("The speech service could not read this recording. Try again or paste text.")
        if state != "completed":
            return None
        with tempfile.TemporaryDirectory() as d:
            await job.download_outputs(d)
            files = list(Path(d).glob("*.json"))
            if not files:
                raise STTError("The speech service returned no text. Try again or paste text.")
            return parse_batch(json.loads(files[0].read_text("utf-8")))
    except ApiError as e:
        if e.status_code == 429:
            return None  # polled too fast; the browser simply asks again
        raise _explain(e) from e
    except (httpx.HTTPError, RuntimeError, ValidationError, KeyError) as e:
        raise STTError("Lost contact with the speech service. Try again.") from e


def parse_batch(data: dict) -> list[Line]:
    entries = (data.get("diarized_transcript") or {}).get("entries") or []
    if entries:
        return split_segments([{"text": e.get("transcript", ""), "start": e.get("start_time_seconds") or 0, "end": e.get("end_time_seconds") or 0,
                                "speaker": f"Speaker {e.get('speaker_id', '?')}"} for e in entries])
    return split_text(data.get("transcript") or "")


HINT_SAFE = {"en", "hi", "english", "hindi"}


def split_segments(segments: list[dict]) -> list[Line]:
    """A speaker's turn can hold several sentences. Split them, sharing out the time by length, so each fact has its own line."""
    out = []
    for s in segments:
        parts = [p for p in re.split(r"(?<=[?!।])\s+|(?<=[^\d\s]{2}\.)\s+", s.get("text", "").strip()) if p]
        total, at = sum(map(len, parts)) or 1, s["start"]
        for p in parts:
            end = at + (s["end"] - s["start"]) * len(p) / total
            out.append(Line(id=f"L{len(out) + 1}", text=p, speaker=s.get("speaker", ""), start=round(at, 2), end=round(end, 2)))
            at = end
    return out


async def groq(audio: bytes, filename: str, language: str, keyterms: list[str]) -> list[Line]:
    """Backup. Medicine-name hints help in Hindi and English, but in testing they made Whisper translate Telugu
    into English, lose a dose and swap one medicine for another. So other languages never get hints."""
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise STTError("No backup speech service is set up.")
    lang = "" if language == "unknown" else language.split("-")[0]

    async def ask(client: httpx.AsyncClient, hints: bool) -> dict:
        data = {"model": os.getenv("GROQ_STT_MODEL", "whisper-large-v3"), "response_format": "verbose_json", "temperature": "0"}
        if lang:
            data["language"] = lang
        if hints:
            data["prompt"] = ", ".join(keyterms[:40])  # Whisper reads at most 224 tokens
        r = await client.post("https://api.groq.com/openai/v1/audio/transcriptions", headers={"Authorization": f"Bearer {key}"},
                              files={"file": (filename, audio)}, data=data)
        if r.status_code == 429 and float(r.headers.get("retry-after") or 60) <= 10:
            await asyncio.sleep(float(r.headers["retry-after"]))
            return await ask(client, hints)
        r.raise_for_status()
        return r.json()

    try:
        async with httpx.AsyncClient(timeout=60, transport=_transport) as client:
            hints = not lang or lang in HINT_SAFE
            result = await ask(client, hints)
            if hints and not lang and result.get("language", "").lower() not in HINT_SAFE:
                result = await ask(client, False)
    except httpx.HTTPError as e:
        raise STTError("Both speech services failed. Your recording is saved; try again or paste text.") from e
    return split_segments(result.get("segments", []))
