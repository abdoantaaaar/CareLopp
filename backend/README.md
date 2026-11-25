# CareLoop AI FastAPI backend

This service is the authenticated persistence layer for the existing Expo app. Groq Whisper transcription, doctor-reviewed OpenRouter/NVIDIA Nemotron draft summaries, and a disabled-by-default synthetic-only RAG retrieval pipeline are available behind explicit configuration and authorization boundaries.

## Local setup (PowerShell)

```powershell
conda activate careloop-ai
cd A:\CareLoop\CareLoopAI\backend
python -m app.cli.dev_server
```

`app.cli.dev_server` checks the database first, binds FastAPI to `0.0.0.0:8000`, and starts the durable RAG indexing loop in the same development process. One `Ctrl+C` stops both. For production, keep the API and worker as separately supervised services.

`DATABASE_URL` is used at runtime and `DIRECT_DATABASE_URL` is used by Alembic. Neon URLs must retain `sslmode=require`. Credentials belong only in `backend/.env`; never put them in Expo environment variables or logs.

Check `http://127.0.0.1:8000/health`, `http://127.0.0.1:8000/health/database`, and the generated OpenAPI UI at `/docs`.

## Workflow

1. Provision a doctor with the CLI (there is no public doctor signup).
2. Log in from the app and create an invitation. The code is displayed once for manual sharing.
3. Activate a patient with the code, email, phone, and password.
4. The doctor creates a visit, types a note/care plan, and approves it. Only the approved plan is visible to the linked patient.
5. Patient task updates and private document uploads create database notifications for the linked doctor.
6. The doctor schedule in the mobile app calls the appointment create/list/update endpoints; tapping an appointment opens the edit form.
7. A doctor can record a consented session, stop it, and explicitly request an Arabic Whisper transcript. The endpoint is `POST /api/v1/doctor/visits/{visit_id}/transcribe`; audio is validated and held in memory only.
8. With `MEDICAL_SUMMARIZATION_ENABLED=true`, the transcription endpoint creates a structured Arabic draft for any linked patient account, including existing and future accounts. The doctor can read/edit it with `GET/PUT /api/v1/doctor/visits/{visit_id}/summary`, retry with `POST .../summary/retry`, and approve it through the existing visit approval endpoint. Updates and approvals require the current `updated_at` value to prevent stale writes. Only approved notes and plans are returned to the patient.

## Synthetic-only RAG retrieval

Migration `0004_rag_pgvector` enables the Neon `vector` extension and creates `visit_embeddings` plus durable `rag_indexing_jobs`. The 2048-dimensional vector uses exact cosine search; there is intentionally no HNSW/IVFFlat index. A single current embedding is stored per visit/model, while source version and SHA256 prevent stale work from replacing a newer approved record.

RAG is disabled by default. It can run only when all of these server-side conditions hold:

- `RAG_ENABLED=true` is set in `backend/.env` and FastAPI/worker are restarted.
- The patient email ends with `@example.com` and the visit was marked synthetic by the backend.
- The visit, clinical note, and care plan are approved.

`CARELOOP_ENVIRONMENT=development` is the safe default. The Task 10 live verifier additionally requires the exact value `synthetic-staging`, a dedicated staging PostgreSQL/Neon database, and explicit command-line confirmations that the database is synthetic-only and that the OpenRouter key was rotated after any prior exposure. Flags are not sufficient by themselves: before its first write, the verifier also requires the database comment `careloop:synthetic-staging` and proves by aggregate queries that there are zero non-synthetic patient accounts and zero non-synthetic visits.

Real patient text is rejected before any embedding request. Approval only inserts a durable job in the same database transaction; it never calls OpenRouter. The separate worker reads the approved document, closes the database transaction, requests the embedding, re-checks its hash/version/approval, then upserts the vector. Provider failure does not roll back medical approval.

```env
OPENROUTER_EMBEDDING_MODEL=nvidia/nemotron-3.5-embed-1b:free
OPENROUTER_EMBEDDINGS_URL=https://openrouter.ai/api/v1/embeddings
EMBEDDING_DIMENSIONS=2048
RAG_ENABLED=false
```

