# CareLoop — actual Neon PostgreSQL / pgvector verification

Date: **2026-11-18, Africa/Cairo**.

**Existing-Neon read-only verification: 12/12 PASS.**
**New synthetic write-pipeline verification: BLOCKED.**
**AI Evaluation readiness: NOT READY. AI Evaluation has not started.**

**Latest completion attempt:** the dedicated configuration is still unavailable,
so the existing branch command again stopped before connecting to a test branch.
The requested targeted report/job discrepancy investigation succeeded; see
[Section 13](#13-final-completion-attempt-and-report-count-investigation).
The completed 12-check read-only audit was not repeated.

Actual PostgreSQL queries were executed against the configured Neon application
database. Docker was neither required nor installed. This advances the previous
PostgreSQL report, which had no executed PostgreSQL evidence; it does not turn
the unexecuted initial/follow-up write tests into passes.

## 1. Environment and database identity

| Observation | Actual result |
| --- | --- |
| Database name | `neondb` |
| Server | PostgreSQL **18.7 (a21afb5)**, aarch64 |
| SQLAlchemy dialect / driver | `postgresql` / `psycopg` |
| Current configured connection | Existing Neon **pooler** endpoint; credentials/hostname/URI omitted |
| Direct database URL | Not configured in the inspected local file |
| pgvector extension | **0.8.6** |
| Current Alembic revision | **`0010_patient_followup_rag`**, matching source head |
| Actual branch used for read-only checks | Branch behind the existing application endpoint |
| Management branch name/project ID | **Unknown**, not independently available through a management integration |
| Separate testing branch | Not created or connected |

The SQL transaction was server-enforced **READ ONLY** at repeatable-read
isolation, checked before and after the tests. Each independent check used a
savepoint; application-service checks used their own scoped ORM session.
The script reports counts and metadata only, with no patient names, email
addresses, histories, transcripts, vectors or source content in artifacts.

Evidence: [read-only checks](artifacts/neon-acceptance/read-only.json).

## 2. Existing data and job counts

All numbers below come from the completed read-only snapshot, not mock fixtures.

| Item | Count |
| --- | ---: |
| Users | 11 |
| Patient records | 10 |
| Visits | 15 |
| Approved clinical visits | 2 |
| Confirmed patient reports | 8 |
| Initial / follow-up reports | 4 / 4 |
| Stored visit embeddings | 1 |
| Stored report embeddings | 7 |
| Documents in `documents` | 0 |

| Job table | Ready | Pending | Processing | Superseded | Failed |
| --- | ---: | ---: | ---: | ---: | ---: |
| `rag_indexing_jobs` | 1 | 0 | 0 | 2 | 0 |
| `patient_report_indexing_jobs` | 7 | 0 | 0 | 0 | 0 |
| **Total** | **8** | **0** | **0** | **2** | **0** |

The eight ready jobs have **zero missing vector rows, zero patient-link
mismatches and zero job-versus-vector hash/source-version mismatches**. This is
metadata linkage verification. It does not mean the document hash was rebuilt
from current clinical text in this task. Eight reports versus seven report jobs
is an observation; it is not enough to diagnose why one report was not queued.
No report was retroactively enqueued, and neither historical superseded job was
repaired or processed.

Any future recovery needs read-only per-job inspection and private canonical-hash/
version comparison, exclusion of genuinely superseded sources and already-current
vectors, a dry-run list of eligible IDs/actions, then explicit approval of that
list before writes. Do not bulk-reset statuses or mark jobs `ready` manually.

Local configuration reports `RAG_ENABLED=true` and
`RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA=true`. The existing polling worker calls
the patient-report job service and then the visit job service. No worker was
started against this database, and no unrelated queued work was consumed.

## 3. Schema, vector storage and actual cosine queries

The required embedding and job tables exist. PostgreSQL catalog queries confirm:

- `visit_embeddings.embedding`: **`vector(2048)`**.
- `patient_report_embeddings.embedding`: **`vector(2048)`**.
- `vector_dims()` returned **2048** for the one stored visit vector and all seven
  stored report vectors.
- All eight nonzero active stored vectors have self-cosine distance **0.0** using
  the actual PostgreSQL `<=>` operator, without reading their vector values into
  logs or sending them to an AI provider.

A separate read-only `SELECT` CTE supplied controlled 2048-dimensional vectors,
without inserting them into any table:

| Synthetic SQL label | Expected similarity | Actual PostgreSQL similarity |
| --- | ---: | ---: |
| initial | 1.0 | 1.0 |
| followup | 0.6 | 0.6000000238418579 |
| unrelated | 0.0 | 0.0 |

Ranking and dimensions passed the numerical assertions. This proves actual
pgvector casting, dimensionality and cosine calculation. Those CTE values were
**not persisted** and do not constitute new report/vector storage acceptance.
Nemotron semantic quality was not evaluated.

## 4. Real application retrieval and Doctor Agent tool

The script selected an existing authorized doctor/patient link whose patient had
**no embedding rows in either embedding table**. This allowed service execution
without consuming unverified existing clinical source content.

Executed successfully:

1. Real `RagRetrievalService.search_patient_history()` with an injected
   deterministic query-embedding provider.
2. Two actual PostgreSQL cosine-select queries, returning **zero sources**.
3. The SQLite cosine helper patched to raise, ruling out its use as a fallback.
4. Real `DoctorAgentToolExecutor.execute("search_patient_reports", ...)` with
   `search_mode="semantic"` for the authorized patient: `ok=true`, zero records.
5. The same executor with a new, unlinked UUID: **`unauthorized_patient`**.

No GPT-OSS call was made in these read-only checks. A complete mocked model tool
loop consuming **nonempty synthetic PostgreSQL evidence**, initial/follow-up
ranking and new patient isolation remain blocked pending the testing branch.
The empty-scope passes must not be described as proof of those nonempty flows.

## 5. Data classification and why writes were not attempted

The owner authorized inspection and conditionally authorized controlled writes.
The current dataset could not be independently established to contain only
synthetic information: all 15 visits have `is_synthetic=false`, and all 10 patient
records lack the example-domain account evidence used by the test fixtures.

These aggregate observations prove **neither that the data is real nor that it
is synthetic**. No patient content was exported for manual classification. The
task's condition for writing/cloning the current dataset was therefore not met.
No synthetic patient was added to this database, no schema was changed, and no
migration or worker was run on it. The application database URL remains unchanged.

A **schema-only Neon branch** is the appropriate next environment: it copies
structure without patient rows. Neon documents that these are independent root
branches, so the testing branch can legitimately have no `parent_id` in metadata.
[Neon schema-only branching](https://neon.com/docs/guides/branching-schema-only).

## 6. Management capability and branch isolation

No Neon connector was exposed in the available tool inventory. Neither `neon`
nor `neonctl` was on PATH. The inspected current-user Neon credential directories
were absent, and no `NEON_API_KEY`, project ID or testing URL was configured in
the inspected environment/local backend configuration. Database-role credentials
alone were not treated as authenticated Neon management access.

Automatic branch creation was unavailable. No project, compute, paid resource,
API key or branch was created. The original dataset was not cloned.

The existing harness now provides an explicit, fail-closed alternative:

```powershell
python scripts/provision-disposable-postgres.py --neon-branch --acceptance
```

It requires **all** of these dedicated session variables:

- `NEON_ACCEPTANCE_DATABASE_URL`: testing branch only; never defaults to `DATABASE_URL`.
- `NEON_PROJECT_ID`.
- `NEON_TEST_BRANCH_ID`.
- `NEON_API_KEY`: authenticated management access, never written to reports.

Before application imports/writes, it independently GETs branch and endpoint
metadata from the fixed Neon Management API origin, maps the original and test
URLs to the selected project, and requires distinct endpoint **and branch IDs**.
Pooler/direct aliases of the same endpoint are treated as the same identity.
The target must be the dedicated `careloop-rag-testing` branch, non-default and
unprotected, with acceptable lineage. It must have the same database name and
matching column/constraint schema fingerprint as the inspected parent. All its
application tables must be empty. A name, URL or environment flag alone cannot
enable the mode. Existing Docker and non-Neon modes retain their original guards.

No migration is executed by Neon branch mode. A schema-only branch may have an
empty `alembic_version` table; this is reported as
`SCHEMA_COMPATIBLE_NOT_REPLAYED`, with parent/target heads recorded, not stamped
or called a successful clean migration replay. Nonempty/mismatched test branches
are rejected rather than cleaned. The branch mode is prepared and guard-tested,
but its live Management API and write path are **not executed**.

Actual branch-mode invocation: **BLOCKED, exit 2**, missing the four variables.
See [branch result](artifacts/neon-acceptance/branch-result.json) and
[capabilities](artifacts/neon-acceptance/management-capabilities.json).

## 7. Automatic indexing and follow-up acceptance boundary

Existing persistence is observable: seven report vectors and seven ready report
jobs exist, with matching metadata. This task did **not** create those records.

Fresh initial confirmation -> automatic job -> real worker -> injected vector ->
`ready`, followed by a separate 3/10 follow-up and independent vector, was **not
executed on Neon**. Nor were new-vector idempotency, deliberate stale-source
changes or a full model-directed grounded answer tested there.

All 12 isolated-branch acceptance groups remain BLOCKED on that target. Their
read-only counterparts for schema, actual cosine math, stored dimensions and
empty authorized retrieval were independently executed on the existing database
as described above. The distinction is intentional; no write pass is inferred
from existing rows or from previous SQLite results.

## 8. Migration status

- Existing database: revision **`0010_patient_followup_rag`**, expected tables and
  vector types verified by read-only queries. **No migrations replayed**.
- Copied/schema-only branch: **not connected**. Future schema compatibility is
  checked without replay or version stamping.
- Fresh empty PostgreSQL migration chain: **NOT TESTED**, not a prerequisite for
  the read-only work already performed. The previously identified mutable
  `0001_initial` clean-bootstrap risk remains a separate concern. No old migration
  was rewritten and no new database was provisioned for migration replay.

## 9. Test results actually executed

| Group | PASS | FAIL | BLOCKED / not executed | Database / boundary |
| --- | ---: | ---: | --- | --- |
| Existing Neon read-only checks | **12** | **0** | 0 | Actual PostgreSQL/pgvector |
| New Neon branch isolation guards | **15** | **0** | 0 | Offline catalog/API fixtures only |
| Existing disposable-runtime guards | **16** | **0** | 0 | Offline fixtures, no live database |
| Relevant RAG/embedding/APP-01 regressions | **53** | **0** | 220 deselected | Disposable SQLite, external providers mocked |
| Fresh testing-branch acceptance groups | **0** | **0** | **12 BLOCKED** | No branch management credentials/target |
| TypeScript / Expo lint | PASS | — | — | Exit 0 for each |
| Python compile checks | PASS | — | — | Changed/added harness files |
| Full 273 suite / browser rerun | — | — | Not rerun | No shared app behavior changed |
| External AI providers / AI Evaluation | — | — | Not invoked | Zero requests |

The 53 regressions are not presented as PostgreSQL evidence. Their selection
includes the original automatic-indexing regression, timestamp/hash/version
checks, RAG retrieval/worker and provider-contract tests. They passed in 69.10s
with the existing Starlette/AnyIO deprecation warning.

Artifacts: [RO evidence](artifacts/neon-acceptance/read-only.json),
[Neon guards](artifacts/neon-acceptance/branch-guard-tests.json),
[regression XML](artifacts/neon-acceptance/regressions.xml).

## 10. Bugs and exact files changed

No production application defect was confirmed by the completed checks.
The new read-only harness was corrected during verification: its connection setup
now uses psycopg's `read_only` attribute instead of startup options for the
configured pooler; per-check ORM sessions now own their nested savepoints and
close before their enclosing check savepoint is released. Windows temporary cwd
restoration also precedes cleanup. The final 12-check live read-only run exited 0.
These are harness fixes, not changes to authentication, RAG reasoning or clinical data.

- `scripts/inspect-neon-rag.py`: actual server-enforced read-only metadata, vector,
  retrieval and tool checks; sanitized artifacts.
- `scripts/neon_branch_acceptance.py`: dedicated Neon mode, management attestation,
  empty/schema guards and reuse of the existing acceptance suite.
- `scripts/postgres_acceptance_safety.py`: explicit Neon opt-in parameter; default
  rejection remains active for legacy modes.
- `scripts/provision-disposable-postgres.py`: route `--neon-branch --acceptance` to
  the new guarded mode; preserve Docker/non-Neon behavior.
- `scripts/postgres_rag_acceptance.py`: allow entry only after the additional
  verified Neon-branch predicates; distinguish schema compatibility from replay.
- `tests/infrastructure/test_neon_acceptance.py`: 15 offline branch guard tests,
  including fixed-origin authenticated GETs, no target fallback, endpoint/project/
  branch mismatches, nonempty tables and migration-fingerprint rejection.
- This report and sanitized artifacts under `docs/testing/artifacts/neon-acceptance/`.
- `docs/testing/CARELOOP_POSTGRES_RAG_ACCEPTANCE.md`: add a pointer to the subsequent
  Neon evidence while preserving the earlier local-runtime report.

No application services, models, migrations, `.env`, Doctor Agent architecture,
AI model configuration, Whisper, ElevenLabs, patient conversation, UI,
authentication or follow-up scheduling were modified.

## 11. Exact one-time Neon Console setup

An authorized operator must do this because no authenticated management channel
is currently available here:

1. Open the existing project in Neon Console and identify the branch used by the
   app connection. Do not rename/reset/delete that branch.
2. **Branches -> New branch**, choose that schema source, name the new branch
   **`careloop-rag-testing`**, and select **Schema only**. Review the account's
   included branch allowance; do not authorize an additional paid resource just
   for this test. Create only when allowed by the project plan.
3. **Connect**, select the new branch, its `neondb` database and owner role, and
   obtain its separate URL privately. Prefer the direct connection. Confirm
   application tables contain no rows. Do not put this URL into `backend/.env`.
4. Obtain the project ID and the **new** branch ID from project/branch details,
   and provide management API access securely via `NEON_API_KEY`. The API key is
   needed to independently attest both endpoint identities, not to call any LLM.

Neon's [schema-only instructions](https://neon.com/docs/guides/branching-schema-only)
and [branch creation API](https://neon.com/docs/reference/api/branches/create-project-branch)
explain the distinction between copying schema and copying schema plus data.

From the project root, use only session-scoped variables:

```powershell
cd A:\CareLoop\CareLoopAI
conda activate careloop-ai
$urlSecret = Read-Host 'Testing branch URL only' -AsSecureString
$urlCredential = New-Object System.Management.Automation.PSCredential('unused', $urlSecret)
$env:NEON_ACCEPTANCE_DATABASE_URL = $urlCredential.GetNetworkCredential().Password
$env:NEON_PROJECT_ID = Read-Host 'Neon project ID'
$env:NEON_TEST_BRANCH_ID = Read-Host 'careloop-rag-testing branch ID'
$apiSecret = Read-Host 'Neon Management API key' -AsSecureString
$apiCredential = New-Object System.Management.Automation.PSCredential('unused', $apiSecret)
$env:NEON_API_KEY = $apiCredential.GetNetworkCredential().Password
try {
    python scripts/provision-disposable-postgres.py --neon-branch --acceptance
} finally {
    Remove-Item Env:NEON_ACCEPTANCE_DATABASE_URL, Env:NEON_PROJECT_ID, Env:NEON_TEST_BRANCH_ID, Env:NEON_API_KEY -ErrorAction SilentlyContinue
    $urlCredential = $null; $apiCredential = $null
    $urlSecret = $null; $apiSecret = $null
}
```

This verifies and uses an **already-provisioned** empty testing branch. It does
not create/delete branches, buy resources, copy patient rows or recover old jobs.
After a partial write-test run, the target may no longer be empty; the guard will
reject a blind rerun. An operator must review the disposable test branch lifecycle
instead of resetting the application database or disabling its safety checks.

## 12. Commands executed and readiness

```powershell
python scripts/inspect-neon-rag.py
python tests/infrastructure/test_neon_acceptance.py
python tests/infrastructure/test_postgres_acceptance.py
python scripts/provision-disposable-postgres.py --neon-branch --acceptance
python scripts/run-isolated-backend-tests.py -k 'system_automatic_indexing or patient_report_indexing or test_rag or test_embeddings' --tb=short --junitxml=A:/CareLoop/CareLoopAI/docs/testing/artifacts/neon-acceptance/regressions.xml
npx tsc --noEmit
npx expo lint
```

Python was invoked through the existing Conda `careloop-ai` interpreter. Compile
checks use `python -m py_compile` on the changed/added Python files. No full suite
or provider evaluation was substituted for the missing branch tests.

**Final: PARTIALLY VERIFIED; AI Evaluation gate NOT READY.** Actual Neon schema,
existing vectors, cosine math, empty application retrieval and scoped doctor tool
checks passed. The remaining blocker is a separately attested empty Neon testing
branch with management access, needed to verify fresh initial/follow-up
confirmation, worker execution, persisted controlled vectors and the grounded
agent loop safely. Historical jobs remain untouched; any recovery is a separate
read-only inspection/dry-run/explicitly approved operation. AI Evaluation has not
started.

## 13. Final completion attempt and report-count investigation

### Testing branch and exact configuration blocker

The existing runner was invoked again, without rebuilding the suite:

```powershell
python scripts/provision-disposable-postgres.py --neon-branch --acceptance
```

**Actual outcome: BLOCKED, exit 2; 0 branch tests executed, 0 failed, 12 blocked.**
No testing URL was substituted with the application's URL. No test-branch
connection, schema fingerprint comparison, migration, worker or synthetic write
was attempted. Whether `careloop-rag-testing` already exists in the Neon account
cannot be established without management access; no branch identity is invented.

All four required variables are absent from the current process, persistent
Windows User/Machine environment, and inspected backend configuration:

| Required variable | Current availability | What the operator must provide |
| --- | --- | --- |
| `NEON_ACCEPTANCE_DATABASE_URL` | Missing | Separate empty schema-only branch URL, entered privately |
| `NEON_PROJECT_ID` | Missing | Its Neon project ID |
| `NEON_TEST_BRANCH_ID` | Missing | The dedicated branch ID, different from the application branch |
| `NEON_API_KEY` | Missing | Management access for independent branch/endpoint attestation |

Evidence: [configuration availability](artifacts/neon-acceptance/final-availability.json)
and [blocked runner result](artifacts/neon-acceptance/branch-result.json).

Neither Neon CLI nor a Neon management connector is available. The inspected
current-user CLI credential files are absent. The owner-authorized branch
creation action therefore cannot be performed through an authenticated
management channel available here. Database credentials are not repurposed as a
management token. No paid resources or copied clinical dataset were created.
Use the secure one-time Console/session setup in Section 11; do not put these
secrets into `backend/.env`, Git or chat.

### All 12 isolated-branch groups

| Existing group | Actual result in this attempt |
| --- | --- |
| PG01 — schema compatibility and vector columns | BLOCKED: no verified testing branch |
| PG02 — initial confirmation automatically enqueues | BLOCKED |
| PG03 — retrieval before indexing | BLOCKED |
| PG04 — actual initial-report worker and stored vector | BLOCKED |
| PG05 — independent follow-up confirmation/indexing | BLOCKED |
| PG06 — idempotency and timezone/hash stability | BLOCKED |
| PG07 — persisted controlled-vector cosine ranking | BLOCKED |
| PG08 — patient/report linkage and isolation | BLOCKED |
| PG09 — doctor-scoped semantic tool | BLOCKED |
| PG10 — model-directed fixture tool loop and grounded answer | BLOCKED |
| PG11 — genuine stale-job invalidation | BLOCKED |
| PG12 — historical superseded-job behavior | BLOCKED |

These are **not application failures**. They are unexecuted groups behind the
existing isolation preflight. Prior read-only PostgreSQL schema/operator/tool
checks in Sections 1–4 remain separate executed evidence. No fresh indexing job,
worker completion, initial/follow-up vector or grounded answer is claimed here.
Schema compatibility on a testing branch and fresh migration replay remain
unverified; neither version stamping nor migration replay was used as a shortcut.

### Targeted existing-report discrepancy — actual read-only result

Only the requested metadata investigation was run against the application
database, inside a server-enforced READ ONLY repeatable-read transaction:

```powershell
python scripts/inspect-neon-rag.py --report-gap-only
```

**PASS, exit 0**, with READ ONLY verified at the end. The earlier full audit
artifact was preserved. Evidence: [report-gap.json](artifacts/neon-acceptance/report-gap.json).

The snapshot still contains **8 confirmed reports, 7 indexing jobs and 7 report
embeddings**. Exactly **one report currently has no job in any model/version**,
and it also has no embedding. Its sanitized reference is
`15b3d96ed1a5a342` (SHA256 prefix; no raw patient/report identity is disclosed).

Verified metadata for that report:

- Type **initial**, source version **1**, patient-reported and clinically unverified.
- Its onboarding session is **completed**, stage **completed**, conversation type
  **initial**. This is not an unfinished-session state.
- The patient record, active portal account and active doctor link exist.
- The existing RAG access policy, evaluated using current local `.env` settings
  and defaults (not a historical configuration snapshot),
  considers it **eligible now**. Current ineligibility does not explain the gap.
- It has **zero jobs across all models and versions**, so this is not merely a
  job recorded under another model, a queued delay, or a currently failed job.
- Its confirmation predates the earliest retained patient-report indexing job.
  This temporal fact alone does **not** prove when a feature was enabled/deployed.
- `audit_logs` exists but contains **0 rows**, including zero related audit events.
  The confirmation record does not retain a historical RAG configuration snapshot.

**Determination:** the count discrepancy is a confirmed report with no current
indexing-job row or embedding, despite being eligible under today's rules. The
original omission cause is **not determinable from inspected metadata**. It
cannot be asserted that the report was never queued, that a job was deleted, or
that RAG was disabled then; no evidence was found to choose among such histories.

The source code explains why merely restarting a worker or reconfirming does not
backfill it: the worker claims existing pending jobs, and idempotent confirmation
returns an existing report before the enqueue call. This is a verified code-path
observation, not proof of the historical event that produced this row.

**Recommendation:** a separate metadata-only dry run may identify this report,
recheck current eligibility/model/version/hash and any newer vector, and propose
one explicit enqueue action for review. Obtain approval before any historical
write/provider work. Do not edit the report, create a duplicate confirmation,
bulk-reset statuses or mark a job `ready` manually. No such recovery was performed.

### Changes and tests for this attempt

Only focused inspection/test/report work was added:

- `scripts/inspect-neon-rag.py`: `--report-gap-only`, preserving the completed audit
  and reusing its existing protected read-only connection setup.
- `scripts/neon_report_gap.py`: metadata-only gap inspection, reuse of the actual
  RAG access policy, hashed references and explicit unknown historical causes.
- `tests/infrastructure/test_neon_report_gap.py`: eight offline unit cases for
  eligibility, absent/model/version-specific jobs, unknown history and redaction.
- This report and `report-gap.json` / `report-gap-tests.json` artifacts.

| Check executed now | Actual outcome |
| --- | --- |
| Targeted live Neon metadata investigation | 1 PASS, 0 FAIL |
| New offline report-gap tests | **8/8 PASS**, no database/network |
| Existing branch acceptance command | **12 BLOCKED**, exit 2 |
| Python compile checks for the focused changes | PASS, exit 0 |
| TypeScript | PASS, exit 0 |
| Expo lint | PASS, exit 0 |
| Full read-only audit / 273 suite / browser E2E | Not rerun |
| Real AI provider calls / AI Evaluation | None |

The preceding 12 Neon checks, 53 regressions and 31 infrastructure guards are
prior evidence, not counted as newly executed in this attempt. The application
database, `.env`, clinical reports, historical jobs and all clinical workflows
remain unchanged. No Docker installation, patient-data clone, new patient,
schema change or background worker was started.

**Final readiness remains NOT READY** for AI Evaluation: the current application
database's targeted discrepancy is now explained to the extent metadata permits,
but fresh PostgreSQL write-pipeline acceptance still requires the four dedicated
configuration values and a verified empty `careloop-rag-testing` branch.
