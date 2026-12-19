import hashlib
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import SessionLocal, User
from app.security import hash_password, verify_password

client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent


def register(org, email):
    r = client.post("/api/v1/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text


def legacy_pbkdf2(password):
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def test_new_passwords_use_argon2():
    stored = hash_password("correct-horse-1")
    assert stored.startswith("$argon2id$")
    assert verify_password("correct-horse-1", stored)
    assert not verify_password("wrong-password-1", stored)


def test_legacy_pbkdf2_hashes_verify_and_are_upgraded_on_sign_in():
    email = "legacy-admin@legacy.test"
    register("Legacy Co", email)
    with SessionLocal() as db:
        db.scalar(select(User).where(User.email == email)).password_hash = legacy_pbkdf2("correct-horse-1")
        db.commit()
    body = {"email": email, "password": "correct-horse-1"}
    assert client.post("/api/v1/auth/login", json=body).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.email == email)).password_hash.startswith("$argon2id$")


def test_repeated_failed_sign_ins_are_throttled():
    email = "throttle-admin@throttle.test"
    register("Throttle Co", email)
    for _ in range(10):
        assert client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password-1"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-1"}).status_code == 429


def test_production_refuses_to_start_without_a_jwt_secret():
    env = {k: v for k, v in os.environ.items() if k != "JWT_SECRET"}
    env.update({"ENVIRONMENT": "production", "PYTHONPATH": str(ROOT)})
    r = subprocess.run([sys.executable, "-c", "import app.config"], env=env, cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "JWT_SECRET" in r.stderr
