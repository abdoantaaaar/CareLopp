# CareLoop AI — Task 10 RAG Test Report

> Audit date: **2026-11-01** (Africa/Cairo)  
> Final status: **BLOCKED**  
> Safety boundary: only schema metadata and aggregate counts were read from the currently configured Neon database. No identity, email, transcript, note, document, vector, or other clinical content was loaded; no row was created, modified, or deleted; and no OpenRouter request was made.

## A. Initial Project State

Task 9 was already implemented. The repository contained:

- An OpenRouter embedding client using `nvidia/nemotron-3.5-embed-1b:free`, `input_type` values `passage`/`query`, float encoding, and an exact 2048-dimension response check.
- A deterministic one-visit/one-document builder for approved clinical notes, care plans, prescriptions, and tasks. It does not chunk a short visit and refuses an oversized document instead of silently truncating it.
- A durable database job model and worker with pending/processing/ready/failed/superseded states.
- Idempotent vector upsert by visit/model, content hash and source-version checks, stale-job protection, and exact pgvector cosine retrieval.
- Patient identity derived from JWT and a linked-doctor endpoint protected by the active doctor–patient relationship.
- Server-side synthetic restrictions: the patient email must end in `@example.com` and the visit must be marked synthetic.

The live path was disabled in the current environment:

| Check | Observed value |
| --- | --- |
| Database dialect | PostgreSQL |
| `RAG_ENABLED` | `false` |
| OpenRouter key configured | Yes, value not displayed |
| Embedding model | `nvidia/nemotron-3.5-embed-1b:free` |
| Expected dimensions | 2048 |
| `CARELOOP_ENVIRONMENT=synthetic-staging` | No |

A second, independent read-only isolation check counted records without selecting any email, name, transcript, note, or medical content:

| Aggregate check | Result |
| --- | ---: |
| Patient accounts | 1 |
| Synthetic `@example.com` patient accounts | 0 |
| Non-synthetic patient accounts | 1 |
| Visits | 5 |
| Non-synthetic visits | 5 |
| Existing embeddings | 0 |
| Existing RAG jobs | 0 |

This proved that the configured database was not a synthetic-only staging database under the original metadata policy. The repository owner subsequently provided explicit written authorization confirming that all records in this development database are synthetic fixtures despite their metadata classification. That authorization permits a narrowly scoped development test, but it does not permit weakening normal/staging protections or using an exposed provider key.

### Authorized existing-development preflight

The current database identity was reduced to a credential-free SHA-256 fingerprint and a private logical backup was created before any write test:

| Backup evidence | Result |
| --- | --- |
| Method | PostgreSQL `COPY` for every public table |
| Snapshot isolation | `REPEATABLE READ READ ONLY` |
| Tables | 19 |
| Rows | 24 |
| Per-table verification | Database row count, CSV record count, byte size, SHA-256 |
| Manifest re-verification | Passed |
| Restore artifact | `restore.psql` for an identical-schema disposable recovery database |
| Git exposure | `backend/backups/` is ignored |

Private backup directory:

```text
backend/backups/task10_20261101T170732Z_5d8d6d9851d6/
```

The restore file was generated but not executed because no disposable recovery database and no local `psql`/`pg_dump` tools were available. The data files, counts, and hashes were verified locally. No backup content was printed.

The OpenRouter credential previously appeared in an IDE/conversation context. Rotation could not be proven without exposing or comparing secrets. The task therefore did not reuse it.

The model identifier and endpoint were checked against the current official OpenRouter model page and embeddings API reference. As of the audit date, the model is listed and returns 2048-dimensional embeddings. The API documents `dimensions`, `encoding_format`, and optional `input_type`. The free model page explicitly warns against confidential/personal data, which reinforces the synthetic-only policy:

- <https://openrouter.ai/nvidia/nemotron-3.5-embed-1b:free>
- <https://openrouter.ai/docs/api/api-reference/embeddings/create-embeddings>

