# APP-01 fix and regression verification

Date: 2026-11-18, Africa/Cairo. Scope: patient-report timestamp serialization only.

## Result

**APP-01: FIXED AND REGRESSION-VERIFIED on disposable SQLite.**
Full backend suite: **273/273 PASS** (the original 257 plus 16 new cases).
Browser verification: **12/12 PASS**, zero runtime errors.
Actual PostgreSQL/pgvector acceptance: **BLOCKED**. AI evaluation: **not started**.

## Confirmed cause and minimal fix

The real confirmation flow in `PatientOnboardingConversationManager.confirm()`
flushes the new report, enqueues its indexing job, then commits. The worker builds
the document again in a separate session. Previously, the document builder called
`isoformat()` directly on both `confirmed_at` and `visit_date`. SQLite strips
timezone information on persistence, so the same UTC timestamp lost its `+00:00`
suffix after reload. The JSON and SHA256 changed although the report version and
clinical information did not. The worker correctly rejected the mismatched hash;
the defect was the noncanonical input to that comparison.

`patient_report_document_service._utc_timestamp()` now serializes both stored
timestamps as UTC ISO8601 with `+00:00`. Aware timestamps are converted to UTC;
naive stored timestamps receive the UTC timezone without changing their clock
fields. JSON sorting, SHA256, source versions and both worker freshness checks
are unchanged. No worker bypass, forced success or schema change was introduced.

The naive-as-UTC rule is based on the existing **stored timestamp** contract:
`models/entities.py::utcnow()` produces UTC, the visit intake API normalizes
incoming dates to UTC, `clinic_workflow._stored_utc()` treats reloaded naive dates
as UTC, and `onboarding_manager._as_utc()` uses the same convention. Incoming
timezone-naive user dates have a separate Cairo interpretation at intake; this
fix does not apply that input conversion a second time to stored dates. Raw
non-UTC aware values persisted directly into SQLite without intake normalization
cannot retain their offsets; that unsupported write path is not newly supported.

| Representation of the same instant | Previous serialization | New serialization |
| --- | --- | --- |
| UTC aware | `2026-11-18T09:10:11.123456+00:00` | unchanged |
| SQLite stored UTC, naive on reload | `2026-11-18T09:10:11.123456` | `2026-11-18T09:10:11.123456+00:00` |
| Aware at UTC+02:00 | `2026-11-18T11:10:11.123456+02:00` | `2026-11-18T09:10:11.123456+00:00` |

Before fixing, the isolated original regression failed with `status=superseded`,
`source_version_changed=false`, `document_hash_changed_after_commit=true`.
After fixing, the same API confirmation/worker path reaches `ready`, with
unchanged version/hash after reload and one linked 2048-dimensional embedding.
Evidence: [baseline XML](artifacts/app01/baseline.xml),
[passing regression XML](artifacts/app01/regression.xml),
[indexing evidence](artifacts/app01/automatic-indexing.json).

## Exact source and documentation changes

- `backend/app/services/patient_report_document_service.py`: one UTC serializer,
  used for the two timestamp fields in the deterministic document.
- `backend/tests/test_patient_report_indexing.py`: 16 additional regression cases.
- `backend/tests/test_system_e2e.py`: strengthen the original automatic-enqueue
  assertion, remove its obsolete expected-failure comment, and write current
  APP-01 indexing/retrieval artifacts separately from the historical audit.
- `docs/testing/CARELOOP_APP01_FIX_REPORT.md`: this report.
- `docs/testing/CARELOOP_AUTOMATED_E2E_REPORT.md`: link to the subsequent fix;
  retain the original audit's results as historical evidence.

Execution evidence is under `docs/testing/artifacts/app01/`. Historical artifact
snapshots are under its `before/` directory. No authentication, Doctor Agent,
voice, follow-up scheduling, frontend, provider configuration or migration code
was changed. No existing clinical database or provider was accessed.

## Existing queued-job compatibility

The old document format was not uniform: it depended on whether each datetime
was still aware in the identity map or had been reloaded. Compatibility is
therefore evaluated per stored hash, rather than assuming all old jobs are safe.

- Old documents already containing UTC `+00:00` for **both** fields retain the
  same bytes and hash. Their unchanged pending jobs can reach `ready` normally.
- Old documents with naive, mixed naive/aware, or non-UTC-offset timestamp strings
  can have a different hash. Those pending jobs remain subject to the existing
  freshness checks and can become `superseded`. The fix does not rewrite their
  hashes or convert old `superseded` jobs to `ready`.
- Already-`superseded` jobs are never revived automatically, even if their stored
  hash now matches the canonical document. In that matching-hash case the enqueue
  function returns the existing job, rather than resetting its status. Recovery
  of such historical statuses needs a separately reviewed operator action; this
  fix neither performs one nor claims ordinary enqueue resets those jobs.
- For an incompatible old job, an intentional call to the existing
  `enqueue_patient_report_indexing(db, report, settings)` creates the canonical
  work item. It is not an automatic backfill. The tests simulate that call only
  on disposable data and prove one vector per report/model, with no duplicate
  embedding call when the canonical job is already ready.
