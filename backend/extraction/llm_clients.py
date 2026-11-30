"""
Claude client for invoice extraction.

The model, effort level and API key come from the admin settings
(backend/settings_service.py), falling back to ANTHROPIC_API_KEY.
"""
import base64
import logging
from dataclasses import dataclass
from typing import List, Optional

import anthropic
from pydantic import ValidationError

from backend.settings_service import get_llm_settings
from .schemas import LLMExtraction

logger = logging.getLogger("invoice_reader.llm")

MAX_OUTPUT_TOKENS = 32000
REQUEST_TIMEOUT_SECONDS = 180
MAX_RETRIES = 2
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models with a server-side refusal fallback. Claude Haiku 5.5 has none (a list of
# fallbacks returns 400 there), so it gets no `fallbacks` parameter.
MODELS_WITH_SERVER_FALLBACK = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}

_OUTPUT_FORMAT = {"type": "json_schema", "schema": anthropic.transform_schema(LLMExtraction)}


class LLMConfigError(RuntimeError):
    """Missing/invalid configuration (no API key, bad key). Retrying won't help."""


class LLMTransientError(RuntimeError):
    """Overload, rate limit, timeout or 5xx. Another attempt or model may succeed."""


class LLMRefusalError(RuntimeError):
    """The model (and its server-side fallback) declined the request."""


@dataclass
class LLMResponse:
    parsed: Optional[LLMExtraction]
    model: str
    stop_reason: Optional[str]
    input_tokens: int
    output_tokens: int


def _client(api_key: str) -> anthropic.Anthropic:
    # max_retries covers 429/5xx/overloaded with backoff before we fall back to another model.
    return anthropic.Anthropic(api_key=api_key, max_retries=MAX_RETRIES, timeout=REQUEST_TIMEOUT_SECONDS)


def build_content(text: Optional[str], pages: List[dict], instruction: str) -> list:
    """User-turn content: page images first, then the text layer, then the instruction."""
    content: list = []
    for i, page in enumerate(pages, start=1):
        content.append({"type": "text", "text": f"Page {i}:"})
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": page["media_type"],
                "data": base64.b64encode(page["data"]).decode("ascii"),
            },
        })
    if text:
        label = "Text layer of the document (use it to read values exactly; positions come from the page images):" \
            if pages else "Document content:"
        content.append({"type": "text", "text": f"{label}\n<document_text>\n{text}\n</document_text>"})
    content.append({"type": "text", "text": instruction})
    return content


def extract_with_claude(model: str, system: str, content: list) -> LLMResponse:
    settings = get_llm_settings()
    if not settings.api_key:
        raise LLMConfigError("No Anthropic API key configured. An admin can set it under Settings.")

    client = _client(settings.api_key)
    request = dict(
        model=model,
        max_tokens=MAX_OUTPUT_TOKENS,
        system=system,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": settings.effort, "format": _OUTPUT_FORMAT},
    )
    if model in MODELS_WITH_SERVER_FALLBACK:
        # On a safety decline, the API re-runs the request on a suitable fallback model.
        request.update(betas=[FALLBACK_BETA], fallbacks="default")
    try:
        response = client.beta.messages.create(**request)
    except anthropic.AuthenticationError as e:
        raise LLMConfigError(f"Anthropic rejected the API key: {e.message}") from e
    except anthropic.PermissionDeniedError as e:
        raise LLMConfigError(f"API key has no access to {model}: {e.message}") from e
    except anthropic.NotFoundError as e:
        raise LLMConfigError(f"Model {model} not found: {e.message}") from e
    except anthropic.BadRequestError as e:
        raise LLMConfigError(f"Request rejected by the API: {e.message}") from e
    except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError) as e:
        raise LLMTransientError(f"{type(e).__name__}: {e}") from e
    except anthropic.APIStatusError as e:
        raise LLMTransientError(f"API error {e.status_code}: {e.message}") from e

    if response.stop_reason == "refusal":
        raise LLMRefusalError("The model declined to process this document.")

    parsed: Optional[LLMExtraction] = None
    text = "".join(b.text for b in response.content if b.type == "text")
    if response.stop_reason != "max_tokens" and text:
        try:
            parsed = LLMExtraction.model_validate_json(text)
        except ValidationError as e:
            logger.error(f"Structured output did not match the schema: {e}")

    return LLMResponse(
        parsed=parsed,
        model=response.model,
        stop_reason=response.stop_reason,
        input_tokens=response.usage.input_tokens or 0,
        output_tokens=response.usage.output_tokens or 0,
    )


def test_api_key(api_key: str, model: str) -> str:
    """Cheap check used by the admin screen. Returns the model's display name."""
    client = _client(api_key)
    try:
        info = client.models.retrieve(model)
        return info.display_name
    except anthropic.AuthenticationError as e:
        raise LLMConfigError("Invalid API key.") from e
    except anthropic.NotFoundError as e:
        raise LLMConfigError(f"This key cannot access {model}.") from e
    except anthropic.APIError as e:
        raise LLMConfigError(f"Could not reach Anthropic: {e}") from e
