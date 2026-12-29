"""Runs the real SDKs against fake servers: request shape, retries, refusals and the whole Sarvam batch flow."""
import json

import anyio
import httpx
import pytest
from sarvamai import AsyncSarvamAI

from app import llm, stt
from app.schemas import Line
from tests.test_checks import facts, med

LINES = [Line(id="L1", text="Dolo 650 BD five days")]


def groq(monkeypatch, *replies):
    seen, queue = [], list(replies)

    def handler(req):
        seen.append(json.loads(req.content))
        status, stop, text = queue.pop(0)
        return httpx.Response(status, headers={"retry-after": "0"}, json={"choices": [{"finish_reason": stop, "message": {"content": text}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(llm, "_transport", httpx.MockTransport(handler))
    return seen


GOOD = (200, "stop", facts(med()).model_dump_json())


def test_extract_request_and_parse(monkeypatch):
    seen = groq(monkeypatch, GOOD)
    assert anyio.run(llm.extract, LINES).medicines[0].name == "Dolo"
    schema = seen[0]["response_format"]["json_schema"]
    assert seen[0]["model"] == "openai/gpt-oss-120b" and schema["strict"]
    for node in [schema["schema"], *schema["schema"]["$defs"].values()]:
        assert node["additionalProperties"] is False and node["required"] == list(node["properties"])


@pytest.mark.parametrize("first", [(429, "", ""), (500, "", ""), (400, "", ""), (200, "length", '{"age": "3'), (200, "stop", "not json")])
def test_backup_model_takes_over(monkeypatch, first):
    seen = groq(monkeypatch, first, GOOD)
    assert anyio.run(llm.extract, LINES).medicines
    assert [s["model"] for s in seen] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def test_all_models_limited_is_readable(monkeypatch):
    groq(monkeypatch, *[(429, "", "")] * 3)
    with pytest.raises(llm.LLMError, match="free limit"):
        anyio.run(llm.extract, LINES)


def test_bad_key_is_readable(monkeypatch):
    seen = groq(monkeypatch, (401, "", ""))
    with pytest.raises(llm.LLMError, match="API key"):
        anyio.run(llm.extract, LINES)
    assert len(seen) == 1


def test_sarvam_batch_flow(monkeypatch):
    seen, state = [], {"n": 0}

    def handler(req):
        path = req.url.path
        seen.append((req.method, req.url.host, path, dict(req.headers)))
        if req.url.host == "store.test":
            return httpx.Response(201) if req.method == "PUT" else httpx.Response(200, json={"diarized_transcript": {"entries": [
                {"transcript": "fever hai", "start_time_seconds": 0, "end_time_seconds": 1, "speaker_id": "1"}]}})
        if path.endswith("/upload-files"):
            return httpx.Response(200, json={"job_id": "j1", "job_state": "Accepted", "storage_container_type": "Azure", "upload_urls": {"visit.webm": {"file_url": "https://store.test/up"}}})
        if path.endswith("/download-files"):
            return httpx.Response(200, json={"job_id": "j1", "job_state": "Completed", "storage_container_type": "Azure", "download_urls": {"0.json": {"file_url": "https://store.test/0.json"}}})
        status = {"job_id": "j1", "job_state": "Running", "created_at": "2026-12-29T00:00:00Z", "updated_at": "2026-12-29T00:00:00Z", "storage_container_type": "Azure"}
        if path.endswith("/status"):
            state["n"] += 1
            if state["n"] > 1:
                status |= {"job_state": "Completed", "job_details": [{"state": "Success", "inputs": [{"file_name": "visit.webm", "file_id": "0"}], "outputs": [{"file_name": "0.json", "file_id": "0"}]}]}
            return httpx.Response(200, json=status)
        if path.endswith("/start"):
            return httpx.Response(200, json=status)
        return httpx.Response(202, json={"job_id": "j1", "job_state": "Accepted", "storage_container_type": "Azure", "job_parameters": {}})
    monkeypatch.setattr(stt, "_sarvam", lambda: AsyncSarvamAI(api_subscription_key="secret", httpx_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))

    async def go():
        job = await stt.start_batch(b"x" * 2000, "visit.webm", "unknown", ["Dolo"])
        return job, await stt.batch_result("j1"), await stt.listen_twice_result(job)
    job, first, second = anyio.run(go)
    assert job == "j1~j1" and first is None and second[0].text == "fever hai" and second[0].speaker == "Speaker 1" and second[0].alt == "fever hai"
    assert all("secret" not in str(h) for m, host, p, h in seen if host == "store.test")  # the key never goes to file storage


@pytest.mark.parametrize("status,words", [(429, "busy"), (403, "API key"), (400, "could not read")])
def test_sarvam_errors_are_readable(monkeypatch, status, words):
    t = httpx.MockTransport(lambda r: httpx.Response(status, json={"error": {"message": "x", "code": "y", "request_id": "z"}}))
    monkeypatch.setattr(stt, "_sarvam", lambda: AsyncSarvamAI(api_subscription_key="k", httpx_client=httpx.AsyncClient(transport=t)))
    with pytest.raises(stt.STTError, match=words):
        anyio.run(stt.short, b"x", "a.webm", "unknown", [])


def test_unexpected_sarvam_reply_is_readable(monkeypatch):
    t = httpx.MockTransport(lambda r: httpx.Response(200, json={"surprise": 1}))
    monkeypatch.setattr(stt, "_sarvam", lambda: AsyncSarvamAI(api_subscription_key="k", httpx_client=httpx.AsyncClient(transport=t)))
    with pytest.raises(stt.STTError):
        anyio.run(stt.start_batch, b"x", "a.webm", "unknown", [])


@pytest.mark.parametrize("choice,detected,hints", [("unknown", "Hindi", [True]), ("unknown", "Telugu", [True, False]), ("te-IN", "Telugu", [False]), ("en-IN", "English", [True])])
def test_backup_speech_never_hints_outside_hindi_and_english(monkeypatch, choice, detected, hints):
    seen = []

    def handler(req):
        seen.append(b'name="prompt"' in req.content)
        return httpx.Response(200, json={"language": detected, "segments": [{"text": "Dolo 650 BD. Pan 40 subah.", "start": 0, "end": 4}]})
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(stt, "_transport", httpx.MockTransport(handler))
    lines = anyio.run(stt.groq, b"x", "a.webm", choice, ["Dolo"])
    assert seen == hints and [l.text for l in lines] == ["Dolo 650 BD.", "Pan 40 subah."] and lines[1].start == lines[0].end


def test_audio_types_do_not_depend_on_the_computer():
    import mimetypes
    assert mimetypes.guess_type("visit.m4a")[0] == "audio/mp4" and mimetypes.guess_type("visit.webm")[0] == "audio/webm"


def test_one_long_turn_becomes_one_line_per_sentence():
    lines = stt.parse_batch({"diarized_transcript": {"entries": [{"transcript": "Dolo 650 दिन में 3 बार लेना। Pan 40 सुबह।", "start_time_seconds": 10, "end_time_seconds": 20, "speaker_id": "0"}]}})
    assert [l.text for l in lines] == ["Dolo 650 दिन में 3 बार लेना।", "Pan 40 सुबह।"] and lines[1].speaker == "Speaker 0" and 10 < lines[1].start < 20
