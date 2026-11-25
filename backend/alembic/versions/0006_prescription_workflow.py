"""Add receptionist, clinic isolation, prescriptions, and QR activation."""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision = "0006_prescription_workflow"
down_revision = "0005_patient_medical_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'RECEPTIONIST'")

    op.create_table(
        "clinics",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "clinic_staff_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("clinic_id", sa.Uuid(), sa.ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("clinic_id", "user_id", name="uq_clinic_staff_user"),
    )

    default_clinic_id = uuid4()
    clinics = sa.table("clinics", sa.column("id", sa.Uuid()), sa.column("name", sa.String()))
    op.bulk_insert(clinics, [{"id": default_clinic_id, "name": "CareLoop Clinic"}])

    memberships = sa.table(
        "clinic_staff_memberships",
        sa.column("id", sa.Uuid()),
        sa.column("clinic_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("is_active", sa.Boolean()),
    )
    doctor_ids = [row[0] for row in bind.execute(sa.text("SELECT id FROM users WHERE role = 'DOCTOR'"))]
    if doctor_ids:
        op.bulk_insert(memberships, [{"id": uuid4(), "clinic_id": default_clinic_id, "user_id": doctor_id, "is_active": True} for doctor_id in doctor_ids])

    op.add_column("patient_records", sa.Column("clinic_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_patient_records_clinic_id", "patient_records", "clinics", ["clinic_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_patient_records_clinic_id", "patient_records", ["clinic_id"])
    bind.execute(sa.text("UPDATE patient_records SET clinic_id = :clinic_id WHERE clinic_id IS NULL"), {"clinic_id": default_clinic_id})
    op.alter_column("patient_records", "clinic_id", nullable=False)

    op.create_table(
        "patient_activation_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("clinic_id", sa.Uuid(), sa.ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False),
        sa.Column("issued_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_activation_token_hash", "patient_activation_tokens", ["token_hash"])

    op.create_table(
        "prescriptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("clinic_id", sa.Uuid(), sa.ForeignKey("clinics.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_by_receptionist_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("ocr_status", sa.String(30), nullable=False, server_default="not_started"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_prescriptions_patient_created", "prescriptions", ["patient_id", "created_at"])
    op.create_table(
        "prescription_images",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("prescription_id", sa.Uuid(), sa.ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("side", sa.String(10), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer()),
        sa.Column("height", sa.Integer()),
        sa.Column("crop_metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("prescription_id", "side", name="uq_prescription_image_side"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM prescriptions")).scalar_one():
        raise RuntimeError("Cannot downgrade while prescription records exist")
    op.drop_table("prescription_images")
    op.drop_index("ix_prescriptions_patient_created", table_name="prescriptions")
    op.drop_table("prescriptions")
    op.drop_index("ix_activation_token_hash", table_name="patient_activation_tokens")
    op.drop_table("patient_activation_tokens")
    op.drop_index("ix_patient_records_clinic_id", table_name="patient_records")
    op.drop_constraint("fk_patient_records_clinic_id", "patient_records", type_="foreignkey")
    op.drop_column("patient_records", "clinic_id")
    op.drop_table("clinic_staff_memberships")
    op.drop_table("clinics")
    # PostgreSQL enum values are intentionally retained; removing one is not a
    # safe metadata-only operation and existing users may reference it.
