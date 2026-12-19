"""Review decisions, review history and workload, and login throttling on a store that every process shares."""
import socket
import uuid

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.ratelimit import MemoryStore, RedisStore, SharedStore

client = TestClient(app)
API = "/api/v1"
INVOICE = b"Invoice 77 amount due and subtotal vat payable to supplier."


def register(org, email):
    r = client.post(f"{API}/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def upload(headers, name, content):
    r = client.post(f"{API}/documents", headers=headers, files={"file": (name, content, "text/plain")})
    assert r.status_code == 200, r.text
    return r.json()


def add_reviewer(admin, email):
    assert client.post(f"{API}/users", headers=admin,
                       json={"email": email, "password": "reviewer-pass-1", "role": "reviewer"}).status_code == 200
    token = client.post(f"{API}/auth/login", json={"email": email, "password": "reviewer-pass-1"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---- review decisions

def test_approving_keeps_the_classifier_label_and_is_recorded():
    headers = register("Approve Co", f"approve-{uuid.uuid4().hex[:6]}@review.test")
    doc = upload(headers, "invoice-a.txt", INVOICE)
    assert doc["label"] == "Invoice"
    r = client.post(f"{API}/documents/{doc['id']}/review", headers=headers, json={"decision": "approve"})
    assert r.status_code == 200 and r.json()["final_label"] == "Invoice"
    history = client.get(f"{API}/documents/{doc['id']}/reviews", headers=headers).json()
    assert history[0]["decision"] == "approve" and history[0]["label"] == "Invoice"


def test_correcting_a_prediction_needs_a_reason_and_keeps_what_the_classifier_said():
    headers = register("Correct Co", f"correct-{uuid.uuid4().hex[:6]}@review.test")
    doc = upload(headers, "invoice-c.txt", INVOICE)
    no_reason = client.post(f"{API}/documents/{doc['id']}/review", headers=headers,
                            json={"label": "Contract", "decision": "correct"})
    assert no_reason.status_code == 422 and "reason" in no_reason.json()["detail"]
    ok = client.post(f"{API}/documents/{doc['id']}/review", headers=headers,
                     json={"label": "Contract", "decision": "correct", "reason": "It is a supply agreement, not an invoice"})
    assert ok.status_code == 200 and ok.json()["final_label"] == "Contract"
    entry = client.get(f"{API}/documents/{doc['id']}/reviews", headers=headers).json()[0]
    assert entry["decision"] == "correct" and entry["previous_label"] == "Invoice"
    assert entry["reason"].startswith("It is a supply agreement")


def test_an_approval_cannot_quietly_change_the_label():
    headers = register("Quiet Co", f"quiet-{uuid.uuid4().hex[:6]}@review.test")
    doc = upload(headers, "invoice-q.txt", INVOICE)
    r = client.post(f"{API}/documents/{doc['id']}/review", headers=headers,
                    json={"label": "Contract", "decision": "approve"})
    assert r.status_code == 422


def test_a_correction_must_actually_change_the_label():
    headers = register("Same Co", f"same-{uuid.uuid4().hex[:6]}@review.test")
    doc = upload(headers, "invoice-s.txt", INVOICE)
    r = client.post(f"{API}/documents/{doc['id']}/review", headers=headers,
                    json={"label": "Invoice", "decision": "correct", "reason": "none"})
    assert r.status_code == 422


def test_an_unknown_document_needs_a_chosen_category():
    headers = register("Unknown Co", f"unknown-{uuid.uuid4().hex[:6]}@review.test")
    doc = upload(headers, "memo.txt", b"Quarterly memo about the parking garage closure.")
    assert doc["status"] == "unknown"
    assert client.post(f"{API}/documents/{doc['id']}/review", headers=headers, json={}).status_code == 422
    ok = client.post(f"{API}/documents/{doc['id']}/review", headers=headers, json={"label": "Claim Form"})
    assert ok.status_code == 200 and ok.json()["final_label"] == "Claim Form"


def test_review_history_and_workload_stay_inside_the_organization_and_role():
    admin = register("Work Co", f"work-{uuid.uuid4().hex[:6]}@review.test")
    other = register("Elsewhere Co", f"elsewhere-{uuid.uuid4().hex[:6]}@review.test")
    reviewer = add_reviewer(admin, f"rev-{uuid.uuid4().hex[:6]}@review.test")
    doc = upload(admin, "invoice-w.txt", INVOICE)
    client.post(f"{API}/documents/{doc['id']}/review", headers=reviewer, json={"decision": "approve"})
    assert client.get(f"{API}/documents/{doc['id']}/reviews", headers=other).status_code == 404
    workload = client.get(f"{API}/review/workload", headers=admin).json()
    assert workload and workload[0]["decisions"] >= 1
    assert client.get(f"{API}/review/workload", headers=reviewer).status_code == 403


# ---- shared rate limiting

def test_memory_counters_count_and_expire():
    store = MemoryStore()
    assert store.incr("k", 60) == 1 and store.incr("k", 60) == 2
    assert store.get("k") == 2
    store.delete("k")
    assert store.get("k") == 0


def _redis_or_skip():
    try:
        RedisStore(config.REDIS_URL).client.ping()
    except Exception:
        pytest.skip("Redis is not reachable at REDIS_URL")


def test_two_api_processes_share_one_redis_counter():
    _redis_or_skip()
    key = f"test-shared-{uuid.uuid4().hex}"
    process_a = RedisStore(config.REDIS_URL)
    process_b = RedisStore(config.REDIS_URL)
    process_a.incr(key, 60)
    process_b.incr(key, 60)
    assert process_a.get(key) == 2 == process_b.get(key)
    process_a.delete(key)


def test_redis_outage_falls_back_to_local_counting_and_keeps_enforcing():
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    url = f"redis://127.0.0.1:{dead.getsockname()[1]}/0"
    dead.close()
    shared = SharedStore("redis", url)
    assert shared.incr("outage", 60) == 1 and shared.incr("outage", 60) == 2


def test_login_throttle_uses_the_shared_store(monkeypatch):
    _redis_or_skip()
    monkeypatch.setattr(config, "RATE_LIMIT_BACKEND", "redis")
    email = f"throttle-{uuid.uuid4().hex[:6]}@review.test"
    register("Throttle Co", email)
    for _ in range(10):
        assert client.post(f"{API}/auth/login", json={"email": email, "password": "wrong-password-1"}).status_code == 401
    blocked = client.post(f"{API}/auth/login", json={"email": email, "password": "correct-horse-1"})
    assert blocked.status_code == 429
