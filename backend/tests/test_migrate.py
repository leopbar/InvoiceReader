"""Schema migrations and the first admin (backend/migrate.py)."""
import psycopg
import pytest

from backend import auth, migrate
from backend.database import connection


def table_exists(name: str) -> bool:
    with connection() as conn:
        return conn.execute("SELECT to_regclass(%s) IS NOT NULL AS yes", (name,)).fetchone()["yes"]


def test_applies_each_file_once(db):
    assert migrate.apply_migrations() == []   # the fixture already applied them


def test_failure_leaves_the_database_untouched(db, tmp_path, monkeypatch):
    (tmp_path / "900_fine.sql").write_text("CREATE TABLE from_900 (id int);")
    (tmp_path / "901_broken.sql").write_text("CREATE TABLE from_901 (id int); SELECT * FROM missing;")
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", tmp_path)
    with pytest.raises(psycopg.errors.UndefinedTable):
        migrate.apply_migrations()
    assert not table_exists("from_900") and not table_exists("from_901")


def test_first_admin_is_created_only_when_there_is_none(db, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "first@example.test")
    monkeypatch.setenv("ADMIN_PASSWORD", "first password")
    migrate.create_first_admin()
    monkeypatch.setenv("ADMIN_EMAIL", "second@example.test")
    migrate.create_first_admin()
    assert [(u.email, u.role) for u in auth.list_users()] == [("first@example.test", "admin")]


def test_without_admin_variables_nothing_is_created(db, monkeypatch):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    migrate.create_first_admin()
    assert auth.list_users() == []
