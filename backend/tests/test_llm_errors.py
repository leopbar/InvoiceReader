"""How failures of the Anthropic API are classified: the graph retries, falls back or stops based on this."""
import json
from functools import partial

import anthropic
import httpx2 as httpx
import pytest

from backend.extraction import llm_clients, nodes
from backend.extraction.graph import run_extraction
from backend.extraction.llm_clients import LLMConfigError, LLMRefusalError, LLMResponse, LLMTransientError
from backend.extraction.schemas import LLMExtraction
from backend.settings_service import LLMSettings
from backend.tests.conftest import flat_extraction

SETTINGS = LLMSettings(model="claude-opus-5-5", effort="medium", fallback_model="claude-sonnet-5-5", api_key="sk-test")


@pytest.fixture
def api(monkeypatch):
    """Real SDK client whose HTTP calls get a canned answer, so the SDK's own error mapping is exercised."""
    def install(status=200, body=None, exception=None):
        requests = []

        def handler(request):
            requests.append(request)
            if exception:
                raise exception
            return httpx.Response(status, json=body or {})

        monkeypatch.setattr(llm_clients, "get_llm_settings", lambda: SETTINGS)
        monkeypatch.setattr(llm_clients, "MAX_RETRIES", 0)
        monkeypatch.setattr(anthropic, "Anthropic", partial(
            anthropic.Anthropic, http_client=httpx.Client(transport=httpx.MockTransport(handler))))
        return requests
    return install


def _error(kind):
    return {"type": "error", "error": {"type": kind, "message": "details"}}


@pytest.mark.parametrize("status, kind, expected", [
    (400, "invalid_request_error", LLMConfigError),
    (401, "authentication_error", LLMConfigError),
    (403, "permission_error", LLMConfigError),
    (404, "not_found_error", LLMConfigError),
    (429, "rate_limit_error", LLMTransientError),
    (500, "api_error", LLMTransientError),
    (529, "overloaded_error", LLMTransientError),
    (413, "request_too_large", LLMTransientError),
])
def test_http_errors(api, status, kind, expected):
    api(status, _error(kind))
    with pytest.raises(expected):
        llm_clients.extract_with_claude("claude-opus-5-5", "sys", [{"type": "text", "text": "x"}])


@pytest.mark.parametrize("exception", [httpx.ConnectError("no network"), httpx.ReadTimeout("slow")])
def test_network_errors_are_transient(api, exception):
    api(exception=exception)
    with pytest.raises(LLMTransientError):
        llm_clients.extract_with_claude("claude-opus-5-5", "sys", [{"type": "text", "text": "x"}])


def test_answer_over_http(api):
    requests = api(body={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
        "stop_sequence": None, "usage": {"input_tokens": 7, "output_tokens": 3},
        "content": [{"type": "text", "text": json.dumps(flat_extraction(supplier_name="Ação Ltda"))}],
    })
    response = llm_clients.extract_with_claude("claude-opus-5-5", "sys", [{"type": "text", "text": "x"}])
    assert response.parsed.supplier_name == "Ação Ltda"
    assert (response.input_tokens, response.output_tokens) == (7, 3)
    assert json.loads(requests[0].content)["model"] == "claude-opus-5-5"


def test_key_check(api):
    api(body={"id": "claude-opus-5-5", "type": "model", "display_name": "Claude Opus 5.5", "created_at": "2026-01-01T00:00:00Z"})
    assert llm_clients.test_api_key("sk-test", "claude-opus-5-5") == "Claude Opus 5.5"


@pytest.mark.parametrize("status, kind, message", [
    (401, "authentication_error", "Invalid API key"),
    (404, "not_found_error", "cannot access claude-opus-5-5"),
    (500, "api_error", "Could not reach Anthropic"),
])
def test_key_check_explains_the_problem(api, status, kind, message):
    api(status, _error(kind))
    with pytest.raises(LLMConfigError, match=message):
        llm_clients.test_api_key("sk-test", "claude-opus-5-5")


# ─── What the whole graph does with those failures ───────────────────────────

@pytest.fixture
def answers(monkeypatch):
    def install(*queue):
        queue, models = list(queue), []

        def extract(model, system, content):
            models.append(model)
            answer = queue.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        monkeypatch.setattr(nodes, "get_llm_settings", lambda: SETTINGS)
        monkeypatch.setattr(nodes, "extract_with_claude", extract)
        return models
    return install


def _response(parsed=None, stop_reason="end_turn", model="claude-opus-5-5"):
    data = LLMExtraction.model_validate(parsed) if parsed else None
    return LLMResponse(parsed=data, model=model, stop_reason=stop_reason, input_tokens=10, output_tokens=5)


GOOD = flat_extraction(supplier_name="Acme", invoice_number="1", total_amount=10.0)


def test_cut_off_answer_uses_the_fallback_model(answers):
    models = answers(_response(stop_reason="max_tokens"), _response(GOOD, model="claude-sonnet-5-5"))
    result = run_extraction(text="invoice", file_type="txt")
    assert result["success"]
    assert models == ["claude-opus-5-5", "claude-sonnet-5-5"]
    assert result["token_stats"] == {"input_tokens": 20, "output_tokens": 10}


def test_both_models_down(answers):
    answers(LLMTransientError("overloaded"), LLMTransientError("overloaded"))
    result = run_extraction(text="invoice", file_type="txt")
    assert (result["success"], result["attempts"]) == (False, 2)
    assert "temporarily unavailable" in result["error"]


def test_refusal_is_not_retried(answers):
    models = answers(LLMRefusalError("The model declined to process this document."))
    result = run_extraction(text="invoice", file_type="txt")
    assert "declined" in result["error"]
    assert len(models) == 1


def test_repair_that_fails_again_is_an_error(answers):
    bad = flat_extraction(supplier_name="Acme", invoice_date="31/02/2026")
    models = answers(_response(bad), _response(bad))
    result = run_extraction(text="invoice", file_type="txt")
    assert "did not pass validation" in result["error"]
    assert result["validation_errors"][0]["loc"] == "invoice_info.invoice_date"
    assert len(models) == 2


def test_blank_document_never_reaches_the_model(answers):
    models = answers()
    result = run_extraction(text="", file_type="txt")
    assert "no readable content" in result["error"]
    assert models == []
