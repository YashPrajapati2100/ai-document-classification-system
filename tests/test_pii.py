"""Personal-data masking: each pattern, its checksum, what must stay visible, and the API behaviour."""
import uuid

from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.pii import mask

client = TestClient(app)
API = "/api/v1"


def test_email_phone_ssn_are_masked():
    masked, counts = mask("Contact jane.doe@example.org or +44 20 7946 0958, SSN 123-45-6789.")
    assert "jane.doe" not in masked and "7946" not in masked and "123-45-6789" not in masked
    assert counts == {"EMAIL": 1, "PHONE": 1, "SSN": 1}


def test_card_numbers_are_masked_only_when_the_luhn_check_passes():
    masked, counts = mask("Paid with 4111 1111 1111 1111. Reference 4111 1111 1111 1112.")
    assert "4111 1111 1111 1111" not in masked and "[CARD]" in masked
    assert "4111 1111 1111 1112" in masked  # fails the Luhn check, so it isn't a card number
    assert counts == {"CARD": 1}


def test_iban_is_masked_only_when_the_checksum_passes():
    masked, counts = mask("Pay to GB82 WEST 1234 5698 7654 32 or to GB00 WEST 1234 5698 7654 32.")
    assert masked.count("[IBAN]") == 1 and "GB00 WEST" in masked
    assert counts == {"IBAN": 1}


def test_amounts_dates_and_invoice_numbers_stay_visible():
    text = "INVOICE 2026-0142. Amount due: 1,250.00 USD. Due date: 30 November 2026. Account 00123456."
    masked, counts = mask(text)
    assert masked == text and counts == {}


def test_masking_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(config, "PII_MASKING", False)
    assert mask("mail a@b.co")[0] == "mail a@b.co"


def test_api_shows_masked_excerpt_and_evidence_while_classifying_the_original():
    suffix = uuid.uuid4().hex[:6]
    r = client.post(f"{API}/auth/register", json={"org_name": "Privacy Co", "email": f"admin-{suffix}@privacy.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    customer = f"customer-{suffix}@privacy.test"
    content = f"Invoice 55 amount due and subtotal vat. Bill to {customer}, call +44 20 7946 0958.".encode()
    doc = client.post(f"{API}/documents", headers=headers, files={"file": ("pii.txt", content, "text/plain")}).json()
    assert doc["label"] == "Invoice"  # classified from the original text
    assert customer not in doc["excerpt"] and "[EMAIL]" in doc["excerpt"] and "[PHONE]" in doc["excerpt"]


def test_metrics_need_the_configured_token_and_are_off_without_one(monkeypatch):
    monkeypatch.setattr(config, "METRICS_TOKEN", "")
    assert client.get("/metrics").status_code == 404
    monkeypatch.setattr(config, "METRICS_TOKEN", "scrape-secret-123")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = client.get("/metrics", headers={"Authorization": "Bearer scrape-secret-123"})
    assert r.status_code == 200 and "documents_total" in r.text and "oldest_queued_job_age_seconds" in r.text
