"""
Tests for backend.extraction.llm_clients — request shape and response handling (no network).
"""
import json
from types import SimpleNamespace

import pytest

from backend.extraction import llm_clients
from backend.extraction.llm_clients import LLMConfigError, LLMRefusalError, extract_with_claude
from backend.settings_service import LLMSettings

VALID = {
    "is_invoice": True,
    "supplier": {"name": "Acme", "address": None, "tax_id": None, "phone": None, "email": None},
    "invoice_info": {"invoice_number": "1", "invoice_date": None, "due_date": None, "currency": None,
                     "payment_terms": None, "purchase_order": None},
    "bill_to": {k: None for k in ["company_name", "address_line", "city", "state", "zip_code", "country"]},
    "ship_to": {k: None for k in ["company_name", "address_line", "city", "state", "zip_code", "country"]},
    "line_items": [],
    "totals": {"subtotal": None, "tax_amount": None, "discount": None, "shipping": None,
               "total_amount": None, "amount_due": None},
    "notes": None,
    "locations": [],
}


class FakeClient:
    def __init__(self, text, stop_reason="end_turn"):
        self.calls = []
        self._text, self._stop = text, stop_reason
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=self._text)],
            stop_reason=self._stop,
            model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=100, output_tokens=50),
        )


@pytest.fixture
def setup(monkeypatch):
    def install(text, stop_reason="end_turn", effort="medium", key="sk-test"):
        client = FakeClient(text, stop_reason)
        monkeypatch.setattr(llm_clients, "_client", lambda api_key: client)
        monkeypatch.setattr(llm_clients, "get_llm_settings",
                            lambda: LLMSettings(model="claude-opus-5-5", effort=effort, api_key=key))
        return client
    return install


def test_request_shape_opus(setup):
    client = setup(json.dumps(VALID), effort="high")
    res = extract_with_claude("claude-opus-5-5", "sys", [{"type": "text", "text": "x"}])
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["effort"] == "high"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default"
    assert "thinking" not in call and "temperature" not in call
    assert res.parsed.supplier.name == "Acme"
    assert res.input_tokens == 100


def test_haiku_has_no_server_fallback(setup):
    client = setup(json.dumps(VALID))
    extract_with_claude("claude-haiku-5-5", "sys", [])
    assert "fallbacks" not in client.calls[0]
    assert "betas" not in client.calls[0]


def test_truncated_output_returns_none(setup):
    setup('{"is_invoice": true, "supplier": {', stop_reason="max_tokens")
    res = extract_with_claude("claude-opus-5-5", "sys", [])
    assert res.parsed is None
    assert res.stop_reason == "max_tokens"


def test_schema_mismatch_returns_none(setup):
    setup('{"unexpected": 1}')
    assert extract_with_claude("claude-opus-5-5", "sys", []).parsed is None


def test_refusal_raises(setup):
    setup("", stop_reason="refusal")
    with pytest.raises(LLMRefusalError):
        extract_with_claude("claude-opus-5-5", "sys", [])


def test_missing_key_is_config_error(setup):
    setup("{}", key=None)
    with pytest.raises(LLMConfigError):
        extract_with_claude("claude-opus-5-5", "sys", [])
