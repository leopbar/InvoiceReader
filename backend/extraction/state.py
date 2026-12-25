from typing import Any, Dict, List, Literal, Optional, TypedDict


ErrorKind = Literal["config", "transient", "refusal", "not_invoice", "validation"]


class ExtractionState(TypedDict, total=False):
    # Inputs
    raw_text: Optional[str]
    pages: List[dict]               # page images: {media_type, data(bytes), width, height}
    page_words: List[list]          # PDF text-layer words per page, for snapping boxes
    file_type: Optional[str]

    # After preprocessing
    cleaned_text: Optional[str]

    # Control
    current_model: str              # Anthropic model id, e.g. "claude-opus-5-5"
    fallback_model: Optional[str]
    fallback_used: bool
    attempts: int                   # total model calls made
    repair_attempts: int
    max_repair_attempts: int
    repair_feedback: Optional[List[str]]

    # Transient
    parsed_data: Optional[dict]     # invoice dict straight from the model
    field_locations: Optional[List[dict]]
    error_kind: Optional[ErrorKind]
    validation_errors: Optional[List[dict]]
    warnings: Optional[List[str]]

    # Terminal
    final_result: Optional[dict]
    final_error: Optional[str]
    token_stats: Optional[Dict[str, int]]

    # Streaming progress (optional, injected by the streaming endpoint)
    progress_callback: Optional[Any]  # Callable[[str, str], None] - (step_id, detail)
