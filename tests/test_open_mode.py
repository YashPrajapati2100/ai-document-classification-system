"""Open mode: the app works without sign-in, sign-in endpoints are absent, and production refuses open mode."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app

client = TestClient(app)
API = "/api/v1"


def test_open_mode_serves_the_local_administrator_without_sign_in(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "open")
    me = client.get(f"{API}/me").json()
    assert me["email"] == "local@localhost" and me["role"] == "org_admin"


def test_open_mode_has_no_sign_in_endpoints(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "open")
    body = {"email": "x@y.test", "password": "correct-horse-1", "org_name": "X", "token": "t" * 30}
    assert client.post(f"{API}/auth/login", json=body).status_code == 404
    assert client.post(f"{API}/auth/register", json=body).status_code == 404
    assert client.post(f"{API}/auth/password-reset", json=body).status_code == 404


def test_open_mode_upload_and_review_work_without_credentials(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "open")
    content = f"Invoice {uuid.uuid4().hex} amount due and subtotal vat.".encode()
    doc = client.post(f"{API}/documents", files={"file": ("open.txt", content, "text/plain")}).json()
    assert doc["label"] == "Invoice"
    assert client.get(f"{API}/documents/{doc['id']}").json()["filename"] == "open.txt"


def test_production_refuses_open_mode():
    with pytest.raises(RuntimeError):
        config.check_auth_mode("production", "open")
    config.check_auth_mode("development", "open")
    config.check_auth_mode("production", "accounts")
    with pytest.raises(RuntimeError):
        config.check_auth_mode("development", "guest")
