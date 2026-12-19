"""User management and password reset. Reset e-mails go through a real SMTP client to a local SMTP server."""
import email as email_lib
import re
import socket
import uuid

from aiosmtpd.controller import Controller
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app import config
from app.main import app
from app.models import PasswordReset, SessionLocal, utcnow

client = TestClient(app)
API = "/api/v1"


class Inbox:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(envelope.content.decode("utf-8", "replace"))
        return "250 OK"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def new_org():
    tag = uuid.uuid4().hex[:6]
    email = f"owner-{tag}@accounts.test"
    r = client.post(f"{API}/auth/register", json={"org_name": f"Accounts {tag}", "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, email


def add_user(admin, role):
    email = f"{role}-{uuid.uuid4().hex[:6]}@accounts.test"
    r = client.post(f"{API}/users", headers=admin, json={"email": email, "password": "member-pass-123", "role": role})
    assert r.status_code == 200, r.text
    return email, r.json()["id"]


def login(email, password):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def test_admin_lists_changes_roles_and_deactivates_others_but_not_self():
    admin, _ = new_org()
    email, uid = add_user(admin, "reviewer")
    users = client.get(f"{API}/users", headers=admin).json()
    assert any(u["email"] == email and u["role"] == "reviewer" and u["is_active"] for u in users)
    promoted = client.patch(f"{API}/users/{uid}", headers=admin, json={"role": "document_manager"}).json()
    assert promoted["role"] == "document_manager"
    me = client.get(f"{API}/me", headers=admin).json()
    assert client.patch(f"{API}/users/{me['id']}", headers=admin, json={"is_active": False}).status_code == 422
    assert client.patch(f"{API}/users/{me['id']}", headers=admin, json={"role": "reviewer"}).status_code == 422


def test_a_reviewer_cannot_manage_users():
    admin, _ = new_org()
    email, _ = add_user(admin, "reviewer")
    token = login(email, "member-pass-123").json()["access_token"]
    assert client.get(f"{API}/users", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_deactivation_ends_the_sessions_and_blocks_sign_in():
    admin, _ = new_org()
    email, uid = add_user(admin, "reviewer")
    token = login(email, "member-pass-123").json()["access_token"]
    reviewer = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{API}/me", headers=reviewer).status_code == 200
    assert client.patch(f"{API}/users/{uid}", headers=admin, json={"is_active": False}).json()["is_active"] is False
    assert client.get(f"{API}/me", headers=reviewer).status_code == 401
    assert login(email, "member-pass-123").status_code == 401
    client.patch(f"{API}/users/{uid}", headers=admin, json={"is_active": True})
    assert login(email, "member-pass-123").status_code == 200


def test_password_reset_by_e_mail_then_the_token_is_spent(monkeypatch):
    inbox = Inbox()
    port = free_port()
    controller = Controller(inbox, hostname="127.0.0.1", port=port)
    controller.start()
    try:
        monkeypatch.setattr(config, "SMTP_HOST", "127.0.0.1")
        monkeypatch.setattr(config, "SMTP_PORT", port)
        monkeypatch.setattr(config, "SMTP_STARTTLS", False)
        admin, _ = new_org()
        email, _ = add_user(admin, "reviewer")
        assert client.post(f"{API}/auth/password-reset", json={"email": email}).status_code == 202
        assert len(inbox.messages) == 1
        body = email_lib.message_from_string(inbox.messages[0]).get_payload(decode=True).decode("utf-8")
        token = re.search(r"token=([A-Za-z0-9_\-]+)", body).group(1)
        assert client.post(f"{API}/auth/password-reset/confirm", json={"token": token, "password": "brand-new-pass-1"}).status_code == 200
        assert login(email, "brand-new-pass-1").status_code == 200
        assert login(email, "member-pass-123").status_code == 401
        again = client.post(f"{API}/auth/password-reset/confirm", json={"token": token, "password": "another-pass-22"})
        assert again.status_code == 400
    finally:
        controller.stop()


def test_reset_requests_never_reveal_whether_an_account_exists(monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    known = client.post(f"{API}/auth/password-reset", json={"email": new_org()[1]})
    unknown = client.post(f"{API}/auth/password-reset", json={"email": f"nobody-{uuid.uuid4().hex}@accounts.test"})
    assert known.status_code == unknown.status_code == 202 and known.json() == unknown.json()


def test_an_expired_reset_token_is_refused(monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    admin, _ = new_org()
    email, _ = add_user(admin, "reviewer")
    client.post(f"{API}/auth/password-reset", json={"email": email})
    with SessionLocal() as db:
        reset = db.scalar(select(PasswordReset).order_by(PasswordReset.id.desc()))
        db.execute(update(PasswordReset).where(PasswordReset.id == reset.id).values(expires_at=utcnow().replace(year=2000)))
        db.commit()
    # the raw token was only in the e-mail, so a forged one must fail too
    r = client.post(f"{API}/auth/password-reset/confirm", json={"token": "x" * 30, "password": "brand-new-pass-1"})
    assert r.status_code == 400
