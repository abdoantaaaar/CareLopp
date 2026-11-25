"""Read-only structural verification for migration 0005."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import engine


PRESERVED_TABLES = (
    "users",
    "patient_profiles",
    "doctor_patient_links",
    "appointments",
    "visits",
    "medical_summaries",
    "clinical_notes",
    "care_plans",
    "medication_instructions",
    "follow_up_tasks",
    "documents",
    "visit_embeddings",
    "rag_indexing_jobs",
)

PATIENT_REFERENCES = (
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup-schema", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"careloop_backup_0005_\d{8}_\d{6}", args.backup_schema):
        raise SystemExit("Invalid backup schema name")

    with engine.connect() as connection:
        for table in PRESERVED_TABLES:
            current = connection.execute(sa.text(f'SELECT COUNT(*) FROM public."{table}"')).scalar_one()
            backup = connection.execute(sa.text(f'SELECT COUNT(*) FROM "{args.backup_schema}"."{table}"')).scalar_one()
            if current != backup:
                raise RuntimeError(f"Row count mismatch for {table}: current={current} backup={backup}")

        for table, column in PATIENT_REFERENCES:
            orphaned = connection.execute(sa.text(
                f'SELECT COUNT(*) FROM public."{table}" AS source '
                f'LEFT JOIN public.patient_records AS patient ON patient.id = source."{column}" '
                'WHERE patient.id IS NULL'
            )).scalar_one()
            if orphaned:
                raise RuntimeError(f"Orphaned patient references in {table}: {orphaned}")

        patient_records = connection.execute(sa.text("SELECT COUNT(*) FROM patient_records")).scalar_one()
        activated_records = connection.execute(sa.text(
            "SELECT COUNT(*) FROM patient_records WHERE portal_user_id IS NOT NULL"
        )).scalar_one()
        profiles = connection.execute(sa.text("SELECT COUNT(*) FROM patient_profiles")).scalar_one()
        if activated_records != profiles:
            raise RuntimeError("Activated patient record count does not match patient profiles")

    print("MIGRATION_0005_VERIFIED=True")
    print(f"PATIENT_RECORDS={patient_records}")
    print(f"ACTIVATED_RECORDS={activated_records}")
    print("PRESERVED_TABLE_COUNTS_MATCH=True")
    print("ORPHANED_PATIENT_REFERENCES=0")
    print("ROW_CONTENT_PRINTED=False")


if __name__ == "__main__":
    main()
