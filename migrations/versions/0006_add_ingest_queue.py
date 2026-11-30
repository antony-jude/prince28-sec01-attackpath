"""add ingest jobs and items

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("ingest_jobs", sa.Column("id", sa.String(32), primary_key=True), sa.Column("requested", sa.Integer(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_table("ingest_items", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("job_id", sa.String(32), sa.ForeignKey("ingest_jobs.id", ondelete="CASCADE"), nullable=False), sa.Column("record", postgresql.JSONB(), nullable=False), sa.Column("status", sa.String(10), server_default="queued"), sa.Column("attempts", sa.Integer(), server_default="0"), sa.Column("error", sa.Text(), server_default=""), sa.Column("pages", sa.Integer(), server_default="0"), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()))
    op.create_index("ix_ingest_items_job_id", "ingest_items", ["job_id"])
    op.create_index("ix_ingest_items_status", "ingest_items", ["status"])


def downgrade():
    op.drop_index("ix_ingest_items_status", table_name="ingest_items")
    op.drop_index("ix_ingest_items_job_id", table_name="ingest_items")
    op.drop_table("ingest_items")
    op.drop_table("ingest_jobs")
