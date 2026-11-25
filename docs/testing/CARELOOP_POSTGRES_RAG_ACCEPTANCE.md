# CareLoop PostgreSQL / pgvector acceptance

> Subsequent Neon verification: 12 actual read-only PostgreSQL/pgvector checks
> passed against the configured database. Fresh isolated-branch write tests remain
> blocked. See [Neon acceptance report](CARELOOP_NEON_RAG_ACCEPTANCE.md). This file
> preserves the earlier local-runtime attempt and its results.

Date: **2026-11-18, Africa/Cairo**.

**Execution: BLOCKED. Readiness for the AI Evaluation gate: NOT READY.**

The acceptance runner was executed and stopped at infrastructure preflight,
before opening any database connection. No actual PostgreSQL query, migration,
embedding write, cosine retrieval or PostgreSQL-backed agent turn ran. SQLite
was not used as a substitute. The previously recorded 273 backend and 12 browser
passes remain prior SQLite evidence, not PostgreSQL evidence.

## 1. Environment and versions

| Item | Observed state |
| --- | --- |
| Python | Existing Conda `careloop-ai`, Python 3.11 |
| Docker / Podman commands | Unavailable |
| Docker Desktop | Not found in inspected Program Files or current-user installation locations |
| `postgres`, `pg_ctl`, `psql` | Unavailable on PATH; no server found in inspected Program Files/Conda location |
| WSL | `wsl --list --quiet` reports not installed |
| Dedicated external test URL / manifest | Neither supplied |
| PostgreSQL server version | **Unknown — no server connected** |
| pgvector extension version | **Unknown — no server connected** |
| Prepared Docker image | `pgvector/pgvector:pg17`; not downloaded or started |
| Current database access | None; backend `.env` not read by this harness |

See [inventory](artifacts/postgres-acceptance/inventory.json) and
[actual runner result](artifacts/postgres-acceptance/result.json).
No system infrastructure was installed, no external resource was purchased, and
no existing database, credential, clinical record or historical job was modified.

## 2. Database isolation mechanism

The prepared runner supports two explicit modes:

1. **Docker:** create a new container with a unique ownership label, generated
   database/password/nonce, tmpfs data directory and an ephemeral loopback-only
   port. Verify label, tmpfs and bind identity before use and again before removal.
   The PostgreSQL initialization script creates only the independent marker.
2. **External/local server supplied separately:** use only the dedicated
   `CARELOOP_ACCEPTANCE_DATABASE_URL` and `CARELOOP_ACCEPTANCE_MANIFEST` variables.
   The target must have been provisioned empty by its operator. The harness never
   creates/resets a database on an existing server and never reads the normal
   application database URL from `.env`.

Before the first write, both modes perform only read-only identity queries:

- Database name matches the independently supplied identity; connection user owns
  that database.
- All non-system table/view/materialized-view/foreign-table/sequence relations
  consist of **only** `public.careloop_disposable_marker`.
- Exactly one marker row matches the separately supplied random 64-hex nonce.
- No unexpected non-extension user functions exist.

An environment name or `test` substring is not accepted as isolation proof.
All Neon endpoints ending in `.neon.tech`, SQLite targets and connection-routing
overrides are rejected. Ambient libpq `PG*` variables are cleared in the dedicated
runner process before connection so they cannot override its explicit target.
A separate **non-Neon** target is required by this harness.
App imports occur only after verification; an additional suite entry guard
requires verified migration/isolation state before importing application services.

The isolated process clears provider keys, disables auto table creation and
cloud summarization, and changes cwd to its checked temporary directory.
External Python SDK sockets are blocked except the database endpoint; loopback
socket pairs remain available for asyncio/TestClient. HTTP proxy variables are
removed. Provider implementations are injected from the existing test fixtures.
The temporary directory is constrained to the repository. Cleanup can remove
only the container whose label/storage/bind match this run. External targets are
left for their operator; they are never automatically dropped or reset.

These guards have offline unit coverage. Their live PostgreSQL/Docker execution
paths remain **unverified**, because the required runtime is absent.

## 3. Migration execution and risk

Actual migration execution: **BLOCKED / not attempted**.
Source chain ends at `0010_patient_followup_rag`; actual database head is unknown.
There is no observed PostgreSQL migration error to report.

When a verified target is supplied, the runner first enables/checks `vector`,
records actual server/extension versions, and executes the **existing** Alembic
chain to head. It then compares the database's `alembic_version` with source
heads and checks report/job tables and the two `vector(2048)` columns.

Static inspection found an existing clean-bootstrap risk: `0001_initial` imports
current ORM metadata and calls `create_all`, whereas later revisions, including
`0003_structured_care_plan`, add some of the same columns unconditionally.
Duplicate columns/tables are therefore possible on clean replay. This is a
**source finding, not a PostgreSQL failure observed in this task**. No historical
migration was rewritten, skipped or stamped over. If replay fails, the harness
stops and stores the actual exception category, PostgreSQL SQLSTATE and primary
DDL diagnostic. It omits URLs, bound parameters and DETAIL/CONTEXT. There is no
fallback to ORM schema creation or a fake migration head.

