"""
LLM settings managed from the admin screen.

Stored in the `app_settings` table (one row, id = 'llm'), readable only with the
service-role key. The Anthropic API key is encrypted at rest with Fernet; the
encryption key comes from SETTINGS_ENCRYPTION_KEY, or is derived from
SUPABASE_SERVICE_ROLE_KEY when that variable is not set.
"""
import base64
import hashlib
import logging
import os
import threading
import time
from dataclasses import dataclass, asdict
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from backend.database import supabase_admin

logger = logging.getLogger("invoice_reader.settings")

SETTINGS_TABLE = "app_settings"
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

_CACHE_TTL_SECONDS = 30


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


def _fernet() -> Fernet:
    secret = os.environ.get("SETTINGS_ENCRYPTION_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not secret:
        raise RuntimeError("SETTINGS_ENCRYPTION_KEY (or SUPABASE_SERVICE_ROLE_KEY) must be set to store API keys.")
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> Optional[str]:
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        logger.error("Stored Anthropic API key could not be decrypted (encryption key changed?).")
        return None


_lock = threading.Lock()
_cached: Optional[LLMSettings] = None
_cached_at = 0.0


def _read_row() -> Optional[dict]:
    if not supabase_admin:
        return None
    try:
        res = supabase_admin.table(SETTINGS_TABLE).select("*").eq("id", SETTINGS_ROW_ID).execute()
        return res.data[0] if res.data else None
    except Exception as e:
        logger.warning(f"Could not read {SETTINGS_TABLE}: {e}")
        return None


def get_llm_settings(force_refresh: bool = False) -> LLMSettings:
    global _cached, _cached_at
    with _lock:
        if not force_refresh and _cached and time.time() - _cached_at < _CACHE_TTL_SECONDS:
            return _cached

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

        _cached, _cached_at = settings, time.time()
        return settings


def update_llm_settings(
    model: str,
    effort: str,
    fallback_model: Optional[str],
    api_key: Optional[str] = None,
    clear_api_key: bool = False,
    updated_by: Optional[str] = None,
) -> LLMSettings:
    if not supabase_admin:
        raise RuntimeError("Admin client not configured (SUPABASE_SERVICE_ROLE_KEY missing).")
    if model not in MODEL_IDS:
        raise ValueError(f"Unknown model: {model}")
    if effort not in EFFORT_LEVELS:
        raise ValueError(f"Unknown effort level: {effort}")
    if fallback_model and fallback_model not in MODEL_IDS:
        raise ValueError(f"Unknown fallback model: {fallback_model}")
    if fallback_model == model:
        fallback_model = None

    record = {
        "id": SETTINGS_ROW_ID,
        "model": model,
        "effort": effort,
        "fallback_model": fallback_model or "none",
        "updated_by": updated_by,
    }
    if api_key:
        record["api_key_encrypted"] = encrypt_secret(api_key.strip())
    elif clear_api_key:
        record["api_key_encrypted"] = None

    supabase_admin.table(SETTINGS_TABLE).upsert(record).execute()
    return get_llm_settings(force_refresh=True)
