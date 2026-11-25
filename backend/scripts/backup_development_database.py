"""Create a transaction-consistent, local PostgreSQL COPY backup.

The backup contains data and must remain private. It is written under the
git-ignored ``backend/backups`` directory. No connection string, identity,
email, clinical text, credential, or row value is printed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg import sql

from app.core.config import get_settings
from scripts.task10_live_rag import database_fingerprint


BACKUP_ROOT = (Path(__file__).resolve().parents[1] / "backups").resolve()


def _table_metadata(cursor) -> list[tuple[str, list[str]]]:
    cursor.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """
    )
    tables = [row[0] for row in cursor.fetchall()]
    result: list[tuple[str, list[str]]] = []
    for table in tables:
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position
            """,
            (table,),
        )
        result.append((table, [row[0] for row in cursor.fetchall()]))
    return result


def _dependency_order(cursor, tables: list[str]) -> list[str]:
    cursor.execute(
        """
        SELECT tc.table_name, ccu.table_name
        FROM information_schema.table_constraints AS tc
        JOIN information_schema.constraint_column_usage AS ccu
          ON ccu.constraint_name = tc.constraint_name
         AND ccu.constraint_schema = tc.constraint_schema
        WHERE tc.constraint_schema = 'public'
          AND tc.constraint_type = 'FOREIGN KEY'
        """
    )
    dependencies: dict[str, set[str]] = {table: set() for table in tables}
    for child, parent in cursor.fetchall():
        if child in dependencies and parent in dependencies and child != parent:
            dependencies[child].add(parent)
    ordered: list[str] = []
    remaining = set(tables)
    while remaining:
        ready = sorted(table for table in remaining if not (dependencies[table] & remaining))
        if not ready:
            # The current CareLoop schema has no FK cycles. Retain a deterministic
            # order if a future schema introduces one; restore will then need review.
            ordered.extend(sorted(remaining))
            break
        ordered.extend(ready)
        remaining.difference_update(ready)
    return ordered


def _write_copy(cursor, target: Path, table: str, columns: list[str]) -> tuple[int, int, str]:
    copy_query = sql.SQL("COPY {} ({}) TO STDOUT WITH (FORMAT CSV, HEADER TRUE)").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
    )
    with target.open("wb") as handle:
        with cursor.copy(copy_query) as copy:
            for chunk in copy:
                handle.write(bytes(chunk))
    cursor.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table)))
    rows = int(cursor.fetchone()[0])
    payload = target.read_bytes()
    return rows, len(payload), hashlib.sha256(payload).hexdigest()


def _csv_record_count(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        next(reader, None)
        return sum(1 for _ in reader)


def create_backup() -> Path:
    settings = get_settings()
    if not settings.normalized_database_url.startswith("postgresql+"):
        raise SystemExit("A PostgreSQL database is required for this backup.")
    fingerprint = database_fingerprint(settings)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = (BACKUP_ROOT / f"task10_{stamp}_{fingerprint[:12]}").resolve()
    if backup_dir.parent != BACKUP_ROOT:
        raise SystemExit("Unexpected backup path.")
    backup_dir.mkdir(parents=True, exist_ok=False)

    table_entries: list[dict] = []
    schema_revision: str | None = None
    with psycopg.connect(settings.database_url) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        with connection.cursor() as cursor:
            cursor.execute("SELECT version_num FROM alembic_version")
            revision_row = cursor.fetchone()
            schema_revision = str(revision_row[0]) if revision_row else None
            metadata = _table_metadata(cursor)
            restore_order = _dependency_order(cursor, [table for table, _ in metadata])
            by_table = {table: columns for table, columns in metadata}
            for table in restore_order:
                columns = by_table[table]
                filename = f"{len(table_entries) + 1:02d}_{table}.csv"
                target = backup_dir / filename
                rows, size, digest = _write_copy(cursor, target, table, columns)
                if _csv_record_count(target) != rows:
                    raise RuntimeError(f"Backup row-count verification failed for table {table}")
                table_entries.append(
                    {
                        "table": table,
                        "file": filename,
                        "columns": columns,
                        "rows": rows,
                        "bytes": size,
                        "sha256": digest,
                    }
                )
        connection.rollback()

    restore_lines = [
        "\\set ON_ERROR_STOP on",
        "-- Run only against a disposable recovery database with the identical schema.",
        "BEGIN;",
        "TRUNCATE " + ", ".join(f'\"{entry["table"]}\"' for entry in reversed(table_entries)) + " CASCADE;",
    ]
    for entry in table_entries:
        columns = ", ".join(f'\"{column}\"' for column in entry["columns"])
        csv_path = (backup_dir / entry["file"]).as_posix().replace("'", "''")
        restore_lines.append(
            f"\\copy \"{entry['table']}\" ({columns}) FROM '{csv_path}' WITH (FORMAT CSV, HEADER TRUE)"
        )
    restore_lines.extend(["COMMIT;", "-- Compare restored row counts and file hashes with manifest.json."])
    restore_path = backup_dir / "restore.psql"
    restore_path.write_text("\n".join(restore_lines) + "\n", encoding="utf-8")

    manifest = {
        "format": "careloop-postgresql-copy-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "database_fingerprint": fingerprint,
        "schema_revision": schema_revision,
        "transaction_isolation": "REPEATABLE READ READ ONLY",
        "restore_file": restore_path.name,
        "restore_sha256": hashlib.sha256(restore_path.read_bytes()).hexdigest(),
        "verified": True,
        "tables": table_entries,
    }
    manifest_path = backup_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"BACKUP_DIRECTORY={backup_dir}")
    print(f"DATABASE_FINGERPRINT={fingerprint}")
    print(f"TABLES_BACKED_UP={len(table_entries)}")
    print(f"ROWS_BACKED_UP={sum(entry['rows'] for entry in table_entries)}")
    print("BACKUP_VERIFIED=True")
    return manifest_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a private Task 10 development database backup.")
    parser.add_argument(
        "--confirm-private-local-backup",
        action="store_true",
        help="Confirm the git-ignored backup will remain private on this workstation.",
    )
    args = parser.parse_args()
    if not args.confirm_private_local_backup:
        raise SystemExit("Explicit --confirm-private-local-backup is required.")
    create_backup()


if __name__ == "__main__":
    main()
