"""APP-01: actual disposable SQLite transactions, mocked embeddings, no providers."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from hashlib import sha256

import pytest

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import (
    DoctorPatientLink, PatientOnboardingSession, PatientRecord, PatientReportEmbedding,
    PatientReportIndexingJob, PatientReportedVisitReport, User, UserRole, Visit,
)
from app.services.patient_report_document_service import _utc_timestamp, build_patient_report_document
from app.services.patient_report_indexing_service import enqueue_patient_report_indexing, process_next_patient_report_job


UTC_TIME = datetime(2026, 11, 18, 9, 10, 11, 123456, tzinfo=timezone.utc)
STORY = {
    "chief_complaint": {
        "status": "reported", "value": "ألم في البطن", "evidence": ["بطني بتوجعني"],
        "source": "patient_reported", "clinical_verification": "unverified",
    },
}


class CountingEmbeddings:
    def __init__(self, during_embedding=None):
        self.calls = 0
        self.during_embedding = during_embedding

    async def generate_document_embedding(self, text):
        self.calls += 1
        assert json.loads(text)["clinical_verification"] == "unverified"
        if self.during_embedding:
            self.during_embedding()
        return [1.0] + [0.0] * 2047


@pytest.fixture
def source():
    """Keep the report uncommitted so enqueue uses real aware ORM timestamps."""
    config = get_settings().model_copy(update={"rag_enabled": True, "careloop_environment": "test"})
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(email="doctor@example.com").one()
        user = User(email="indexing@example.com", display_name="Synthetic Patient",
                    role=UserRole.PATIENT, password_hash="not-used-by-this-test")
        db.add(user)
        db.flush()
        patient = PatientRecord(full_name="Synthetic Patient", portal_user_id=user.id,
                                created_by_doctor_id=doctor.id)
        db.add(patient)
        db.flush()
        db.add(DoctorPatientLink(doctor_id=doctor.id, patient_id=patient.id))
        visit = Visit(doctor_id=doctor.id, patient_id=patient.id, visit_date=UTC_TIME, is_synthetic=True)
        db.add(visit)
        db.flush()
        session = PatientOnboardingSession(patient_id=patient.id, visit_id=visit.id,
                                           status="completed", opening_message="Synthetic fixture")
        db.add(session)
        db.flush()
        report = PatientReportedVisitReport(session_id=session.id, patient_id=patient.id,
                                            visit_id=visit.id, report_json=STORY, confirmed_at=UTC_TIME)
        db.add(report)
        db.flush()
        yield db, report, visit, config


def run_worker(provider, config):
    return asyncio.run(process_next_patient_report_job(provider, config))


@pytest.mark.parametrize("offset", [0, 2, -4, 5.5])
def test_aware_timestamp_serialization_uses_the_same_utc_instant(offset):
    aware = UTC_TIME.astimezone(timezone(timedelta(hours=offset)))
    assert _utc_timestamp(aware) == "2026-11-18T09:10:11.123456+00:00"
    # A naive *stored* timestamp means UTC, never the host's local timezone.
    assert _utc_timestamp(UTC_TIME.replace(tzinfo=None)) == _utc_timestamp(aware)


@pytest.mark.parametrize("naive", [False, True], ids=["aware-utc", "stored-naive-utc"])
@pytest.mark.parametrize("microsecond", [0, 123456])
def test_sqlite_commit_reload_preserves_document_hash_and_patient_attribution(source, naive, microsecond):
    db, report, visit, config = source
    timestamp = UTC_TIME.replace(microsecond=microsecond)
    report.confirmed_at = timestamp.replace(tzinfo=None) if naive else timestamp
    visit.visit_date = report.confirmed_at - timedelta(days=1)
    before = build_patient_report_document(db, report.id)
    job = enqueue_patient_report_indexing(db, report, config)
    assert job is not None
    db.flush()
    assert job.status == "pending" and job.content_sha256 == before.content_sha256
    report_id, patient_id, visit_id = report.id, report.patient_id, report.visit_id
    db.commit()
    with SessionLocal() as reloaded:
        saved = reloaded.get(PatientReportedVisitReport, report_id)
        saved_visit = reloaded.get(Visit, visit_id)
        assert saved.confirmed_at.tzinfo is None and saved_visit.visit_date.tzinfo is None
        after = build_patient_report_document(reloaded, report_id)
        assert after == before
        assert (after.patient_id, after.visit_id) == (patient_id, visit_id)
        payload = json.loads(after.content)
        assert payload["story"] == STORY == saved.report_json
        assert payload["source"] == saved.source == "patient_reported"
        assert payload["clinical_verification"] == saved.clinical_verification == "unverified"
        assert payload["report_date"] == timestamp.isoformat()
        assert payload["visit_date"] == (timestamp - timedelta(days=1)).isoformat()


def test_worker_ready_vector_and_repeated_enqueue_are_idempotent(source):
    db, report, visit, config = source
    before = build_patient_report_document(db, report.id)
    job = enqueue_patient_report_indexing(db, report, config)
    db.commit()
    provider = CountingEmbeddings()
    assert run_worker(provider, config)
    with SessionLocal() as check:
        saved_job = check.get(PatientReportIndexingJob, job.id)
        assert saved_job.status == "ready" and saved_job.attempts == 1
        vector = check.query(PatientReportEmbedding).one()
        vector_id = vector.id
        assert len(vector.embedding) == 2048 and vector.is_active
        assert (vector.report_id, vector.visit_id, vector.patient_id) == (report.id, visit.id, report.patient_id)
        assert vector.content == before.content and vector.content_sha256 == before.content_sha256
        assert vector.source_version == report.version
        same_job = enqueue_patient_report_indexing(check, check.get(PatientReportedVisitReport, report.id), config)
        assert same_job.id == job.id
        check.commit()
    assert not run_worker(provider, config)
    assert provider.calls == 1
    with SessionLocal() as check:
        assert check.query(PatientReportIndexingJob).count() == 1
        assert check.query(PatientReportEmbedding).one().id == vector_id


@pytest.mark.parametrize("change", ["content", "version"])
def test_real_changes_supersede_pending_jobs_without_embedding(source, change):
    db, report, _, config = source
    original = build_patient_report_document(db, report.id)
    job = enqueue_patient_report_indexing(db, report, config)
    db.commit()
    with SessionLocal() as edit:
        changed = edit.get(PatientReportedVisitReport, report.id)
        if change == "content":
            changed.report_json = {**STORY, "symptom_duration": {"status": "reported", "value": "5 أيام"}}
        else:
            changed.version += 1
        edit.commit()
        current = build_patient_report_document(edit, report.id)
        assert (current.content_sha256 != original.content_sha256) == (change == "content")
        assert (current.source_version != original.source_version) == (change == "version")
    provider = CountingEmbeddings()
    assert run_worker(provider, config) and provider.calls == 0
    with SessionLocal() as check:
        assert check.get(PatientReportIndexingJob, job.id).status == "superseded"
        assert check.query(PatientReportEmbedding).count() == 0
        replacement = enqueue_patient_report_indexing(check, check.get(PatientReportedVisitReport, report.id), config)
        check.commit()
        assert replacement.id != job.id
    assert run_worker(provider, config) and provider.calls == 1
    with SessionLocal() as check:
        assert check.get(PatientReportIndexingJob, replacement.id).status == "ready"
        assert check.query(PatientReportEmbedding).one().source_version == current.source_version


@pytest.mark.parametrize("change", ["content", "version"])
def test_change_during_provider_call_still_supersedes_job(source, change):
    db, report, _, config = source
    job = enqueue_patient_report_indexing(db, report, config)
    db.commit()

    def mutate_after_first_freshness_check():
        with SessionLocal() as edit:
            changed = edit.get(PatientReportedVisitReport, report.id)
            if change == "content":
                changed.report_json = {**STORY, "symptom_duration": {"status": "reported", "value": "5 أيام"}}
            else:
                changed.version += 1
            edit.commit()

    provider = CountingEmbeddings(mutate_after_first_freshness_check)
    assert run_worker(provider, config) and provider.calls == 1
    with SessionLocal() as check:
        assert check.get(PatientReportIndexingJob, job.id).status == "superseded"
        assert check.query(PatientReportEmbedding).count() == 0


@pytest.mark.parametrize("legacy_form", ["utc", "mixed", "naive"])
def test_legacy_hashes_are_not_trusted_or_silently_rewritten(source, legacy_form):
    db, report, visit, config = source
    canonical = build_patient_report_document(db, report.id)
    payload = json.loads(canonical.content)
    # Reproduce the old serializer, including a common mixed pre-commit state:
    # newly created aware report, but a visit reloaded from SQLite without tzinfo.
    payload["report_date"] = (report.confirmed_at.replace(tzinfo=None) if legacy_form == "naive" else report.confirmed_at).isoformat()
    payload["visit_date"] = (visit.visit_date if legacy_form == "utc" else visit.visit_date.replace(tzinfo=None)).isoformat()
    legacy_hash = sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    job = PatientReportIndexingJob(report_id=report.id, visit_id=visit.id, patient_id=report.patient_id,
                                   embedding_model=config.openrouter_embedding_model,
                                   source_version=report.version, content_sha256=legacy_hash)
    db.add(job)
    db.commit()
    provider = CountingEmbeddings()
    assert run_worker(provider, config)
    compatible = legacy_form == "utc"
    with SessionLocal() as check:
        original_job = check.get(PatientReportIndexingJob, job.id)
        assert original_job.content_sha256 == legacy_hash
        assert original_job.status == ("ready" if compatible else "superseded")
        assert provider.calls == int(compatible)
        # Explicit re-enqueue uses the existing API and the canonical document.
        replacement = enqueue_patient_report_indexing(check, check.get(PatientReportedVisitReport, report.id), config)
        check.commit()
        assert (replacement.id == job.id) == compatible
    assert run_worker(provider, config) == (not compatible)
    with SessionLocal() as check:
        vector = check.query(PatientReportEmbedding).one()
        assert vector.content == canonical.content and len(vector.embedding) == 2048
        assert check.get(PatientReportIndexingJob, replacement.id).status == "ready"
        assert provider.calls == 1
