"""dispatch tracking for processing jobs

Revision ID: c7a1e2f9d001
Revises: b3005d666447
"""
import sqlalchemy as sa
from alembic import op

revision = "c7a1e2f9d001"
down_revision = "b3005d666447"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("processing_jobs", sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("processing_jobs", sa.Column("dispatch_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("processing_jobs", sa.Column("last_dispatch_error", sa.String(length=200), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("processing_jobs") as batch:
        batch.drop_column("last_dispatch_error")
        batch.drop_column("dispatch_attempts")
        batch.drop_column("dispatched_at")