## 4. Prepared acceptance checks — NOT EXECUTED

The implementation reuses `tests/system_runtime.py`, onboarding/API helpers from
`tests/test_system_e2e.py`, `PatientOnboardingConversationManager`, the actual
`app.cli.rag_worker.run(once=True, ...)`, `RagRetrievalService`, and
`DoctorAgentToolExecutor` / `DoctorAgentService`. It does not recreate the UI/E2E
suite or introduce an AI service.

| Group | Prepared assertion | Actual result |
| --- | --- | --- |
| PG01 | Migration head, report/job tables, actual column types `vector(2048)` | BLOCKED |
| PG02 | Real synthetic initial onboarding confirmation automatically enqueues a pending job; committed hash/version match | BLOCKED |
| PG03 | Confirmed report with no vector returns empty results through actual PostgreSQL retrieval | BLOCKED |
| PG04 | Actual worker reaches `ready`, stores correct report/visit/patient vector; SQL `vector_dims` = 2048 | BLOCKED |
| PG05 | Follow-up via existing scheduling/start/message/confirm APIs; independent initial/follow-up reports and two ready vectors | BLOCKED |
| PG06 | Re-enqueue is idempotent; no extra embedding call; PostgreSQL session timezone change preserves canonical hash | BLOCKED |
| PG07 | Application and raw SQL `<=>` ranking agree; initial similarity 1.0, follow-up approximately 0.6; top-k and source IDs correct | BLOCKED |
| PG08 | Other patient, missing embeddings, no-report patient and authenticated patient API remain isolated | BLOCKED |
| PG09 | Doctor semantic tool consumes real vector results; unlinked patient denied; absent patient scope rejected | BLOCKED |
| PG10 | Scripted model chooses SQL patient-list tool then semantic search, consumes actual pgvector results and returns validated grounded fixture answer | BLOCKED |
| PG11 | Actual disposable report content/version changes after valid enqueue supersede stale jobs; no new provider call or stale vector publication | BLOCKED |
| PG12 | Historical `superseded` simulation is not revived or rehashed by enqueue/worker | BLOCKED |

The controlled provider emits 2048-dimensional vectors with known geometry:
initial abdominal story `[1,0,...]`, its follow-up `[0.6,0.8,...]`, unrelated
headache `[0,1,...]`, and abdominal query `[1,0,...]`. Values are injected at the
existing provider boundary. The service must run with the PostgreSQL dialect;
the SQLite cosine helper is patched to raise. SQL execution instrumentation
records only table/operator identifiers, never parameters or clinical text.

If executed successfully, sanitized evidence would contain column types,
dimension checks, ready-job results, ranking/similarities, synthetic source IDs,
patient linkage and agent tool rounds. **No such PostgreSQL results exist yet.**
Nemotron semantic quality, GPT-OSS accuracy, Whisper transcription and ElevenLabs
audio quality are outside this acceptance task and were not evaluated.

## 5. Doctor Agent scope

The existing semantic tool requires an authorized patient scope. The prepared
global-question fixture first invokes `list_doctor_patients` (SQL identity/RBAC),
selects its known synthetic patient, then invokes `search_patient_reports` with
`search_mode="semantic"` (actual pgvector). The final scripted answer cites only
retrieved authorized visits, retaining distinct initial/follow-up report IDs.
This is not a cross-patient global vector scan and is not evidence that the real
model can infer that patient correctly. No Doctor Agent behavior was changed.

## 6. Exact execution outcomes

| Execution | Executed | Passed | Failed | Blocked |
| --- | --- | --- | --- | --- |
| Offline isolation/harness unit tests | 16 | 16 | 0 | 0 |
| PostgreSQL-specific acceptance groups | **0** | **0** | **0** | **12** |

- `python tests/infrastructure/test_postgres_acceptance.py`: **PASS**, exit 0.
  Fake catalog responses and socket mocks only; no PostgreSQL or SQLite database.
  [Guard evidence](artifacts/postgres-acceptance/guard-tests.json).
- Python compile checks for all four added/modified Python files: **PASS**, exit 0.
- `python scripts/provision-disposable-postgres.py --acceptance`: **BLOCKED**,
  exit **2**. Reason: `Docker CLI/engine is unavailable; no isolated PostgreSQL target was supplied`.
- `npx tsc --noEmit`: **PASS**, exit 0.
- `npx expo lint`: **PASS**, exit 0.
- Full 273-case suite and browser suite: **not rerun**, as no shared application
  behavior was changed. Their earlier results are recorded in the APP-01 report.
- Real provider requests, Neon access, AI Evaluation: **none**.

Unit tests cover engine/Neon/routing rejection, independent manifest identity,
owner mismatch, hidden-schema relations, absent/wrong/duplicate markers,
unexpected functions, container ownership/storage/bind checks, blocked provider
network, error sanitization, refusal to enter the suite without verification,
and prevention of a false PASS after a late infrastructure/cleanup failure.

