# CareLoop Step 3 — Existing Neon Integration

Audit date: 2026-11-11 (Africa/Cairo)

## Database migration

- Configured database connection: verified without printing credentials.
- Credential-free database fingerprint: `5d8d6d9851d6e3ed26a5be715e52d2fff714a9af99073b31994a100f1453edd2`.
- Previous revision: `0009_patient_reports`.
- Current revision: `0010_patient_followup_rag`.
- Generated SQL was reviewed before application. Upgrade operations were limited to `CREATE TABLE`, `CREATE INDEX`, `ALTER TABLE ADD COLUMN`, and the Alembic revision update.
- pgvector and both 2048-dimensional visit/report vector columns were verified.

## Backup and preservation

- Private backup directory: `backend/backups/task10_20261111T183956Z_5d8d6d9851d6` (git-ignored).
- Manifest revision: `0009_patient_reports`.
- 29 table files and 110 rows passed row-count and SHA-256 verification.
- `restore.psql` passed SHA-256 verification.
- After migration, 28 pre-existing tables and 109 rows were compared on every pre-existing column. `alembic_version` was the only excluded row because it was expected to change.
- Result: `EXISTING_DATA_PRESERVED=True`.

Baseline and postflight counts remained identical:

| Table | Rows |
| --- | ---: |
| users | 7 |
| patient_records | 5 |
| doctor_patient_links | 5 |
| visits | 10 |
| documents | 0 |
| clinical_notes | 2 |
| care_plans | 2 |
| medication_instructions | 2 |
| follow_up_tasks | 0 |
| patient_onboarding_sessions | 3 |
| patient_reported_visit_reports | 1 |

## Step 3 schema

Verified present:

- `patient_follow_up_opportunities`
- `demo_clock_states`
- `patient_report_embeddings`
- `patient_report_indexing_jobs`
- Session/report lineage and version columns from migration 0010
- Required foreign keys, indexes, retry metadata, and `VECTOR(2048)` columns

## Application smoke verification

- FastAPI `/health`: 200.
- FastAPI `/health/database`: 200.
- Initial onboarding, report confirmation, follow-ups, timeline, patient/doctor answer, and patient/doctor voice paths are registered in OpenAPI.
- The smoke server was started without the RAG worker and then stopped. No provider call was made.

## Development follow-up test mode

The database remains `CARELOOP_ENVIRONMENT=development`; it was not marked as synthetic staging. A strict opt-in was added for one patient only:

```env
DEVELOPMENT_FOLLOWUP_TEST_MODE=true
DEVELOPMENT_FOLLOWUP_TEST_PATIENT_ID=<explicit approved patient_records.id>
```

Server access additionally requires an `@example.com` patient portal account and an `is_synthetic=true` visit owned by that exact patient. Current configuration keeps the mode disabled, and no eligible synthetic patient/visit currently exists. No test account or record was created automatically.

## Automated verification

- Backend: 182 passed.
- TypeScript: passed.
- Expo lint: passed.
- Provider calls: not executed.
- Physical-device voice flow: not executed.

## Manual-test blocker

Migration and application integration are complete. Three-minute follow-up and live voice/RAG testing remain blocked until the owner explicitly approves or creates one synthetic `@example.com` patient with an `is_synthetic=true` visit and configures its `patient_records.id`. Existing real patient records must not be used for simulated time or automatic provider testing.
