"""
Extraction pipeline:

  preprocess -> select_model -> extract -> validate --ok--------------------------> finalize_success
                                  ^          |
                                  |          +--validation error, repair left---> repair --+
                                  |          |                                             |
                                  +----------+--overload/5xx, fallback unused---> fallback_model
                                  |          |
                                  +----------+--config / refusal / not an invoice / out of tries --> finalize_error
"""
from typing import Callable, List, Optional

from langgraph.graph import END, START, StateGraph

from .nodes import (
    extract_node,
    fallback_model_node,
    finalize_error_node,
    finalize_success_node,
    preprocess_document_node,
    repair_node,
    select_model_node,
    validate_node,
)
from .schemas import ExtractionResult
from .state import ExtractionState


def route_after_validate(state: ExtractionState) -> str:
    kind = state.get("error_kind")

    if kind is None and state.get("parsed_data") is not None:
        return "finalize_success"

    if kind == "transient":
        if state.get("fallback_model") and not state.get("fallback_used"):
            return "fallback_model"
        return "finalize_error"

    if kind == "validation":
        if state.get("repair_attempts", 0) < state.get("max_repair_attempts", 1):
            return "repair"
        return "finalize_error"

    # config errors, refusals and non-invoices: another call won't help
    return "finalize_error"


def build_graph():
    workflow = StateGraph(ExtractionState)

    workflow.add_node("preprocess_document", preprocess_document_node)
    workflow.add_node("select_model", select_model_node)
    workflow.add_node("extract", extract_node)
    workflow.add_node("validate", validate_node)
    workflow.add_node("repair", repair_node)
    workflow.add_node("fallback_model", fallback_model_node)
    workflow.add_node("finalize_success", finalize_success_node)
    workflow.add_node("finalize_error", finalize_error_node)

    workflow.add_edge(START, "preprocess_document")
    workflow.add_edge("preprocess_document", "select_model")
    workflow.add_edge("select_model", "extract")
    workflow.add_edge("extract", "validate")
    workflow.add_conditional_edges(
        "validate",
        route_after_validate,
        {
            "finalize_success": "finalize_success",
            "repair": "repair",
            "fallback_model": "fallback_model",
            "finalize_error": "finalize_error",
        },
    )
    workflow.add_edge("repair", "extract")
    workflow.add_edge("fallback_model", "extract")
    workflow.add_edge("finalize_success", END)
    workflow.add_edge("finalize_error", END)

    return workflow.compile()


_GRAPH = None


def _graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    return _GRAPH


def run_extraction(
    text: Optional[str] = None,
    pages: Optional[List[dict]] = None,
    file_type: Optional[str] = None,
    page_words: Optional[List[list]] = None,
    progress_callback: Optional[Callable[[str, str], None]] = None,
) -> dict:
    initial_state: ExtractionState = {
        "raw_text": text,
        "pages": pages or [],
        "page_words": page_words or [],
        "file_type": file_type,
        "progress_callback": progress_callback,
    }
    final_state = _graph().invoke(initial_state)

    result = ExtractionResult(
        success=final_state.get("final_result") is not None,
        data=final_state.get("final_result"),
        error=final_state.get("final_error"),
        validation_errors=final_state.get("validation_errors"),
        attempts=final_state.get("attempts", 0),
        model_used=final_state.get("current_model"),
        token_stats=final_state.get("token_stats"),
    )
    return result.model_dump(mode="json")


# Kept for callers of the old name.
run_extraction_streaming = run_extraction
