"""Users, passwords and sessions (backend/auth.py)."""
import hashlib
from uuid import UUID, uuid4

import bcrypt
import pytest

from backend import auth
from backend.database import connection

IP = "10.0.0.1"
PASSWORD = "correct horse"


@pytest.fixture
def user(db):
    return auth.create_user("Ana@Example.test", PASSWORD, "user")


def set_expiry(interval: str) -> None:
    with connection() as conn:
        conn.execute("UPDATE sessions SET expires_at = now() + %s::interval", (interval,))


class TestLogin:
    def test_returns_a_token_that_identifies_the_user(self, user):
        token, logged_in = auth.login(" ana@example.TEST ", PASSWORD, IP)
        assert logged_in == user
        assert auth.authenticate(token) == user

    def test_database_keeps_only_the_hash_of_the_token(self, user):
        token, _ = auth.login(user.email, PASSWORD, IP)
        with connection() as conn:
            stored = conn.execute("SELECT token_hash FROM sessions").fetchone()["token_hash"]
        assert stored == hashlib.sha256(token.encode()).digest()

    @pytest.mark.parametrize("email, password", [
        ("ana@example.test", "wrong"),
        ("ana@example.test", ""),
        ("nobody@example.test", PASSWORD),
    ])
    def test_wrong_credentials(self, user, email, password):
        with pytest.raises(auth.InvalidCredentials):
            auth.login(email, password, IP)

    def test_user_without_a_password_cannot_sign_in(self, db):
        with connection() as conn:
            conn.execute("INSERT INTO users (email) VALUES ('invited@example.test')")
        with pytest.raises(auth.InvalidCredentials):
            auth.login("invited@example.test", "", IP)

    def test_accepts_password_hashes_imported_from_supabase(self, user):
        old_hash = bcrypt.hashpw(b"old password", bcrypt.gensalt(10, prefix=b"2a")).decode()
        with connection() as conn:
            conn.execute("UPDATE users SET password_hash = %s", (old_hash,))
        auth.login(user.email, "old password", IP)


class TestThrottle:
    @pytest.fixture(autouse=True)
    def two_failures(self, user, monkeypatch):
        monkeypatch.setattr(auth, "MAX_LOGIN_FAILURES", 2)
        for _ in range(2):
            with pytest.raises(auth.InvalidCredentials):
                auth.login("ana@example.test", "wrong", IP)

    def test_blocks_even_the_right_password(self):
        with pytest.raises(auth.TooManyAttempts):
            auth.login("ana@example.test", PASSWORD, IP)

    def test_does_not_block_the_user_from_another_address(self):
        auth.login("ana@example.test", PASSWORD, "10.0.0.2")

    def test_ends_after_the_window(self):
        with connection() as conn:
            conn.execute("UPDATE login_failures SET at = at - make_interval(mins => %s)",
                         (auth.LOGIN_FAILURE_WINDOW_MINUTES,))
        auth.login("ana@example.test", PASSWORD, IP)


class TestSession:
    @pytest.fixture
    def token(self, user):
        return auth.login(user.email, PASSWORD, IP)[0]

    def test_unknown_token(self, db):
        assert auth.authenticate("anything") is None

    def test_expires(self, token):
        set_expiry("-1 second")
        assert auth.authenticate(token) is None

    def test_use_extends_it(self, token):
        set_expiry("1 day")
        assert auth.authenticate(token)
        with connection() as conn:
            days = conn.execute("SELECT extract(day FROM expires_at - now()) AS n FROM sessions").fetchone()["n"]
        assert days == auth.SESSION_DAYS - 1   # 6 days, 23 hours and some minutes

    def test_logout_ends_only_that_session(self, user, token):
        other, _ = auth.login(user.email, PASSWORD, IP)
        auth.logout(token)
        assert auth.authenticate(token) is None
        assert auth.authenticate(other) == user

    def test_ends_when_the_user_is_deleted(self, user, token):
        assert auth.delete_user(UUID(user.id))
        assert auth.authenticate(token) is None


class TestUsers:
    @pytest.mark.parametrize("email, password, role, message", [
        ("ANA@example.test", PASSWORD, "user", "already a user"),
        ("not-an-email", PASSWORD, "user", "valid email"),
        ("b@example.test", "short", "user", "at least 8"),
        ("b@example.test", "ç" * 37, "user", "too long"),       # 74 bytes: bcrypt would cut it silently
        ("b@example.test", PASSWORD, "root", "Unknown role"),
    ])
    def test_create_refuses(self, user, email, password, role, message):
        with pytest.raises(ValueError, match=message):
            auth.create_user(email, password, role)
        assert auth.list_users() == [user]

    def test_delete_unknown_user(self, db):
        assert auth.delete_user(uuid4()) is False

    def test_set_admin_promotes_and_signs_out(self, user):
        token, _ = auth.login(user.email, PASSWORD, IP)
        assert not auth.admin_exists()
        admin = auth.set_admin("ana@example.test", "another password")
        assert (admin.id, admin.role) == (user.id, "admin")
        assert auth.admin_exists()
        assert auth.authenticate(token) is None
        auth.login(user.email, "another password", IP)
