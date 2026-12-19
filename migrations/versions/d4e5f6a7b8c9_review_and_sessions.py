"""review decisions on feedback, and session versions on users

Revision ID: d4e5f6a7b8c9
Revises: c7a1e2f9d001
"""
import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c7a1e2f9d001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("feedback", sa.Column("decision", sa.String(length=16), nullable=False, server_default=""))
    op.add_column("feedback", sa.Column("previous_label", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("feedback", sa.Column("reason", sa.Text(), nullable=False, server_default=""))
    op.add_column("users", sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("session_version")
    with op.batch_alter_table("feedback") as batch:
        batch.drop_column("reason")
        batch.drop_column("previous_label")
        batch.drop_column("decision")
