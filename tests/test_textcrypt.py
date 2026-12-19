"""Extracted text is encrypted in the database, readable through the API, and older plain rows still read."""
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import update

from app.main import app
from app.models import Document, SessionLocal
from app.tenancy import allow_all_tenants
from app.textcrypt import PREFIX, open_text, seal_text

client = TestClient(app)
API = "/api/v1"


def headers_for(tag):
    r = client.post(f"{API}/auth/register", json={"org_name": f"Crypt {tag}", "email": f"c-{tag}-{uuid.uuid4().hex[:6]}@crypt.test", "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_the_stored_text_is_not_plain_and_the_api_still_shows_it():
    h = headers_for("enc")
    marker = f"walnut{uuid.uuid4().hex[:8]}"
    doc = client.post(f"{API}/documents", headers=h, files={"file": ("n.txt", f"Quarterly note {marker} about the car park.".encode(), "text/plain")}).json()
    with SessionLocal() as db:
        allow_all_tenants(db)
        stored = db.get(Document, doc["id"]).text
    assert stored.startswith(PREFIX) and marker not in stored
    assert marker in client.get(f"{API}/documents/{doc['id']}", headers=h).json()["excerpt"]


def test_text_sealed_for_one_document_does_not_open_as_another():
    sealed = seal_text(7, 100, "secret clause")
    assert open_text(7, 100, sealed) == "secret clause"
    import pytest
    from app.storage import StorageError
    with pytest.raises(StorageError):
        open_text(7, 101, sealed)


def test_plain_text_stored_before_the_change_still_reads():
    h = headers_for("legacy")
    doc = client.post(f"{API}/documents", headers=h, files={"file": ("old.txt", b"Old plain note about the loading bay.", "text/plain")}).json()
    with SessionLocal() as db:
        allow_all_tenants(db)
        db.execute(update(Document).where(Document.id == doc["id"]).values(text="Old plain note about the loading bay."))
        db.commit()
    assert "loading bay" in client.get(f"{API}/documents/{doc['id']}", headers=h).json()["excerpt"]
