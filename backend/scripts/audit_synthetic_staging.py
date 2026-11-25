"""Read-only safety audit for the configured synthetic-staging database.

This command never prints database URLs, credentials, account identifiers, or
clinical content. It performs aggregate/metadata reads only and never migrates
or mutates the configured database.
"""

from __future__ import annotations

from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import User, UserRole, Visit
from scripts.task10_live_rag import SYNTHETIC_STAGING_DATABASE_MARKER, database_fingerprint


def main() -> None:
    settings = get_settings()
    with SessionLocal() as db:
        marker = db.execute(
            text(
                "SELECT shobj_description(oid, 'pg_database') "
                "FROM pg_database WHERE datname = current_database()"
            )
        ).scalar_one_or_none()
        alembic_version = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        step3_table_present = bool(
            db.execute(text("SELECT to_regclass('public.patient_follow_up_opportunities') IS NOT NULL")).scalar_one()
        )
        patient_accounts = db.query(User).filter(User.role == UserRole.PATIENT).count()
        non_synthetic_patient_accounts = (
            db.query(User)
            .filter(User.role == UserRole.PATIENT, ~User.email.ilike("%@example.com"))
            .count()
        )
        visits = db.query(Visit).count()
        non_synthetic_visits = db.query(Visit).filter(Visit.is_synthetic.is_(False)).count()

    environment_ok = settings.careloop_environment.strip().lower() == "synthetic-staging"
    marker_ok = marker == SYNTHETIC_STAGING_DATABASE_MARKER
    migration_ok = alembic_version == "0010_patient_followup_rag" and step3_table_present
    isolation_ok = non_synthetic_patient_accounts == 0 and non_synthetic_visits == 0
    isolation_verified = environment_ok and settings.synthetic_staging_database and marker_ok and isolation_ok
    ready = isolation_verified and migration_ok

    print(f"DATABASE_FINGERPRINT={database_fingerprint(settings)}")
    print(f"ENVIRONMENT_SYNTHETIC_STAGING={environment_ok}")
    print(f"SYNTHETIC_STAGING_FLAG={settings.synthetic_staging_database}")
    print(f"DATABASE_MARKER_OK={marker_ok}")
    print(f"PATIENT_ACCOUNTS={patient_accounts}")
    print(f"NON_SYNTHETIC_PATIENT_ACCOUNTS={non_synthetic_patient_accounts}")
    print(f"VISITS={visits}")
    print(f"NON_SYNTHETIC_VISITS={non_synthetic_visits}")
    print(f"ALEMBIC_VERSION={alembic_version}")
    print(f"STEP3_TABLE_PRESENT={step3_table_present}")
    print(f"SYNTHETIC_ISOLATION_VERIFIED={isolation_verified}")
    print(f"SYNTHETIC_STAGING_READY={ready}")


if __name__ == "__main__":
    main()
