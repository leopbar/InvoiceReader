"""
Users, passwords and login sessions, stored in Postgres.

Signing in creates a random token. The browser keeps it and sends it as a Bearer header;
the database keeps only its SHA-256, so a leaked dump cannot be used to sign in. A session
ends on sign-out, when the user is deleted, or after SESSION_DAYS without use.
"""
import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple
from uuid import UUID

import bcrypt
from psycopg import errors

from backend.database import connection

SESSION_DAYS = 7
ROLES = ("admin", "user")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 72   # bcrypt's limit

# After this many wrong passwords for one email from one address, sign-in pauses.
MAX_LOGIN_FAILURES = 10
LOGIN_FAILURE_WINDOW_MINUTES = 15

# Checked when the email is unknown, so the answer takes as long as for a real user.
_UNKNOWN_USER_HASH = "$2b$12$AgjnBtnjVTup7sbdpnpaAO3PO97huWF2REqD//HWf0EtWWtXdfrNC"


class InvalidCredentials(Exception):
    pass


class TooManyAttempts(Exception):
    pass


@dataclass(frozen=True)
class User:
    id: str
    email: str
    role: str
    created_at: datetime


def _user(row: dict) -> User:
    return User(id=str(row["id"]), email=row["email"], role=row["role"], created_at=row["created_at"])


# ─── Passwords ────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must have at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError(f"The password is too long (maximum {MAX_PASSWORD_BYTES} bytes).")
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def _password_matches(password: str, password_hash: Optional[str]) -> bool:
    raw = password.encode("utf-8")[:MAX_PASSWORD_BYTES]
    matches = bcrypt.checkpw(raw, (password_hash or _UNKNOWN_USER_HASH).encode("ascii"))
    return matches and password_hash is not None and len(password.encode("utf-8")) <= MAX_PASSWORD_BYTES


# ─── Sessions ─────────────────────────────────────────────────────────────────

def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def login(email: str, password: str, ip: str) -> Tuple[str, User]:
    """Returns (token, user). Raises InvalidCredentials or TooManyAttempts."""
    email = email.strip().lower()
    with connection() as conn:
        failures = conn.execute(
            "SELECT count(*) AS n FROM login_failures "
            "WHERE email = %s AND ip = %s AND at > now() - make_interval(mins => %s)",
            (email, ip, LOGIN_FAILURE_WINDOW_MINUTES),
        ).fetchone()["n"]
        row = conn.execute("SELECT * FROM users WHERE lower(email) = %s", (email,)).fetchone()
    if failures >= MAX_LOGIN_FAILURES:
        raise TooManyAttempts()

    # Outside the transaction: bcrypt is slow on purpose and should not hold a connection.
    if not _password_matches(password, row["password_hash"] if row else None):
        with connection() as conn:
            conn.execute("DELETE FROM login_failures WHERE at < now() - interval '1 day'")
            conn.execute("INSERT INTO login_failures (email, ip) VALUES (%s, %s)", (email, ip))
        raise InvalidCredentials()

    token = secrets.token_urlsafe(32)
    with connection() as conn:
        conn.execute("DELETE FROM login_failures WHERE email = %s AND ip = %s", (email, ip))
        conn.execute("DELETE FROM sessions WHERE expires_at < now()")
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, now() + make_interval(days => %s))",
            (_token_hash(token), row["id"], SESSION_DAYS),
        )
    return token, _user(row)


def authenticate(token: str) -> Optional[User]:
    """The user behind a token, or None. Role changes and deletions apply immediately."""
    with connection() as conn:
        row = conn.execute(
            "SELECT u.*, s.expires_at < now() + make_interval(days => %s) AS renew "
            "FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = %s AND s.expires_at > now()",
            (SESSION_DAYS - 1, _token_hash(token)),
        ).fetchone()
        if not row:
            return None
        if row["renew"]:   # at most one write per session per day
            conn.execute(
                "UPDATE sessions SET expires_at = now() + make_interval(days => %s) WHERE token_hash = %s",
                (SESSION_DAYS, _token_hash(token)),
            )
    return _user(row)


def logout(token: str) -> None:
    with connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_token_hash(token),))


# ─── User management ──────────────────────────────────────────────────────────

def list_users() -> List[User]:
    with connection() as conn:
        return [_user(r) for r in conn.execute("SELECT * FROM users ORDER BY created_at, email")]


def create_user(email: str, password: str, role: str) -> User:
    email = email.strip()
    if "@" not in email:
        raise ValueError("Enter a valid email address.")
    if role not in ROLES:
        raise ValueError(f"Unknown role: {role}")
    password_hash = hash_password(password)
    try:
        with connection() as conn:
            row = conn.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, %s) RETURNING *",
                (email, password_hash, role),
            ).fetchone()
    except errors.UniqueViolation:
        raise ValueError(f"There is already a user with the email {email}.") from None
    return _user(row)


def delete_user(user_id: UUID) -> bool:
    with connection() as conn:
        return conn.execute("DELETE FROM users WHERE id = %s", (user_id,)).rowcount > 0


def admin_exists() -> bool:
    with connection() as conn:
        return conn.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone() is not None


def set_admin(email: str, password: str) -> User:
    """Create an admin or, if the user exists, make them admin with this password and sign them out."""
    password_hash = hash_password(password)
    with connection() as conn:
        row = conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, 'admin') "
            "ON CONFLICT (lower(email)) DO UPDATE SET password_hash = EXCLUDED.password_hash, role = 'admin' "
            "RETURNING *",
            (email.strip(), password_hash),
        ).fetchone()
        conn.execute("DELETE FROM sessions WHERE user_id = %s", (row["id"],))
    return _user(row)
