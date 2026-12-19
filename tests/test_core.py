import email.message
import io

import docx
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ml import DEFAULT_CATEGORIES, L1Model, L2Result, LLMProvider, Unsupported, classify, extract_text, sniff

client = TestClient(app)
INVOICE = b"Invoice number 1042. Amount due 500 USD. Due date 30 November 2026. Bill to: Acme."


def cats():
    return [dict(c) for c in DEFAULT_CATEGORIES]


def test_extraction_formats():
    assert "Acme" in extract_text(sniff(b"bill to Acme", "a.txt"), b"bill to Acme")
    assert "Acme Ltd" in extract_text("csv", b"name,vendor\nAcme,Acme Ltd")
    assert "1042" in extract_text("json", b'{"invoice": 1042}')
    msg = email.message.EmailMessage()
    msg["Subject"], msg["From"] = "Invoice 1042", "billing@acme.test"
    msg.set_content("Please pay the amount due.")
    assert "Invoice 1042" in extract_text("eml", msg.as_bytes())
    buf = io.BytesIO()
    word = docx.Document()
    word.add_paragraph("Services agreement between Acme and Globex.")
    word.save(buf)
    assert sniff(buf.getvalue(), "contract.docx") == "docx"
    assert "Globex" in extract_text("docx", buf.getvalue())
    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), "Invoice number 1042. Amount due 500 USD. Due date 30 November 2026.")
    data = pdf.tobytes()
    assert sniff(data, "invoice.pdf") == "pdf"
    assert "Amount due" in extract_text("pdf", data)
    blank = fitz.open()
    blank.new_page()
    with pytest.raises(Unsupported, match="No readable text"):
        extract_text("pdf", blank.tobytes())


def test_l0_routes_clear_invoice_automatically():
    final, _ = classify(INVOICE.decode(), "scan.txt", cats())
    assert (final.label, final.method, final.route) == ("Invoice", "L0", "auto")


def test_l1_learns_from_reviewed_examples():
    texts = [f"Invoice {i} amount due {100 + i} USD subtotal vat" for i in range(3)]
    texts += [f"Agreement between parties under governing law clause {i}" for i in range(3)]
    model = L1Model.train(texts, ["Invoice"] * 3 + ["Contract"] * 3)
    assert model.predict("Invoice 9 amount due subtotal")[0][0] == "Invoice"


class FakeLLM(LLMProvider):
    def __init__(self, result):
        self.result = result

    def classify(self, text, categories):
        return self.result


def test_l2_evidence_must_appear_in_the_document():
    memo = "Memorandum of understanding between Acme and Globex about delivery schedules."
    good = L2Result(label="Contract", confidence=0.95, evidence="about delivery schedules")
    final, _ = classify(memo, "memo.txt", cats(), None, FakeLLM(good))
    assert (final.method, final.route) == ("L2", "auto")
    unverified = L2Result(label="Contract", confidence=0.95, evidence="this sentence is nowhere in the document")
    final, _ = classify(memo, "memo.txt", cats(), None, FakeLLM(unverified))
    assert (final.confidence, final.route) == (0.5, "review")


def register(org, email_address):
    r = client.post("/api/v1/auth/register", json={"org_name": org, "email": email_address, "password": "correct-horse-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def upload(headers, name, data):
    return client.post("/api/v1/documents", headers=headers, files={"file": (name, data, "text/plain")})


def test_api_flow_dedupe_isolation_and_roles():
    admin = register("Acme Ltd", "admin@acme.test")
    doc = upload(admin, "invoice.txt", INVOICE).json()
    assert (doc["status"], doc["label"], doc["duplicate"]) == ("auto", "Invoice", False)
    assert upload(admin, "copy.txt", INVOICE).json()["duplicate"] is True

    globex = register("Globex", "admin@globex.test")
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=globex).status_code == 404
    assert client.get("/api/v1/documents", headers=globex).json() == []

    r = client.post("/api/v1/users", headers=admin, json={"email": "rev@acme.test", "password": "reviewer-pass-1", "role": "reviewer"})
    assert r.status_code == 200, r.text
    token = client.post("/api/v1/auth/login", json={"email": "rev@acme.test", "password": "reviewer-pass-1"}).json()["access_token"]
    reviewer = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/categories", headers=reviewer, json={"name": "Receipt"}).status_code == 403

    memo = upload(admin, "memo.txt", b"Memorandum of understanding about delivery schedules and staffing.").json()
    assert memo["status"] == "unknown"
    r = client.post(f"/api/v1/documents/{memo['id']}/review", headers=reviewer, json={"label": "Other", "comment": "no category fits"})
    assert r.status_code == 200 and r.json()["status"] == "reviewed"
    assert client.post("/api/v1/model/train", headers=admin).status_code == 409
