"""Add durable RAG indexing and pgvector storage."""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR


revision = "0004_rag_pgvector"
down_revision = "0003_structured_care_plan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "visit_embeddings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("embedding_model", sa.String(255), nullable=False),
        sa.Column("embedding", VECTOR(2048), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("visit_id", "embedding_model", name="uq_visit_embedding_model"),
    )
    op.create_index(
        "ix_visit_embeddings_patient_model_active",
        "visit_embeddings",
        ["patient_id", "embedding_model", "is_active"],
    )
    op.create_table(
        "rag_indexing_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("embedding_model", sa.String(255), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.String(255), nullable=True),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "visit_id", "embedding_model", "source_version", "content_sha256", name="uq_rag_job_source"
        ),
    )
    op.create_index("ix_rag_jobs_status_available", "rag_indexing_jobs", ["status", "available_at"])


def downgrade() -> None:
    op.drop_index("ix_rag_jobs_status_available", table_name="rag_indexing_jobs")
    op.drop_table("rag_indexing_jobs")
    op.drop_index("ix_visit_embeddings_patient_model_active", table_name="visit_embeddings")
    op.drop_table("visit_embeddings")
    # The vector extension may be shared by other database objects, so it is intentionally retained.
