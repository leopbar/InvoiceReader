"""
Tests for backend.extraction.graph — routing logic and end-to-end runs with a fake Claude client.
"""
import pytest

from backend.extraction import graph as graph_mod
from backend.extraction import nodes as nodes_mod
from backend.extraction.graph import route_after_validate, build_graph, run_extraction
from backend.extraction.llm_clients import LLMResponse, LLMTransientError, LLMConfigError
from backend.extraction.schemas import LLMExtraction
from backend.settings_service import LLMSettings


class TestRouteAfterValidate:
    def test_success(self):
        assert route_after_validate({"error_kind": None, "parsed_data": {"a": 1}}) == "finalize_success"

    def test_transient_goes_to_fallback(self):
        state = {"error_kind": "transient", "fallback_model": "claude-sonnet-5-5", "fallback_used": False}
        assert route_after_validate(state) == "fallback_model"

    def test_transient_after_fallback_is_error(self):
        state = {"error_kind": "transient", "fallback_model": "claude-sonnet-5-5", "fallback_used": True}
        assert route_after_validate(state) == "finalize_error"

    def test_transient_without_fallback_model_is_error(self):
        state = {"error_kind": "transient", "fallback_model": None, "fallback_used": False}
        assert route_after_validate(state) == "finalize_error"

    def test_validation_goes_to_repair(self):
        state = {"error_kind": "validation", "repair_attempts": 0, "max_repair_attempts": 1}
        assert route_after_validate(state) == "repair"

    def test_validation_after_repair_is_error(self):
        state = {"error_kind": "validation", "repair_attempts": 1, "max_repair_attempts": 1}
        assert route_after_validate(state) == "finalize_error"

    @pytest.mark.parametrize("kind", ["config", "refusal", "not_invoice"])
    def test_non_retryable_errors(self, kind):
        state = {"error_kind": kind, "fallback_model": "claude-sonnet-5-5", "fallback_used": False}
        assert route_after_validate(state) == "finalize_error"


def test_graph_compiles():
    assert build_graph() is not None


# ─── End-to-end with a fake client ────────────────────────────────────────────

def _extraction(**overrides) -> LLMExtraction:
    base = {
        "is_invoice": True,
        "supplier": {"name": "Acme Corp", "address": None, "tax_id": None, "phone": None, "email": None},
        "invoice_info": {"invoice_number": "INV-1", "invoice_date": "2025-04-16", "due_date": None,
                         "currency": "usd", "payment_terms": None, "purchase_order": None},
        "bill_to": {k: None for k in ["company_name", "address_line", "city", "state", "zip_code", "country"]},
        "ship_to": {k: None for k in ["company_name", "address_line", "city", "state", "zip_code", "country"]},
        "line_items": [{"description": "Cloud plan", "item_code": None, "quantity": 1, "unit": None,
                        "unit_price": 120.0, "total_price": 120.0, "tax_rate": None}],
        "totals": {"subtotal": 120.0, "tax_amount": None, "discount": None, "shipping": None,
                   "total_amount": 120.0, "amount_due": None},
        "notes": None,
        "locations": [
            {"field": "invoice_info.invoice_number", "page": 1, "source_text": "INV-1",
             "box": {"x0": 600, "y0": 100, "x1": 700, "y1": 120}},
            {"field": "invoice_info.due_date", "page": 1, "source_text": None, "box": None},  # null field → dropped
        ],
    }
    base.update(overrides)
    return LLMExtraction.model_validate(base)


@pytest.fixture
def settings(monkeypatch):
    s = LLMSettings(model="claude-opus-5-5", effort="medium", fallback_model="claude-sonnet-5-5", api_key="sk-test")
    monkeypatch.setattr(nodes_mod, "get_llm_settings", lambda: s)
    graph_mod._GRAPH = None
    return s


def _fake(responses, calls):
    def fake_extract(model, system, content):
        calls.append({"model": model, "content": content})
        r = responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return LLMResponse(parsed=r, model=model, stop_reason="end_turn", input_tokens=10, output_tokens=5)
    return fake_extract


PAGE = {"media_type": "image/png", "data": b"\x89PNG", "width": 100, "height": 100}


def test_happy_path(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(nodes_mod, "extract_with_claude", _fake([_extraction()], calls))
    steps = []
    result = run_extraction(text=None, pages=[PAGE], file_type="png", progress_callback=lambda s, d="": steps.append(s))

    assert result["success"] is True
    assert result["model_used"] == "claude-opus-5-5"
    assert result["data"]["invoice_info"]["currency"] == "USD"
    locs = result["data"]["field_locations"]
    assert [l["field"] for l in locs] == ["invoice_info.invoice_number"]
    assert locs[0]["box"] == {"x0": 0.6, "y0": 0.1, "x1": 0.7, "y1": 0.12}
    assert result["data"]["warnings"] == []
    assert steps[:3] == ["reading", "sending_to_ai", "waiting_for_ai"]
    assert calls[0]["content"][1]["type"] == "image"


def test_transient_error_uses_fallback_model(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(nodes_mod, "extract_with_claude",
                        _fake([LLMTransientError("overloaded"), _extraction()], calls))
    result = run_extraction(text="Invoice INV-1", pages=[], file_type="txt")
    assert result["success"] is True
    assert [c["model"] for c in calls] == ["claude-opus-5-5", "claude-sonnet-5-5"]
    assert result["model_used"] == "claude-sonnet-5-5"


def test_config_error_does_not_retry(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(nodes_mod, "extract_with_claude", _fake([LLMConfigError("bad key")], calls))
    result = run_extraction(text="x", pages=[], file_type="txt")
    assert result["success"] is False
    assert len(calls) == 1
    assert "not configured" in result["error"]


def test_validation_error_triggers_one_repair(settings, monkeypatch):
    empty = _extraction(
        supplier={"name": None, "address": None, "tax_id": None, "phone": None, "email": None},
        invoice_info={"invoice_number": None, "invoice_date": None, "due_date": None, "currency": None,
                      "payment_terms": None, "purchase_order": None},
        totals={"subtotal": None, "tax_amount": None, "discount": None, "shipping": None,
                "total_amount": None, "amount_due": None},
        line_items=[], locations=[],
    )
    calls = []
    monkeypatch.setattr(nodes_mod, "extract_with_claude", _fake([empty, _extraction()], calls))
    result = run_extraction(text="x", pages=[], file_type="txt")
    assert result["success"] is True
    assert len(calls) == 2
    repair_instruction = calls[1]["content"][-1]["text"]
    assert "failed validation" in repair_instruction


def test_not_invoice_stops(settings, monkeypatch):
    calls = []
    monkeypatch.setattr(nodes_mod, "extract_with_claude", _fake([_extraction(is_invoice=False)], calls))
    result = run_extraction(text="a cooking recipe", pages=[], file_type="txt")
    assert result["success"] is False
    assert len(calls) == 1
    assert "does not look like an invoice" in result["error"]


def test_text_documents_have_no_boxes(settings, monkeypatch):
    monkeypatch.setattr(nodes_mod, "extract_with_claude", _fake([_extraction()], []))
    result = run_extraction(text="INV-1", pages=[], file_type="txt")
    assert result["data"]["field_locations"][0]["box"] is None
    assert result["data"]["field_locations"][0]["source_text"] == "INV-1"
