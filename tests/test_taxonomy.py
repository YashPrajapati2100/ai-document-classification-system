"""Taxonomy versions: every change is recorded, and each document keeps the version that classified it."""
import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
API = "/api/v1"


def admin_headers():
    r = client.post(f"{API}/auth/register", json={"org_name": "Versions Co", "email": f"v-{uuid.uuid4().hex[:6]}@versions.test", "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_each_change_creates_a_version_and_documents_remember_theirs():
    h = admin_headers()
    assert [v["change"] for v in client.get(f"{API}/categories/versions", headers=h).json()] == ["default taxonomy"]
    before = client.post(f"{API}/documents", headers=h, files={"file": ("before.txt", b"Notes from the offsite kitchen.", "text/plain")}).json()
    assert client.post(f"{API}/categories", headers=h, json={"name": "Receipt", "keywords": ["receipt total"]}).status_code == 201
    client.put(f"{API}/categories/Invoice", headers=h, json={"name": "Invoice", "keywords": ["amount due", "subtotal"], "description": "", "auto_threshold": 0.8, "unknown_below": 0.5, "always_review": False})
    after = client.post(f"{API}/documents", headers=h, files={"file": ("after.txt", b"Receipt total 12 usd, thank you.", "text/plain")}).json()
    versions = client.get(f"{API}/categories/versions", headers=h).json()
    assert [v["change"] for v in versions[:3]] == ["update Invoice", "create Receipt", "default taxonomy"]
    assert client.get(f"{API}/documents/{before['id']}", headers=h).json()["taxonomy_version"] == 1
    assert client.get(f"{API}/documents/{after['id']}", headers=h).json()["taxonomy_version"] == 3


def test_a_version_snapshot_holds_the_categories_as_they_were():
    h = admin_headers()
    client.post(f"{API}/categories", headers=h, json={"name": "Permit", "keywords": ["permit number"]})
    snap = client.get(f"{API}/categories/versions/2", headers=h).json()
    assert snap["change"] == "create Permit"
    assert "Permit" in [c["name"] for c in snap["categories"]]
    client.delete(f"{API}/categories/Permit", headers=h)
    latest = client.get(f"{API}/categories/versions/3", headers=h).json()
    assert "Permit" not in [c["name"] for c in latest["categories"]] and latest["change"] == "delete Permit"
    assert "Permit" in [c["name"] for c in client.get(f"{API}/categories/versions/2", headers=h).json()["categories"]]
