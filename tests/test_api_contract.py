from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
FRONTEND_ORIGIN = "http://localhost:5173"


def test_cors_allows_the_frontend_dev_server():
    r = client.options("/api/v1/documents", headers={"Origin": FRONTEND_ORIGIN, "Access-Control-Request-Method": "POST",
                                              "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == FRONTEND_ORIGIN


def test_cors_rejects_unknown_origins():
    r = client.options("/api/v1/documents", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers


def test_document_payload_has_the_fields_the_frontend_reads():
    r = client.post("/api/v1/auth/register", json={"org_name": "Contract Co", "email": "contract-admin@contract.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    doc = client.post("/api/v1/documents", headers=headers, files={"file": ("invoice.txt", b"Invoice 9001 amount due 12 usd", "text/plain")}).json()
    listed = client.get("/api/v1/documents", headers=headers).json()
    expected = {"id", "filename", "status", "label", "confidence", "method", "evidence", "reason",
                "final_label", "excerpt", "model_version"}
    assert expected <= set(doc) and expected <= set(listed[0])
