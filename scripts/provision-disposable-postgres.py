"""Disposable PostgreSQL migration probe / full RAG acceptance.

Use --acceptance for application checks. --external requires a separately
provisioned empty database and independent manifest; no existing DB is reset.
Docker/non-Neon modes never read .env. Explicit --neon-branch mode privately
reads the application's parent URL for independent management attestation.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

from postgres_acceptance_safety import (
    IsolationError, clear_libpq_environment, database_network_only, migration_error, validate_manifest,
    validate_target, verify_empty_identity,
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/testing/artifacts/postgres-acceptance/result.json"
CASES = [
    "PG01_migration_head_and_vector_schema", "PG02_initial_confirmation_enqueues",
    "PG03_missing_embedding_is_empty", "PG04_initial_worker_vector",
    "PG05_followup_confirmation_and_worker", "PG06_idempotency_and_utc_hash",
    "PG07_actual_cosine_ranking", "PG08_patient_isolation_and_empty_results",
    "PG09_doctor_semantic_tool_authorization", "PG10_model_tool_loop_grounding",
    "PG11_stale_hash_and_version_protection", "PG12_historical_superseded_unchanged",
]


def docker_command(executable, *arguments):
    # Never echo docker arguments: they include an ephemeral generated password.
    completed = subprocess.run([executable, *arguments], capture_output=True, text=True, timeout=60)
    if completed.returncode:
        raise IsolationError("Docker command failed: " + arguments[0])
    return completed.stdout.strip()


def verify_container(identity: dict, token: str):
    if (identity.get("Config", {}).get("Labels", {}).get("careloop.disposable") != token
            or "/var/lib/postgresql/data" not in identity.get("HostConfig", {}).get("Tmpfs", {})
            or identity["HostConfig"]["PortBindings"]["5432/tcp"][0]["HostIp"] != "127.0.0.1"):
        raise IsolationError("Container ownership/tmpfs/loopback identity mismatch")


def execute_verified(url, token, scratch: Path, result: dict, acceptance: bool):
    import psycopg
    from sqlalchemy import create_engine, text
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    clear_libpq_environment()
    with database_network_only(url):
        dsn = url.render_as_string(hide_password=False).replace("postgresql+psycopg:", "postgresql:", 1)
        with psycopg.connect(dsn, connect_timeout=5) as connection:
            result["isolation"] = verify_empty_identity(connection, database=url.database, token=token)
            result["postgresql_version"] = connection.execute("SHOW server_version").fetchone()[0]
            # First permitted write, after independent nonce + empty catalog checks.
            connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
            result["pgvector_version"] = connection.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()[0]
        os.chdir(scratch)
        assert not Path(".env").exists()
        rendered = url.render_as_string(hide_password=False)
        os.environ.update({
            "DATABASE_URL": rendered, "DIRECT_DATABASE_URL": rendered,
            "CARELOOP_ENVIRONMENT": "test", "AUTO_CREATE_TABLES": "false",
            "JWT_SECRET_KEY": secrets.token_hex(32), "GROQ_API_KEY": "", "OPENROUTER_API_KEY": "",
            "ELEVENLABS_API_KEY": "", "ELEVENLABS_VOICE_ID": "",
            "RAG_ENABLED": "true", "RAG_ANSWER_ENABLED": "true", "DOCTOR_AGENT_ENABLED": "true",
            "RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA": "false", "UPLOAD_DIR": str(scratch / "uploads"),
            "ALLOWED_ORIGIN_REGEX": "", "MEDICAL_SUMMARIZATION_ENABLED": "false",
        })
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            os.environ.pop(name, None)
        sys.path.insert(0, str(ROOT / "backend"))
        config = Config(str(ROOT / "backend/alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "backend/alembic"))
        previous_logging = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        try:
            command.upgrade(config, "head")
        except Exception as error:
            result["migrations"] = {"status": "FAIL", **migration_error(error)}
            result["status"] = "FAIL"
            return
        finally:
            logging.disable(previous_logging)
        probe = create_engine(rendered)
        try:
            with probe.connect() as db:
                heads = db.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        finally:
            probe.dispose()
        expected = ScriptDirectory.from_config(config).get_heads()
        if set(heads) != set(expected):
            raise IsolationError("Database migration head differs from source head")
        result["migrations"] = {"status": "PASS", "heads": heads}
        if acceptance:
            from postgres_rag_acceptance import run_acceptance
            run_acceptance(result)
        else:
            result["status"] = "MIGRATIONS_ONLY"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acceptance", action="store_true", help="Run application RAG checks after migrations")
    parser.add_argument("--external", action="store_true", help="Use dedicated URL and manifest environment variables")
    parser.add_argument("--neon-branch", action="store_true", help="Verify an independently attested, empty Neon testing branch; never migrate the parent")
    args = parser.parse_args(argv)
    if args.neon_branch:
        if args.external or not args.acceptance:
            parser.error("--neon-branch requires --acceptance and cannot be combined with --external")
        from neon_branch_acceptance import run_branch_acceptance
        return run_branch_acceptance(CASES)
    result = {"status": "BLOCKED", "readiness": "NOT READY", "external_providers": "mocked_only",
              "neon_used": False, "ai_evaluation_started": False,
              "postgresql_version": None, "pgvector_version": None,
              "migrations": {"status": "BLOCKED"},
              "tests": [{"id": name, "status": "BLOCKED"} for name in CASES]}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    parent = ROOT / ".expo" / "postgres-acceptance"
    parent.mkdir(parents=True, exist_ok=True)
    if not parent.resolve().is_relative_to(ROOT.resolve()):
        raise SystemExit("Disposable directory must remain inside workspace")
    docker = shutil.which("docker")
    try:
        with tempfile.TemporaryDirectory(prefix="run-", dir=parent) as directory:
            scratch = Path(directory).resolve()
            assert scratch.parent == parent.resolve()
            container = None
            try:
                if args.external:
                    value = os.environ.get("CARELOOP_ACCEPTANCE_DATABASE_URL", "")
                    manifest_file = os.environ.get("CARELOOP_ACCEPTANCE_MANIFEST", "")
                    if not value or not manifest_file:
                        raise IsolationError("Missing CARELOOP_ACCEPTANCE_DATABASE_URL or CARELOOP_ACCEPTANCE_MANIFEST")
                    url = validate_target(value)
                    token = validate_manifest(json.loads(Path(manifest_file).read_text(encoding="utf-8-sig")), url.database)
                    result["environment"] = "separately_provisioned_empty_postgresql"
                else:
                    if not docker:
                        raise IsolationError("Docker CLI/engine is unavailable; no isolated PostgreSQL target was supplied")
                    docker_command(docker, "info", "--format", "{{.ServerVersion}}")
                    token, password = secrets.token_hex(32), secrets.token_hex(32)
                    database = "careloop_acceptance_" + uuid4().hex[:16]
                    marker = scratch / "marker.sql"
                    marker.write_text("CREATE TABLE public.careloop_disposable_marker (run_token text PRIMARY KEY);\n"
                                      f"INSERT INTO public.careloop_disposable_marker VALUES ('{token}');\n", encoding="utf-8")
                    container = docker_command(docker, "create", "--name", "careloop-acceptance-" + uuid4().hex[:12],
                        "--label", "careloop.disposable=" + token, "--tmpfs", "/var/lib/postgresql/data:rw",
                        "-e", "POSTGRES_USER=careloop_acceptance", "-e", "POSTGRES_DB=" + database,
                        "-e", "POSTGRES_PASSWORD=" + password, "-p", "127.0.0.1::5432",
                        "--mount", f"type=bind,source={marker},target=/docker-entrypoint-initdb.d/marker.sql,readonly",
                        "pgvector/pgvector:pg17")
                    verify_container(json.loads(docker_command(docker, "inspect", container))[0], token)
                    docker_command(docker, "start", container)
                    deadline = time.monotonic() + 45
                    while True:
                        try:
                            docker_command(docker, "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "careloop_acceptance", "-d", database)
                            break
                        except IsolationError:
                            if time.monotonic() >= deadline:
                                raise IsolationError("Disposable PostgreSQL did not become ready") from None
                            time.sleep(0.5)
                    identity = json.loads(docker_command(docker, "inspect", container))[0]
                    verify_container(identity, token)
                    port = int(identity["NetworkSettings"]["Ports"]["5432/tcp"][0]["HostPort"])
                    from sqlalchemy import URL
                    url = validate_target(URL.create("postgresql+psycopg", username="careloop_acceptance", password=password,
                        host="127.0.0.1", port=port, database=database).render_as_string(hide_password=False))
                    result["environment"] = "owned_docker_tmpfs_loopback"
                    result["container_identity_verified"] = True
                execute_verified(url, token, scratch, result, args.acceptance)
            finally:
                session = sys.modules.get("app.db.session")
                if session:
                    session.engine.dispose()
                os.chdir(ROOT)
                if container:
                    verify_container(json.loads(docker_command(docker, "inspect", container))[0], token)
                    docker_command(docker, "rm", "-f", container)
                    result["owned_container_removed"] = True
    except IsolationError as error:
        result["reason"] = str(error)
        if result["status"] in {"PASS", "MIGRATIONS_ONLY"}:
            result["status"] = "FAIL"
        result["readiness"] = "NOT READY"
    except Exception as error:
        result["infrastructure_error"] = migration_error(error)
        result["reason"] = "Acceptance infrastructure failed; no success claimed"
        if result["status"] in {"PASS", "MIGRATIONS_ONLY"}:
            result["status"] = "FAIL"
        result["readiness"] = "NOT READY"
    finally:
        os.chdir(ROOT)
        result["counts"] = {status.lower(): sum(item["status"] == status for item in result["tests"])
                            for status in ("PASS", "FAIL", "BLOCKED")}
        OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("POSTGRES_RAG_ACCEPTANCE=" + result["status"])
    print("EVIDENCE=docs/testing/artifacts/postgres-acceptance/result.json")
    return 0 if result["status"] in {"PASS", "MIGRATIONS_ONLY"} else (2 if result["status"] == "BLOCKED" else 1)


if __name__ == "__main__":
    raise SystemExit(main())
