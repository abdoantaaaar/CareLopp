"""Patient follow-up opportunities, report lineage, demo clock, and report RAG.

Revision ID: 0010_patient_followup_rag
Revises: 0009_patient_reports
"""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR


revision = "0010_patient_followup_rag"
down_revision = "0009_patient_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "patient_follow_up_opportunities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_report_id", sa.Uuid(), sa.ForeignKey("patient_reported_visit_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(30), server_default="scheduled", nullable=False),
        sa.Column("postponed_until", sa.DateTime(timezone=True)),
        sa.Column("active_session_id", sa.Uuid()),
        sa.Column("completed_report_id", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("source_report_id", "interval_days", name="uq_patient_followup_report_interval"),
    )
    op.create_index("ix_patient_followup_patient_due", "patient_follow_up_opportunities", ["patient_id", "due_at", "status"])
    op.create_table(
        "demo_clock_states",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), unique=True, nullable=False),
        sa.Column("offset_days", sa.Integer(), server_default="0", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.add_column("patient_onboarding_sessions", sa.Column("conversation_type", sa.String(30), server_default="initial", nullable=False))
    op.add_column("patient_onboarding_sessions", sa.Column("follow_up_opportunity_id", sa.Uuid(), nullable=True))
    op.add_column("patient_onboarding_sessions", sa.Column("prior_report_id", sa.Uuid(), nullable=True))
    op.add_column("patient_reported_visit_reports", sa.Column("report_type", sa.String(30), server_default="initial", nullable=False))
    op.add_column("patient_reported_visit_reports", sa.Column("sequence_number", sa.Integer(), server_default="0", nullable=False))
    op.add_column("patient_reported_visit_reports", sa.Column("parent_report_id", sa.Uuid(), nullable=True))
    op.add_column("patient_reported_visit_reports", sa.Column("follow_up_opportunity_id", sa.Uuid(), nullable=True))
    op.add_column("patient_reported_visit_reports", sa.Column("version", sa.Integer(), server_default="1", nullable=False))

    op.create_table(
        "patient_report_embeddings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("patient_reported_visit_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("embedding_model", sa.String(255), nullable=False),
        sa.Column("embedding", VECTOR(2048), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("report_id", "embedding_model", name="uq_patient_report_embedding_model"),
    )
    op.create_index("ix_patient_report_embeddings_patient_active", "patient_report_embeddings", ["patient_id", "embedding_model", "is_active"])
    op.create_table(
        "patient_report_indexing_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("patient_reported_visit_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("embedding_model", sa.String(255), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_message", sa.String(255)),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("report_id", "embedding_model", "source_version", "content_sha256", name="uq_patient_report_rag_job_source"),
    )
    op.create_index("ix_patient_report_rag_jobs_status_available", "patient_report_indexing_jobs", ["status", "available_at"])


def downgrade() -> None:
    op.drop_table("patient_report_indexing_jobs")
    op.drop_table("patient_report_embeddings")
    for column in ("version", "follow_up_opportunity_id", "parent_report_id", "sequence_number", "report_type"):
        op.drop_column("patient_reported_visit_reports", column)
    for column in ("prior_report_id", "follow_up_opportunity_id", "conversation_type"):
        op.drop_column("patient_onboarding_sessions", column)
    op.drop_table("demo_clock_states")
    op.drop_table("patient_follow_up_opportunities")
