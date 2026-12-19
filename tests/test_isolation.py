import re

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
API = "/api/v1"
PUBLIC = {f"{API}/auth/login", f"{API}/auth/register", f"{API}/auth/password-reset", f"{API}/auth/password-reset/confirm"}


def register(org, email):
    r = client.post(f"{API}/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_tenant_b_cannot_read_or_change_tenant_a():
    headers_a = register("Tenant A", "a-admin@tenant-a.test")
    headers_b = register("Tenant B", "b-admin@tenant-b.test")
    doc = client.post(f"{API}/documents", headers=headers_a,
                      files={"file": ("a.txt", b"Invoice 7001 amount due 50 usd subtotal vat", "text/plain")}).json()
    job_id = client.get(f"{API}/jobs", headers=headers_a).json()[0]["id"]
    assert client.post(f"{API}/categories", headers=headers_a,
                       json={"name": "Receipt", "keywords": ["receipt"]}).status_code == 201
    receipt = {"name": "Receipt", "description": "", "keywords": ["receipt"],
               "auto_threshold": 0.9, "unknown_below": 0.5, "always_review": False}
    attempts = [
        ("GET", f"{API}/documents/{doc['id']}", None),
        ("GET", f"{API}/documents/{doc['id']}/file", None),
        ("POST", f"{API}/documents/{doc['id']}/review", {"label": "Other", "comment": ""}),
        ("GET", f"{API}/jobs/{job_id}", None),
        ("POST", f"{API}/jobs/{job_id}/retry", None),
        ("PUT", f"{API}/categories/Receipt", receipt),
        ("DELETE", f"{API}/categories/Receipt", None),
    ]
    for method, url, body in attempts:
        r = client.request(method, url, headers=headers_b, json=body)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
    listed = client.get(f"{API}/documents", headers=headers_b).json()
    assert doc["id"] not in [d["id"] for d in listed]
    assert client.get(f"{API}/jobs", headers=headers_b).json() == []
    assert "Receipt" not in [c["name"] for c in client.get(f"{API}/categories", headers=headers_b).json()]
    assert client.get(f"{API}/analytics/summary", headers=headers_b).json()["total"] == 0
    mine = client.get(f"{API}/documents/{doc['id']}", headers=headers_a).json()
    assert (mine["status"], mine["label"]) == ("auto", "Invoice")
    assert "Receipt" in [c["name"] for c in client.get(f"{API}/categories", headers=headers_a).json()]


def test_every_business_endpoint_rejects_anonymous_requests():
    # The OpenAPI document lists every operation, including routers mounted with a prefix.
    anonymous = TestClient(app)
    spec = client.get("/openapi.json").json()
    checked = 0
    for path, operations in spec["paths"].items():
        if not path.startswith(f"{API}/") or path in PUBLIC:
            continue
        url = re.sub(r"\{[^}]+\}", "1", path)
        for method in operations:
            if method not in {"get", "post", "put", "delete"}:
                continue
            r = anonymous.request(method.upper(), url)  # a client with no cookies or tokens
            assert r.status_code == 401, (method, path, r.status_code)
            checked += 1
    assert checked >= 20, checked
