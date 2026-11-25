"""Decouple the patient medical record from the portal user account."""

from alembic import op
import sqlalchemy as sa


revision = "0005_patient_medical_identity"
down_revision = "0004_rag_pgvector"
branch_labels = None
depends_on = None


PATIENT_REFERENCE_COLUMNS = (
    ("doctor_patient_links", "patient_id"),
    ("appointments", "patient_id"),
    ("visits", "patient_id"),
    ("medical_summaries", "patient_id"),
    ("care_plans", "patient_id"),
    ("follow_up_tasks", "patient_id"),
    ("documents", "owner_patient_id"),
    ("visit_embeddings", "patient_id"),
    ("rag_indexing_jobs", "patient_id"),
)


def _replace_reference(table_name: str, column_name: str, old_table: str, new_table: str) -> None:
    inspector = sa.inspect(op.get_bind())
    for foreign_key in inspector.get_foreign_keys(table_name):
        if foreign_key["constrained_columns"] == [column_name] and foreign_key["referred_table"] == old_table:
            op.drop_constraint(foreign_key["name"], table_name, type_="foreignkey")
    op.create_foreign_key(
        f"fk_{table_name}_{column_name}_{new_table}",
        table_name,
        new_table,
        [column_name],
        ["id"],
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "patient_records",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("phone", sa.String(40), nullable=True),
        sa.Column("date_of_birth", sa.DateTime(timezone=True), nullable=True),
        sa.Column("portal_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True),
        sa.Column("created_by_doctor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_patient_records_phone", "patient_records", ["phone"])
    op.create_index("ix_patient_records_name", "patient_records", ["full_name"])

    # Reuse each existing patient account UUID as the medical-record UUID. All
    # historical clinical foreign-key values therefore remain unchanged.
    op.execute(sa.text("""
        INSERT INTO patient_records (
            id, full_name, phone, date_of_birth, portal_user_id,
            created_by_doctor_id, created_at, updated_at
        )
        SELECT
            users.id,
            users.display_name,
            profiles.phone,
            profiles.date_of_birth,
            users.id,
            (
                SELECT links.doctor_id
                FROM doctor_patient_links AS links
                WHERE links.patient_id = users.id
                ORDER BY links.created_at ASC
                LIMIT 1
            ),
            users.created_at,
            CURRENT_TIMESTAMP
        FROM users
        JOIN patient_profiles AS profiles ON profiles.user_id = users.id
    """))

    for table_name, column_name in PATIENT_REFERENCE_COLUMNS:
        _replace_reference(table_name, column_name, "users", "patient_records")

    op.add_column("patient_invitations", sa.Column("patient_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_patient_invitations_patient_id_patient_records",
        "patient_invitations",
        "patient_records",
        ["patient_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.add_column("visits", sa.Column("recording_consent", sa.Boolean(), nullable=True))
    op.add_column("visits", sa.Column("recording_consent_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    unlinked_count = bind.execute(
        sa.text("SELECT COUNT(*) FROM patient_records WHERE portal_user_id IS NULL")
    ).scalar_one()
    if unlinked_count:
        raise RuntimeError("Cannot downgrade while account-independent patient records exist")

    op.drop_column("visits", "recording_consent_at")
    op.drop_column("visits", "recording_consent")
    op.drop_constraint(
        "fk_patient_invitations_patient_id_patient_records",
        "patient_invitations",
        type_="foreignkey",
    )
    op.drop_column("patient_invitations", "patient_id")

    for table_name, column_name in PATIENT_REFERENCE_COLUMNS:
        _replace_reference(table_name, column_name, "patient_records", "users")

    op.drop_index("ix_patient_records_name", table_name="patient_records")
    op.drop_index("ix_patient_records_phone", table_name="patient_records")
    op.drop_table("patient_records")
