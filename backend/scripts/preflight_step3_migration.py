"""Read-only pre/post-flight checks for the additive Step 3 migration."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.base import Base
from app.db.session import SessionLocal
from scripts.task10_live_rag import database_fingerprint
from app.core.config import get_settings


PARENT_TABLES = {
    "patient_records",
    "visits",
    "patient_onboarding_sessions",
    "patient_reported_visit_reports",
}
STEP3_TABLES = {
    "patient_follow_up_opportunities",
    "demo_clock_states",
    "patient_report_embeddings",
    "patient_report_indexing_jobs",
}
STEP3_COLUMNS = {
    "patient_onboarding_sessions": {
        "conversation_type",
        "follow_up_opportunity_id",
        "prior_report_id",
    },
    "patient_reported_visit_reports": {
        "report_type",
        "sequence_number",
        "parent_report_id",
        "follow_up_opportunity_id",
        "version",
    },
}
PRESERVATION_TABLES = (
    "users",
    "patient_records",
    "doctor_patient_links",
    "visits",
    "documents",
    "clinical_notes",
    "care_plans",
    "medication_instructions",
    "follow_up_tasks",
    "patient_onboarding_sessions",
    "patient_reported_visit_reports",
    "patient_follow_up_opportunities",
    "demo_clock_states",
    "patient_report_embeddings",
    "patient_report_indexing_jobs",
)


def main() -> None:
    settings = get_settings()
    with SessionLocal() as db:
        inspector = inspect(db.bind)
        tables = set(inspector.get_table_names())
        revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        vector_extension = bool(
            db.execute(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")).scalar_one()
        )
        columns = {
            table: {column["name"] for column in inspector.get_columns(table)}
            for table in STEP3_COLUMNS
            if table in tables
        }
        counts = {
            table: int(db.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one())
            for table in PRESERVATION_TABLES
            if table in tables
        }
        legacy_session_defaults_ok = True
        if "conversation_type" in columns.get("patient_onboarding_sessions", set()):
            legacy_session_defaults_ok = db.execute(
                text(
                    "SELECT count(*) = 0 FROM patient_onboarding_sessions "
                    "WHERE conversation_type IS NULL OR conversation_type <> 'initial'"
                )
            ).scalar_one()
        legacy_report_defaults_ok = True
        if STEP3_COLUMNS["patient_reported_visit_reports"] <= columns.get("patient_reported_visit_reports", set()):
            legacy_report_defaults_ok = db.execute(
                text(
                    "SELECT count(*) = 0 FROM patient_reported_visit_reports "
                    "WHERE report_type IS NULL OR report_type <> 'initial' "
                    "OR sequence_number <> 0 OR version <> 1"
                )
            ).scalar_one()

    parents_present = PARENT_TABLES <= tables
    targets_present = STEP3_TABLES <= tables
    targets_absent = not (STEP3_TABLES & tables)
    columns_present = all(required <= columns.get(table, set()) for table, required in STEP3_COLUMNS.items())
    columns_absent = all(not (required & columns.get(table, set())) for table, required in STEP3_COLUMNS.items())
    model_tables_known = STEP3_TABLES <= set(Base.metadata.tables)
    ready_to_apply = (
        revision == "0009_patient_reports"
        and parents_present
        and targets_absent
        and columns_absent
        and vector_extension
        and model_tables_known
    )
    integrated = (
        revision == "0010_patient_followup_rag"
        and parents_present
        and targets_present
        and columns_present
        and vector_extension
        and model_tables_known
    )

    print(f"DATABASE_FINGERPRINT={database_fingerprint(settings)}")
    print(f"ALEMBIC_VERSION={revision}")
    print(f"PARENT_TABLES_PRESENT={parents_present}")
    print(f"STEP3_TABLES_ABSENT={targets_absent}")
    print(f"STEP3_TABLES_PRESENT={targets_present}")
    print(f"STEP3_COLUMNS_ABSENT={columns_absent}")
    print(f"STEP3_COLUMNS_PRESENT={columns_present}")
    print(f"PGVECTOR_PRESENT={vector_extension}")
    print(f"SQLALCHEMY_MODELS_COMPATIBLE={model_tables_known}")
    print(f"LEGACY_SESSION_DEFAULTS_OK={legacy_session_defaults_ok}")
    print(f"LEGACY_REPORT_DEFAULTS_OK={legacy_report_defaults_ok}")
    for table, count in counts.items():
        print(f"COUNT_{table.upper()}={count}")
    print(f"STEP3_MIGRATION_READY_TO_APPLY={ready_to_apply}")
    print(f"STEP3_DATABASE_INTEGRATED={integrated}")


if __name__ == "__main__":
    main()
