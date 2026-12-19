"""row-level security on documents (PostgreSQL), and the parent of a document created by splitting a bundle

Revision ID: h8c9d0e1f2a3
Revises: g7b8c9d0e1f2
"""
import sqlalchemy as sa
from alembic import op

revision = "h8c9d0e1f2a3"
down_revision = "g7b8c9d0e1f2"
branch_labels = None
depends_on = None

POLICY_TEST = ("tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::int "
               "OR current_setting('app.bypass_rls', true) = 'on'")


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("parent_document_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_documents_parent", "documents", ["parent_document_id"], ["id"])
        batch.create_index("ix_documents_parent_document_id", ["parent_document_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE documents ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE documents FORCE ROW LEVEL SECURITY")  # the table owner is subject to it too
        op.execute(f"CREATE POLICY tenant_isolation ON documents USING ({POLICY_TEST}) WITH CHECK ({POLICY_TEST})")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation ON documents")
        op.execute("ALTER TABLE documents NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE documents DISABLE ROW LEVEL SECURITY")
    with op.batch_alter_table("documents") as batch:
        batch.drop_index("ix_documents_parent_document_id")
        batch.drop_constraint("fk_documents_parent", type_="foreignkey")
        batch.drop_column("parent_document_id")