## B. Database Verification

Read-only commands actually executed against the configured Neon database:

```powershell
cd backend
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\python.exe -m scripts.verify_rag_schema
```

Results:

- Alembic: `0004_rag_pgvector (head)`.
- pgvector extension: present.
- All required tables: present.
- `visit_embeddings.embedding`: `VECTOR(2048)`.
- Required embedding metadata columns: present.
- Job status/retry/lock columns: present.
- Every required `visit_id → visits.id` foreign key: present.

Verified links:

| Table | Link to visit | Verified |
| --- | --- | --- |
| `medical_summaries` | `visit_id → visits.id` | Yes |
| `clinical_notes` | `visit_id → visits.id` | Yes |
| `care_plans` | `visit_id → visits.id` | Yes |
| `visit_embeddings` | `visit_id → visits.id` | Yes |
| `rag_indexing_jobs` | `visit_id → visits.id` | Yes |

No table rows or medical content were selected during this schema check.

### Fresh database migration assessment

The previously reported defect remains: `0001_initial` calls the current `Base.metadata.create_all()`. A clean replay can therefore create columns/tables that `0003` and `0004` later attempt to create again. Existing Neon is healthy because it was upgraded incrementally, but this does not prove empty-database reproducibility.

The safe compatibility strategy is not to edit already-applied `0001`–`0004`. Prepare a separate immutable empty-database baseline from the reviewed current schema, test it on a disposable PostgreSQL database, verify it structurally, then stamp that empty database at `0004_rag_pgvector` before applying future revisions. Existing databases continue using the historical chain. That baseline work was not implemented here because no isolated PostgreSQL database was available for the required clean replay and downgrade testing.

## C. Real Indexing Flow

The owner authorization resolved the data-origin objection for the existing development database. A new authorized-development mode uses only freshly created `@example.com` fixtures and never sends the five pre-existing visits. `RAG_ENABLED=false` remains the safe default and rotation of the exposed credential still cannot be verified.

The provider-independent sequence was executed against the real Neon database with a clearly labeled local deterministic 2048-dimensional test double:

1. Two patients were activated through the real API.
2. Two visits and physician-authored drafts were created through the real API.
3. Both visits were approved through the existing approval endpoint.
4. Two real `rag_indexing_jobs` rows appeared as `pending`.
5. The existing `process_next_job()` worker service claimed and processed both jobs.
6. Two real pgvector rows were inserted and both jobs reached `ready`.
7. The authenticated patient RAG API performed exact Neon cosine retrieval.
8. RBAC, patient isolation, invalid JWT, and expired JWT checks passed.
9. The script deleted only its newly created fixtures; all pre-test counts were restored.

This verifies the API → approval → job → worker service → document → Neon vector → exact retrieval path, but **not** the OpenRouter network call. Output explicitly recorded `REAL_PROVIDER_CALLED=False`.

Key execution evidence:

```text
INDEXING_PENDING=2
EMBEDDING_PROVIDER=local_deterministic_test_double
REAL_PROVIDER_CALLED=False
INDEXING_FINAL_STATUS=ready
VECTOR_STORED=True
VECTOR_DIMENSIONS=2048
DUPLICATE_VECTOR_COUNT=0
PATIENT_ISOLATION=True
AUTHORIZATION_CHECKS=True
TASK10_RESULT=NEON_INTEGRATION_VERIFIED_PROVIDER_BLOCKED
SYNTHETIC_ROWS_CLEANED=True
```

The existing flow was verified by code inspection and automated tests:

1. Doctor saves a draft.
2. Approval locks the visit and summary.
3. The approval transaction publishes the clinical note, care plan, medications, tasks, and patient notification.
4. `enqueue_visit_indexing()` creates a pending job only when RAG is enabled and the visit/account satisfy the synthetic restrictions.
5. The clinical transaction commits without contacting OpenRouter.
6. The worker claims the job with row locking, builds the approved document, closes the database transaction, requests an embedding, then reopens the database and revalidates status/hash/version before upsert.
7. Provider failure leaves the clinical approval intact and marks the job failed with only a sanitized exception class.

