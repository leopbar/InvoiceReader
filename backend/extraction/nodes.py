import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import ValidationError

from backend.settings_service import get_llm_settings
from .llm_clients import (
    LLMConfigError,
    LLMRefusalError,
    LLMTransientError,
    build_content,
    extract_with_claude,
)
from .box_snapping import snap_locations
from .preprocessor import preprocess
from .prompts import EXTRACTION_PROMPT, EXTRACT_INSTRUCTION, build_repair_instruction
from .schemas import Invoice
from .state import ExtractionState

logger = logging.getLogger("invoice_reader.nodes")

# Tolerance for arithmetic cross-checks (rounding on printed invoices).
MONEY_TOLERANCE = Decimal("0.05")


def _emit(state: ExtractionState, step: str, detail: str = "") -> None:
    """Safely emit a progress step if a callback is registered."""
    cb = state.get("progress_callback")
    if cb:
        try:
            cb(step, detail)
        except Exception:
            pass  # Never crash the pipeline due to a progress emit failure


# ─── Nodes ────────────────────────────────────────────────────────────────────

def preprocess_document_node(state: ExtractionState) -> Dict[str, Any]:
    _emit(state, "reading", "Reading and parsing invoice file...")
    return {"cleaned_text": preprocess(state.get("raw_text"))}


def select_model_node(state: ExtractionState) -> Dict[str, Any]:
    settings = get_llm_settings()
    _emit(state, "sending_to_ai", settings.model)
    return {
        "current_model": settings.model,
        "fallback_model": settings.fallback_model,
        "fallback_used": False,
        "attempts": 0,
        "repair_attempts": 0,
        "max_repair_attempts": state.get("max_repair_attempts", 1),
        "repair_feedback": None,
    }


def extract_node(state: ExtractionState) -> Dict[str, Any]:
    model = state["current_model"]
    _emit(state, "waiting_for_ai", model)

    feedback = state.get("repair_feedback")
    instruction = build_repair_instruction(feedback) if feedback else EXTRACT_INSTRUCTION
    content = build_content(state.get("cleaned_text"), state.get("pages") or [], instruction)
    attempts = state.get("attempts", 0) + 1

    if not content or (not state.get("cleaned_text") and not state.get("pages")):
        return {
            "attempts": attempts,
            "parsed_data": None,
            "error_kind": "not_invoice",
            "validation_errors": [{"type": "empty_document", "msg": "The document has no readable content."}],
        }

    logger.info(f"Invoking {model} (attempt {attempts}, {len(state.get('pages') or [])} page image(s))")
    try:
        response = extract_with_claude(model, EXTRACTION_PROMPT, content)
    except LLMConfigError as e:
        logger.error(f"LLM configuration error: {e}")
        _emit(state, "ai_failed", str(e))
        return {"attempts": attempts, "parsed_data": None, "error_kind": "config",
                "validation_errors": [{"type": "api_config_error", "msg": str(e)}]}
    except LLMRefusalError as e:
        logger.warning(f"LLM refusal: {e}")
        _emit(state, "ai_failed", str(e))
        return {"attempts": attempts, "parsed_data": None, "error_kind": "refusal",
                "validation_errors": [{"type": "refusal", "msg": str(e)}]}
    except LLMTransientError as e:
        logger.error(f"LLM call failed: {e}")
        _emit(state, "ai_failed", str(e))
        return {"attempts": attempts, "parsed_data": None, "error_kind": "transient",
                "validation_errors": [{"type": "api_error", "msg": str(e)}]}

    stats = dict(state.get("token_stats") or {})
    stats["input_tokens"] = stats.get("input_tokens", 0) + response.input_tokens
    stats["output_tokens"] = stats.get("output_tokens", 0) + response.output_tokens

    if response.parsed is None:
        reason = "output was cut off (max_tokens)" if response.stop_reason == "max_tokens" else "no structured output"
        return {"attempts": attempts, "token_stats": stats, "parsed_data": None, "error_kind": "transient",
                "validation_errors": [{"type": "api_error", "msg": f"Model returned {reason}."}]}

    parsed = response.parsed
    if not parsed.is_invoice:
        return {"attempts": attempts, "token_stats": stats, "parsed_data": None, "error_kind": "not_invoice",
                "validation_errors": [{"type": "not_invoice", "msg": "The document does not look like an invoice, bill or receipt."}]}

    has_pages = bool(state.get("pages"))
    locations = parsed.field_locations()
    if not has_pages:
        for loc in locations:
            loc["box"] = None  # boxes are meaningless without page images

    _emit(state, "ai_answering", response.model)
    return {
        "attempts": attempts,
        "token_stats": stats,
        "current_model": response.model,  # may differ if the server-side fallback answered
        "parsed_data": parsed.invoice_dict(),
        "field_locations": locations,
        "error_kind": None,
        "validation_errors": None,
    }


