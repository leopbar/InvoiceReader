"""The live upload (server-sent events) that the upload page uses."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from backend import auth, main


@pytest.fixture
def upload(db, documents, monkeypatch):
    auth.create_user("user@example.test", "correct horse", "user")
    token, _ = auth.login("user@example.test", "correct horse", "test")

    def _upload(run_extraction):
        monkeypatch.setattr(main, "run_extraction", run_extraction)
        response = TestClient(main.app).post(
            "/api/upload/stream", headers={"Authorization": f"Bearer {token}"}, files={"file": ("nota.txt", "ação".encode())})
        assert response.headers["content-type"].startswith("text/event-stream")
        return response.text, [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return _upload


def _stored(documents):
    return list(documents.iterdir()) if documents.exists() else []


def test_progress_then_result(upload, documents, valid_invoice_data):
    def run(progress_callback, text, **_):
        assert text == "ação"
        progress_callback("reading", "")
        progress_callback("waiting_for_ai", "claude-opus-5-5")
        return {"success": True, "data": valid_invoice_data, "model_used": "claude-opus-5-5"}

    _, events = upload(run)
    assert [e.get("step", e["type"]) for e in events] == ["reading", "waiting_for_ai", "result"]
    metadata = events[-1]["data"]["data"]["metadata"]
    assert (metadata["original_filename"], metadata["model_used"]) == ("nota.txt", "claude-opus-5-5")
    assert [p.name for p in _stored(documents)] == [metadata["document_id"]]


def test_failed_extraction_stores_no_file(upload, documents):
    _, events = upload(lambda **_: {"success": False, "data": None, "error": "not an invoice"})
    assert events[-1]["data"]["error"] == "not an invoice"
    assert _stored(documents) == []


def test_crash_becomes_an_error_event(upload):
    def run(**_):
        raise RuntimeError("boom")
    assert upload(run)[1] == [{"type": "error", "message": "boom"}]


def test_result_survives_a_storage_failure(upload, monkeypatch, valid_invoice_data):
    def full(*_):
        raise OSError("disk full")
    monkeypatch.setattr(main, "store_document", full)
    _, events = upload(lambda **_: {"success": True, "data": valid_invoice_data})
    assert events[-1]["data"]["success"] is True
    assert events[-1]["data"]["data"]["metadata"]["document_id"] is None


def test_quiet_stream_sends_keepalives(upload, monkeypatch):
    monkeypatch.setattr(main, "STREAM_HEARTBEAT_SECONDS", 0.05)

    def slow(**_):
        time.sleep(0.3)
        return {"success": False, "data": None, "error": "x"}
    text, events = upload(slow)
    assert ": keepalive" in text
    assert events[-1]["type"] == "result"


def test_stream_gives_up_after_the_time_limit(upload, monkeypatch):
    monkeypatch.setattr(main, "STREAM_HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(main, "STREAM_TOTAL_TIMEOUT", 0.1)

    def stuck(**_):
        time.sleep(1)
        return {"success": False, "data": None, "error": "late"}
    assert upload(stuck)[1] == [{"type": "error", "message": "Extraction timed out"}]


def test_large_file_does_not_block_other_requests(upload, monkeypatch):
    """Reading a file (rendering a PDF) takes seconds, so it must not run on the event loop."""
    import asyncio
    process_file = main.process_file
    on_event_loop = []

    def spy(*args):
        try:
            asyncio.get_running_loop()
            on_event_loop.append(True)
        except RuntimeError:
            on_event_loop.append(False)
        return process_file(*args)
    monkeypatch.setattr(main, "process_file", spy)
    upload(lambda **_: {"success": False, "data": None, "error": "x"})
    assert on_event_loop == [False]
