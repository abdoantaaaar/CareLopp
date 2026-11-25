"""Add structured prescriptions, medical tasks, and follow-up fields."""

from alembic import op
import sqlalchemy as sa


revision = "0003_structured_care_plan"
down_revision = "0002_medical_summaries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("care_plans", sa.Column("follow_up_interval_text", sa.String(length=255), nullable=True))
    op.add_column("care_plans", sa.Column("follow_up_instructions", sa.Text(), nullable=True))
    op.add_column("care_plans", sa.Column("follow_up_status", sa.String(length=30), nullable=False, server_default="recommended"))
    op.add_column("care_plans", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("care_plans", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))

    op.add_column("medication_instructions", sa.Column("strength_text", sa.String(length=255), nullable=True))
    op.add_column("medication_instructions", sa.Column("dose_unit", sa.String(length=80), nullable=True))
    op.add_column("medication_instructions", sa.Column("quantity_text", sa.String(length=255), nullable=True))
    op.add_column("medication_instructions", sa.Column("administration_instructions", sa.Text(), nullable=True))
    op.add_column("medication_instructions", sa.Column("start_date", sa.DateTime(timezone=True), nullable=True))
    op.add_column("medication_instructions", sa.Column("end_date", sa.DateTime(timezone=True), nullable=True))
    op.add_column("medication_instructions", sa.Column("source_text", sa.Text(), nullable=True))
    op.add_column("medication_instructions", sa.Column("confirmed_by_doctor", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("medication_instructions", sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"))
    op.add_column("medication_instructions", sa.Column("approved_by", sa.Uuid(), nullable=True))
    op.add_column("medication_instructions", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("medication_instructions", sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.add_column("medication_instructions", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_foreign_key("fk_medication_instructions_approved_by", "medication_instructions", "users", ["approved_by"], ["id"])
    op.execute(sa.text("""
        UPDATE medication_instructions AS medication
        SET confirmed_by_doctor = TRUE,
            status = CASE WHEN plan.status = 'approved' THEN 'approved' ELSE 'draft' END,
            approved_by = plan.approved_by,
            approved_at = plan.approved_at
        FROM care_plans AS plan
        WHERE medication.care_plan_id = plan.id
    """))

    op.add_column("follow_up_tasks", sa.Column("title", sa.String(length=255), nullable=False, server_default=""))
    op.add_column("follow_up_tasks", sa.Column("category", sa.String(length=60), nullable=False, server_default="follow_up_action"))
    op.add_column("follow_up_tasks", sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.add_column("follow_up_tasks", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.execute(sa.text("UPDATE follow_up_tasks SET title = description, category = task_type WHERE title = ''"))


def downgrade() -> None:
    for column in ("updated_at", "created_at", "category", "title"):
        op.drop_column("follow_up_tasks", column)

    op.drop_constraint("fk_medication_instructions_approved_by", "medication_instructions", type_="foreignkey")
    for column in (
        "updated_at",
        "created_at",
        "approved_at",
        "approved_by",
        "status",
        "confirmed_by_doctor",
        "source_text",
        "end_date",
        "start_date",
        "administration_instructions",
        "quantity_text",
        "dose_unit",
        "strength_text",
    ):
        op.drop_column("medication_instructions", column)

    for column in ("updated_at", "version", "follow_up_status", "follow_up_instructions", "follow_up_interval_text"):
        op.drop_column("care_plans", column)