def validate_node(state: ExtractionState) -> Dict[str, Any]:
    data = state.get("parsed_data")
    if data is None:
        return {}  # extract_node already recorded the error

    try:
        invoice = Invoice.model_validate(data)
    except ValidationError as e:
        errors = [
            {"loc": ".".join(str(p) for p in err["loc"]) or "invoice", "msg": err["msg"], "type": err["type"]}
            for err in e.errors()
        ]
        return {"error_kind": "validation", "validation_errors": errors}

    clean = invoice.model_dump(mode="json")
    return {
        "parsed_data": clean,
        "field_locations": snap_locations(
            _filter_locations(state.get("field_locations") or [], clean),
            state.get("page_words") or [],
            clean,
        ),
        "warnings": consistency_warnings(invoice),
        "error_kind": None,
        "validation_errors": None,
    }


def repair_node(state: ExtractionState) -> Dict[str, Any]:
    errors = state.get("validation_errors") or []
    problems = [f"{e.get('loc', 'invoice')}: {e.get('msg')}" for e in errors]
    _emit(state, "targeted_retry", f"Correcting {len(problems)} problem(s)")
    return {
        "repair_attempts": state.get("repair_attempts", 0) + 1,
        "repair_feedback": problems,
        "parsed_data": None,
        "error_kind": None,
    }


def fallback_model_node(state: ExtractionState) -> Dict[str, Any]:
    new_model = state["fallback_model"]
    _emit(state, "trying_new_ai", new_model)
    return {
        "current_model": new_model,
        "fallback_used": True,
        "parsed_data": None,
        "error_kind": None,
        "validation_errors": None,
    }


def finalize_success_node(state: ExtractionState) -> Dict[str, Any]:
    _emit(state, "preparing_data", "Structuring extracted data...")
    result = dict(state["parsed_data"])
    result["field_locations"] = state.get("field_locations") or []
    result["warnings"] = state.get("warnings") or []
    return {"final_result": result, "final_error": None}


FRIENDLY_ERRORS = {
    "config": "The AI model is not configured correctly",
    "refusal": "The AI model declined to process this document",
    "not_invoice": "This document does not look like an invoice",
    "transient": "The AI service is temporarily unavailable",
    "validation": "The extracted data did not pass validation",
}


def finalize_error_node(state: ExtractionState) -> Dict[str, Any]:
    errors = state.get("validation_errors") or []
    kind = state.get("error_kind") or "validation"
    detail = "; ".join(str(e.get("msg")) for e in errors) or "Unknown extraction error"
    return {"final_result": None, "final_error": f"{FRIENDLY_ERRORS.get(kind, 'Extraction failed')}: {detail}"}


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _value_at(data: Any, path: str) -> Any:
    cur = data
    for part in path.split("."):
        if isinstance(cur, list):
            if not part.isdigit() or int(part) >= len(cur):
                return None
            cur = cur[int(part)]
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _filter_locations(locations: List[dict], data: dict) -> List[dict]:
    """Drop locations that point at fields that don't exist or are null; keep one per field."""
    seen = set()
    out = []
    for loc in locations:
        field = loc.get("field")
        if not field or field in seen:
            continue
        value = _value_at(data, field)
        if value is None or isinstance(value, (dict, list)):
            continue
        seen.add(field)
        out.append(loc)
    return out


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= MONEY_TOLERANCE


def consistency_warnings(invoice: Invoice) -> List[str]:
    """Arithmetic and date sanity checks. Non-fatal: shown to the user for review."""
    warnings: List[str] = []
    t = invoice.totals

    line_totals = [i.total_price for i in invoice.line_items if i.total_price is not None]
    if t.subtotal is not None and line_totals and len(line_totals) == len(invoice.line_items):
        s = sum(line_totals, Decimal(0))
        if not _close(s, t.subtotal):
            warnings.append(f"Line items add up to {s}, but the subtotal is {t.subtotal}.")

    for idx, item in enumerate(invoice.line_items):
        if item.quantity is not None and item.unit_price is not None and item.total_price is not None:
            expected = item.quantity * item.unit_price
            # allow for per-line discounts/taxes: only flag large mismatches
            if not _close(expected, item.total_price) and abs(expected - item.total_price) > abs(item.total_price) * Decimal("0.02"):
                warnings.append(f"Line {idx + 1}: {item.quantity} × {item.unit_price} = {expected}, but the line total is {item.total_price}.")

    if t.subtotal is not None and t.total_amount is not None:
        expected_total = t.subtotal + (t.tax_amount or 0) + (t.shipping or 0) - (t.discount or 0)
        if not _close(expected_total, t.total_amount):
            warnings.append(f"Subtotal + tax + shipping − discount = {expected_total}, but the total is {t.total_amount}.")

    info = invoice.invoice_info
    if info.invoice_date and info.due_date and info.due_date < info.invoice_date:
        warnings.append("The due date is before the invoice date.")

    return warnings
