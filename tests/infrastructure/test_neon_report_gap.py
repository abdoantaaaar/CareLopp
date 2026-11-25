"""Metadata-only findings and actual RAG access policy; no database or network."""
import json
from pathlib import Path
import sys
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend"))
from neon_report_gap import current_eligibility, sanitized_finding


class ReportGapTests(unittest.TestCase):
    def setUp(self):
        self.config = {"RAG_ENABLED": "true", "CARELOOP_ENVIRONMENT": "development", "RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA": "true"}
        self.row = dict(report_id=uuid4(), report_type="initial", version=1, source="patient_reported",
            clinical_verification="unverified", session_status="completed", session_stage="completed",
            session_conversation_type="initial", job_count=0, embedding_count=0,
            current_model_job_count=0, current_version_job_count=0, patient_exists=True,
            portal_exists=True, portal_active=True, example_domain=False, active_link=True,
            predates_first_job=True, related_audit_events=0)

    def test_missing_job_is_distinct_from_current_eligibility(self):
        result = sanitized_finding(self.row, self.config)
        self.assertEqual(result["category"], "NO_INDEXING_JOB")
        self.assertTrue(result["eligible_under_current_configuration"])
        self.assertEqual(result["historical_omission_cause"], "NOT_DETERMINABLE_FROM_INSPECTED_METADATA")

    def test_current_disabled_flag_does_not_invent_historical_cause(self):
        result = sanitized_finding(self.row, {**self.config, "RAG_ENABLED": "false"})
        self.assertFalse(result["eligible_under_current_configuration"])
        self.assertEqual(result["historical_omission_cause"], "NOT_DETERMINABLE_FROM_INSPECTED_METADATA")

    def test_development_override_never_applies_to_production(self):
        self.assertFalse(current_eligibility(self.row, {**self.config, "CARELOOP_ENVIRONMENT": "production"}))

    def test_example_account_uses_existing_synthetic_policy(self):
        self.row["example_domain"] = True
        self.assertTrue(current_eligibility(self.row, {**self.config, "CARELOOP_ENVIRONMENT": "test", "RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA": "false"}))

    def test_missing_patient_and_missing_portal_follow_actual_policy(self):
        self.row["patient_exists"] = False
        self.assertFalse(current_eligibility(self.row, self.config))
        self.row.update(patient_exists=True, portal_exists=False)
        self.assertTrue(current_eligibility(self.row, self.config))

    def test_other_model_or_version_is_not_reported_as_absent_job(self):
        self.row.update(job_count=1)
        self.assertEqual(sanitized_finding(self.row, self.config)["category"], "NO_CURRENT_MODEL_JOB")
        self.row.update(current_model_job_count=1)
        self.assertEqual(sanitized_finding(self.row, self.config)["category"], "NO_CURRENT_VERSION_JOB")
        self.row.update(current_version_job_count=1)
        self.assertEqual(sanitized_finding(self.row, self.config)["category"], "NO_EMBEDDING")

    def test_unknown_history_and_timing_remain_unknown(self):
        self.row.update(related_audit_events=None, predates_first_job=None)
        result = sanitized_finding(self.row, self.config)
        self.assertIsNone(result["historical_configuration_snapshot_available"])
        self.assertIsNone(result["confirmed_before_first_retained_report_job"])

    def test_only_sanitized_fields_are_exposed(self):
        self.row.update(patient_name="PRIVATE_FIXTURE_NAME", transcript="PRIVATE_FIXTURE_STORY")
        data = json.dumps(sanitized_finding(self.row, self.config))
        self.assertNotIn("PRIVATE_FIXTURE", data)
        self.assertNotIn(str(self.row["report_id"]), data)
        self.assertEqual(len(sanitized_finding(self.row, self.config)["report_reference_sha256_prefix"]), 16)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ReportGapTests))
    output = ROOT / "docs/testing/artifacts/neon-acceptance/report-gap-tests.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"executed": result.testsRun, "passed": result.testsRun-len(result.failures)-len(result.errors),
        "failed": len(result.failures), "errors": len(result.errors), "database_connections": 0}, indent=2), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
