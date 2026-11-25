"""Create a server-side, read-only data snapshot before migration 0005.

The snapshot lives in a timestamped PostgreSQL schema in the configured Neon
database. It never prints connection details or row content. The copied tables
are recovery material only and are not read by the application.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import engine


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    if not args.confirm:
        raise SystemExit("Pass --confirm to create the pre-migration backup schema")
    if engine.dialect.name != "postgresql":
        raise SystemExit("The server-side backup is only supported for PostgreSQL")

    schema_name = f"careloop_backup_0005_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    with engine.begin() as connection:
        inspector = sa.inspect(connection)
        tables = sorted(inspector.get_table_names(schema="public"))
        if not tables:
            raise RuntimeError("No public tables were found")
        connection.execute(sa.text(f'CREATE SCHEMA "{schema_name}"'))
        for table_name in tables:
            safe_table = table_name.replace('"', '""')
            connection.execute(sa.text(
                f'CREATE TABLE "{schema_name}"."{safe_table}" AS TABLE public."{safe_table}" WITH DATA'
            ))
        connection.execute(sa.text(
            f'CREATE TABLE "{schema_name}"."_backup_metadata" '
            '(created_at timestamptz NOT NULL, source_schema text NOT NULL, migration_target text NOT NULL)'
        ))
        connection.execute(
            sa.text(
                f'INSERT INTO "{schema_name}"."_backup_metadata" '
                '(created_at, source_schema, migration_target) VALUES (CURRENT_TIMESTAMP, :source, :target)'
            ),
            {"source": "public", "target": "0005_patient_medical_identity"},
        )

    print(f"BACKUP_SCHEMA={schema_name}")
    print(f"TABLES_COPIED={len(tables)}")
    print("ROW_CONTENT_PRINTED=False")


if __name__ == "__main__":
    main()
