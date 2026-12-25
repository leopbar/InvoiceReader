"""
Prepares the database. Runs before the API starts (see Dockerfile.backend):

1. applies the files in backend/migrations that this database has not seen yet, in name order;
2. creates the first admin from ADMIN_EMAIL / ADMIN_PASSWORD when there is no admin.

    python -m backend.migrate
"""
import logging
import os
from pathlib import Path
from typing import List

import psycopg

from backend.auth import admin_exists, set_admin
from backend.settings_service import app_secret

logger = logging.getLogger("invoice_reader.migrate")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
LOCK_ID = 7203115   # any constant: makes two containers starting together take turns


def apply_migrations() -> List[str]:
    """Apply pending files in a single transaction, so a failure leaves the database untouched."""
    applied = []
    with psycopg.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_ID,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        done = {name for (name,) in conn.execute("SELECT name FROM schema_migrations")}
        for file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if file.name in done:
                continue
            conn.execute(file.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (file.name,))
            applied.append(file.name)
    return applied


def create_first_admin() -> None:
    if admin_exists():
        return
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if not email or not password:
        logger.warning("There is no admin user yet. Set ADMIN_EMAIL and ADMIN_PASSWORD and restart.")
        return
    set_admin(email, password)
    logger.info("Created the first admin user from ADMIN_EMAIL.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app_secret()   # stop here, with a clear message, if the server secret is missing
    names = apply_migrations()
    logger.info(f"Applied migrations: {', '.join(names)}" if names else "Database schema is up to date.")
    create_first_admin()
