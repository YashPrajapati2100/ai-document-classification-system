"""Row-level security (PostgreSQL): a session sees and writes only its own tenant's documents, at the database level."""
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.main import app
from app.models import Document, SessionLocal
from app.tenancy import allow_all_tenants, apply_tenant

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="row-level security is a PostgreSQL feature; set TEST_DATABASE_URL")
client = TestClient(app)
API = "/api/v1"


def org_with_document(tag):
    r = client.post(f"{API}/auth/register", json={"org_name": f"RLS {tag}", "email": f"rls-{tag}-{uuid.uuid4().hex[:6]}@rls.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    doc = client.post(f"{API}/documents", headers=headers, files={"file": (f"{tag}.txt", f"Note {tag} {uuid.uuid4().hex}".encode(), "text/plain")}).json()
    return doc["id"], r.json()["access_token"]


def test_the_database_hides_other_tenants_documents_even_from_raw_queries():
    a_id, _ = org_with_document("alpha")
    b_id, _ = org_with_document("beta")
    with SessionLocal() as db:
        apply_tenant(db, tenant_of(db, a_id))
        visible = {d.id for d in db.scalars(select(Document)).all()}
        assert a_id in visible and b_id not in visible
    with SessionLocal() as db:  # no tenant at all: nothing is visible
        assert db.scalars(select(Document)).all() == []


def test_the_database_refuses_to_write_into_another_tenants_space():
    a_id, _ = org_with_document("gamma")
    b_id, _ = org_with_document("delta")
    with SessionLocal() as db:
        apply_tenant(db, tenant_of(db, a_id))
        # Another tenant's row isn't visible, so changing it matches nothing.
        db.execute(Document.__table__.update().where(Document.__table__.c.id == b_id).values(filename="stolen.txt"))
        db.commit()
    with SessionLocal() as db:
        allow_all_tenants(db)
        assert db.get(Document, b_id).filename != "stolen.txt"
    # Moving one of your own documents into another tenant fails the WITH CHECK rule.
    b_tenant = tenant_of_as_operator(b_id)
    with SessionLocal() as db:
        apply_tenant(db, tenant_of(db, a_id))
        with pytest.raises(DBAPIError):
            db.execute(Document.__table__.update().where(Document.__table__.c.id == a_id).values(tenant_id=b_tenant))
            db.commit()


def test_operator_views_are_explicit_and_not_the_default():
    a_id, _ = org_with_document("eps")
    with SessionLocal() as db:
        allow_all_tenants(db)
        assert a_id in {d.id for d in db.scalars(select(Document)).all()}


def tenant_of(db, doc_id):
    allow_all_tenants(db)  # look the tenant up as an operator, then apply it normally
    return db.scalar(select(Document.tenant_id).where(Document.id == doc_id))


def tenant_of_as_operator(doc_id):
    with SessionLocal() as db:
        allow_all_tenants(db)
        return db.scalar(select(Document.tenant_id).where(Document.id == doc_id))
