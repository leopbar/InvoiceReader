"""
Tests for backend.extraction.nodes — validation, location filtering and consistency checks.
"""
from decimal import Decimal

from backend.extraction.nodes import (
    validate_node,
    repair_node,
    fallback_model_node,
    consistency_warnings,
    _filter_locations,
    _value_at,
)
from backend.extraction.schemas import Invoice


class TestValidateNode:
    def test_valid(self, valid_invoice_data):
        out = validate_node({"parsed_data": valid_invoice_data, "field_locations": []})
        assert out["error_kind"] is None
        assert out["validation_errors"] is None
        assert out["warnings"] == []

    def test_invalid_reports_paths(self, empty_invoice_data):
        out = validate_node({"parsed_data": empty_invoice_data})
        assert out["error_kind"] == "validation"
        assert out["validation_errors"][0]["loc"] == "invoice"

    def test_noop_without_data(self):
        assert validate_node({"parsed_data": None}) == {}


def test_repair_node_builds_feedback():
    out = repair_node({"validation_errors": [{"loc": "line_items.0", "msg": "missing description"}], "repair_attempts": 0})
    assert out["repair_attempts"] == 1
    assert out["repair_feedback"] == ["line_items.0: missing description"]


def test_fallback_node_switches_model():
    out = fallback_model_node({"current_model": "claude-opus-5-5", "fallback_model": "claude-sonnet-5-5"})
    assert out["current_model"] == "claude-sonnet-5-5"
    assert out["fallback_used"] is True


class TestLocations:
    data = {"invoice_info": {"invoice_number": "A1", "due_date": None}, "line_items": [{"total_price": "5.00"}]}

    def test_value_at(self):
        assert _value_at(self.data, "invoice_info.invoice_number") == "A1"
        assert _value_at(self.data, "line_items.0.total_price") == "5.00"
        assert _value_at(self.data, "line_items.3.total_price") is None
        assert _value_at(self.data, "nope.x") is None

    def test_filter_drops_null_unknown_and_duplicates(self):
        locs = [
            {"field": "invoice_info.invoice_number", "page": 1},
            {"field": "invoice_info.invoice_number", "page": 2},
            {"field": "invoice_info.due_date", "page": 1},
            {"field": "line_items.0.total_price", "page": 1},
            {"field": "line_items", "page": 1},
            {"field": "made.up", "page": 1},
        ]
        kept = _filter_locations(locs, self.data)
        assert [(l["field"], l["page"]) for l in kept] == [
            ("invoice_info.invoice_number", 1),
            ("line_items.0.total_price", 1),
        ]


class TestConsistencyWarnings:
    def test_clean_invoice(self, valid_invoice_data):
        assert consistency_warnings(Invoice.model_validate(valid_invoice_data)) == []

    def test_subtotal_mismatch(self, valid_invoice_data):
        valid_invoice_data["totals"]["subtotal"] = "450.00"
        valid_invoice_data["totals"]["total_amount"] = "490.00"
        w = consistency_warnings(Invoice.model_validate(valid_invoice_data))
        assert any("Line items add up to 500.00" in x for x in w)

    def test_total_mismatch(self, valid_invoice_data):
        valid_invoice_data["totals"]["total_amount"] = "999.00"
        w = consistency_warnings(Invoice.model_validate(valid_invoice_data))
        assert any("but the total is 999.00" in x for x in w)

    def test_line_math(self, valid_invoice_data):
        valid_invoice_data["line_items"][0]["total_price"] = "300.00"
        w = consistency_warnings(Invoice.model_validate(valid_invoice_data))
        assert any(x.startswith("Line 1:") for x in w)

    def test_due_before_invoice_date(self, valid_invoice_data):
        valid_invoice_data["invoice_info"]["due_date"] = "2024-01-01"
        w = consistency_warnings(Invoice.model_validate(valid_invoice_data))
        assert "The due date is before the invoice date." in w

    def test_rounding_tolerated(self, valid_invoice_data):
        valid_invoice_data["totals"]["total_amount"] = "540.03"
        assert consistency_warnings(Invoice.model_validate(valid_invoice_data)) == []