The updated live verifier, `backend/scripts/task10_live_rag.py`, executes this sequence through the real API and existing worker CLI only after all staging guards pass. It now requires independent database-side evidence in addition to environment flags: the database comment must equal `careloop:synthetic-staging`, and aggregate checks must find zero non-synthetic patient accounts and zero non-synthetic visits. Running it in the current environment produced:

```text
TASK10_RESULT=BLOCKED
BLOCKER=CARELOOP_ENVIRONMENT must equal synthetic-staging
```

The authorized-development command was also executed without the key-rotation acknowledgment and correctly stopped before any database write or provider request:

```text
TASK10_RESULT=BLOCKED
BLOCKER=Explicit rotated-key confirmation is required
```

## D. Embedding Storage

Prepared synthetic test facts (not sent during this audit):

```text
Patient: Ahmed (synthetic)
Symptoms: headache and dizziness for three days
Patient-reported medication: paracetamol
Doctor-prescribed medication: none
Required test: CBC
Follow-up: after five days
```

Expected live path:

| Item | Expected/verified state |
| --- | --- |
| Input unit | One approved visit = one deterministic document |
| Chunking | None for the short synthetic visit |
| Model | `nvidia/nemotron-3.5-embed-1b:free` |
| Document request type | `passage` |
| Vector dimensions | Exactly 2048 |
| Target table | `visit_embeddings` |
| Relationship | `visit_embeddings.visit_id → visits.id` |
| Idempotency | Unique visit/model vector plus unique job source tuple |

Actual temporary Neon rows were inserted during the authorized local-provider integration:

| Evidence | Actual result |
| --- | --- |
| Jobs | 2 pending → ready |
| Embeddings | 2 temporary rows |
| Vector dimensions | 2048, verified with `vector_dims()` |
| Indexed document length | 384 characters |
| Indexed document SHA-256 | `1274f9ef9e6d0e62c927c4666719b8ebcecdabf9164d4be64ccb8ef25f283f0e` |
| Required approved fields | Symptoms, CBC instruction, follow-up, and follow-up task present |
| Duplicate unchanged vector | None |
| External provider | Not called |

The temporary vectors/jobs were removed only through cascade cleanup of the exact test accounts. No existing row was modified.

Safe diagnostics were added to the embedding service. On a permitted live run they log only model, `passage`/`query`, HTTP status, dimensions, and duration; they never log the input document, question, API key, or response vector.

## E. Retrieval Results

Prepared query:

```text
الدكتور طلب مني تحليل إيه لما كنت بدوخ؟
```

A real authenticated API request and real Neon exact-cosine query were executed using a local deterministic query vector because provider credential rotation was unavailable.

| Retrieval evidence | Actual result |
| --- | --- |
| Query | `الدكتور طلب مني تحليل إيه لما كنت بدوخ؟` |
| Retrieved temporary visit | `04e489b7-f717-4c06-8cfc-ca3e2357a8cc` |
| Similarity | `1.000000` (expected for identical deterministic test vectors; not a model-quality result) |
| Indexed content match | Passed |
| Patient isolation | Passed |
| Unlinked doctor denial | Passed |
| Invalid/expired JWT | Passed |

This proves pgvector storage/filtering/cosine/API behavior. It does not measure Nemotron Arabic retrieval quality because OpenRouter was not called.

Mocked integration tests did execute the complete authenticated API path and confirmed:

- Query embeddings use `input_type="query"`.
- Results are filtered by authenticated patient, current model, active vector, synthetic visit, approved visit/plan, and matching care-plan version.
- The response is retrieval-only and returns source visit content/metadata, not an LLM-generated answer.
- Exact cosine ordering is used, and no score is treated as medical confidence.

