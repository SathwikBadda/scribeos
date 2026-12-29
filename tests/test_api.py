import anyio
import pytest
from fastapi.testclient import TestClient

from app import llm, main, stt
from app.schemas import Line, Verdict, Verdicts
from tests.test_checks import facts, med

c = TestClient(main.app)
LINES = [{"id": "L1", "text": "Dolo 650 BD five days"}]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    main._calls.clear()
    for k in ("SARVAM_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def test_extract_returns_reviewed_note(monkeypatch):
    async def fake(lines):
        return facts(med(strength="500 mg"))
    monkeypatch.setattr(llm, "extract", fake)
    r = c.post("/api/extract", json={"lines": LINES}).json()
    assert r["generics"] == ["PARACETAMOL"] and "strength_not_heard" in {i["code"] for i in r["issues"]}


def test_llm_failure_is_readable(monkeypatch):
    async def fake(lines):
        raise llm.LLMError("AI is busy")
    monkeypatch.setattr(llm, "extract", fake)
    r = c.post("/api/extract", json={"lines": LINES})
    assert r.status_code == 503 and r.json()["detail"] == "AI is busy"


def test_verify_flags_contradicted_and_skipped(monkeypatch):
    async def fake(*a, **k):
        return Verdicts(verdicts=[Verdict(claim=0, verdict="contradicted", reason="Said 3 days"), Verdict(claim=99, verdict="supported", reason="")])
    monkeypatch.setattr(llm, "_ask", fake)
    out = anyio.run(llm.verify, facts(med(), med("Pan")), [Line(**LINES[0])])
    assert [(i.level, i.path) for i in out] == [("block", "medicines.0"), ("check", "medicines.1")]


def test_audio_validation():
    def up(name, data, **d):
        return c.post("/api/transcribe", files={"file": (name, data)}, data=d).status_code
    assert up("a.exe", b"x" * 2000) == 415
    assert up("a.webm", b"x") == 422
    assert up("a.webm", b"x" * 4_500_000) == 413
    assert up("a.webm", b"x" * 2000, seconds=5000) == 413
    assert up("a.webm", b"x" * 2000, seconds=5) == 503  # no key: a clear message, not a crash


def test_groq_is_used_when_sarvam_fails(monkeypatch):
    async def fail(*a):
        raise stt.STTError("down")

    async def ok(*a):
        return [Line(id="L1", text="fever hai")]
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(stt, "start_batch", fail)
    monkeypatch.setattr(stt, "groq", ok)
    r = c.post("/api/transcribe", files={"file": ("a.webm", b"x" * 2000)}, data={"seconds": 60})
    assert r.json()["lines"][0]["text"] == "fever hai" and r.json()["backup"]


def test_limits_and_bad_ids(monkeypatch):
    assert c.get("/api/transcribe/..%2Fx").status_code == 404
    assert c.post("/api/extract", json={"lines": []}).status_code == 422
    assert c.post("/api/lines", json={"text": "x" * 20_001}).status_code == 422
    monkeypatch.setattr(main, "LIMIT", 0)
    assert c.post("/api/extract", json={"lines": LINES}).status_code == 429


def test_slip_and_static():
    r = c.post("/api/slip", json={"facts": facts(med()).model_dump(), "lang": "te"}).json()
    assert "ఉదయం" in r["text"] and "650 mg" in r["text"]
    assert c.get("/api/health").json()["ok"]


def report(**k):
    lines = k.pop("lines", LINES)
    body = {"facts": facts(med()).model_dump(), "lines": lines, "patient": {"name": "Test"}, "doctor": {"name": "Dr. Demo"}, "visited": "2026-12-29T21:00:00+05:30"}
    return c.post("/api/report", json=body | k)


def test_pdf_downloads_signed_and_draft():
    for extra in ({"signed": "2026-12-29T21:05:00+05:30"}, {"unresolved": ["Allergy to Penicillin is recorded."]}):
        r = report(**extra)
        assert r.status_code == 200 and r.content.startswith(b"%PDF") and r.headers["content-type"] == "application/pdf"


def test_pdf_handles_every_script_long_talks_and_odd_characters():
    texts = ["नहीं डॉक्टर", "లేదు డాక్టర్", "இல்லை", "ಇಲ್ಲ", "ഇല്ല", "না", "ના", "ਨਹੀਂ", "ନା", "😀 <b>x</b>", "x" * 400]
    r = report(lines=[{"id": f"L{i}", "text": t, "start": i, "end": i + 1} for i, t in enumerate(texts * 12)])
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_pdf_with_nothing_filled_in():
    assert report(facts=facts().model_dump(), patient={}, doctor={}).status_code == 200
