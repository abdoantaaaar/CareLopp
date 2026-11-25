# CareLoop AI — Patient Onboarding & Clinical Session Workflow Report

> Implemented and verified on 2026-11-03 (Africa/Cairo).

## 1. Original workflow problem

The original schema used `users.id` as both the login identity and the clinical patient identity. A doctor could only receive a usable patient ID after invitation activation created a patient user. This incorrectly made application signup a prerequisite for consultation, visit creation, approval, tasks, and RAG indexing.

## 2. New doctor-first workflow

```text
Doctor Dashboard
  → Start New Session
  → Search an existing medical record OR create a minimal record
  → Confirm recording consent OR continue with manual notes
  → Record and transcribe (when consented) OR enter notes manually
  → Review structured draft
  → Doctor approval
  → Visit persistence and RAG indexing job
  → Finish / view record / start another session
  → Optional patient invitation now or later
```

The clinical workflow no longer creates or requires a patient login. The minimum frontend form requires only the patient name; phone is optional.

## 3. Patient medical identity and account architecture

Migration `0005_patient_medical_identity` adds `patient_records`:

| Column | Purpose |
| --- | --- |
| `id` | Stable clinical patient UUID used by visits and related clinical tables. |
| `full_name` | Doctor-visible medical-record name. |
| `phone` | Optional contact/search field; not accepted alone as activation proof. |
| `date_of_birth` | Optional clinical identity field supported by the API. |
| `portal_user_id` | Nullable unique link to the activated application user. |
| `created_by_doctor_id` | Doctor who created the independent medical record. |

`users` remains the authentication identity. `patient_profiles` remains account-specific login/profile metadata. Existing patient-account UUIDs were reused as their medical-record UUIDs during backfill, so historical `patient_id` values did not change.

The following foreign keys now target `patient_records.id`: doctor-patient links, appointments, visits, medical summaries, care plans, follow-up tasks, document ownership, visit embeddings, and RAG indexing jobs.

## 4. Migration and data preservation

- Previous Neon revision: `0004_rag_pgvector`.
- Backup created before migration: `careloop_backup_0005_20261103_092243` in the configured Neon database.
- Backup contains copies of all 19 pre-migration public tables and metadata; no row content or connection details were printed.
- Applied revision: `0005_patient_medical_identity (head)`.
- Existing activated patient accounts backfilled: 1.
- Existing patient medical records after backfill: 1.
- Preserved-table row counts match the backup.
- Orphaned patient references: 0.
- Existing visits, summaries, plans, tasks, documents, embeddings, and indexing jobs were not duplicated or rewritten.

The downgrade refuses to run if account-independent patient records have since been created, preventing destructive rollback of valid new clinical identities.

## 5. Backend API changes

| Method | Endpoint | Behavior |
| --- | --- | --- |
| POST | `/api/v1/doctor/patients` | Creates a medical record and doctor link without a user account. Detects an exact linked phone or name/DOB duplicate. |
| POST | `/api/v1/doctor/patients/{patient_id}/visits` | Creates a visit for a linked medical record; accepts the recording-consent decision. |
| POST | `/api/v1/doctor/patient-invitations` | New clients provide `patient_id`; invitation references an existing linked record. |
| POST | `/api/v1/auth/activate-patient` | Locks and claims the invitation, creates the portal user, and links it to the existing medical record. |

Legacy invitations without `patient_id` remain accepted only for backward compatibility with already-issued/pre-redesign flows. The new frontend always creates or selects the medical record first.

## 6. Invitation and delayed activation security

- Invitation codes remain random, stored as hashes, expiring, one-time, and doctor-only to create.
- A new invitation is authorized against the doctor-patient link.
- An activated record cannot receive another activation invitation.
- When `intended_email` is provided, activation must use exactly that address.
- When a record already contains a phone, activation must match it, but phone matching alone never grants access; the one-time secret is still required.
- Activation uses a row lock and refuses reused, expired, missing-record, already-linked, duplicate-email, and duplicate-phone attempts.
- Activation updates `portal_user_id`; it does not create a second patient record or copy visits.
- No SMS or email delivery is claimed. Codes are shown for explicit manual sharing.

## 7. Recording consent

Visits now store nullable `recording_consent` and `recording_consent_at`. The recording component requires a non-defaulted checkbox. Before microphone recording begins, the frontend creates the visit with `recording_consent=true`. The transcription endpoint rejects a visit without persisted explicit consent using HTTP 409.

If consent is declined, the doctor can continue to the manual clinical-note workflow with `recording_consent=false`; consultation documentation and approval remain available without audio.

## 8. Frontend changes