## 7. Exact missing setup / next commands

### Preferred: operator-provided Docker runtime

No installation was performed. An operator must install/start Docker Desktop (or
provide a working Docker engine), following its [Windows setup documentation](https://docs.docker.com/desktop/setup/install/windows-install/).
Use Linux containers. The pgvector project documents its [Docker image and supported PostgreSQL tags](https://github.com/pgvector/pgvector#docker).
Once `docker version` successfully reports both client and server:

```powershell
cd A:\CareLoop\CareLoopAI
conda activate careloop-ai
docker version
docker pull pgvector/pgvector:pg17
python scripts/provision-disposable-postgres.py --acceptance
```

The runner then owns creation, verification, migrations, acceptance and cleanup
of its new container. It does not require changing `backend/.env`. Running the
script without `--acceptance` performs migration checks only and reports
`MIGRATIONS_ONLY`; that is not full acceptance. If migrations fail, inspect the
sanitized `result.json` and resolve that separate migration issue before rerun.

### Alternative: separately provisioned empty non-Neon PostgreSQL

An operator must provide a brand-new empty database, its owner connection, and
pgvector availability on the server. Do not reuse/reset a development database.
On **that new empty database only**, the operator creates:

```sql
CREATE TABLE public.careloop_disposable_marker (run_token text PRIMARY KEY);
-- Insert exactly one newly generated random 64-hex nonce, shared with the manifest.
INSERT INTO public.careloop_disposable_marker VALUES ('REPLACE_WITH_RANDOM_64_HEX_NONCE');
```

Create an independent manifest outside application configuration, e.g.
`.expo/postgres-acceptance-manifest.json` (not a `.env` file):

```json
{
  "purpose": "careloop-disposable-acceptance",
  "database": "EXACT_NEW_DATABASE_NAME",
  "run_token": "SAME_RANDOM_64_HEX_NONCE"
}
```

This manifest alone is insufficient; the runner also checks the actual owner,
marker and all user relations/functions before any write. Enter the dedicated
owner URL without echoing it or storing it in the repository:

```powershell
cd A:\CareLoop\CareLoopAI
conda activate careloop-ai
$secureAcceptanceUrl = Read-Host 'Dedicated empty non-Neon PostgreSQL URL' -AsSecureString
$acceptanceCredential = New-Object System.Management.Automation.PSCredential('unused', $secureAcceptanceUrl)
$env:CARELOOP_ACCEPTANCE_DATABASE_URL = $acceptanceCredential.GetNetworkCredential().Password
$env:CARELOOP_ACCEPTANCE_MANIFEST = (Resolve-Path '.expo/postgres-acceptance-manifest.json').Path
try {
    python scripts/provision-disposable-postgres.py --external --acceptance
} finally {
    Remove-Item Env:CARELOOP_ACCEPTANCE_DATABASE_URL -ErrorAction SilentlyContinue
    Remove-Item Env:CARELOOP_ACCEPTANCE_MANIFEST -ErrorAction SilentlyContinue
    $acceptanceCredential = $null
    $secureAcceptanceUrl = $null
}
```

This path is prepared but not live-tested. Do not use the normal application URL,
and do not paste credentials into logs or documentation. External target cleanup
belongs to its operator; this harness never drops an existing server database.

## 8. Historical-job recovery boundary

No historical job in Neon was inspected or modified. The prepared test simulates
an already-`superseded` job in disposable synthetic data only and asserts enqueue
and the worker do not reset its status/hash.

Any future production recovery is a separate operation: first read-only inspect
job/report/model/version/authorization metadata; exclude genuine content changes
and already-current embeddings; compare canonical hashes privately; produce a
dry-run list of eligible job IDs and proposed actions without transcripts or
vectors; obtain explicit approval for that concrete list before writing. A
matching historical `superseded` job is not reset by normal enqueue. This task
does not implement a backfill, bulk status reset or automatic retry policy.

## 9. Changed files and final readiness

- `scripts/provision-disposable-postgres.py`: extend the existing migration probe
  with guarded full acceptance and separate-target support; keep migration-only mode.
- `scripts/postgres_acceptance_safety.py`: reusable fail-closed identity/network/
  error-sanitization checks, with no application/env imports.
- `scripts/postgres_rag_acceptance.py`: 12 PostgreSQL-only integration groups,
  reusing existing fixture/API/worker/retrieval/agent components.
- `tests/infrastructure/test_postgres_acceptance.py`: 16 standalone offline guard tests.
- This report and execution artifacts under `docs/testing/artifacts/postgres-acceptance/`.

Application services, models, migrations, frontend, Doctor Agent and model
configuration remain unchanged. The code path for actual PostgreSQL acceptance
is prepared, **not proven operational**. Readiness remains **NOT READY** until a
verified isolated runtime executes migrations and all PostgreSQL/vector/agent
checks successfully. AI Evaluation has not started.
