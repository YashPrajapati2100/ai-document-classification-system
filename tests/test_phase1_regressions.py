"""Regression tests for the Phase 1 defects: dispatch, worker claims, L2 'Other', ML refit and routing,
artifact and taxonomy checks, and reviewer permissions. Each test demonstrates the behaviour that was missing."""
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select

from app import main as main_module
from app.main import app
from app.ml import DEFAULT_CATEGORIES, L1Model, L2Result, LLMProvider, assert_labels_in_taxonomy, classify
from app.models import Classification, ModelVersion, ProcessingJob, SessionLocal, utcnow
from app.services import recover_jobs, run_processing_job
from app.workers.tasks import enqueue as real_enqueue

client = TestClient(app)
API = "/api/v1"


def register(org, email):
    r = client.post(f"{API}/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def queue_down(job_id, bulk=False):
    raise ConnectionError("redis unreachable")


def upload(headers, name, text):
    return client.post(f"{API}/documents", headers=headers, files={"file": (name, text.encode(), "text/plain")})


def job_for(db, doc_id):
    return db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == doc_id))


def count_results(db, doc_id):
    return db.scalar(select(func.count()).select_from(Classification).where(Classification.document_id == doc_id))


# ---- A. dispatch: an upload survives a queue outage, and recovery dispatches it

def test_upload_survives_a_queue_outage_and_recovery_dispatches_it(monkeypatch):
    headers = register("Outage Co", "outage@outage.test")
    monkeypatch.setattr(main_module, "enqueue", queue_down)
    r = upload(headers, "memo.txt", "Quarterly memo about the parking garage closure.")
    assert r.status_code == 200 and r.json()["status"] == "queued"
    doc_id = r.json()["id"]
    with SessionLocal() as db:
        job = job_for(db, doc_id)
        assert job.dispatched_at is None and job.dispatch_attempts == 1
        assert job.last_dispatch_error == "ConnectionError"
    with SessionLocal() as db:
        assert recover_jobs(db, real_enqueue, grace_seconds=0)["dispatched"] == 1
    assert client.get(f"{API}/documents/{doc_id}", headers=headers).json()["status"] != "queued"


def test_duplicate_upload_hands_over_a_job_that_never_reached_the_queue(monkeypatch):
    headers = register("Dup Co", "dup@dup.test")
    monkeypatch.setattr(main_module, "enqueue", queue_down)
    first = upload(headers, "notice.txt", "Loading dock schedule notice for the warehouse.").json()
    assert first["status"] == "queued"
    monkeypatch.setattr(main_module, "enqueue", real_enqueue)
    again = upload(headers, "notice-copy.txt", "Loading dock schedule notice for the warehouse.").json()
    assert again["duplicate"] is True and again["status"] != "queued"


# ---- B. worker claims: one worker at a time, and results never duplicate

def test_a_job_held_by_a_live_worker_is_left_alone(monkeypatch):
    headers = register("Claim Co", "claim@claim.test")
    monkeypatch.setattr(main_module, "enqueue", queue_down)
    doc_id = upload(headers, "claim.txt", "Claim test text about a lounge schedule.").json()["id"]
    with SessionLocal() as db:
        job = job_for(db, doc_id)
        job.state, job.task_id, job.updated_at = "running", "worker-a", utcnow()
        db.commit()
        assert run_processing_job(db, job.id, task_id="worker-b") == "queued"
        assert count_results(db, doc_id) == 0
        db.refresh(job)
        assert (job.state, job.task_id) == ("running", "worker-a")


def test_a_job_whose_worker_went_silent_is_reclaimed(monkeypatch):
    headers = register("Silent Co", "silent@silent.test")
    monkeypatch.setattr(main_module, "enqueue", queue_down)
    doc_id = upload(headers, "silent.txt", "Lounge schedule for the silent worker test.").json()["id"]
    with SessionLocal() as db:
        job = job_for(db, doc_id)
        job.state, job.task_id, job.updated_at = "running", "worker-a", utcnow() - timedelta(hours=1)
        db.commit()
        status = run_processing_job(db, job.id, task_id="worker-b")
        assert status in ("auto", "review", "unknown")
        db.refresh(job)
        assert (job.state, job.task_id) == ("succeeded", "worker-b")


def test_reprocessing_replaces_results_instead_of_duplicating():
    headers = register("Replay Co", "replay@replay.test")
    doc_id = upload(headers, "replay.txt", "Services agreement with governing law and the parties agree.").json()["id"]
    with SessionLocal() as db:
        job = job_for(db, doc_id)
        first = count_results(db, doc_id)
        assert first >= 1
        job.state = "queued"
        db.commit()
        run_processing_job(db, job.id, task_id="second-run")
        assert count_results(db, doc_id) == first


# ---- C. L2 handling: 'Other' is kept and reviewed; invalid output is recorded, never silently dropped

class StubLLM(LLMProvider):
    def __init__(self, answer=None, error=None):
        self.answer, self.error = answer, error

    def classify(self, text, cats):
        if self.error is not None:
            raise self.error
        return self.answer