- Existing ready embeddings are not rewritten by this fix. Any deliberate
  reindex uses the existing upsert by report/model. Source-version and hash
  checks still reject genuinely changed reports before and after embedding.

No inspection, repair or backfill of queued jobs in Neon was performed.

## Executed tests

All backend execution uses the existing isolated runner: a fresh SQLite file,
no backend `.env`, empty provider keys and a non-loopback socket block. The
browser harness separately creates a marked disposable SQLite environment and
runs the real API and polling worker with provider fixtures.

| Check | Actual result |
| --- | --- |
| Original regression before fix | 1 failed, 256 deselected; reproduced `superseded` |
| Original regression after fix, run first | 1 passed, 256 deselected |
| New timestamp/indexing cases plus existing SQLite retrieval control | 17 passed, 256 deselected |
| Complete isolated backend suite | 273 passed, 0 failed/errors/skipped; 462.39 seconds, 1 deprecation warning |
| Existing isolated browser suite | 12 passed, 0 failed/blocked, 0 runtime errors |
| TypeScript `npx tsc --noEmit` | PASS, exit 0 |
| Expo `npx expo lint` | PASS, exit 0 |
| Actual PostgreSQL, VECTOR(2048), SQL cosine query | BLOCKED; not executed |
| External AI/provider calls | Not executed |

The full run includes 7 existing `test_rag` cases, 1 worker failure-sanitization
case, 9 embedding-contract cases, all 16 new APP-01 cases and all 3 system
integration cases. These are included in the 273 total, not additional tests.
The warning is the existing Starlette/AnyIO `BlockingPortal` deprecation.
See [full pytest XML](artifacts/app01/backend-full.xml),
[targeted XML](artifacts/app01/targeted.xml) and
[verification summary](artifacts/app01/verification-summary.json).

The 16 new cases cover UTC/positive/negative/fractional offsets, naive stored UTC,
zero/nonzero microseconds, actual SQLite commit/reload, patient/visit linkage and
unchanged report contents/provenance, ready-vector persistence, enqueue and worker
idempotency, independent hash/version invalidation, changes during the embedding
call, and compatible/incompatible legacy hashes. The original system regression
uses the actual patient confirmation endpoint, without repairing its jobs.
SQLite vectors use JSON storage and Python cosine retrieval with mocked
2048-dimensional vectors; this is **not** actual pgvector or real-model evidence.

The browser run used the real confirmation endpoints and the normal development
server's polling worker. Its final database snapshot contained **2 confirmed
reports, 2 embeddings, 2 jobs both `ready`, dimensions `[2048, 2048]`**. Initial
and follow-up reports therefore indexed automatically without explicit manual
enqueue. The existing 12 scenarios also passed patient confirmation, timeline,
doctor text/voice, protected prescription modal, scheduling and network recovery
checks. Provider fixtures received 7 patient STT, 3 doctor STT and 13 TTS calls;
these are not live-provider tests. See [browser evidence](artifacts/app01/browser-e2e.json).
Test ports 8821/8084 were verified closed afterward.

## PostgreSQL blocker and boundary

Read-only inventory found no Docker CLI/Desktop, PostgreSQL server binaries on
PATH/in the inspected Program Files or Conda locations, or installed WSL runtime.
No verified disposable PostgreSQL/pgvector runtime was available. See
[inventory](artifacts/app01/postgres-environment.json). No migration was run.

Before claiming full database acceptance, provision a fresh disposable local
PostgreSQL instance with pgvector, verify its unique disposable identity, and
execute confirmation -> automatic enqueue -> actual worker -> VECTOR(2048)
storage -> SQL cosine retrieval. Use provider fixtures and never the existing
Neon URL. Do not interpret the migration-only provisioning script as completion
of those application acceptance checks. Live AI accuracy/evaluation remains a
separate explicitly requested phase; it was not started here.

## Commands executed

From `A:\CareLoop\CareLoopAI`, using the existing Conda environment:

```powershell
conda activate careloop-ai
# Before the fix (expected and observed failure):
python scripts/run-isolated-backend-tests.py -k system_automatic_indexing --tb=short --junitxml=A:/CareLoop/CareLoopAI/docs/testing/artifacts/app01/baseline.xml
# After the fix, first regression:
python scripts/run-isolated-backend-tests.py -k system_automatic_indexing --tb=short --junitxml=A:/CareLoop/CareLoopAI/docs/testing/artifacts/app01/regression.xml
python scripts/run-isolated-backend-tests.py -k 'patient_report_indexing or system_committed_reports' --tb=short --junitxml=A:/CareLoop/CareLoopAI/docs/testing/artifacts/app01/targeted.xml
python scripts/run-isolated-backend-tests.py --tb=short --junitxml=A:/CareLoop/CareLoopAI/docs/testing/artifacts/app01/backend-full.xml
python scripts/run-isolated-browser-e2e.py
npx tsc --noEmit
npx expo lint
```

Python commands were invoked through
`C:\Users\Administrator\miniconda3\envs\careloop-ai\python.exe`.
Browser test service ports are 8821/8084. The harness closes its own processes
and deletes its temporary database after execution; existing development
services are not stopped. Current APP-01 browser artifacts are copied into
`artifacts/app01/`, and historical root artifacts are preserved.
