from fastapi.testclient import TestClient

from app.main import app
from app.models import Document, SessionLocal
from app.tenancy import allow_all_tenants

client = TestClient(app)


def register(org, email):
    r = client.post("/api/v1/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_download_returns_the_original_and_hides_other_tenants():
    acme = register("Download Co", "dl-admin@download.test")
    payload = b"Invoice 6101 amount due 40 usd subtotal vat"
    doc = client.post("/api/v1/documents", headers=acme, files={"file": ("invoice.txt", payload, "text/plain")}).json()
    r = client.get(f"/api/v1/documents/{doc['id']}/file", headers=acme)
    assert r.status_code == 200 and r.content == payload
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"].startswith("attachment")
    globex = register("Other Download Co", "dl-admin@other-download.test")
    assert client.get(f"/api/v1/documents/{doc['id']}/file", headers=globex).status_code == 404


def test_files_outside_the_tenant_storage_are_never_served():
    acme = register("Escape Co", "escape-admin@escape.test")
    doc = client.post("/api/v1/documents", headers=acme, files={"file": ("note.txt", b"Routine note 6202 about parking.", "text/plain")}).json()
    with SessionLocal() as db:
        allow_all_tenants(db)  # the test plays the database owner: it sets up a row of another tenant
        row = db.get(Document, doc["id"])
        row.storage_path = "/etc/hostname"
        db.commit()
    assert client.get(f"/api/v1/documents/{doc['id']}/file", headers=acme).status_code == 404


def test_taxonomy_edits_are_blocked_for_reviewers_and_used_categories():
    admin = register("Taxonomy Co", "tax-admin@taxonomy.test")
    client.post("/api/v1/documents", headers=admin, files={"file": ("bill.txt", b"Invoice 6301 amount due 9 usd subtotal vat", "text/plain")})
    invoice = {"name": "Invoice", "description": "Bills", "keywords": ["invoice", "bill"],
               "auto_threshold": 0.95, "unknown_below": 0.4, "always_review": True}
    r = client.put("/api/v1/categories/Invoice", headers=admin, json=invoice)
    assert r.status_code == 200 and r.json()["auto_threshold"] == 0.95
    assert client.delete("/api/v1/categories/Invoice", headers=admin).status_code == 409  # documents still use it
    client.post("/api/v1/categories", headers=admin, json={"name": "Receipt", "keywords": ["receipt"]})
    assert client.delete("/api/v1/categories/Receipt", headers=admin).json() == {"deleted": "Receipt"}
    client.post("/api/v1/users", headers=admin, json={"email": "tax-reviewer@taxonomy.test", "password": "reviewer-pass-1", "role": "reviewer"})
    token = client.post("/api/v1/auth/login", json={"email": "tax-reviewer@taxonomy.test", "password": "reviewer-pass-1"}).json()["access_token"]
    reviewer = {"Authorization": f"Bearer {token}"}
    assert client.put("/api/v1/categories/Invoice", headers=reviewer, json=invoice).status_code == 403
    assert client.delete("/api/v1/categories/Invoice", headers=reviewer).status_code == 403