- Doctor dashboard has a prominent `بدء جلسة جديدة` action.
- New Expo Router screen: `src/app/doctor/session/new.tsx`.
- Existing patients can be searched by name or phone and selected directly.
- A new minimal medical record can be created with name and optional phone, then opens the session immediately.
- Patient cards show whether the record has an activated app account.
- The patient list no longer creates an invitation as a side effect of adding a record.
- Session screens persist recording consent, offer a manual workflow when consent is declined, and show a completion state after approval.
- Completion actions include finish/view record, start another session, and optional invitation.
- Invitations can also be generated later from the patient profile.
- Manual and AI-assisted review paths use clinical language and no longer imply that an inactive account was notified.

## 9. AI and RAG behavior

Existing STT, medical summarization, approval, RAG document generation, OpenRouter Nemotron embedding, pgvector retrieval, and Groq GPT-OSS answer services were preserved.

RAG jobs and embeddings now reference the independent medical-record ID. In the authorized development environment, an approved visit for an unactivated record can enqueue normally. After activation, patient endpoints resolve the portal user to the same medical-record ID, so existing approved visits and vectors become accessible without reindexing or duplication.

No new model or provider was added. No live STT/summarization/provider call was required for this schema workflow verification.

## 10. Security validation

Automated coverage verifies:

- doctor-only record creation;
- no user account created with a new medical record;
- repeat visits for one unactivated record;
- linked-doctor enforcement and unlinked-doctor denial;
- persisted recording consent and transcription denial without it;
- duplicate linked-patient detection;
- intended-email mismatch rejection;
- invitation reuse rejection;
- delayed activation reuses the same record and visits;
- draft information remains hidden from patient accounts;
- approved historical visits appear after activation;
- unactivated approved visits can create RAG jobs;
- existing activated account workflows remain operational.

## 11. Verification results

- Backend: `75 passed`, `0 failed`; one dependency deprecation warning.
- TypeScript: passed (`npx tsc --noEmit`).
- Expo lint: passed.
- Expo Doctor: `20/20` checks passed.
- Expo Web export: passed, including the new `/doctor/session/new` route.
- Neon database health and doctor sync: HTTP 200.
- Live temporary Neon workflow: passed.
- Temporary live records: removed.
- Post-cleanup table counts: still match the pre-migration backup.

The live workflow actually created an account-independent medical record, approved a manual visit, verified the RAG job, invited the record afterward, activated a user, and loaded the existing approved visit through that account. It did not call external AI providers and printed no clinical content.

## 12. Files created or materially modified

Backend:

- `backend/app/models/entities.py`
- `backend/alembic/versions/0005_patient_medical_identity.py`
- `backend/app/api/auth.py`
- `backend/app/api/deps.py`
- `backend/app/api/doctor.py`
- `backend/app/api/patient.py`
- `backend/app/api/rag.py`
- `backend/app/schemas/api.py`
- `backend/app/services/state.py`
- `backend/app/services/rag_access_policy.py`
- `backend/app/services/rag_indexing_service.py`
- `backend/app/services/rag_service.py`
- `backend/tests/test_patient_onboarding.py`
- consent/RAG/backward-compatibility test updates
- `backend/scripts/backup_before_patient_identity.py`
- `backend/scripts/verify_patient_identity_migration.py`
- `backend/scripts/verify_patient_onboarding_live.py`

Frontend:

- `src/app/doctor/session/new.tsx`
- `src/app/doctor/session/[patientId].tsx`
- `src/app/doctor/summary/[patientId].tsx`
- `src/app/doctor/(tabs)/index.tsx`
- `src/app/doctor/(tabs)/patients.tsx`
- `src/app/doctor/patient/[id].tsx`
- `src/components/session-recorder.tsx`
- `src/components/patient-card.tsx`
- `src/services/api-client.ts`
- `src/state/demo-context.tsx`
- `src/types/index.ts`

## 13. Run and test commands

Backend plus RAG worker in the `careloop-ai` Conda environment:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.dev_server --host 0.0.0.0 --port 8000
```

Frontend:

```powershell
cd A:\CareLoop\CareLoopAI
npx expo start -c
```

Validation:

```powershell
cd A:\CareLoop\CareLoopAI\backend
C:\Users\Administrator\miniconda3\envs\careloop-ai\python.exe -m pytest -q

cd A:\CareLoop\CareLoopAI
npx tsc --noEmit
npx expo lint
npx expo-doctor
```

## 14. Remaining limitations

- SMS/email invitation delivery is not implemented; sharing remains manual and honest.
- Physical Android/iOS recording and consent interaction was not manually exercised during this implementation; Expo static/build validation passed and backend consent enforcement is automated.
- DOB is accepted by the backend but the minimal new-session form currently exposes only name and optional phone to keep intake short.
- The backup schema is intentionally retained for recovery and should only be removed later under an explicit retention decision.
