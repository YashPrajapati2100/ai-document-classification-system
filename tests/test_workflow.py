from fastapi.testclient import TestClient
from sqlalchemy import select

from app import services
from app.main import app
from app.ml import L2Result, LLMProvider
from app.models import AuditLog, SessionLocal

client = TestClient(app)
API = "/api/v1"


class FakeLLM(LLMProvider):
    """Stands in for a configured LLM provider and answers in the shape the real provider must return."""

    def classify(self, text, cats):
        if "governing law applies" in text.lower():
            return L2Result(label="Contract", confidence=0.95, evidence="governing law applies", explanation="Contract clause")
        return L2Result(label="Claim Form", confidence=0.95, evidence="this sentence is not in the document", explanation="guess")


def register(org, email):
    r = client.post(f"{API}/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def upload(headers, name, text):
    r = client.post(f"{API}/documents", headers=headers, files={"file": (name, text.encode(), "text/plain")})
    assert r.status_code == 200, r.text
    return r.json()


def review(headers, doc_id, label, comment=""):
    r = client.post(f"{API}/documents/{doc_id}/review", headers=headers, json={"label": label, "comment": comment})
    assert r.status_code == 200, r.text
    return r.json()


def test_upload_classify_review_train_predict_and_audit(monkeypatch):
    monkeypatch.setattr(services, "llm_from_config", lambda: FakeLLM())
    admin = register("Workflow Co", "flow-admin@workflow.test")

    # 1. The LLM is consulted only when the rules are inconclusive, and its evidence is checked against the text.
    contract = upload(admin, "contract-0.txt", "Memorandum 0 about delivery. Governing law applies to this document.")
    assert (contract["status"], contract["label"], contract["method"]) == ("auto", "Contract", "L2")

    # 2. Evidence that isn't in the document caps the confidence, so a person reviews the document.
    doubtful = upload(admin, "claim-0.txt", "Note 0 about delivery. Please call the office.")
    assert doubtful["status"] == "review" and "quoted evidence" in doubtful["reason"]

    # 3. Reviewers approve or correct each document. Each decision becomes training data.
    review(admin, contract["id"], "Contract", "Confirmed")
    review(admin, doubtful["id"], "Claim Form", "Missing signature")
    for i in range(1, 4):
        review(admin, upload(admin, f"contract-{i}.txt", f"Memorandum {i} about delivery. Governing law applies to this document.")["id"], "Contract")
        review(admin, upload(admin, f"claim-{i}.txt", f"Note {i} about delivery. Please call the office.")["id"], "Claim Form")

    # 4. Train on the reviewed documents. The new version becomes active.
    trained = client.post(f"{API}/model/train", headers=admin)
    assert trained.status_code == 200, trained.text
    assert trained.json()["version"] == 1
    client.post(f"{API}/model/versions/1/activate", headers=admin)  # training never promotes a model by itself

    # 5. A new document is scored by the active model, and the version is recorded on it.
    parking = upload(admin, "parking.txt", "Routine notice 900 about the parking garage schedule.")
    detail = client.get(f"{API}/documents/{parking['id']}", headers=admin).json()
    assert "L1" in [s["method"] for s in detail["stages"]]
    assert detail["model_version"] == 1

    # 6. Analytics come from the database: 8 reviewed documents, all confirmed by the reviewers.
    summary = client.get(f"{API}/analytics/summary", headers=admin).json()
    assert summary["reviewed"] == 8 and summary["reviewer_agreement"] == 1.0

    # 7. Every step is recorded in the audit log for this tenant.
    tenant_id = client.get(f"{API}/me", headers=admin).json()["tenant_id"]
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == tenant_id)))
    assert {"upload", "review", "train_model"} <= actions

    # 8. Another tenant can't see or activate this model.
    other = register("Workflow Other", "flow-admin@workflow-other.test")
    assert client.get(f"{API}/model/versions/1", headers=other).status_code == 404
    assert client.post(f"{API}/model/versions/1/activate", headers=other).status_code == 404
    assert client.get(f"{API}/model/versions", headers=other).json() == []
