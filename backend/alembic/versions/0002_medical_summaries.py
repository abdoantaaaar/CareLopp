"""Add synthetic-gated medical summary drafts."""

from alembic import op
import sqlalchemy as sa


revision = "0002_medical_summaries"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "is_synthetic" not in {column["name"] for column in inspector.get_columns("visits")}:
        op.add_column("visits", sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "medical_summaries" not in set(inspector.get_table_names()):
        op.create_table(
            "medical_summaries",
            sa.Column("visit_id", sa.Uuid(), nullable=False),
            sa.Column("doctor_id", sa.Uuid(), nullable=False),
            sa.Column("patient_id", sa.Uuid(), nullable=False),
            sa.Column("transcript", sa.Text(), nullable=False),
            sa.Column("summary_json", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"),
            sa.Column("model", sa.String(length=160), nullable=False),
            sa.Column("error_message", sa.String(length=255), nullable=True),
            sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("approved_by", sa.Uuid(), nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["visit_id"], ["visits.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["doctor_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["patient_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("visit_id"),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "medical_summaries" in set(inspector.get_table_names()):
        op.drop_table("medical_summaries")
    if "is_synthetic" in {column["name"] for column in inspector.get_columns("visits")}:
        op.drop_column("visits", "is_synthetic")