The unified development launcher starts the worker automatically. To run the worker independently for operational debugging:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.rag_worker
# Process at most one job, optionally requeueing recoverable failures:
.\.venv\Scripts\python.exe -m app.cli.rag_worker --once --retry-failed
```

Protected retrieval-only endpoints:

### Task 10 isolated live verification

Never point this command at the primary CareLoop database. First create a separate Neon database that contains only disposable synthetic data, add the database comment `careloop:synthetic-staging` from the Neon SQL editor after verifying the selected database, put its URLs and a newly rotated OpenRouter key in the staging process environment, and keep the normal `.env` default unchanged. A branch cloned from real data is not acceptable until every real record has been removed and the aggregate isolation check passes.

```powershell
cd backend
$env:CARELOOP_ENVIRONMENT = 'synthetic-staging'
$env:SYNTHETIC_STAGING_DATABASE = 'true'
$env:RAG_ENABLED = 'true'
# Set DATABASE_URL, DIRECT_DATABASE_URL, and OPENROUTER_API_KEY securely for the isolated process.
python -m scripts.audit_synthetic_staging
# Continue only when SYNTHETIC_ISOLATION_VERIFIED=True.
.\.venv\Scripts\alembic.exe upgrade head
python -m scripts.audit_synthetic_staging
# Full Step 3 readiness requires SYNTHETIC_STAGING_READY=True.
.\.venv\Scripts\python.exe -m scripts.verify_rag_schema
.\.venv\Scripts\python.exe -m scripts.task10_live_rag --confirm-synthetic-staging --confirm-key-rotated
```

`scripts.audit_synthetic_staging` is read-only and prints only a credential-free database fingerprint, aggregate row counts, the database marker result, and migration readiness. It never prints account identities, connection URLs, credentials, or clinical content.

### One-patient follow-up test mode in development

The normal development database must never be marked as synthetic staging. Minute-based follow-up controls can be authorized for exactly one designated synthetic patient without widening access for any other account:

```env
CARELOOP_ENVIRONMENT=development
DEVELOPMENT_FOLLOWUP_TEST_MODE=true
DEVELOPMENT_FOLLOWUP_TEST_PATIENT_ID=<patient_records.id for the approved synthetic patient>
```

The feature remains denied unless all conditions pass on the server: the feature flag is true, the configured UUID exactly matches the authenticated patient's record, the portal email ends with `@example.com`, and that patient owns an `is_synthetic=true` visit. Production is always denied. The frontend hides the controls whenever the protected demo-clock endpoint denies access. Do not set these variables until the synthetic account and visit have been explicitly approved for test use.

The verifier creates unique `@example.com` doctor/patient accounts, approves two synthetic visits through the real API, launches the existing worker CLI, verifies `VECTOR(2048)` persistence and patient-isolated retrieval, then removes only the rows created by that run. It prints no passwords, JWTs, connection strings, keys, or source documents. Without all environment, database-marker, aggregate-isolation, and explicit-confirmation checks, it exits before any database write or provider call.

### Task 10 authorized existing-development mode

When the repository owner explicitly confirms that an existing development database contains synthetic fixtures only, the same verifier supports a narrower authorized-development mode. It does not reclassify or send any existing visit. It creates fresh `@example.com` fixtures through the normal invitation/approval APIs, verifies and then removes only those exact rows.

Before this mode can run, create a private transaction-consistent backup and retain the printed manifest path and credential-free database fingerprint:

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.backup_development_database --confirm-private-local-backup
```

Backups are stored under the git-ignored `backend/backups/` directory. Every table is exported with PostgreSQL `COPY` inside one `REPEATABLE READ READ ONLY` transaction. `manifest.json` records columns, row counts, sizes, SHA-256 hashes, schema revision, and the database fingerprint. `restore.psql` restores into a disposable recovery database with the identical schema; it must never be run against a healthy primary/development database.

Only after manually rotating the previously exposed OpenRouter key, run the authorized test in a temporary PowerShell process. Do not change the safe `.env` default permanently:

```powershell
$env:RAG_ENABLED = 'true'
.\.venv\Scripts\python.exe -m scripts.task10_live_rag `
  --confirm-authorized-development-database `
  --confirm-key-rotated `
  --expected-database-fingerprint <fingerprint-from-backup-command> `
  --backup-manifest <absolute-path-to-manifest.json>
```

The command refuses a wrong database fingerprint, a missing/tampered backup, a non-development environment, disabled RAG, an unexpected model/dimension, or missing explicit credential-rotation confirmation. Passing `--confirm-key-rotated` without actually replacing the exposed credential violates the safety contract.

If credential rotation is still pending, the provider-independent Neon integration can be executed with a deterministic local 2048-dimensional test double:

```powershell
$env:RAG_ENABLED = 'true'
.\.venv\Scripts\python.exe -m scripts.task10_live_rag `
  --confirm-authorized-development-database `
  --expected-database-fingerprint <fingerprint-from-backup-command> `
  --backup-manifest <absolute-path-to-manifest.json> `
  --local-deterministic-embeddings
Remove-Item Env:RAG_ENABLED
```

