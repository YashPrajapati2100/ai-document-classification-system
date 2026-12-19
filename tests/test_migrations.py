from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.models import Base, engine


def test_models_and_migrations_agree():
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": False}), Base.metadata)
    assert diff == [], diff


def test_migrations_create_every_table():
    tables = set(inspect(engine).get_table_names())
    assert {"tenants", "users", "categories", "documents", "classifications", "feedback",
            "audit_log", "model_versions", "processing_jobs"} <= tables
