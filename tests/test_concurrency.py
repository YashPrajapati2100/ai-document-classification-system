"""Concurrency: several workers race for the same job. The claim must stay exclusive on every database."""
import threading

from sqlalchemy import func, select

from app import main as main_module
from app.main import app
from app.models import Classification, ProcessingJob, SessionLocal
from app.services import run_processing_job
from fastapi.testclient import TestClient

client = TestClient(app)
API = "/api/v1"


def queue_down(job_id, bulk=False):
    raise ConnectionError("held back by the test")


def test_eight_workers_racing_for_one_job_process_it_exactly_once(monkeypatch):
    r = client.post(f"{API}/auth/register", json={"org_name": "Race Co", "email": "race@race.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    monkeypatch.setattr(main_module, "enqueue", queue_down)  # the job stays queued until the racers start
    doc = client.post(f"{API}/documents", headers=headers,
                      files={"file": ("race.txt", b"Invoice 91 amount due and subtotal vat payable to supplier.", "text/plain")}).json()
    with SessionLocal() as db:
        job_id = db.scalar(select(ProcessingJob.id).where(ProcessingJob.document_id == doc["id"]))

    barrier = threading.Barrier(8)
    errors = []

    def racer(i):
        barrier.wait()
        try:
            with SessionLocal() as db:
                run_processing_job(db, job_id, task_id=f"racer-{i}")
        except Exception as e:  # a database lock can surface as an error; the claim must still hold
            errors.append(type(e).__name__)

    threads = [threading.Thread(target=racer, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    with SessionLocal() as db:
        job = db.get(ProcessingJob, job_id)
        db.refresh(job)
        results = db.scalar(select(func.count()).select_from(Classification).where(Classification.document_id == doc["id"]))
        assert job.attempts == 1, f"claimed {job.attempts} times; errors: {errors}"
        assert job.state == "succeeded", f"state {job.state}; errors: {errors}"
        assert results == 1