This mode still uses the real auth, approval API, durable jobs, worker service, document builder, Neon `VECTOR(2048)` storage, exact cosine query, retrieval API, RBAC checks, and cleanup. It prints `REAL_PROVIDER_CALLED=False` and can never count as a live OpenRouter/Nemotron pass.

- `POST /api/v1/patient/assistant/search` resolves the patient from the JWT and never accepts a patient ID.
- `POST /api/v1/doctor/patients/{patient_id}/assistant/search` requires an active doctor-patient link.

Request body: `{"question":"ما التحاليل المطلوبة؟","top_k":3}`. Results are approved source records with cosine similarity metadata; the score is relevance, not medical confidence. No LLM-generated answer, diagnosis, or recommendation is produced.

Uploads are stored in the ignored `UPLOAD_DIR` folder with MIME and size validation. Production must replace this with private encrypted object storage, malware scanning, retention, and backups. No upload is publicly served; download routes require the patient or linked doctor token.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The tests use a local SQLite database and synthetic users. They cover auth, invitations, role/ownership, draft/approve publication, STT, summary validation, embedding validation/failures, durable RAG jobs, stale-version exclusion, exact cosine ordering, model/patient filtering, and retrieval permissions. Providers are mocked; tests do not contact OpenRouter or read Neon medical rows.

For a complete check against the configured Neon database, run `scripts/neon_e2e.py`. It asks for the provisioned doctor's password without echoing it, uses unique synthetic records, verifies persistence and role boundaries, and removes the temporary rows/files before exiting. Do not run it against production data.

## Groq Whisper and OpenRouter configuration

Set these values only in `backend/.env`:

```env
GROQ_API_KEY=your-key
GROQ_STT_MODEL=whisper-large-v3
GROQ_TIMEOUT_SECONDS=60
STT_MAX_UPLOAD_BYTES=20971520
```

The endpoint accepts MP3, WAV, M4A, WebM, OGG, and FLAC, validates file signatures, limits uploads below Groq's free-tier direct-upload limit, and returns raw Arabic text for development inspection. It does not persist audio.

Set these values only in `backend/.env` to enable structured draft summaries:

```env
OPENROUTER_API_KEY=your-key
OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free
MEDICAL_SUMMARIZATION_ENABLED=true
MEDICAL_SUMMARIZATION_MAX_TOKENS=3000
MEDICAL_SUMMARIZATION_TEMPERATURE=0.2
```

No patient UUID allowlist is required. The doctor must have an active link to the patient and explicitly submit the consented recording. Audio is sent to Groq for transcription; transcript text is sent to OpenRouter and its selected model provider for summarization. The prompt requests strict JSON with symptoms, negation, duration, history, medication provenance/timing, tests, instructions, follow-up, uncertainty, and an Arabic summary. The provider output is validated and saved as an unapproved draft. The transcript is durably stored before the provider call for retry; audio is not stored. A doctor can reopen an unapproved visit from the patient profile to continue review. This is summarization/extraction only, not diagnosis or treatment advice.

After schema validation, a deterministic quality pass normalizes empty display-only values, removes clear duplicates, assigns medication provenance from its source list, and creates transcript-backed review warnings when duration, medication details, follow-up, or ambiguous clinical wording did not map safely. It never fills a missing medical fact. Warnings include a short source excerpt and require explicit doctor acknowledgement before approval. Existing records without the newer provenance and uncertainty-detail fields remain readable through schema defaults.

Migration `0003_structured_care_plan` extends the existing care-plan entities instead of introducing a parallel workflow. `MedicationInstruction` is the prescription-ticket item and stores strength, prescribed dose/unit, quantity, frequency, duration, administration instructions, optional dates, source text, confirmation, and approval metadata. `FollowUpTask` stores a title and category while remaining linked to its visit through `CarePlan`. Follow-up interval, instructions, optional confirmed date, status, and plan version live on `CarePlan`. AI candidates always start unconfirmed; approval rejects any remaining unconfirmed prescription, task, or follow-up candidate.

To test the real provider with a fixed synthetic transcript, explicitly run:

```powershell
.\.venv\Scripts\python.exe -m scripts.openrouter_smoke --confirm-synthetic
```

The command requires a configured key and enabled summarization. It never uses database patient records. Review the output medically; valid JSON does not imply an accurate summary.

The animated frontend orb remains scripted UI/TTS. Its patient text field can display retrieval-only approved records when synthetic RAG is explicitly enabled; it still performs no agent reasoning, diagnosis, treatment recommendation, or generated medical answer.
