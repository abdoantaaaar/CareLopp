"""Verify a private CareLoop backup without printing row contents."""

from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import json
from pathlib import Path

from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal
from scripts.backup_development_database import BACKUP_ROOT
from scripts.task10_live_rag import database_fingerprint


def _csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        next(reader, None)
        return sum(1 for _ in reader)


def verify(manifest_value: str) -> None:
    manifest_path = Path(manifest_value).resolve()
    if manifest_path.name != "manifest.json" or BACKUP_ROOT not in manifest_path.parents:
        raise SystemExit("Manifest must be inside the private backend/backups directory")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "careloop-postgresql-copy-v1" or manifest.get("verified") is not True:
        raise SystemExit("Backup manifest format or verification marker is invalid")

    expected_fingerprint = database_fingerprint(get_settings())
    if not hmac.compare_digest(str(manifest.get("database_fingerprint", "")), expected_fingerprint):
        raise SystemExit("Backup belongs to a different configured database")
    with SessionLocal() as db:
        current_revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    if manifest.get("schema_revision") != current_revision:
        raise SystemExit("Backup revision does not match the configured database")

    total_rows = 0
    for entry in manifest.get("tables", []):
        target = (manifest_path.parent / str(entry.get("file", ""))).resolve()
        if target.parent != manifest_path.parent or not target.is_file():
            raise SystemExit("Backup table file is missing")
        if not hmac.compare_digest(hashlib.sha256(target.read_bytes()).hexdigest(), str(entry.get("sha256", ""))):
            raise SystemExit("Backup table hash mismatch")
        row_count = _csv_rows(target)
        if row_count != int(entry.get("rows", -1)):
            raise SystemExit("Backup table row-count mismatch")
        total_rows += row_count

    restore_path = (manifest_path.parent / str(manifest.get("restore_file", ""))).resolve()
    if restore_path.parent != manifest_path.parent or not restore_path.is_file():
        raise SystemExit("Backup restore script is missing")
    if not hmac.compare_digest(
        hashlib.sha256(restore_path.read_bytes()).hexdigest(),
        str(manifest.get("restore_sha256", "")),
    ):
        raise SystemExit("Backup restore script hash mismatch")

    print(f"DATABASE_FINGERPRINT_VERIFIED={expected_fingerprint}")
    print(f"SCHEMA_REVISION_VERIFIED={current_revision}")
    print(f"TABLES_VERIFIED={len(manifest.get('tables', []))}")
    print(f"ROWS_VERIFIED={total_rows}")
    print("RESTORE_SCRIPT_VERIFIED=True")
    print("BACKUP_RESTORABLE_MANIFEST_VERIFIED=True")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify a private CareLoop backup manifest and restore script")
    parser.add_argument("manifest")
    args = parser.parse_args()
    verify(args.manifest)


if __name__ == "__main__":
    main()