The patient UI now shows a short visit reference and labels the percentage as **search similarity**, with explicit copy that it is not medical confidence.

## F. Security Tests

Executed automated checks passed for:

- Patient A cannot retrieve Patient B vectors.
- Wrong-model, inactive, unapproved, and stale-version rows are excluded.
- An unlinked doctor receives a denial before retrieval.
- Real/non-`@example.com` patients are rejected before an embedding provider call.
- Re-approval and duplicate work do not create duplicate jobs/vectors.
- Older jobs cannot overwrite newer approved content.
- Invalid and expired JWT handling is covered by the existing authentication tests; the isolated live verifier also checks both when it is permitted to run.
- Provider exceptions store/log only sanitized categories.

The new live verifier deletes only the exact UUIDs it creates, in a `finally` block, and relies on FK cascades for their disposable synthetic rows. It refuses to run unless:

1. `CARELOOP_ENVIRONMENT=synthetic-staging`.
2. PostgreSQL is configured.
3. `RAG_ENABLED=true`.
4. Model and dimensions match the reviewed values.
5. A key exists.
6. The operator passes both `--confirm-synthetic-staging` and `--confirm-key-rotated`.

## G. Test Results

### Actually executed

| Test | Result |
| --- | --- |
| Full backend suite: `.\.venv\Scripts\python.exe -m pytest -q` | **54 passed**, 0 failed, 0 skipped; 109 deprecation warnings |
| Latest focused Task 10 safety + RAG suite | **20 passed** before the final full run |
| TypeScript: `npx tsc --noEmit` | Passed |
| Expo lint: `npx expo lint` | Passed |
| Expo Doctor: `npx expo-doctor` | **20/20 passed** |
| Expo Web export | Passed; temporary output removed |
| Alembic current | `0004_rag_pgvector (head)` |
| Neon schema metadata check | Passed all required tables/FKs/vector/retry-column checks |
| Live verifier safety block in current environment | Passed: exited before writes/provider call |
| Read-only database isolation audit | Blocked live run: 1 non-synthetic patient account and 5 non-synthetic visits detected |
| Owner authorization for development fixtures | Received; existing metadata was not rewritten |
| Private logical backup | 19 tables / 24 rows; manifest integrity re-verified |
| Authorized-development safety tests | **15 passed** |
| Authorized live command without rotation confirmation | Correctly blocked before database writes/provider call |
| Authorized Neon integration with local deterministic vectors | Passed: jobs ready, 2 vectors stored, exact retrieval/RBAC passed, fixtures cleaned |

### Mocked tests that passed

- Approval → pending job → worker processing → ready vector → authenticated retrieval.
- Document/query request modes and vector validation.
- Empty, malformed JSON, wrong dimension, non-numeric, NaN, and infinity responses.
- Missing key, HTTP 429, timeouts, and transient 503 failures.
- Approval isolation from provider failure and failed-job requeue.
- Stale content/model/version exclusion and superseding.
- Worker database-cycle failure logging without sensitive exception text.

### Not executed

- Real OpenRouter embedding request.
- Real Task 10 write flow on an isolated Neon staging branch.
- Existing worker CLI with the real OpenRouter provider; the same worker service was exercised with a local test double.
- Nemotron-generated document/query vectors and their Arabic semantic similarity quality.
- Physical Android/iOS UI test.
- Fresh empty PostgreSQL migration replay.

### Exact database changes in this authorized attempt

| Metric | Before | During verified indexing | Final after cleanup |
| --- | ---: | ---: | ---: |
| Patient accounts | 1 | 3 | 1 |
| Visits | 5 | 7 | 5 |
| `visit_embeddings` | 0 | 2 | 0 |
| `rag_indexing_jobs` | 0 | 2 | 0 |

