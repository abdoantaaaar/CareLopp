"""Read-only verification for migration 0006 without printing record content."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.session import engine


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup-schema", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"careloop_backup_0006_\d{8}_\d{6}", args.backup_schema):
        raise SystemExit("Invalid backup schema name")
    with engine.connect() as connection:
        backup_tables = [name for name in sa.inspect(connection).get_table_names(schema=args.backup_schema) if not name.startswith("_backup")]
        for table in backup_tables:
            current = connection.execute(sa.text(f'SELECT COUNT(*) FROM public."{table}"')).scalar_one()
            backup = connection.execute(sa.text(f'SELECT COUNT(*) FROM "{args.backup_schema}"."{table}"')).scalar_one()
            if current != backup:
                raise RuntimeError(f"Row count mismatch for preserved table {table}")
        required = {"clinics", "clinic_staff_memberships", "patient_activation_tokens", "prescriptions", "prescription_images"}
        current_tables = set(sa.inspect(connection).get_table_names(schema="public"))
        if not required.issubset(current_tables):
            raise RuntimeError("One or more prescription workflow tables are missing")
        unassigned_patients = connection.execute(sa.text("SELECT COUNT(*) FROM patient_records WHERE clinic_id IS NULL")).scalar_one()
        doctors_without_clinic = connection.execute(sa.text("SELECT COUNT(*) FROM users u WHERE u.role = 'DOCTOR' AND NOT EXISTS (SELECT 1 FROM clinic_staff_memberships m WHERE m.user_id = u.id AND m.is_active)" )).scalar_one()
        if unassigned_patients or doctors_without_clinic:
            raise RuntimeError("Clinic backfill verification failed")
        clinic_count = connection.execute(sa.text("SELECT COUNT(*) FROM clinics")).scalar_one()
        membership_count = connection.execute(sa.text("SELECT COUNT(*) FROM clinic_staff_memberships")).scalar_one()
    print("MIGRATION_0006_VERIFIED=True")
    print("PRESERVED_TABLE_COUNTS_MATCH=True")
    print(f"CLINICS={clinic_count}")
    print(f"STAFF_MEMBERSHIPS={membership_count}")
    print("UNASSIGNED_PATIENTS=0")
    print("DOCTORS_WITHOUT_CLINIC=0")
    print("ROW_CONTENT_PRINTED=False")


if __name__ == "__main__":
    main()
