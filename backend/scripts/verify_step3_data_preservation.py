"""Compare the pre-migration backup with live post-migration rows.

No row content is printed. Existing columns are exported inside a read-only,
repeatable-read transaction and compared as canonicalized CSV rows. The
``alembic_version`` table is excluded because its single value must change.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path

import psycopg
from psycopg import sql

from app.core.config import get_settings
from scripts.backup_development_database import BACKUP_ROOT
from scripts.task10_live_rag import database_fingerprint


def _rows_from_bytes(payload: bytes) -> tuple[list[str], list[tuple[str, ...]]]:
    reader = csv.reader(io.StringIO(payload.decode("utf-8"), newline=""))
    header = next(reader, [])
    return header, sorted(tuple(row) for row in reader)


def verify(manifest_value: str) -> None:
    manifest_path = Path(manifest_value).resolve()
    if manifest_path.name != "manifest.json" or BACKUP_ROOT not in manifest_path.parents:
        raise SystemExit("Manifest must be inside the private backend/backups directory")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    settings = get_settings()
    if manifest.get("database_fingerprint") != database_fingerprint(settings):
        raise SystemExit("Backup belongs to a different configured database")
    if manifest.get("schema_revision") != "0009_patient_reports":
        raise SystemExit("Expected a pre-Step-3 backup at revision 0009_patient_reports")

    compared_tables = 0
    compared_rows = 0
    with psycopg.connect(settings.database_url) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        current_revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        if current_revision != "0010_patient_followup_rag":
            raise SystemExit("Configured database is not at Step 3 revision 0010")
        with connection.cursor() as cursor:
            for entry in manifest.get("tables", []):
                table = str(entry["table"])
                if table == "alembic_version":
                    continue
                columns = [str(column) for column in entry["columns"]]
                backup_path = (manifest_path.parent / str(entry["file"])).resolve()
                backup_header, backup_rows = _rows_from_bytes(backup_path.read_bytes())
                if backup_header != columns:
                    raise SystemExit(f"Backup column mismatch for {table}")
                query = sql.SQL("COPY (SELECT {} FROM {}) TO STDOUT WITH (FORMAT CSV, HEADER TRUE)").format(
                    sql.SQL(", ").join(sql.Identifier(column) for column in columns),
                    sql.Identifier(table),
                )
                live_payload = bytearray()
                with cursor.copy(query) as copy:
                    for chunk in copy:
                        live_payload.extend(bytes(chunk))
                live_header, live_rows = _rows_from_bytes(bytes(live_payload))
                if live_header != columns or live_rows != backup_rows:
                    raise SystemExit(f"Existing row data changed unexpectedly in {table}")
                compared_tables += 1
                compared_rows += len(live_rows)
        connection.rollback()

    print(f"PREVIOUS_REVISION={manifest.get('schema_revision')}")
    print("CURRENT_REVISION=0010_patient_followup_rag")
    print(f"EXISTING_TABLES_COMPARED={compared_tables}")
    print(f"EXISTING_ROWS_COMPARED={compared_rows}")
    print("EXISTING_DATA_PRESERVED=True")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Step 3 preserved every pre-existing database row")
    parser.add_argument("manifest")
    args = parser.parse_args()
    verify(args.manifest)


if __name__ == "__main__":
    main()