- Existing visit IDs, clinical content, accounts, passwords, care plans, summaries, tasks, and documents were not changed.
- No `is_synthetic` flag was changed.
- Two temporary ready jobs/vectors were created with the local deterministic test double, verified, and removed with their exact fixtures.
- The only persisted artifact is the private local backup under `backend/backups/`; it is not a database change and is ignored by Git.

## H. Code Changes

| File | Change and reason |
| --- | --- |
| `backend/app/core/config.py` | Added `CARELOOP_ENVIRONMENT` setting with safe `development` default. |
| `backend/.env.example` | Documented the safe environment marker. |
| `backend/app/services/embedding_service.py` | Added safe success diagnostics: model, mode, status, dimensions, duration only. |
| `backend/app/cli/rag_worker.py` | Added sanitized cycle logs and continuous-worker recovery from an unexpected cycle exception. |
| `backend/scripts/verify_rag_schema.py` | Expanded read-only verification to all required tables, FKs, metadata columns, retry columns, extension, and vector dimension. |
| `backend/scripts/task10_live_rag.py` | Preserved staging guards and added authorized-development mode with exact database fingerprint, verified backup, fresh-fixture-only behavior, before/during/final counts, document-field checks, cleanup, and an explicitly labeled provider-free Neon/pgvector integration mode. |
| `backend/scripts/backup_development_database.py` | Added private, transaction-consistent PostgreSQL COPY backup with manifest, hashes, row counts, database fingerprint, and recovery script. |
| `backend/tests/test_embeddings.py` | Added diagnostics, malformed JSON, and transient-provider regression checks. |
| `backend/tests/test_rag_worker.py` | Added sanitized worker failure/recovery coverage. |
| `backend/tests/test_task10_safety.py` | Added staging/key/database/model guards plus database-marker and non-synthetic-row rejection tests. |
| `backend/.gitignore` | Excluded private database backups from Git. |
| `src/services/api-client.ts` | Fixed Arabic 401 handling for an expired assistant session. |
| `src/app/patient/(tabs)/index.tsx` | Displays source visit references and search similarity with a non-medical-confidence warning. |
| `backend/README.md` | Added isolated Task 10 configuration and exact PowerShell commands. |
| `CARELOOP_TASK10_RAG_TEST_REPORT.md` | Added this evidence report. |
| `CARELOOP_PROJECT_HANDOFF.md` | Updated RAG verification status and next-step evidence. |

No historical migration, database schema, UI theme, navigation, AI Orb, clinical approval contract, or provider model was replaced.

## I. Remaining Issues

1. The currently configured OpenRouter key was previously exposed; rotation has not been confirmed.
2. `RAG_ENABLED=false` remains the safe current default and will only be overridden in the authorized test process after rotation.
3. Existing records remain classified non-synthetic in metadata; the authorized test mode avoids them and creates dedicated fixtures instead of rewriting them.
4. No managed worker service, health probe, queue metric, alert, or dead-letter operator UI exists.
5. The mutable `0001_initial` fresh-database defect remains unresolved pending an isolated PostgreSQL baseline exercise.
6. Live provider latency, rate-limit behavior, and Nemotron Arabic retrieval quality remain unmeasured.
7. Physical-device behavior was not tested.

## J. Final Task Status

**BLOCKED**

The live completion is blocked by one unresolved external prerequisite: replacement of the exposed OpenRouter credential cannot be confirmed. The owner authorized the development dataset, a verified private backup was created, exact database fingerprint protection was added, and the real API/approval/job/worker-service/Neon/pgvector/retrieval/RBAC path passed with a local deterministic test double. It is still not valid to claim the real embedding provider or Nemotron retrieval quality succeeded until a newly rotated key completes the provider/index/retrieval run.

### Exact safe completion commands

For the explicitly authorized existing development database, first replace/revoke the exposed OpenRouter credential through the provider dashboard. After the new value is configured privately in `backend/.env`, run:

