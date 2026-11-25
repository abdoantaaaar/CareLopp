"""Real PostgreSQL acceptance after isolation and migrated-schema verification.

Reuses existing synthetic onboarding/API fixtures and the actual worker, retrieval
and Doctor Agent. This module is not a production service or a model evaluation.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import ExitStack
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from postgres_acceptance_safety import IsolationError, migration_error, validate_target


def run_acceptance(result):
    import os
    isolation = result.get("isolation", {})
    verified_neon = bool(result.get("environment") == "authorized_neon_testing_branch"
                         and isolation.get("management_identity_verified")
                         and isolation.get("different_endpoint_and_branch")
                         and isolation.get("schema_fingerprint_matched")
                         and isolation.get("empty_application_tables_verified")
                         and result.get("migrations", {}).get("status") == "SCHEMA_COMPATIBLE_NOT_REPLAYED")
    if not verified_neon and (result.get("migrations", {}).get("status") != "PASS" or not isolation.get("marker_matched")):
        raise IsolationError("Run acceptance only through the verified acceptance runner")
    validate_target(os.environ.get("DATABASE_URL", ""), allow_neon=verified_neon)
    # Imports happen only after independently verified isolation and upgrade head.
    from fastapi.testclient import TestClient
    from sqlalchemy import event, text
    from app.main import app
    from app.core.config import get_settings
    from app.core.security import hash_password
    from app.db.session import engine, SessionLocal
    from app.models import (ClinicStaffMembership, DoctorProfile, PatientReportedVisitReport,
                            PatientReportEmbedding, PatientReportIndexingJob, User, UserRole)
    from app.services import patient_report_indexing_service, rag_indexing_service
    from app.services.patient_report_indexing_service import enqueue_patient_report_indexing
    from app.services.patient_report_document_service import build_patient_report_document
    from app.services.rag_service import RagRetrievalService
    from app.services.doctor_agent_service import DoctorAgentService, DoctorAgentToolExecutor
    from app.cli.rag_worker import run as worker_run
    from app.schemas.rag import DoctorAssistantIn
    from tests.system_runtime import SystemRuntime, FixtureEmbeddings, INITIAL, FOLLOWUP, SALMA_STORY, seed_staff, completion
    from tests.test_system_e2e import enroll, typed_initial, confirm, checked, login

    assert engine.dialect.name == "postgresql", "SQLite acceptance is forbidden"
    assert get_settings().embedding_dimensions == 2048
    statements = []

    def capture(_conn, _cursor, statement, _parameters, _context, _many):
        # Keep operator/table identifiers only; never capture bound parameters.
        if "<=>" in statement:
            statements.append("patient_report_embeddings" if "patient_report_embeddings" in statement else "visit_embeddings")

    class ControlledEmbeddings(FixtureEmbeddings):
        def __init__(self):
            self.document_calls = 0
            self.query_calls = 0

        async def generate_document_embedding(self, value):
            self.document_calls += 1
            document = json.loads(value)
            if document["report_type"] == "followup":
                return [0.6, 0.8] + [0.0] * 2046
            return await super().generate_document_embedding(value)

        async def generate_query_embedding(self, value):
            self.query_calls += 1
            return await super().generate_query_embedding(value)

    state = SystemRuntime()
    provider = state.embeddings = ControlledEmbeddings()
    retrieval = RagRetrievalService(embedding_provider=provider)
    data = {}

    def worker():
        asyncio.run(worker_run(once=True, retry_failed=False, poll_seconds=0.25))

    def search(patient_id, top_k=5):
        before = len(statements)
        with SessionLocal() as db:
            rows = asyncio.run(retrieval.search_patient_history(db, UUID(patient_id), "ألم في البطن بعد الأكل", top_k))
        assert len(statements) > before, "Application retrieval did not execute the pgvector operator"
        return rows

    def schema():
        with engine.connect() as db:
            types = db.execute(text(
                "SELECT c.relname, format_type(a.atttypid,a.atttypmod) FROM pg_attribute a "
                "JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND a.attname='embedding' "
                "AND c.relname IN ('visit_embeddings','patient_report_embeddings')"
            )).all()
            assert set(map(tuple, types)) == {("visit_embeddings", "vector(2048)"), ("patient_report_embeddings", "vector(2048)")}
            names = set(db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).scalars())
            assert {"patient_reported_visit_reports", "patient_report_indexing_jobs", "rag_indexing_jobs"} <= names
        result["vector_column_types"] = dict(types)

    def initial():
        doctor, _ = seed_staff()
        data["doctor"] = UUID(doctor)
        data["karim"] = enroll(client, doctor, "كريم Karim Test", "karim@example.com", "01000000101")
        report = typed_initial(client, data["karim"], INITIAL)
        data["initial"] = UUID(report["report_id"])
        with SessionLocal() as db:
            original = db.get(PatientReportedVisitReport, data["initial"])
            data["original_story"] = json.dumps(original.report_json, sort_keys=True)
            job = db.query(PatientReportIndexingJob).filter_by(report_id=original.id).one()
            document = build_patient_report_document(db, original.id)
            assert job.status == "pending" and job.content_sha256 == document.content_sha256
            assert job.source_version == document.source_version
            assert original.confirmed_at.tzinfo is not None

    def missing():
        assert search(data["karim"]["patient_id"]) == []

    def initial_worker():
        worker()
        with SessionLocal() as db:
            vector = db.query(PatientReportEmbedding).filter_by(report_id=data["initial"]).one()
            assert str(vector.patient_id) == data["karim"]["patient_id"]
            assert str(vector.visit_id) == data["karim"]["visit_id"]
            assert db.query(PatientReportIndexingJob).filter_by(report_id=vector.report_id).one().status == "ready"
            assert db.execute(text("SELECT vector_dims(embedding) FROM patient_report_embeddings WHERE report_id=:id"), {"id": vector.report_id}).scalar_one() == 2048

    def followup():
        doctor_headers = login(client, "doctor@example.com")
        scheduled = checked(client.post("/api/v1/doctor/assistant/followups", headers=doctor_headers,
                            json={"source_report_id": str(data["initial"]), "delay_minutes": 1}), 201)
        state.clock_offset = timedelta(minutes=2)
        identity = data["karim"]
        session = checked(client.post(f'/api/v1/patient/followups/{scheduled["opportunity_id"]}/start', headers=identity["headers"]))["session"]
        assert session["conversation_type"] == "followup"
        for index, message in enumerate(FOLLOWUP):
            turn = checked(client.post("/api/v1/patient/onboarding/message", headers=identity["headers"], json={
                "session_id": session["session_id"], "client_request_id": f"postgres-followup-{index}", "message": message}))
        assert turn["ready_for_review"]
        confirmed = confirm(client, identity, session)
        data["followup"] = UUID(confirmed["report_id"])
        assert data["followup"] != data["initial"]
        with SessionLocal() as db:
            new = db.get(PatientReportedVisitReport, data["followup"])
            assert new.report_type == "followup" and new.parent_report_id == data["initial"]
            assert db.query(PatientReportIndexingJob).filter_by(report_id=new.id).one().status == "pending"
        worker()
        with SessionLocal() as db:
            reports = db.query(PatientReportedVisitReport).all()
            assert len(reports) == 2 and all(r.source == "patient_reported" and r.clinical_verification == "unverified" for r in reports)
            assert json.dumps(db.get(PatientReportedVisitReport, data["initial"]).report_json, sort_keys=True) == data["original_story"]
            assert [j.status for j in db.query(PatientReportIndexingJob)] == ["ready", "ready"]
            assert db.query(PatientReportEmbedding).count() == 2
            assert db.execute(text("SELECT min(vector_dims(embedding)),max(vector_dims(embedding)) FROM patient_report_embeddings")).one() == (2048, 2048)

    def idempotency():
        before_calls = provider.document_calls
        with SessionLocal() as db:
            # Actual PostgreSQL session timezone change, same UTC instants/hash.
            db.execute(text("SET LOCAL TIME ZONE 'Etc/GMT-2'"))
            for report in db.query(PatientReportedVisitReport):
                document = build_patient_report_document(db, report.id)
                job = db.query(PatientReportIndexingJob).filter_by(report_id=report.id).one()
                assert job.content_sha256 == document.content_sha256
                assert enqueue_patient_report_indexing(db, report).id == job.id
            db.commit()
        worker()
        assert provider.document_calls == before_calls
        with SessionLocal() as db:
            assert db.query(PatientReportEmbedding).count() == db.query(PatientReportIndexingJob).count() == 2

    def ranking():
        rows = search(data["karim"]["patient_id"])
        assert [row["report_id"] for row in rows] == [data["initial"], data["followup"]]
        assert abs(rows[0]["similarity"] - 1.0) < 1e-6 and abs(rows[1]["similarity"] - 0.6) < 1e-6
        assert len(search(data["karim"]["patient_id"], 1)) == 1
        query = "[" + ",".join(map(str, [1.0] + [0.0] * 2047)) + "]"
        with engine.connect() as db:
            raw = db.execute(text("SELECT report_id,1-(embedding <=> CAST(:query AS vector(2048))) AS similarity "
                "FROM patient_report_embeddings WHERE patient_id=:patient ORDER BY embedding <=> CAST(:query AS vector(2048))"),
                {"query": query, "patient": UUID(data["karim"]["patient_id"])}).all()
        assert [row[0] for row in raw] == [data["initial"], data["followup"]]
        result["retrieval"] = {"path": "postgresql_pgvector_cosine_operator", "sqlite_fallback": False,
            "ranking": [{"report_id": str(r["report_id"]), "similarity": r["similarity"]} for r in rows],
            "patient_id": data["karim"]["patient_id"]}

    def isolation():
        with SessionLocal() as db:
            clinic = db.query(ClinicStaffMembership).filter_by(user_id=data["doctor"]).one().clinic_id
            other = User(email="other-doctor@example.com", display_name="Synthetic Other Doctor", role=UserRole.DOCTOR,
                         password_hash=hash_password("SyntheticOnly123!"))
            db.add(other); db.flush()
            db.add(ClinicStaffMembership(clinic_id=clinic, user_id=other.id))
            db.add(DoctorProfile(user_id=other.id, specialty="باطنة"))
            data["other_doctor"] = str(other.id)
            db.commit()
        data["salma"] = enroll(client, data["other_doctor"], "سلمى Salma Test", "salma@example.com", "01000000102")
        data["salma_report"] = UUID(typed_initial(client, data["salma"], [SALMA_STORY])["report_id"])
        assert search(data["salma"]["patient_id"]) == []
        worker()
        assert {r["report_id"] for r in search(data["karim"]["patient_id"])} == {data["initial"], data["followup"]}
        salma = search(data["salma"]["patient_id"])
        assert [r["report_id"] for r in salma] == [data["salma_report"]] and abs(salma[0]["similarity"]) < 1e-6
        empty = enroll(client, str(data["doctor"]), "Empty Synthetic Patient", "empty@example.com", "01000000103")
        assert search(empty["patient_id"]) == []
        response = checked(client.post("/api/v1/patient/assistant/search", headers=data["karim"]["headers"], json={"question": "وجع البطن", "top_k": 5}))
        assert {UUID(r["report_id"]) for r in response["results"]} == {data["initial"], data["followup"]}

    def doctor_tool():
        with SessionLocal() as db:
            executor = DoctorAgentToolExecutor(db, data["doctor"], retrieval_service=retrieval)
            rows = asyncio.run(executor.execute("search_patient_reports", {"patient_id": data["karim"]["patient_id"], "query": "وجع بطن بعد الأكل", "search_mode": "semantic"}))
            assert rows["ok"] and rows["search_mode"] == "semantic"
            assert {UUID(r["report_id"]) for r in rows["records"]} == {data["initial"], data["followup"]}
            denied = asyncio.run(executor.execute("search_patient_reports", {"patient_id": data["salma"]["patient_id"], "query": "وجع بطن", "search_mode": "semantic"}))
            assert denied["code"] == "unauthorized_patient"
            unscoped = DoctorAgentToolExecutor(db, data["doctor"], retrieval_service=retrieval)
            assert asyncio.run(unscoped.execute("search_patient_reports", {"query": "وجع بطن", "search_mode": "semantic"}))["code"] == "patient_required"

    def agent():
        class ScriptedModel:
            async def create(self, **kwargs):
                assert kwargs.get("tools")
                results = [json.loads(m["content"]) for m in kwargs["messages"] if m["role"] == "tool"]
                if not results:
                    return completion(name="list_doctor_patients")
                if len(results) == 1:
                    assert all(p["patient_id"] != data["salma"]["patient_id"] for p in results[0]["patients"])
                    selected = next(p for p in results[0]["patients"] if p["patient_id"] == data["karim"]["patient_id"])
                    return completion(name="search_patient_reports", arguments={"patient_id": selected["patient_id"], "query": "وجع بطن بعد الأكل", "search_mode": "semantic"})
                records = results[-1]["records"]
                assert results[-1]["search_mode"] == "semantic"
                assert {UUID(r["report_id"]) for r in records} == {data["initial"], data["followup"]}
                assert "6/10" in records[0]["content"] and "3/10" in records[1]["content"]
                return completion(content=json.dumps({"answer": "كريم ذكر وجع بطن بعد الأكل، وفي المتابعة قال إن الألم خف من 6/10 إلى 3/10. ده كلام المريض وغير متحقق طبيًا.",
                    "source_visit_ids": [data["karim"]["visit_id"]], "abstained": False}, ensure_ascii=False))
        before = len(statements)
        with SessionLocal() as db:
            service = DoctorAgentService(client=SimpleNamespace(chat=SimpleNamespace(completions=ScriptedModel())), retrieval_service=retrieval)
            answer = asyncio.run(service.handle_doctor_agent_request(db, data["doctor"], DoctorAssistantIn(question="مين المريض اللي كان بيشتكي من وجع بطن بعد الأكل؟")))
        assert not answer.abstained and len(statements) > before
        assert set(answer.source_visit_ids) == {UUID(data["karim"]["visit_id"])}
        assert {s.report_id for s in answer.sources} == {data["initial"], data["followup"]}
        assert service.metrics["provider_calls"] == 3
        result["agent"] = {"model_selection": "scripted_fixture", "tool_rounds": 2, "provider_boundary_calls": 3,
            "tools": ["list_doctor_patients", "search_patient_reports:semantic"], "vector_path": "actual_pgvector",
            "source_report_ids": [str(s.report_id) for s in answer.sources], "grounded_fixture_answer": True}

    def stale():
        # Synthetic mutations only. Distinguish content-only from version-only.
        before = provider.document_calls
        with SessionLocal() as db:
            originals = [db.get(PatientReportedVisitReport, data[name]) for name in ("initial", "followup")]
            for report in originals:
                report.version += 1
                db.flush()
                enqueue_patient_report_indexing(db, report)
            db.commit()
            # Change actual disposable reports after valid jobs were committed.
            originals[0].report_json = {**originals[0].report_json,
                "symptom_duration": {"status": "reported", "mentioned": True, "values": ["5 أيام"],
                                     "evidence": ["خمسة أيام"], "source": "patient_reported", "clinical_verification": "unverified"}}
            originals[1].version += 1
            db.commit()
        worker(); worker()
        assert provider.document_calls == before
        with SessionLocal() as db:
            assert db.query(PatientReportIndexingJob).filter_by(status="superseded").count() == 2
            assert db.query(PatientReportEmbedding).count() == 3
        assert search(data["karim"]["patient_id"]) == []

    def historical():
        with SessionLocal() as db:
            report = db.get(PatientReportedVisitReport, data["salma_report"])
            existing = db.query(PatientReportIndexingJob).filter_by(report_id=report.id, status="ready").one()
            existing.status = "superseded"
            db.commit()
            assert enqueue_patient_report_indexing(db, report).id == existing.id
            saved = [(j.id, j.status, j.content_sha256) for j in db.query(PatientReportIndexingJob)]
        before = provider.document_calls
        worker()
        with SessionLocal() as db:
            assert [(j.id, j.status, j.content_sha256) for j in db.query(PatientReportIndexingJob).order_by(PatientReportIndexingJob.id)] == sorted(saved, key=lambda item: item[0])
        assert provider.document_calls == before
        result["historical_jobs"] = "not_revived_or_rehashed"

    steps = [schema, initial, missing, initial_worker, followup, idempotency, ranking, isolation, doctor_tool, agent, stale, historical]
    event.listen(engine, "before_cursor_execute", capture)
    try:
        with ExitStack() as stack:
            stack.enter_context(state.installed())
            stack.enter_context(patch.object(patient_report_indexing_service, "OpenRouterEmbeddingService", lambda *_: provider))
            stack.enter_context(patch.object(rag_indexing_service, "OpenRouterEmbeddingService", lambda *_: provider))
            stack.enter_context(patch.object(RagRetrievalService, "_cosine_similarity", side_effect=AssertionError("SQLite fallback forbidden")))
            client = stack.enter_context(TestClient(app))
            for check, step in zip(result["tests"], steps):
                try:
                    step()
                    check["status"] = "PASS"
                except Exception as error:
                    check.update(status="FAIL", **migration_error(error))
                    result["status"] = "FAIL"
                    break
            else:
                result.update(status="PASS", readiness="READY WITH LIMITATIONS")
            result["executed_vector_selects"] = len(statements)
            result["provider_fixture_calls"] = {"document": provider.document_calls, "query": provider.query_calls}
    finally:
        event.remove(engine, "before_cursor_execute", capture)
