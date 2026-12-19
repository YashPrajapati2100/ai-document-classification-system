"""Operations and security tests: health checks, headers, JSON logging, malware scanning (against a fake clamd that
speaks the real INSTREAM protocol), upload rejection, and the audit viewer."""
import json
import logging
import socket
import struct
import threading

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import config
from app.logging_config import JsonFormatter
from app.main import app
from app.models import Document, SessionLocal

client = TestClient(app)
API = "/api/v1"
EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"  # the standard, harmless test string


class FakeClamd:
    """Listens like clamd: reads a zINSTREAM command and the length-prefixed chunks, then answers with a verdict."""

    def __init__(self):
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(16)
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            conn, _ = self.server.accept()
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    @staticmethod
    def _exact(conn, n):
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("client closed the stream")
            buf += chunk
        return buf

    def _handle(self, conn):
        with conn:
            command = b""
            while not command.endswith(b"\0"):
                command += self._exact(conn, 1)
            if command != b"zINSTREAM\0":
                conn.sendall(b"UNKNOWN COMMAND\0")
                return
            data = b""
            while True:
                (size,) = struct.unpack("!I", self._exact(conn, 4))
                if size == 0:
                    break
                data += self._exact(conn, size)
            verdict = "Eicar-Test-Signature FOUND" if EICAR in data else "OK"
            conn.sendall(f"stream: {verdict}\0".encode())


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def register(org, email):
    r = client.post(f"{API}/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---- health and headers

def test_liveness_and_readiness_report_database_and_queue():
    assert client.get("/health/live").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and ready.json()["checks"]["database"] == "ok"


def test_readiness_fails_when_the_queue_is_unreachable(monkeypatch):
    monkeypatch.setattr(config, "CELERY_EAGER", False)
    monkeypatch.setattr(config, "REDIS_URL", f"redis://127.0.0.1:{closed_port()}/0")
    r = client.get("/health/ready")
    assert r.status_code == 503 and r.json()["checks"]["queue"] == "error"


def test_responses_carry_security_headers():
    r = client.get("/health/live")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["Cache-Control"] == "no-store"


# ---- structured logging

def test_production_logs_are_one_json_object_per_line():
    record = logging.LogRecord("app.test", logging.WARNING, __file__, 1, "job %s failed", (42,), None)
    line = JsonFormatter().format(record)
    parsed = json.loads(line)
    assert parsed["message"] == "job 42 failed" and parsed["level"] == "WARNING" and parsed["logger"] == "app.test"


# ---- malware scanning

def test_scanner_accepts_clean_bytes_and_flags_the_test_signature(monkeypatch):
    from app.scanner import Infected, scan_bytes
    clamd = FakeClamd()
    monkeypatch.setattr(config, "MALWARE_SCAN", "required")
    monkeypatch.setattr(config, "CLAMAV_HOST", "127.0.0.1")
    monkeypatch.setattr(config, "CLAMAV_PORT", clamd.port)
    scan_bytes(b"an ordinary invoice " * 2000)  # several chunks, no exception
    try:
        scan_bytes(EICAR)
        raise AssertionError("the test signature was not flagged")
    except Infected as e:
        assert e.signature == "Eicar-Test-Signature"


def test_infected_upload_is_refused_audited_and_not_stored(monkeypatch):
    headers = register("Scan Co", "scan@scan.test")
    clamd = FakeClamd()
    monkeypatch.setattr(config, "MALWARE_SCAN", "required")
    monkeypatch.setattr(config, "CLAMAV_PORT", clamd.port)
    r = client.post(f"{API}/documents", headers=headers, files={"file": ("scan-bad-7f3a.txt", EICAR, "text/plain")})
    assert r.status_code == 422 and "malware" in r.json()["detail"]
    with SessionLocal() as db:
        assert db.scalars(select(Document).where(Document.filename == "scan-bad-7f3a.txt")).first() is None
    actions = [e["action"] for e in client.get(f"{API}/audit", headers=headers).json()]
    assert "upload_rejected" in actions


def test_clean_upload_passes_the_scanner(monkeypatch):
    headers = register("Clean Co", "clean@clean.test")
    clamd = FakeClamd()
    monkeypatch.setattr(config, "MALWARE_SCAN", "required")
    monkeypatch.setattr(config, "CLAMAV_PORT", clamd.port)
    r = client.post(f"{API}/documents", headers=headers, files={"file": ("scan-ok-2b8d.txt", b"A clean memo about parking.", "text/plain")})
    assert r.status_code == 200 and r.json()["status"] != "queued"


def test_upload_fails_closed_when_the_scanner_is_down(monkeypatch):
    headers = register("Closed Co", "closed@closed.test")
    monkeypatch.setattr(config, "MALWARE_SCAN", "required")
    monkeypatch.setattr(config, "CLAMAV_PORT", closed_port())
    r = client.post(f"{API}/documents", headers=headers, files={"file": ("scan-closed-9c1e.txt", b"Unscanned note.", "text/plain")})
    assert r.status_code == 503
    with SessionLocal() as db:
        assert db.scalars(select(Document).where(Document.filename == "scan-closed-9c1e.txt")).first() is None


# ---- audit viewer

def test_audit_viewer_is_admin_only_and_tenant_scoped():
    admin = register("Audit View Co", "audit-admin@auditview.test")
    other = register("Audit Other Co", "audit-other@auditview.test")
    entries = client.get(f"{API}/audit", headers=admin).json()
    assert any(e["action"] == "register" for e in entries)
    assert all(e["user_email"] == "audit-admin@auditview.test" for e in entries if e["action"] == "register")
    assert not any("Audit View Co" in e["detail"] for e in client.get(f"{API}/audit", headers=other).json())
    client.post(f"{API}/users", headers=admin, json={"email": "audit-rev@auditview.test", "password": "reviewer-pass-1", "role": "reviewer"})
    token = client.post(f"{API}/auth/login", json={"email": "audit-rev@auditview.test", "password": "reviewer-pass-1"}).json()["access_token"]
    assert client.get(f"{API}/audit", headers={"Authorization": f"Bearer {token}"}).status_code == 403