```powershell
cd A:\CareLoop\CareLoopAI\backend
$env:RAG_ENABLED = 'true'
.\.venv\Scripts\python.exe -m scripts.task10_live_rag `
  --confirm-authorized-development-database `
  --confirm-key-rotated `
  --expected-database-fingerprint 5d8d6d9851d6e3ed26a5be715e52d2fff714a9af99073b31994a100f1453edd2 `
  --backup-manifest A:\CareLoop\CareLoopAI\backend\backups\task10_20261101T170732Z_5d8d6d9851d6\manifest.json
Remove-Item Env:RAG_ENABLED
```

Do not pass `--confirm-key-rotated` until the old credential has actually been revoked/replaced. The command uses fresh disposable `@example.com` accounts/visits, reports before/during/final counts, calls the existing worker/provider/retrieval path, and removes only its own test fixtures in `finally`.

The original isolated-staging mode remains available and unchanged in principle:

Use a separate Neon staging database containing only synthetic records and a newly rotated OpenRouter key. Do not clone real patient data into a provider test environment, do not repoint the existing primary `.env`, and do not print secret values while sharing logs.

Before configuring the app, mark the new database from the Neon SQL editor after visually confirming that the selected database is the new staging target:

```sql
SELECT current_database();
-- Replace the placeholder only after confirming the new empty/sanitized staging database.
COMMENT ON DATABASE <synthetic_staging_database_name> IS 'careloop:synthetic-staging';
```

The current migration history is unsafe for a fresh empty database because `0001_initial` uses mutable current metadata. Therefore either use an independently reviewed staging schema baseline, or first fix and test that baseline on disposable PostgreSQL. Do not work around this by running the application against the primary database.

```powershell
cd A:\CareLoop\CareLoopAI\backend
$env:CARELOOP_ENVIRONMENT = 'synthetic-staging'
$env:RAG_ENABLED = 'true'
# Set DATABASE_URL and DIRECT_DATABASE_URL to the isolated Neon staging database.
# Set OPENROUTER_API_KEY to a newly rotated credential in this process or a private staging .env.
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\python.exe -m scripts.verify_rag_schema
.\.venv\Scripts\python.exe -m scripts.task10_live_rag --confirm-synthetic-staging --confirm-key-rotated
```

Successful completion must print `TASK10_RESULT=FULLY_VERIFIED`, `INDEXING_FINAL_STATUS=ready`, `VECTOR_STORED=True`, `VECTOR_DIMENSIONS=2048`, a synthetic visit reference and actual similarity, `PATIENT_ISOLATION=True`, and `SYNTHETIC_ROWS_CLEANED=True`. Only after that evidence may the project proceed to **Task 11 — RAG + LLM Grounded Answer Generation**.

For normal staging operation after the verifier succeeds, start the API and the existing long-running worker in separate PowerShell windows with the same private staging environment:

```powershell
# Window 1 — FastAPI
cd A:\CareLoop\CareLoopAI\backend
$env:CARELOOP_ENVIRONMENT = 'synthetic-staging'
$env:RAG_ENABLED = 'true'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```powershell
# Window 2 — existing worker
cd A:\CareLoop\CareLoopAI\backend
$env:CARELOOP_ENVIRONMENT = 'synthetic-staging'
$env:RAG_ENABLED = 'true'
.\.venv\Scripts\python.exe -m app.cli.rag_worker
```

```powershell
# Window 3 — read-only health checks
Invoke-WebRequest http://127.0.0.1:8000/health
Invoke-WebRequest http://127.0.0.1:8000/health/database
```

The guarded verifier itself performs the remaining requested steps: it creates the synthetic doctor/patients, saves and approves visits through the API, launches the worker CLI with `--once`, checks job/vector persistence, submits the authenticated Arabic retrieval request, validates the response and patient isolation, and removes only its own rows. This avoids copying JWTs or passwords into shell history.
