"""Add persistent patient onboarding sessions and idempotent turns."""

from alembic import op
import sqlalchemy as sa


revision = "0008_patient_onboarding_sessions"
down_revision = "0007_visit_intake_followups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "patient_onboarding_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="not_started"),
        sa.Column("stage", sa.String(40), nullable=False, server_default="opening"),
        sa.Column("draft_story", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("asked_topics", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("corrections", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("uncertainty", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("opening_message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_onboarding_patient_updated",
        "patient_onboarding_sessions",
        ["patient_id", "updated_at"],
    )
    op.create_index(
        "uq_onboarding_active_patient_visit",
        "patient_onboarding_sessions",
        ["patient_id", "visit_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('not_started', 'in_progress', 'ready_for_review')"),
        sqlite_where=sa.text("status IN ('not_started', 'in_progress', 'ready_for_review')"),
    )
    op.create_table(
        "patient_onboarding_turns",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("patient_onboarding_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("client_request_id", sa.String(100), nullable=False),
        sa.Column("patient_message", sa.Text(), nullable=False),
        sa.Column("assistant_message", sa.Text(), nullable=False),
        sa.Column("selected_topic", sa.String(80)),
        sa.Column("response_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("session_id", "client_request_id", name="uq_onboarding_turn_request"),
    )
    op.create_index(
        "ix_onboarding_turn_session_created",
        "patient_onboarding_turns",
        ["session_id", "created_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM patient_onboarding_sessions")).scalar_one():
        raise RuntimeError("Cannot downgrade while patient onboarding sessions exist")
    op.drop_index("ix_onboarding_turn_session_created", table_name="patient_onboarding_turns")
    op.drop_table("patient_onboarding_turns")
    op.drop_index("uq_onboarding_active_patient_visit", table_name="patient_onboarding_sessions")
    op.drop_index("ix_onboarding_patient_updated", table_name="patient_onboarding_sessions")
    op.drop_table("patient_onboarding_sessions")
