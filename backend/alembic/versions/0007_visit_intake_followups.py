"""Add clinic visit intake fields and operational follow-up schedules."""

from alembic import op
import sqlalchemy as sa


revision = "0007_visit_intake_followups"
down_revision = "0006_prescription_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("visits", sa.Column("clinic_id", sa.Uuid(), nullable=True))
    op.add_column("visits", sa.Column("specialty", sa.String(160)))
    op.add_column("visits", sa.Column("chief_complaint", sa.String(500)))
    op.add_column("visits", sa.Column("complaint_source", sa.String(40), nullable=False, server_default="patient_reported_reception"))
    op.add_column("visits", sa.Column("visit_date", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.add_column("visits", sa.Column("intake_status", sa.String(30), nullable=False, server_default="waiting"))
    op.create_foreign_key("fk_visits_clinic_id", "visits", "clinics", ["clinic_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_visits_clinic_id", "visits", ["clinic_id"])

    bind = op.get_bind()
    bind.execute(sa.text(
        "UPDATE visits SET clinic_id = patient_records.clinic_id "
        "FROM patient_records WHERE visits.patient_id = patient_records.id AND visits.clinic_id IS NULL"
    ))
    missing = bind.execute(sa.text("SELECT COUNT(*) FROM visits WHERE clinic_id IS NULL")).scalar_one()
    if missing:
        raise RuntimeError("Cannot assign every existing visit to a clinic")
    op.alter_column("visits", "clinic_id", nullable=False)
    op.create_index("ix_visits_clinic_doctor_date", "visits", ["clinic_id", "doctor_id", "visit_date"])
    op.create_index("ix_visits_patient_date", "visits", ["patient_id", "visit_date"])

    op.add_column("prescriptions", sa.Column("visit_id", sa.Uuid()))
    op.create_foreign_key("fk_prescriptions_visit_id", "prescriptions", "visits", ["visit_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_prescriptions_visit_id", "prescriptions", ["visit_id"])

    op.create_table(
        "follow_up_schedules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("clinic_id", sa.Uuid(), sa.ForeignKey("clinics.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="scheduled"),
        sa.Column("note", sa.String(500)),
        sa.Column("created_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("checked_in_visit_id", sa.Uuid(), sa.ForeignKey("visits.id", ondelete="SET NULL"), unique=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("visit_id", name="uq_follow_up_schedule_visit"),
    )
    op.create_index("ix_follow_up_clinic_due", "follow_up_schedules", ["clinic_id", "scheduled_for"])
    op.create_index("ix_follow_up_doctor_due", "follow_up_schedules", ["doctor_id", "scheduled_for"])


def downgrade() -> None:
    op.drop_index("ix_follow_up_doctor_due", table_name="follow_up_schedules")
    op.drop_index("ix_follow_up_clinic_due", table_name="follow_up_schedules")
    op.drop_table("follow_up_schedules")
    op.drop_index("ix_prescriptions_visit_id", table_name="prescriptions")
    op.drop_constraint("fk_prescriptions_visit_id", "prescriptions", type_="foreignkey")
    op.drop_column("prescriptions", "visit_id")
    op.drop_index("ix_visits_patient_date", table_name="visits")
    op.drop_index("ix_visits_clinic_doctor_date", table_name="visits")
    op.drop_index("ix_visits_clinic_id", table_name="visits")
    op.drop_constraint("fk_visits_clinic_id", "visits", type_="foreignkey")
    for column in ("intake_status", "visit_date", "complaint_source", "chief_complaint", "specialty", "clinic_id"):
        op.drop_column("visits", column)
