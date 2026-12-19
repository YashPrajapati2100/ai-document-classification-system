import pytest
from fastapi.testclient import TestClient

from app import ml
from app.main import app
from app.ml import L1Model

client = TestClient(app)
API = "/api/v1"
TEMPLATES = {
    "Invoice": "invoice {i} amount due {n} usd subtotal vat payable to supplier",
    "Contract": "agreement {i} between parties subject to governing law clause {n} and termination notice",
    "Claim Form": "claim {i} policy holder incident reimbursement request form case {n}",
}


def dataset(per_class):
    texts, labels = [], []
    for label, template in TEMPLATES.items():
        for i in range(per_class):
            texts.append(template.format(i=i, n=i * 7 + 3))
            labels.append(label)
    return texts, labels


def test_train_reports_holdout_metrics_and_calibration():
    texts, labels = dataset(8)
    model = L1Model.train(texts, labels)
    m = model.metrics
    assert m["n_train"] + m["n_test"] == len(texts)
    assert m["calibration"]["method"] == "sigmoid"
    assert len(m["confusion_matrix"]) == 3 and all(len(row) == 3 for row in m["confusion_matrix"])
    assert set(m["per_class"]) == set(TEMPLATES)
    assert m["accuracy"] >= 0.9 and 0 <= m["calibration"]["ece_calibrated"] <= 1
    assert model.predict("invoice 99 amount due subtotal vat")[0][0] == "Invoice"


def test_refuses_to_train_on_too_little_data():
    texts, labels = dataset(2)
    with pytest.raises(ValueError, match="at least 3"):
        L1Model.train(texts, labels)


def test_tampered_artifact_is_rejected(tmp_path):
    texts, labels = dataset(4)
    path = tmp_path / "v1.joblib"
    sha = ml.save_artifact(L1Model.train(texts, labels), path)
    assert ml.load_artifact(path, sha).predict("claim 1 policy holder")[0][0] in TEMPLATES
    path.write_bytes(path.read_bytes() + b"tampered")
    with pytest.raises(ml.IntegrityError):
        ml.load_artifact(path, sha)


def register(org, email):
    r = client.post("/api/v1/auth/register", json={"org_name": org, "email": email, "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def label_documents(headers, per_class, prefix):
    texts, labels = dataset(per_class)
    for i, (text, label) in enumerate(zip(texts, labels)):
        payload = f"{text} ref {prefix}{i}".encode()
        doc = client.post("/api/v1/documents", headers=headers, files={"file": (f"{prefix}{i}.txt", payload, "text/plain")}).json()
        assert client.post(f"/api/v1/documents/{doc['id']}/review", headers=headers, json={"label": label}).status_code == 200


def test_versions_need_approval_and_tenant_isolation_holds():
    acme = register("Acme", "ml-admin@acme.test")
    label_documents(acme, 4, "acme")
    first = client.post(f"{API}/model/train", headers=acme).json()
    assert first["version"] == 1 and first["metrics"]["accuracy"] >= 0.8
    assert client.get(f"{API}/model/versions", headers=acme).json()[0]["is_active"] is False  # trained, not approved
    assert client.post(f"{API}/model/versions/1/activate", headers=acme).json()["is_active"] is True
    assert client.post(f"{API}/model/train", headers=acme).json()["version"] == 2
    listed = client.get(f"{API}/model/versions", headers=acme).json()
    assert [(v["version"], v["is_active"]) for v in listed] == [(2, False), (1, True)]
    assert client.post(f"{API}/model/versions/2/activate", headers=acme).json()["is_active"] is True
    assert client.get(f"{API}/model/versions/1", headers=acme).json()["is_active"] is False
    globex = register("Globex", "ml-admin@globex.test")
    assert client.get(f"{API}/model/versions/1", headers=globex).status_code == 404
    parking = client.post(f"{API}/documents", headers=acme,
                          files={"file": ("parking.txt", b"Routine notice about the parking garage schedule for March.", "text/plain")}).json()
    assert parking["model_version"] == 2
