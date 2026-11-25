"""Owner-authorized Neon inspection. Every database transaction is read-only.

Reads local configuration privately. No migrations, workers, providers, patient
payload output or synthetic inserts. SQL vectors below are SELECT-only values.
"""
from __future__ import annotations

import asyncio
import argparse
from contextlib import ExitStack
import json
import logging
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import traceback
from unittest.mock import patch
from uuid import UUID, uuid4

from dotenv import dotenv_values
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from postgres_acceptance_safety import clear_libpq_environment, database_network_only

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/testing/artifacts/neon-acceptance/read-only.json"
TABLES = ("users", "patient_records", "visits", "patient_reported_visit_reports", "visit_embeddings",
          "patient_report_embeddings", "rag_indexing_jobs", "patient_report_indexing_jobs", "documents")


def main(*, report_gap_only=False):
    output = OUTPUT.with_name("report-gap.json") if report_gap_only else OUTPUT
    config = dotenv_values(ROOT / "backend/.env")
    result = {"access": "READ ONLY", "external_ai_calls": 0, "writes": 0, "checks": [],
              "data_clone_authorized_by_evidence": False}
    output.parent.mkdir(parents=True, exist_ok=True)
    logging.disable(logging.CRITICAL)
    engine = None
    url = None
    previous_cwd = Path.cwd()
    try:
        raw = os.environ.get("DATABASE_URL") or config.get("DATABASE_URL")
        if not raw:
            raise RuntimeError("Database configuration unavailable")
        url = make_url(raw).set(drivername="postgresql+psycopg")
        if not url.host or not url.host.rstrip(".").lower().endswith(".neon.tech"):
            raise RuntimeError("Configured target is not a Neon endpoint")
        clear_libpq_environment()
        query = dict(url.query)
        query["options"] = "-c default_transaction_read_only=on -c statement_timeout=15000"
        url = url.set(query=query)
        connect_args = {"connect_timeout": 10}
        addresses = socket.getaddrinfo(url.host, url.port or 5432, family=socket.AF_INET, type=socket.SOCK_STREAM)
        if addresses:
            connect_args["hostaddr"] = addresses[0][4][0]
        # Neon poolers can reject libpq startup options. psycopg's read_only
        # connection attribute sets BEGIN READ ONLY without startup overrides.
        metadata_url = url.set(query={key: value for key, value in url.query.items() if key != "options"})
        engine = create_engine(metadata_url, connect_args=connect_args, isolation_level="REPEATABLE READ", echo=False)
        temporary_parent = (ROOT / ".expo").resolve()
        assert temporary_parent.is_relative_to(ROOT)
        with database_network_only(url), ExitStack() as cleanup:
            folder = cleanup.enter_context(tempfile.TemporaryDirectory(prefix="neon-readonly-", dir=temporary_parent))
            os.chdir(folder)
            cleanup.callback(os.chdir, previous_cwd)
            os.environ.update({"DATABASE_URL": url.render_as_string(hide_password=False),
                "DIRECT_DATABASE_URL": url.render_as_string(hide_password=False), "CARELOOP_ENVIRONMENT": "development",
                "AUTO_CREATE_TABLES": "false", "GROQ_API_KEY": "", "OPENROUTER_API_KEY": "", "ELEVENLABS_API_KEY": ""})
            sys.path.insert(0, str(ROOT / "backend"))
            with engine.connect().execution_options(postgresql_readonly=True) as connection, connection.begin():
                assert connection.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on"
                tables = set(connection.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).scalars())

                def check(name, function):
                    item = {"id": name}
                    try:
                        with connection.begin_nested():
                            payload = function()
                        item.update(status="PASS", **(payload or {}))
                    except Exception as error:
                        original = getattr(error, "orig", error)
                        item.update(status="FAIL", error_type=type(error).__name__)
                        if getattr(original, "sqlstate", None): item["sqlstate"] = original.sqlstate
                    result["checks"].append(item)
                    return item

                def identity():
                    row = connection.execute(text("SELECT current_database(),version(),current_setting('server_version')")).one()
                    return {"database_name": row[0], "version": row[1], "server_version": row[2],
                            "driver": engine.dialect.driver, "dialect": engine.dialect.name, "transaction_read_only": True}

                if report_gap_only:
                    from neon_report_gap import investigate
                    check("GAP01_targeted_report_metadata", lambda: investigate(connection, config))
                    assert connection.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on"
                    result["read_only_verified_at_end"] = True
                    return 1 if any(c["status"] == "FAIL" for c in result["checks"]) else 0

                check("RO01_postgresql_identity", identity)
                check("RO02_pgvector_extension", lambda: {"pgvector_version": connection.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'")).scalar_one()})
                check("RO03_migration_head", lambda: {"revisions": connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all(), "source_head": "0010_patient_followup_rag"})

                def schema():
                    columns = connection.execute(text("SELECT c.relname,a.attname,format_type(a.atttypid,a.atttypmod) "
                        "FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
                        "WHERE n.nspname='public' AND c.relname IN ('visit_embeddings','patient_report_embeddings') "
                        "AND a.attname='embedding' AND NOT a.attisdropped")).all()
                    assert {tuple(row) for row in columns} == {("visit_embeddings", "embedding", "vector(2048)"), ("patient_report_embeddings", "embedding", "vector(2048)")}
                    assert set(TABLES[3:8]) <= tables
                    return {"embedding_columns": [list(row) for row in columns], "required_tables_exist": True}
                check("RO04_schema_and_vector_types", schema)

                def counts():
                    counts = {table: connection.exec_driver_sql(f'SELECT count(*) FROM public."{table}"').scalar_one()
                              for table in TABLES if table in tables}
                    approved = connection.execute(text("SELECT count(*) FROM visits WHERE lower(status::text)='approved'")).scalar_one()
                    reports = connection.execute(text("SELECT report_type,count(*) FROM patient_reported_visit_reports GROUP BY report_type")).all()
                    jobs = {}
                    for table in ("rag_indexing_jobs", "patient_report_indexing_jobs"):
                        if table in tables:
                            jobs[table] = dict(connection.exec_driver_sql(f'SELECT status,count(*) FROM public."{table}" GROUP BY status').all())
                    result["counts"] = counts
                    result["job_statuses"] = jobs
                    return {"counts": counts, "approved_clinical_visits": approved, "report_types": dict(reports), "job_statuses": jobs}
                check("RO05_existing_record_and_job_counts", counts)

                def dimensions():
                    values = {}
                    for table in ("visit_embeddings", "patient_report_embeddings"):
                        values[table] = [dict(dimensions=row[0], count=row[1]) for row in connection.exec_driver_sql(
                            f'SELECT vector_dims(embedding),count(*) FROM public."{table}" GROUP BY vector_dims(embedding)').all()]
                        assert all(row["dimensions"] == 2048 for row in values[table])
                    return {"stored_dimension_counts": values, "stored_vectors_observed": any(values.values())}
                check("RO06_existing_vector_dimensions", dimensions)

                def cosine():
                    vector = lambda first, second: "[" + ",".join(map(str, [first, second] + [0.0] * 2046)) + "]"
                    rows = connection.execute(text("WITH samples(label,v) AS (VALUES "
                        "('initial',CAST(:first AS vector(2048))),('followup',CAST(:follow AS vector(2048))),"
                        "('unrelated',CAST(:other AS vector(2048)))) SELECT label,vector_dims(v),"
                        "1-(v <=> CAST(:query AS vector(2048))) similarity FROM samples ORDER BY v <=> CAST(:query AS vector(2048))"),
                        {"first": vector(1, 0), "follow": vector(0.6, 0.8), "other": vector(0, 1), "query": vector(1, 0)}).all()
                    assert [row[0] for row in rows] == ["initial", "followup", "unrelated"]
                    assert all(row[1] == 2048 for row in rows)
                    assert all(abs(row[2] - expected) < 1e-6 for row, expected in zip(rows, [1.0, 0.6, 0.0]))
                    return {"operator": "<=>", "path": "actual_postgresql_select_only", "persisted": False,
                            "ranking": [{"synthetic_label": row[0], "dimensions": row[1], "similarity": row[2]} for row in rows]}
                check("RO07_real_cosine_controlled_select", cosine)

                def stored_cosine():
                    values = {}
                    for table in ("visit_embeddings", "patient_report_embeddings"):
                        rows = connection.exec_driver_sql(f'SELECT count(*),min(embedding <=> embedding),max(embedding <=> embedding) '
                            f'FROM public."{table}" WHERE is_active AND vector_norm(embedding)>0').one()
                        if rows[0]: assert abs(rows[1]) < 1e-6 and abs(rows[2]) < 1e-6
                        values[table] = {"nonzero_active_vectors": rows[0], "minimum_self_distance": rows[1], "maximum_self_distance": rows[2]}
                    return {"values": values, "comparison_available": any(v["nonzero_active_vectors"] for v in values.values())}
                check("RO08_stored_vector_readonly_self_distance", stored_cosine)

                def classification():
                    total = connection.execute(text("SELECT count(*) FROM patient_records")).scalar_one()
                    markers = connection.execute(text("SELECT count(*) FILTER (WHERE is_synthetic),count(*) FROM visits")).one()
                    accounts = connection.execute(text("SELECT count(*) FROM patient_records p LEFT JOIN users u ON u.id=p.portal_user_id "
                        "WHERE u.email IS NULL OR lower(u.email) NOT LIKE '%@example.com'")).scalar_one()
                    return {"classification": "empty" if not total else "not_independently_verified_as_all_synthetic",
                            "patient_record_count": total, "synthetic_visit_flags": markers[0], "visit_count": markers[1],
                            "patients_without_example_domain_evidence": accounts, "clone_existing_patient_data": False,
                            "reason": "Flags and user-created records alone do not prove absence of real patient information"}
                check("RO09_dataset_clone_safety", classification)

                # Only choose an authorized patient with NO embeddings, so no
                # clinical record content is consumed by these read-only tests.
                scope = connection.execute(text("SELECT p.id,l.doctor_id FROM patient_records p JOIN doctor_patient_links l ON l.patient_id=p.id "
                    "JOIN users u ON u.id=p.portal_user_id WHERE l.is_active "
                    "AND NOT EXISTS(SELECT 1 FROM visit_embeddings v WHERE v.patient_id=p.id) "
                    "AND NOT EXISTS(SELECT 1 FROM patient_report_embeddings e WHERE e.patient_id=p.id) LIMIT 1")).first()
                if scope:
                    from app.core.config import Settings
                    from app.services.rag_service import RagRetrievalService
                    from app.services.doctor_agent_service import DoctorAgentToolExecutor
                    settings = Settings(_env_file=None, database_url=url.render_as_string(hide_password=False),
                        rag_enabled=True, careloop_environment="development",
                        rag_allow_authorized_development_data=str(config.get("RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA", "false")).lower() == "true",
                        openrouter_embedding_model=config.get("OPENROUTER_EMBEDDING_MODEL") or "nvidia/nemotron-3.5-embed-1b:free")

                    class NoNetworkEmbeddings:
                        async def generate_query_embedding(self, _question): return [1.0] + [0.0] * 2047
                    service = RagRetrievalService(settings, NoNetworkEmbeddings())
                    sql_calls = []
                    def observe(_c, _cursor, statement, _parameters, _context, _many):
                        if "<=>" in statement: sql_calls.append(True)
                    event.listen(engine, "before_cursor_execute", observe)
                    try:
                        with patch.object(RagRetrievalService, "_cosine_similarity", side_effect=AssertionError("SQLite fallback forbidden")):
                            def retrieval():
                                with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                                    records = asyncio.run(service.search_patient_history(db, scope[0], "ألم في البطن", 3))
                                assert records == [] and len(sql_calls) >= 2
                                return {"results": 0, "actual_pgvector_selects": len(sql_calls), "no_clinical_source_loaded": True}
                            check("RO10_application_retrieval_empty_authorized_scope", retrieval)
                            def doctor():
                                with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                                    executor = DoctorAgentToolExecutor(db, scope[1], retrieval_service=service, settings=settings)
                                    answer = asyncio.run(executor.execute("search_patient_reports", {"patient_id": str(scope[0]), "query": "ألم في البطن", "search_mode": "semantic"}))
                                    assert answer.get("ok") and answer["records"] == []
                                    denied = asyncio.run(executor.execute("search_patient_reports", {"patient_id": str(uuid4()), "query": "ألم في البطن", "search_mode": "semantic"}))
                                    assert denied.get("code") == "unauthorized_patient"
                                return {"tool": "search_patient_reports", "search_mode": "semantic", "results": 0, "unauthorized_scope_denied": True}
                            check("RO11_doctor_semantic_tool_empty_scope", doctor)
                    finally:
                        event.remove(engine, "before_cursor_execute", observe)
                else:
                    result["checks"].extend({"id": name, "status": "BLOCKED", "reason": "No safe zero-embedding authorized scope available"}
                        for name in ("RO10_application_retrieval_empty_authorized_scope", "RO11_doctor_semantic_tool_empty_scope"))

                def ready_linkage():
                    values = {}
                    for jobs, vectors, key in (("rag_indexing_jobs", "visit_embeddings", "visit_id"),
                                                ("patient_report_indexing_jobs", "patient_report_embeddings", "report_id")):
                        row = connection.exec_driver_sql(f'SELECT count(*),count(*) FILTER (WHERE e.id IS NULL),'
                            f'count(*) FILTER (WHERE e.patient_id<>j.patient_id),'
                            f'count(*) FILTER (WHERE e.content_sha256<>j.content_sha256 OR e.source_version<>j.source_version) '
                            f'FROM public."{jobs}" j LEFT JOIN public."{vectors}" e '
                            f'ON e."{key}"=j."{key}" AND e.embedding_model=j.embedding_model WHERE j.status=\'ready\'').one()
                        values[jobs] = {"ready": row[0], "missing_vectors": row[1], "patient_link_mismatches": row[2], "hash_or_version_mismatches": row[3]}
                        assert row[1:] == (0, 0, 0)
                    return {"linkage": values, "clinical_content_read": False}
                check("RO12_ready_job_vector_metadata_linkage", ready_linkage)
                assert connection.exec_driver_sql("SHOW transaction_read_only").scalar_one() == "on"
                result["read_only_verified_at_end"] = True
    except Exception as error:
        result["connection_or_setup_error"] = {"type": type(error).__name__}
        result["connection_or_setup_error"]["frames"] = [{"file": Path(frame.filename).name, "line": frame.lineno,
            "function": frame.name} for frame in traceback.extract_tb(error.__traceback__)]
        original = getattr(error, "orig", error)
        if getattr(original, "sqlstate", None): result["connection_or_setup_error"]["sqlstate"] = original.sqlstate
        diagnostic = str(original)
        for value in ((url.password, url.username, url.host) if url else ()):
            if value: diagnostic = diagnostic.replace(value, "[redacted]")
        diagnostic = re.sub(r"postgres(?:ql)?(?:\+psycopg)?://\S+", "[redacted-dsn]", diagnostic)
        diagnostic = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "[redacted-address]", diagnostic)
        result["connection_or_setup_error"]["sanitized_reason"] = diagnostic[:400]
    finally:
        os.chdir(previous_cwd)
        if engine: engine.dispose()
        result["summary"] = {status.lower(): sum(c["status"] == status for c in result["checks"])
                             for status in ("PASS", "FAIL", "BLOCKED")}
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"read_only_checks": result["summary"], "connection_success": bool(result.get("read_only_verified_at_end")),
                      "evidence": "docs/testing/artifacts/neon-acceptance/read-only.json"}))
    return (1 if result["summary"]["fail"] else 0) if result.get("read_only_verified_at_end") else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-gap-only", action="store_true", help="Only inspect the report/job discrepancy; preserve the completed audit")
    args = parser.parse_args()
    outcome = main(report_gap_only=args.report_gap_only)
    if args.report_gap_only:
        print("TARGETED_REPORT_GAP_EXIT=" + str(outcome))
        print("EVIDENCE=docs/testing/artifacts/neon-acceptance/report-gap.json")
    raise SystemExit(outcome)
