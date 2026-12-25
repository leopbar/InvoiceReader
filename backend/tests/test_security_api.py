"""Who can do what through the HTTP API (backend/main.py)."""
import re

import pytest
from fastapi.testclient import TestClient

from backend import auth, main

PASSWORD = "correct horse"
SOME_ID = "0b6d2f0e-6a0b-4e53-9d5c-0f3f1f6f7a11"
PUBLIC = {
    "/api/health",
    "/api/auth/login",
    "/api/auth/logout",                             # signing out of an ended session is fine
    "/api/documents/{document_id}/{filename}",      # the signed link is the permission
}


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def sign_in(db, client):
    def _sign_in(role: str) -> dict:
        email = f"{role}@example.test"
        auth.create_user(email, PASSWORD, role)
        response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert response.json()["user"]["role"] == role
        return {"Authorization": f"Bearer {response.json()['token']}"}
    return _sign_in


# Read from the app itself, so a new endpoint without a login check fails here.
PRIVATE = [
    (method, re.sub(r"{\w+}", SOME_ID, route.path))
    for route in main.app.routes if route.path.startswith("/api/") and route.path not in PUBLIC
    for method in sorted(route.methods)
]


@pytest.mark.parametrize("method, path", PRIVATE)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic dGVzdDp0ZXN0"}, {"Authorization": "Bearer fake"}])
def test_login_is_required(db, client, method, path, headers):
    assert client.request(method, path, headers=headers).status_code == 401


@pytest.mark.parametrize("method, path", [e for e in PRIVATE if "/users" in e[1] or "/admin/" in e[1]])
def test_admin_endpoints_refuse_regular_users(sign_in, client, method, path):
    assert client.request(method, path, headers=sign_in("user")).status_code == 403


def test_login_errors_do_not_tell_whether_the_email_exists(sign_in, client):
    sign_in("user")
    answers = [client.post("/api/auth/login", json={"email": email, "password": "wrong"})
               for email in ("user@example.test", "nobody@example.test")]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].json() == answers[1].json()


def test_too_many_failed_logins(db, client, monkeypatch):
    monkeypatch.setattr(auth, "MAX_LOGIN_FAILURES", 1)
    body = {"email": "user@example.test", "password": "wrong"}
    assert [client.post("/api/auth/login", json=body).status_code for _ in range(2)] == [401, 429]


def test_user_management(sign_in, client):
    admin = sign_in("admin")
    created = client.post("/api/users", headers=admin,
                          json={"email": "new@example.test", "password": PASSWORD, "role": "user"})
    assert created.status_code == 200
    assert "password" not in created.text
    me, new = client.get("/api/users", headers=admin).json()
    assert client.delete(f"/api/users/{me['id']}", headers=admin).status_code == 400
    assert client.delete(f"/api/users/{new['id']}", headers=admin).status_code == 200
    assert client.delete(f"/api/users/{new['id']}", headers=admin).status_code == 404


@pytest.mark.parametrize("name, content, status", [
    ("empty.txt", b"", 400),
    ("page.html", b"<script>alert(1)</script>", 400),
    ("large.txt", b"A" * (main.MAX_UPLOAD_SIZE + 1), 413),
])
@pytest.mark.parametrize("path", ["/api/upload", "/api/upload/stream"])
def test_upload_refuses(sign_in, client, path, name, content, status):
    response = client.post(path, headers=sign_in("user"), files={"file": (name, content)})
    assert response.status_code == status


def test_sql_in_an_id_is_refused(sign_in, client):
    assert client.get("/api/invoices/1' OR 1=1--", headers=sign_in("user")).status_code == 422


def test_from_upload_to_the_original_document(sign_in, client, documents, monkeypatch, valid_invoice_data):
    extraction = {"success": True, "data": valid_invoice_data, "validation_errors": [], "attempts": 1,
                  "model_used": "claude-opus-5-5"}
    monkeypatch.setattr(main, "run_extraction", lambda **_: extraction)
    user = sign_in("user")

    data = client.post("/api/upload", headers=user, files={"file": ("nota.txt", "ação".encode())}).json()["data"]
    invoice_id = client.post("/api/save", headers=user, json={"data": data}).json()["invoice_id"]
    view = client.get(f"/api/invoices/{invoice_id}/document", headers=user).json()

    original = client.get(f"/api{view['original_url']}")            # the signed link needs no header
    assert (original.content.decode(), original.headers["x-content-type-options"]) == ("ação", "nosniff")
    assert client.get(f"/api{view['original_url'][:-1]}").status_code == 404

    assert client.post("/api/invoices/delete", headers=user, json={"invoice_ids": [invoice_id]}).json()["deleted"] == 1
    assert client.get(f"/api{view['original_url']}").status_code == 404
    assert client.get(f"/api/invoices/{invoice_id}", headers=user).status_code == 404
