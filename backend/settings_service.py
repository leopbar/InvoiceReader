"""
LLM settings managed from the admin screen.

Stored in the `app_settings` table (one row, id = 'llm'). The Anthropic API key is
encrypted at rest with Fernet, using a key derived from SETTINGS_ENCRYPTION_KEY.
"""
import base64
import hashlib
import logging
import os
from dataclasses import dataclass, asdict
from typing import Optional

import psycopg
from cryptography.fernet import Fernet, InvalidToken

from backend.database import connection

logger = logging.getLogger("invoice_reader.settings")

SETTINGS_ROW_ID = "llm"

# Models the admin can pick from. Keep in sync with the frontend list.
AVAILABLE_MODELS = [
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "description": "Default. Best balance of accuracy and cost."},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "description": "Faster and cheaper; good for clean digital invoices."},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "description": "Lowest cost; best for simple, high-volume documents."},
    {"id": "claude-fable-5-2", "label": "Claude Fable 5.2", "description": "Most capable; highest cost."},
]
MODEL_IDS = {m["id"] for m in AVAILABLE_MODELS}
EFFORT_LEVELS = ["low", "medium", "high", "xhigh", "max"]

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
DEFAULT_FALLBACK_MODEL = "claude-sonnet-5-5"


@dataclass
class LLMSettings:
    model: str = DEFAULT_MODEL
    effort: str = DEFAULT_EFFORT
    fallback_model: Optional[str] = DEFAULT_FALLBACK_MODEL
    api_key: Optional[str] = None          # decrypted, never sent to clients
    api_key_source: str = "none"           # "database" | "environment" | "none"

    def public_dict(self) -> dict:
        d = asdict(self)
        key = d.pop("api_key")
        d["api_key_set"] = bool(key)
        d["api_key_hint"] = f"…{key[-4:]}" if key and len(key) > 8 else None
        return d


def app_secret() -> str:
    """Server secret: encrypts the stored API key and signs document links."""
    secret = os.environ.get("SETTINGS_ENCRYPTION_KEY")
    if not secret:
        raise RuntimeError("SETTINGS_ENCRYPTION_KEY is not set. Generate one with: openssl rand -hex 32")
    return secret


def fernet_for(secret: str) -> Fernet:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    return fernet_for(app_secret()).encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> Optional[str]:
    try:
        return fernet_for(app_secret()).decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        logger.error("Stored Anthropic API key could not be decrypted (encryption key changed?).")
        return None


def _read_row() -> Optional[dict]:
    try:
        with connection() as conn:
            return conn.execute("SELECT * FROM app_settings WHERE id = %s", (SETTINGS_ROW_ID,)).fetchone()
    except psycopg.Error as e:
        logger.warning(f"Could not read app_settings: {e}")
        return None


def get_llm_settings() -> LLMSettings:
    """Always read from the database: there are several API processes, and a change must reach all of them."""
    row = _read_row() or {}
    settings = LLMSettings(
        model=row.get("model") if row.get("model") in MODEL_IDS else DEFAULT_MODEL,
        effort=row.get("effort") if row.get("effort") in EFFORT_LEVELS else DEFAULT_EFFORT,
        fallback_model=row.get("fallback_model") if row.get("fallback_model") in MODEL_IDS else (
            None if row and row.get("fallback_model") in ("", "none") else DEFAULT_FALLBACK_MODEL
        ),
    )
    if row.get("api_key_encrypted"):
        settings.api_key = decrypt_secret(row["api_key_encrypted"])
        settings.api_key_source = "database" if settings.api_key else "none"
    if not settings.api_key and os.environ.get("ANTHROPIC_API_KEY"):
        settings.api_key = os.environ["ANTHROPIC_API_KEY"]
        settings.api_key_source = "environment"
    return settings


def update_llm_settings(
    model: str,
    effort: str,
    fallback_model: Optional[str],
    api_key: Optional[str] = None,
    clear_api_key: bool = False,
    updated_by: Optional[str] = None,
) -> LLMSettings:
    if model not in MODEL_IDS:
        raise ValueError(f"Unknown model: {model}")
    if effort not in EFFORT_LEVELS:
        raise ValueError(f"Unknown effort level: {effort}")
    if fallback_model and fallback_model not in MODEL_IDS:
        raise ValueError(f"Unknown fallback model: {fallback_model}")
    if fallback_model == model:
        fallback_model = None

    params = {
        "id": SETTINGS_ROW_ID,
        "model": model,
        "effort": effort,
        "fallback_model": fallback_model or "none",
        "updated_by": updated_by,
        "api_key": encrypt_secret(api_key.strip()) if api_key else None,
        "change_key": bool(api_key or clear_api_key),
    }
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO app_settings AS s (id, model, effort, fallback_model, updated_by, api_key_encrypted)
            VALUES (%(id)s, %(model)s, %(effort)s, %(fallback_model)s, %(updated_by)s, %(api_key)s)
            ON CONFLICT (id) DO UPDATE SET
                model = EXCLUDED.model,
                effort = EXCLUDED.effort,
                fallback_model = EXCLUDED.fallback_model,
                updated_by = EXCLUDED.updated_by,
                updated_at = now(),
                api_key_encrypted = CASE WHEN %(change_key)s THEN EXCLUDED.api_key_encrypted
                                         ELSE s.api_key_encrypted END
            """,
            params,
        )
    return get_llm_settings()
