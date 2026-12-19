"""Browser sessions: an httpOnly cookie, a CSRF check on cookie-authenticated changes, and logout that revokes tokens."""
import uuid

from fastapi.testclient import TestClient

from app.main import app

API = "/api/v1"


def fresh_user(prefix):
    email = f"{prefix}-{uuid.uuid4().hex[:6]}@sessions.test"
    client = TestClient(app)  # its own cookie jar
    r = client.post(f"{API}/auth/register", json={"org_name": f"{prefix} Co", "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return client, email, r.json()["access_token"]


def test_login_sets_an_httponly_session_cookie_and_a_readable_csrf_cookie():
    client, email, _ = fresh_user("cookies")
    r = client.post(f"{API}/auth/login", json={"email": email, "password": "correct-horse-1"})
    set_cookie = r.headers.get_list("set-cookie")
    session = next(c for c in set_cookie if c.startswith("dcc_session="))
    csrf = next(c for c in set_cookie if c.startswith("dcc_csrf="))
    assert "httponly" in session.lower() and "samesite=lax" in session.lower()
    assert "httponly" not in csrf.lower()


def test_the_cookie_alone_authenticates_reads():
    client, email, _ = fresh_user("reads")
    client.post(f"{API}/auth/login", json={"email": email, "password": "correct-horse-1"})
    me = client.get(f"{API}/me")
    assert me.status_code == 200 and me.json()["email"] == email


def test_a_cookie_change_without_the_csrf_header_is_refused_and_with_it_accepted():
    client, email, _ = fresh_user("csrf")
    client.post(f"{API}/auth/login", json={"email": email, "password": "correct-horse-1"})
    csrf = client.cookies.get("dcc_csrf")
    assert client.post(f"{API}/auth/logout").status_code == 403  # no header: looks like a forged cross-site form
    assert client.post(f"{API}/auth/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    ok = client.post(f"{API}/auth/logout", headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 200


def test_logout_revokes_every_token_issued_before_it():
    client, email, token = fresh_user("revoke")
    bearer = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{API}/me", headers=bearer).status_code == 200
    assert client.post(f"{API}/auth/logout", headers=bearer).status_code == 200
    stale = client.get(f"{API}/me", headers=bearer)
    assert stale.status_code == 401 and "ended" in stale.json()["detail"]
    fresh = client.post(f"{API}/auth/login", json={"email": email, "password": "correct-horse-1"}).json()["access_token"]
    assert client.get(f"{API}/me", headers={"Authorization": f"Bearer {fresh}"}).status_code == 200


def test_a_request_without_any_credentials_is_not_authenticated():
    assert TestClient(app).get(f"{API}/me").status_code == 401
