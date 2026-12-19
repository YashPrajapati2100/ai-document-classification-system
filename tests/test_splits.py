"""Suggested splits for multi-document PDFs: a suggestion is recorded, reviewed by a person, and never applied on its own."""
import uuid

import fitz
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
API = "/api/v1"
INVOICE = "Invoice 1 amount due and subtotal vat for supplier"
CONTRACT = "Services agreement governing law and the parties agree"


def bundle_pdf(pages):
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((60, 80), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def test_a_bundle_gets_a_suggested_split_and_nothing_is_split_automatically():
    r = client.post(f"{API}/auth/register", json={"org_name": "Bundle Co", "email": f"b-{uuid.uuid4().hex[:6]}@bundles.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    pdf = bundle_pdf([INVOICE, INVOICE, CONTRACT, CONTRACT])
    doc = client.post(f"{API}/documents", headers=headers, files={"file": (f"bundle-{uuid.uuid4().hex[:6]}.pdf", pdf, "application/pdf")}).json()
    proposal = client.get(f"{API}/documents/{doc['id']}/split-proposal", headers=headers).json()["suggested"]
    assert [s["pages"] for s in proposal] == [[1, 2], [3, 4]]
    assert [s["label"] for s in proposal] == ["Invoice", "Contract"]
    documents = client.get(f"{API}/documents", headers=headers).json()
    assert len(documents) == 1  # the original is kept; no pages were split off


def test_a_single_type_pdf_has_no_suggestion():
    r = client.post(f"{API}/auth/register", json={"org_name": "Single Co", "email": f"s-{uuid.uuid4().hex[:6]}@bundles.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    pdf = bundle_pdf([INVOICE, INVOICE])
    doc = client.post(f"{API}/documents", headers=headers, files={"file": ("single.pdf", pdf, "application/pdf")}).json()
    assert client.get(f"{API}/documents/{doc['id']}/split-proposal", headers=headers).json()["suggested"] is None


def test_applying_a_suggested_split_creates_linked_parts_and_keeps_the_original():
    r = client.post(f"{API}/auth/register", json={"org_name": "Apply Co", "email": f"ap-{uuid.uuid4().hex[:6]}@bundles.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    pdf = bundle_pdf([INVOICE, INVOICE, CONTRACT, CONTRACT])
    doc = client.post(f"{API}/documents", headers=headers, files={"file": ("apply-bundle.pdf", pdf, "application/pdf")}).json()
    applied = client.post(f"{API}/documents/{doc['id']}/split/apply", headers=headers).json()
    assert applied["parent_id"] == doc["id"] and len(applied["parts"]) == 2
    parts = [client.get(f"{API}/documents/{pid}", headers=headers).json() for pid in applied["parts"]]
    assert [p["label"] for p in parts] == ["Invoice", "Contract"]
    assert client.get(f"{API}/documents/{doc['id']}/split-proposal", headers=headers).json()["suggested"] is None
    assert client.post(f"{API}/documents/{applied['parts'][0]}/split/apply", headers=headers).status_code == 409
    assert client.get(f"{API}/documents/{doc['id']}", headers=headers).json()["filename"] == "apply-bundle.pdf"
