from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import Classification, SessionLocal
from app.services import run_processing_job

client = TestClient(app)


def register(org, email):
    r = client.post("/api/v1/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_bulk_upload_job_tracking_and_tenant_isolation():
    acme = register("Jobs Co", "jobs-admin@jobs.test")
    files = [("files", ("a.txt", b"Invoice 7001 amount due 10 usd subtotal vat", "text/plain")),
             ("files", ("b.txt", b"Routine memo 7002 about the staff picnic.", "text/plain"))]
    results = client.post("/api/v1/documents/bulk", headers=acme, files=files).json()
    assert [x["status"] for x in results] == ["auto", "unknown"]
    jobs = client.get("/api/v1/jobs", headers=acme).json()
    assert len(jobs) == 2 and {j["state"] for j in jobs} == {"succeeded"}
    globex = register("Globex Jobs", "jobs-admin@globex-jobs.test")
    assert client.get("/api/v1/jobs", headers=globex).json() == []
    assert client.get(f"/api/v1/jobs/{jobs[0]['id']}", headers=globex).status_code == 404
    assert client.post(f"/api/v1/jobs/{jobs[0]['id']}/retry", headers=acme).status_code == 409  # finished jobs aren't retried


def test_failed_job_is_recorded_retried_and_processing_is_idempotent():
    acme = register("Retry Co", "retry-admin@retry.test")
    corrupt_png = b"\x89PNG\r\n\x1a\n" + b"not really an image" * 10
    doc = client.post("/api/v1/documents", headers=acme, files={"file": ("broken.png", corrupt_png, "image/png")}).json()
    assert doc["status"] == "failed" and doc["reason"]
    job = next(j for j in client.get("/api/v1/jobs", headers=acme).json() if j["document_id"] == doc["id"])
    assert job["state"] == "failed" and job["error"]
    retried = client.post(f"/api/v1/jobs/{job['id']}/retry", headers=acme).json()
    assert retried["state"] == "failed" and retried["attempts"] == 2
    ok = client.post("/api/v1/documents", headers=acme, files={"file": ("invoice.txt", b"Invoice 7100 amount due 20 usd", "text/plain")}).json()
    ok_job = next(j for j in client.get("/api/v1/jobs", headers=acme).json() if j["document_id"] == ok["id"])
    with SessionLocal() as db:
        count = select(func.count()).select_from(Classification).where(Classification.document_id == ok["id"])
        before = db.scalar(count)
        assert run_processing_job(db, ok_job["id"]) == ok["status"]  # finished job: returned unchanged
        assert db.scalar(count) == before
