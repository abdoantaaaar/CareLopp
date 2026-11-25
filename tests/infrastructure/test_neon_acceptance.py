"""Offline Neon branch isolation guards, no secrets/DB/provider network required."""
from __future__ import annotations

from contextlib import nullcontext
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import neon_branch_acceptance as neon
from postgres_acceptance_safety import IsolationError, validate_target


class NeonBranchTests(unittest.TestCase):
    def setUp(self):
        self.primary = validate_target("postgresql://owner@ep-parent-pooler.example.neon.tech/neondb", allow_neon=True)
        self.target = validate_target("postgresql://owner@ep-test.example.neon.tech/neondb", allow_neon=True)
        self.branches = [{"id": "br-test", "project_id": "project", "name": "careloop-rag-testing", "parent_id": None}]
        self.endpoints = [
            {"id": "ep-parent", "host": "ep-parent.example.neon.tech", "project_id": "project", "branch_id": "br-parent"},
            {"id": "ep-test", "host": "ep-test.example.neon.tech", "project_id": "project", "branch_id": "br-test"},
        ]

    def verify(self):
        return neon.verify_management_identity(self.primary, self.target, "project", "br-test", self.branches, self.endpoints)

    def test_independent_management_identity_allows_distinct_root_branch(self):
        evidence = self.verify()
        self.assertTrue(evidence["management_identity_verified"])
        self.assertEqual(evidence["parent_branch_id"], "br-parent")

    def test_default_non_neon_mode_still_rejects_neon(self):
        with self.assertRaises(IsolationError):
            validate_target(self.target.render_as_string())

    def test_pooler_and_direct_host_are_same_identity(self):
        self.target = self.primary.set(host="ep-parent.example.neon.tech")
        with self.assertRaises(IsolationError): self.verify()

    def test_different_endpoints_on_same_branch_are_rejected(self):
        self.endpoints[1]["branch_id"] = "br-parent"
        with self.assertRaises(IsolationError): self.verify()

    def test_cross_project_endpoint_and_branch_are_rejected(self):
        self.endpoints[1]["project_id"] = "other-project"
        with self.assertRaises(IsolationError): self.verify()

    def test_unknown_or_duplicate_endpoint_is_rejected(self):
        self.endpoints.append(dict(self.endpoints[1]))
        with self.assertRaises(IsolationError): self.verify()

    def test_test_name_alone_is_insufficient(self):
        self.branches[0]["id"] = "br-unattested"
        with self.assertRaises(IsolationError): self.verify()

    def test_default_protected_or_wrong_name_is_rejected(self):
        for field, value in (("default", True), ("primary", True), ("protected", True), ("name", "development")):
            with self.subTest(field=field):
                original = dict(self.branches[0])
                self.branches[0][field] = value
                with self.assertRaises(IsolationError): self.verify()
                self.branches[0] = original

    def test_unrelated_parent_or_database_is_rejected(self):
        self.branches[0]["parent_id"] = "br-other"
        with self.assertRaises(IsolationError): self.verify()
        self.branches[0]["parent_id"] = None
        self.target = self.target.set(database="different")
        with self.assertRaises(IsolationError): self.verify()

    def test_management_auth_or_path_missing_never_opens_http(self):
        with patch.object(neon.httpx, "Client") as client:
            for token, project in ((None, "project"), ("synthetic", "../wrong-path")):
                with self.assertRaises(IsolationError): neon.management_metadata(token, project)
            client.assert_not_called()

    def test_management_gets_are_authenticated_and_stay_on_fixed_api_origin(self):
        calls = []
        original = neon.httpx.Client
        def respond(request):
            calls.append((str(request.url), request.method))
            self.assertEqual(request.headers["Authorization"], "Bearer synthetic-only-fixture")
            payload = {"branches": self.branches} if request.url.path.endswith("/branches") else {"endpoints": self.endpoints}
            return neon.httpx.Response(200, json=payload)
        transport = neon.httpx.MockTransport(respond)
        with patch.object(neon.httpx, "Client", side_effect=lambda **kwargs: original(transport=transport, **kwargs)):
            branches, endpoints = neon.management_metadata("synthetic-only-fixture", "project")
        self.assertEqual(branches, self.branches)
        self.assertEqual(endpoints, self.endpoints)
        self.assertEqual(calls, [("https://console.neon.tech/api/v2/projects/project/branches", "GET"),
                                 ("https://console.neon.tech/api/v2/projects/project/endpoints", "GET")])

    def test_missing_acceptance_url_never_falls_back_to_database_url(self):
        parent = (ROOT / ".expo").resolve()
        self.assertTrue(parent.is_relative_to(ROOT))
        with tempfile.TemporaryDirectory(dir=parent) as folder:
            values = {"DATABASE_URL": self.primary.render_as_string(), "NEON_ACCEPTANCE_DATABASE_URL": "",
                      "NEON_PROJECT_ID": "", "NEON_TEST_BRANCH_ID": "", "NEON_API_KEY": ""}
            with patch.dict(os.environ, values), patch.object(neon, "OUTPUT", Path(folder) / "result.json"), patch.object(neon, "management_metadata") as metadata, patch.object(neon, "verify_branch_schema") as schema:
                self.assertEqual(neon.run_branch_acceptance(["test"]), 2)
                metadata.assert_not_called()
                schema.assert_not_called()

    def fake_schema_verification(self, *, count=0, target_hash="same", target_heads=None):
        class FakeConnection:
            dialect = SimpleNamespace(identifier_preparer=SimpleNamespace(quote_identifier=lambda name: '"' + name + '"'))
            def __enter__(self): return self
            def __exit__(self, *_): pass
            def execution_options(self, **kwargs): return self
            def begin(self): return nullcontext()
            def exec_driver_sql(self, sql):
                value = "on" if "transaction_read_only" in sql else "18.7" if "server_version" in sql else count
                return SimpleNamespace(scalar_one=lambda: value)
            def execute(self, _sql): return SimpleNamespace(scalar_one=lambda: "0.8.6")
        fake = SimpleNamespace(connect=lambda: FakeConnection(), dispose=lambda: None)
        snapshots = [("same", ["alembic_version", "users"], ["0010_patient_followup_rag"]),
                     (target_hash, ["alembic_version", "users"], [] if target_heads is None else target_heads)]
        with patch.object(neon, "create_engine", return_value=fake), patch.object(neon, "schema_snapshot", side_effect=snapshots):
            return neon.verify_branch_schema(self.primary, self.target)

    def test_schema_only_empty_branch_is_not_migration_replay(self):
        evidence = self.fake_schema_verification()
        self.assertEqual(evidence["migrations"]["status"], "SCHEMA_COMPATIBLE_NOT_REPLAYED")
        self.assertEqual(evidence["migrations"]["testing_heads"], [])
        self.assertEqual(evidence["migrations"]["fresh_migration_replay"], "NOT TESTED")

    def test_nonempty_testing_branch_is_rejected_before_app_import(self):
        with self.assertRaises(IsolationError): self.fake_schema_verification(count=1)

    def test_schema_mismatch_and_unknown_migration_head_are_rejected(self):
        with self.assertRaises(IsolationError): self.fake_schema_verification(target_hash="different")
        with self.assertRaises(IsolationError): self.fake_schema_verification(target_heads=["unexpected"])


if __name__ == "__main__":
    outcome = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(NeonBranchTests))
    destination = ROOT / "docs/testing/artifacts/neon-acceptance/branch-guard-tests.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps({"type": "offline_branch_guards", "executed": outcome.testsRun,
        "passed": outcome.testsRun - len(outcome.failures) - len(outcome.errors), "failed": len(outcome.failures),
        "errors": len(outcome.errors), "management_api_calls": 0, "postgresql_connections": 0}, indent=2), encoding="utf-8")
    raise SystemExit(0 if outcome.wasSuccessful() else 1)
