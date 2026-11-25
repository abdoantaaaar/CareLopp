"""Add confirmed patient-reported visit reports.

Revision ID: 0009_patient_reports
Revises: 0008_patient_onboarding_sessions
"""

from alembic import op
import sqlalchemy as sa


revision = "0009_patient_reports"
down_revision = "0008_patient_onboarding_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "patient_reported_visit_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("patient_onboarding_sessions.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "patient_id",
            sa.Uuid(),
            sa.ForeignKey("patient_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "visit_id",
            sa.Uuid(),
            sa.ForeignKey("visits.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("report_json", sa.JSON(), nullable=False),
        sa.Column("correction_audit", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("source", sa.String(40), nullable=False, server_default="patient_reported"),
        sa.Column("clinical_verification", sa.String(40), nullable=False, server_default="unverified"),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_patient_reported_report_patient_confirmed",
        "patient_reported_visit_reports",
        ["patient_id", "confirmed_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM patient_reported_visit_reports")).scalar_one():
        raise RuntimeError("Cannot downgrade while confirmed patient-reported reports exist")
    op.drop_index(
        "ix_patient_reported_report_patient_confirmed",
        table_name="patient_reported_visit_reports",
    )
    op.drop_table("patient_reported_visit_reports")
