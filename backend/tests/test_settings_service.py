"""AI settings stored in the database (backend/settings_service.py)."""
import pytest

from backend import settings_service as service
from backend.database import connection

KEY = "sk-ant-test-0123456789"


@pytest.fixture(autouse=True)
def no_key_in_environment(db, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def save(**changes):
    return service.update_llm_settings(**{
        "model": "claude-haiku-5-5", "effort": "low", "fallback_model": None, **changes})


def test_defaults_until_an_admin_saves():
    settings = service.get_llm_settings()
    assert (settings.model, settings.effort) == (service.DEFAULT_MODEL, service.DEFAULT_EFFORT)
    assert (settings.fallback_model, settings.api_key_source) == (service.DEFAULT_FALLBACK_MODEL, "none")


def test_saved_values_are_read_back():
    save(api_key=f" {KEY} ")
    settings = service.get_llm_settings()
    assert (settings.model, settings.effort, settings.fallback_model) == ("claude-haiku-5-5", "low", None)
    assert (settings.api_key, settings.api_key_source) == (KEY, "database")


def test_key_is_encrypted_in_the_database_and_hidden_from_the_screen():
    public = save(api_key=KEY).public_dict()
    with connection() as conn:
        row = conn.execute("SELECT * FROM app_settings").fetchone()
    assert KEY not in str(row)
    assert KEY not in str(public)
    assert public["api_key_hint"] == "…6789"


def test_changing_the_model_keeps_the_key():
    save(api_key=KEY)
    assert save(model="claude-opus-5-5").api_key == KEY
    assert save(clear_api_key=True).api_key is None


def test_key_from_another_secret_falls_back_to_the_environment(monkeypatch):
    save(api_key=KEY)
    monkeypatch.setenv("SETTINGS_ENCRYPTION_KEY", "changed-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-environment")
    settings = service.get_llm_settings()
    assert (settings.api_key, settings.api_key_source) == ("sk-ant-from-environment", "environment")


def test_secret_is_required(monkeypatch):
    monkeypatch.delenv("SETTINGS_ENCRYPTION_KEY")
    with pytest.raises(RuntimeError, match="SETTINGS_ENCRYPTION_KEY"):
        save(api_key=KEY)