NOTES = "Notes from the offsite, written with an unusual layout and no headings."


def test_other_from_the_llm_is_kept_and_sent_to_review_never_auto_accepted():
    answer = L2Result(label="Other", confidence=0.99, evidence="unusual layout", explanation="No category fits")
    final, stages = classify(NOTES, "notes.txt", DEFAULT_CATEGORIES, None, StubLLM(answer))
    assert final.label == "Other" and final.route == "review"
    assert stages[-1].method == "L2" and stages[-1].label == "Other"


def test_a_label_outside_the_taxonomy_is_recorded_and_not_auto_accepted():
    answer = L2Result(label="Pizza Menu", confidence=0.97, evidence="unusual layout", explanation="guess")
    final, stages = classify(NOTES, "notes.txt", DEFAULT_CATEGORIES, None, StubLLM(answer))
    assert final.route == "unknown" and final.label == ""
    assert any(s.method == "L2" and "outside the taxonomy" in s.detail for s in stages)


def test_malformed_missing_evidence_and_slow_answers_are_recorded_as_unavailable():
    try:  # the reply has no evidence, which the schema requires
        L2Result.model_validate_json('{"label": "Invoice", "confidence": 0.9}')
    except ValidationError as err:
        malformed = err
    final, stages = classify(NOTES, "notes.txt", DEFAULT_CATEGORIES, None, StubLLM(error=malformed))
    assert final.route == "unknown"
    assert any(s.detail == "L2 unavailable: ValidationError" for s in stages)

    _, stages = classify(NOTES, "notes.txt", DEFAULT_CATEGORIES, None, StubLLM(error=httpx.TimeoutException("slow")))
    assert any(s.detail == "L2 unavailable: TimeoutException" for s in stages)


# ---- D. ML: refit after evaluation, category-specific routing, taxonomy guard

def dataset():
    texts, labels = [], []
    for i in range(4):
        texts.append(f"Invoice {i} amount due and subtotal vat for supplier {i}")
        labels.append("Invoice")
        texts.append(f"Services agreement {i} governing law and the parties agree {i}")
        labels.append("Contract")
    return texts, labels


def test_training_refits_on_all_data_and_reports_the_routing_policy():
    texts, labels = dataset()
    rules = {"Invoice": {"auto_threshold": 0.9, "always_review": False},
             "Contract": {"auto_threshold": 0.9, "always_review": True}}
    model = L1Model.train(texts, labels, rules=rules)
    m = model.metrics
    assert m["refit_on_all_data"] is True and m["n_final"] == len(texts)
    assert m["weighted_f1"] is not None
    assert m["auto_routing"]["policy"].startswith("each category")
    assert model.predict(texts[0])[0][0] == labels[0]


def test_a_model_for_categories_that_no_longer_exist_is_refused():
    texts, labels = dataset()
    labels = ["Receipt" if label == "Contract" else label for label in labels]
    model = L1Model.train(texts, labels)
    with pytest.raises(ValueError):
        assert_labels_in_taxonomy(model, ["Invoice"])
    assert_labels_in_taxonomy(model, ["Invoice", "Receipt"])


def seed_reviewed(headers, prefix, per_label=4):
    for i in range(per_label):
        for label, text in (("Invoice", f"Invoice {i} amount due and vat for supplier {prefix}"),
                            ("Contract", f"Services agreement {i} governing law and the parties {prefix}")):
            doc = upload(headers, f"{prefix}-{label}-{i}.txt", f"{text} ref {prefix}-{label}-{i}").json()
            assert client.post(f"{API}/documents/{doc['id']}/review", headers=headers, json={"label": label}).status_code == 200


def test_activation_refuses_an_artifact_that_changed_on_disk():
    headers = register("Tamper Co", "tamper@tamper.test")
    seed_reviewed(headers, "tamper")
    trained = client.post(f"{API}/model/train", headers=headers)
    assert trained.status_code == 200, trained.text
    with SessionLocal() as db:
        row = db.scalars(select(ModelVersion).order_by(ModelVersion.id.desc())).first()
        version, path = row.version, Path(row.artifact_path)
    path.write_bytes(path.read_bytes() + b"tampered")
    r = client.post(f"{API}/model/versions/{version}/activate", headers=headers)
    assert r.status_code == 409 and "checksum" in r.json()["detail"]


# ---- E. reviewers get their own queue summary, not admin analytics

def test_reviewer_sees_a_queue_summary_and_no_admin_analytics():
    admin = register("Queue Co", "regression-admin@regression.test")
    created = client.post(f"{API}/users", headers=admin,
                          json={"email": "regression-reviewer@regression.test", "password": "reviewer-pass-1", "role": "reviewer"})
    assert created.status_code == 200, created.text
    token = client.post(f"{API}/auth/login", json={"email": "regression-reviewer@regression.test",
                                                   "password": "reviewer-pass-1"}).json()["access_token"]
    reviewer = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{API}/analytics/summary", headers=reviewer).status_code == 403
    r = client.get(f"{API}/review/summary", headers=reviewer)
    assert r.status_code == 200 and set(r.json()) == {"pending", "reviewed_by_me"}
