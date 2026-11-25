"""Explicit Neon testing-branch mode; no fallback to the application's database.

Management GETs independently bind both endpoints to distinct branch identities.
Only an empty, schema-compatible testing branch can reach the existing suite.
No branch creation, migrations, resets, stamps or production job processing.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile

import httpx
from dotenv import dotenv_values
from sqlalchemy import create_engine, text

from postgres_acceptance_safety import (
    IsolationError, clear_libpq_environment, database_network_only, validate_target,
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/testing/artifacts/neon-acceptance/branch-result.json"


def endpoint_host(value):
    return value.rstrip(".").lower().replace("-pooler.", ".")


def verify_management_identity(primary, target, project_id, branch_id, branches, endpoints):
    if endpoint_host(primary.host) == endpoint_host(target.host):
        raise IsolationError("Testing URL resolves to the original Neon endpoint")
    if primary.database != target.database:
        raise IsolationError("Schema compatibility requires the same database name on a different branch")

    def resolve(url):
        matches = [e for e in endpoints if e.get("host") and endpoint_host(e["host"]) == endpoint_host(url.host)
                   and e.get("project_id") == project_id]
        if len(matches) != 1:
            raise IsolationError("Endpoint is not uniquely attested by Neon management metadata")
        return matches[0]

    source, destination = resolve(primary), resolve(target)
    if source["branch_id"] == destination["branch_id"] or destination["branch_id"] != branch_id:
        raise IsolationError("Testing branch is not distinct from the original branch")
    matching = [b for b in branches if b.get("id") == branch_id and b.get("project_id") == project_id]
    if len(matching) != 1:
        raise IsolationError("Testing branch is not attested in the selected project")
    branch = matching[0]
    if branch.get("name") != "careloop-rag-testing" or branch.get("default") or branch.get("primary") or branch.get("protected"):
        raise IsolationError("Testing branch must be dedicated, non-default and unprotected")
    if branch.get("parent_id") not in (None, source["branch_id"]):
        raise IsolationError("Unexpected source lineage for testing branch")
    return {"project_id": project_id, "parent_branch_id": source["branch_id"],
            "testing_branch_id": branch_id, "testing_branch_name": branch["name"],
            "management_identity_verified": True, "different_endpoint_and_branch": True}


def management_metadata(api_key, project):
    if not api_key or not re.fullmatch(r"[A-Za-z0-9-]+", project or ""):
        raise IsolationError("NEON_API_KEY and a valid NEON_PROJECT_ID are required")
    with httpx.Client(base_url="https://console.neon.tech/api/v2", headers={"Authorization": "Bearer " + api_key},
                      timeout=20, trust_env=False, follow_redirects=False) as client:
        outputs = []
        for resource in ("branches", "endpoints"):
            response = client.get(f"/projects/{project}/{resource}")
            if response.status_code != 200:
                raise IsolationError(f"Neon management {resource} verification returned HTTP {response.status_code}")
            outputs.append(response.json()[resource])
        return outputs


def schema_snapshot(connection):
    columns = connection.execute(text("SELECT table_name,column_name,data_type,udt_schema,udt_name,is_nullable,"
        "column_default,character_maximum_length,numeric_precision,numeric_scale FROM information_schema.columns "
        "WHERE table_schema='public' ORDER BY table_name,ordinal_position")).all()
    constraints = connection.execute(text("SELECT c.relname,k.contype,pg_get_constraintdef(k.oid) "
        "FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='public' ORDER BY c.relname,k.contype,pg_get_constraintdef(k.oid)")).all()
    payload = [list(map(list, columns)), list(map(list, constraints))]
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
    tables = connection.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")).scalars().all()
    heads = connection.execute(text("SELECT version_num FROM alembic_version ORDER BY version_num")).scalars().all()
    return digest, tables, heads


def verify_branch_schema(source_url, target_url):
    # All verification connections are server-enforced READ ONLY. No DDL is used.
    engines = [create_engine(url, connect_args={"connect_timeout": 10}, isolation_level="REPEATABLE READ")
               for url in (source_url, target_url)]
    try:
        with engines[0].connect().execution_options(postgresql_readonly=True) as source, source.begin():
            assert source.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on"
            source_hash, source_tables, source_heads = schema_snapshot(source)
        with engines[1].connect().execution_options(postgresql_readonly=True) as target, target.begin():
            assert target.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on"
            target_hash, target_tables, target_heads = schema_snapshot(target)
            if source_hash != target_hash or source_tables != target_tables:
                raise IsolationError("Testing schema differs from the original migrated schema")
            if source_heads != ["0010_patient_followup_rag"] or target_heads not in ([], source_heads):
                raise IsolationError("Unexpected migration metadata on source or schema-only branch")
            for table in target_tables:
                if table == "alembic_version":
                    continue
                # Identifiers come from the server catalog, quoted by the dialect.
                quoted = target.dialect.identifier_preparer.quote_identifier(table)
                if target.exec_driver_sql(f"SELECT count(*) FROM public.{quoted}").scalar_one():
                    raise IsolationError("Testing branch contains existing rows; no writes allowed")
            version = target.exec_driver_sql("SHOW server_version").scalar_one()
            extension = target.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'")).scalar_one()
        return {"schema_fingerprint_matched": True, "empty_application_tables_verified": True,
                "postgresql_version": version, "pgvector_version": extension,
                "migrations": {"status": "SCHEMA_COMPATIBLE_NOT_REPLAYED", "parent_heads": source_heads,
                               "testing_heads": target_heads, "fresh_migration_replay": "NOT TESTED"}}
    finally:
        for engine in engines:
            engine.dispose()


def run_branch_acceptance(cases):
    result = {"status": "BLOCKED", "readiness": "NOT READY", "environment": "authorized_neon_testing_branch",
              "tests": [{"id": name, "status": "BLOCKED"} for name in cases], "parent_writes": 0,
              "external_ai_calls": 0, "fresh_migration_replay": "NOT TESTED", "ai_evaluation_started": False}
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    previous_cwd = Path.cwd()
    previous_logging = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        # The target has no default. DATABASE_URL is used only as parent identity.
        value = os.environ.get("NEON_ACCEPTANCE_DATABASE_URL")
        project = os.environ.get("NEON_PROJECT_ID")
        branch = os.environ.get("NEON_TEST_BRANCH_ID")
        api_key = os.environ.get("NEON_API_KEY")
        if not all((value, project, branch, api_key)):
            raise IsolationError("Missing NEON_ACCEPTANCE_DATABASE_URL, NEON_PROJECT_ID, NEON_TEST_BRANCH_ID or NEON_API_KEY")
        config = dotenv_values(ROOT / "backend/.env")
        primary = validate_target(os.environ.get("DATABASE_URL") or config.get("DATABASE_URL", ""), allow_neon=True)
        target = validate_target(value, allow_neon=True)
        if not all(url.host.rstrip(".").lower().endswith(".neon.tech") for url in (primary, target)):
            raise IsolationError("Explicit Neon mode requires Neon endpoints")
        branches, endpoints = management_metadata(api_key, project)
        identity = verify_management_identity(primary, target, project, branch, branches, endpoints)
        clear_libpq_environment()
        schema = verify_branch_schema(primary, target)
        result.update({k: v for k, v in schema.items() if k not in {"schema_fingerprint_matched", "empty_application_tables_verified"}})
        result["isolation"] = {**identity, "schema_fingerprint_matched": True, "empty_application_tables_verified": True}
        result["run_id"] = secrets.token_hex(16)
        parent = (ROOT / ".expo" / "neon-acceptance").resolve()
        parent.mkdir(parents=True, exist_ok=True)
        assert parent.is_relative_to(ROOT)
        with tempfile.TemporaryDirectory(prefix="branch-", dir=parent) as folder:
            try:
                os.chdir(folder)
                assert not Path(".env").exists()
                rendered = target.render_as_string(hide_password=False)
                os.environ.update({"DATABASE_URL": rendered, "DIRECT_DATABASE_URL": rendered,
                    "JWT_SECRET_KEY": secrets.token_hex(32), "CARELOOP_ENVIRONMENT": "test", "AUTO_CREATE_TABLES": "false",
                    "GROQ_API_KEY": "", "OPENROUTER_API_KEY": "", "ELEVENLABS_API_KEY": "", "ELEVENLABS_VOICE_ID": "",
                    "RAG_ENABLED": "true", "RAG_ANSWER_ENABLED": "true", "DOCTOR_AGENT_ENABLED": "true",
                    "RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA": "false", "MEDICAL_SUMMARIZATION_ENABLED": "false",
                    "UPLOAD_DIR": str(Path(folder) / "uploads")})
                for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
                    os.environ.pop(name, None)
                sys.path.insert(0, str(ROOT / "backend"))
                with database_network_only(target):
                    from postgres_rag_acceptance import run_acceptance
                    run_acceptance(result)
            finally:
                session = sys.modules.get("app.db.session")
                if session: session.engine.dispose()
                os.chdir(previous_cwd)
    except IsolationError as error:
        result["reason"] = str(error)
    except Exception as error:
        result["reason"] = "Neon branch verification failed; no acceptance success claimed"
        result["error_type"] = type(error).__name__
    finally:
        logging.disable(previous_logging)
        os.chdir(previous_cwd)
        if result.get("reason"):
            if result["status"] == "PASS": result["status"] = "FAIL"
            result["readiness"] = "NOT READY"
        result["counts"] = {s.lower(): sum(c["status"] == s for c in result["tests"]) for s in ("PASS", "FAIL", "BLOCKED")}
        OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("NEON_BRANCH_ACCEPTANCE=" + result["status"])
    print("EVIDENCE=docs/testing/artifacts/neon-acceptance/branch-result.json")
    return 0 if result["status"] == "PASS" else 2 if result["status"] == "BLOCKED" else 1
