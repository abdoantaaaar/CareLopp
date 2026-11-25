"""Read-only indexing-gap metadata. Never loads clinical JSON or patient identity."""
from __future__ import annotations

from hashlib import sha256
from types import SimpleNamespace

from sqlalchemy import text


def current_eligibility(metadata, config):
    from app.services.rag_access_policy import patient_allowed_for_rag
    settings = SimpleNamespace(
        rag_enabled=str(config.get("RAG_ENABLED", "false")).lower() == "true",
        careloop_environment=config.get("CARELOOP_ENVIRONMENT") or "development",
        rag_allow_authorized_development_data=str(config.get("RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA", "false")).lower() == "true",
    )
    patient = object() if metadata["patient_exists"] else None
    # Only the already-computed domain predicate is required by this policy.
    # Do not fetch or expose the patient's real email address.
    user = (SimpleNamespace(email="synthetic@example.com" if metadata["example_domain"] else "non-example.invalid")
            if metadata["portal_exists"] else None)
    return settings.rag_enabled and patient_allowed_for_rag(settings, patient, user)


def sanitized_finding(row, config):
    jobs, embeddings = int(row["job_count"]), int(row["embedding_count"])
    category = ("NO_INDEXING_JOB" if not jobs else "NO_CURRENT_MODEL_JOB" if not row["current_model_job_count"]
                else "NO_CURRENT_VERSION_JOB" if not row["current_version_job_count"]
                else "NO_EMBEDDING" if not embeddings else "INDEXED")
    return {
        "report_reference_sha256_prefix": sha256(str(row["report_id"]).encode()).hexdigest()[:16],
        "category": category, "report_type": row["report_type"], "source_version": row["version"],
        "report_source": row["source"], "clinical_verification": row["clinical_verification"],
        "session_status": row["session_status"], "session_stage": row["session_stage"],
        "session_conversation_type": row["session_conversation_type"],
        "job_count_all_models_versions": jobs, "current_model_job_count": row["current_model_job_count"],
        "current_version_job_count": row["current_version_job_count"], "embedding_count": embeddings,
        "patient_record_exists": row["patient_exists"], "portal_account_exists": row["portal_exists"],
        "portal_account_active": row["portal_active"], "active_doctor_link_exists": row["active_link"],
        "eligible_under_current_configuration": current_eligibility(row, config),
        "confirmed_before_first_retained_report_job": row["predates_first_job"],
        "related_audit_events": row.get("related_audit_events"),
        "historical_configuration_snapshot_available": False if row.get("related_audit_events") == 0 else None,
        "historical_omission_cause": "NOT_DETERMINABLE_FROM_INSPECTED_METADATA",
    }


def investigate(connection, config):
    model = config.get("OPENROUTER_EMBEDDING_MODEL") or "nvidia/nemotron-3.5-embed-1b:free"
    inventory = connection.execute(text("SELECT "
        "(SELECT count(*) FROM patient_reported_visit_reports),"
        "(SELECT count(*) FROM patient_report_indexing_jobs),"
        "(SELECT count(*) FROM patient_report_embeddings),"
        "(SELECT count(*) FROM patient_reported_visit_reports r WHERE NOT EXISTS "
        "(SELECT 1 FROM patient_report_indexing_jobs j WHERE j.report_id=r.id))")).one()
    audit_exists = connection.execute(text("SELECT to_regclass('public.audit_logs') IS NOT NULL")).scalar_one()
    audit_count = connection.execute(text("SELECT count(*) FROM public.audit_logs")).scalar_one() if audit_exists else None
    audit_expression = "(SELECT count(*) FROM public.audit_logs a WHERE a.entity_id=r.id)" if audit_exists else "NULL::bigint"
    rows = connection.execute(text("""
        SELECT r.id AS report_id,r.report_type,r.version,r.source,r.clinical_verification,
               s.status AS session_status,s.stage AS session_stage,s.conversation_type AS session_conversation_type,
               (p.id IS NOT NULL) AS patient_exists,(u.id IS NOT NULL) AS portal_exists,
               u.is_active AS portal_active,COALESCE(lower(u.email) LIKE '%@example.com',false) AS example_domain,
               EXISTS(SELECT 1 FROM doctor_patient_links l WHERE l.patient_id=r.patient_id AND l.is_active) AS active_link,
               (SELECT count(*) FROM patient_report_indexing_jobs j WHERE j.report_id=r.id) AS job_count,
               (SELECT count(*) FROM patient_report_indexing_jobs j WHERE j.report_id=r.id AND j.embedding_model=:model) AS current_model_job_count,
               (SELECT count(*) FROM patient_report_indexing_jobs j WHERE j.report_id=r.id AND j.embedding_model=:model AND j.source_version=r.version) AS current_version_job_count,
               (SELECT count(*) FROM patient_report_embeddings e WHERE e.report_id=r.id) AS embedding_count,
               r.confirmed_at < (SELECT min(created_at) FROM patient_report_indexing_jobs) AS predates_first_job,
               __AUDIT_COUNT__ AS related_audit_events
        FROM patient_reported_visit_reports r
        LEFT JOIN patient_records p ON p.id=r.patient_id
        LEFT JOIN users u ON u.id=p.portal_user_id
        LEFT JOIN patient_onboarding_sessions s ON s.id=r.session_id
        WHERE NOT EXISTS(SELECT 1 FROM patient_report_indexing_jobs j WHERE j.report_id=r.id AND j.embedding_model=:model AND j.source_version=r.version)
           OR NOT EXISTS(SELECT 1 FROM patient_report_embeddings e WHERE e.report_id=r.id)
        ORDER BY r.confirmed_at,r.id LIMIT 100
    """.replace("__AUDIT_COUNT__", audit_expression)), {"model": model}).mappings().all()
    return {
        "snapshot_counts": {"confirmed_reports": inventory[0], "indexing_jobs": inventory[1],
                            "report_embeddings": inventory[2], "reports_with_no_job_any_model": inventory[3]},
        "findings": [sanitized_finding(row, config) for row in rows],
        "findings_limit": 100, "current_rag_enabled": str(config.get("RAG_ENABLED", "false")).lower() == "true",
        "clinical_json_selected": False, "patient_identity_selected_for_output": False,
        "historical_jobs_modified": False, "automatic_recovery_performed": False,
        "audit_log_table_exists": audit_exists, "audit_log_row_count": audit_count,
    }
