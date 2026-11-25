# CareLoop — Step 2 / Task 2.5 Final Report

Audit date: 2026-11-05 (Africa/Cairo)

## Outcome

Task 2.5 adds an authenticated Arabic RTL review/correction screen, an
idempotent confirmation API, and a separate persistent patient-reported visit
report. Confirmation does not update `medical_summaries`, `clinical_notes`,
`care_plans`, prescriptions, or doctor-approved instructions.

The saved report retains `source = patient_reported`,
`clinical_verification = unverified`, the validated final `PatientStory`, a
server-generated correction audit, and patient/visit/session ownership.

## Files

Created:

- `backend/alembic/versions/0009_patient_reported_visit_reports.py`
- `backend/tests/test_onboarding_confirmation.py`
- `CARELOOP_STEP2_TASK25_FINAL_REPORT.md`

Modified:

- `backend/app/models/entities.py`
- `backend/app/schemas/onboarding.py`
- `backend/app/services/onboarding_manager.py`
- `backend/app/api/patient_onboarding.py`
- `src/services/api-client.ts`
- `src/app/patient/onboarding/review.tsx`
- `CARELOOP_NEW_WORKFLOW_IMPLEMENTATION.md`
- `README.md`

## API

- `POST /api/v1/patient/onboarding/confirm` requires a patient JWT and accepts
  `session_id`, validated `final_story`, and `expected_updated_at`. It checks
  ownership, visit ownership, ready status, and draft freshness. An exact retry
  returns the same report; changed duplicate content returns HTTP 409.
- `GET /api/v1/patient/onboarding/report?session_id=<uuid>` returns the owning
  patient's confirmed report. Cross-patient access returns HTTP 404.

## Database status

- Code head: `0009_patient_reports`.
- The migration is additive and does not rewrite existing clinical records.
- Original Task 2.5 run made no Neon writes.
- Deployment update (2026-11-05): migration `0009_patient_reports` was applied
  to the configured Neon development database to fix the missing-table runtime
  error. It created only the new table/index and did not rewrite clinical rows.
- Persistence tests used the isolated SQLite database from test configuration.

## Verification executed

| Check | Result |
| --- | --- |
| Backend tests | 163 passed |
| TypeScript | Passed |
| Expo lint | Passed |
| Expo Doctor | 20/20 passed |
| Expo Web export | Passed |
| Voice static checks | 16/16 passed |
| Alembic code head | 0009 (head) |
| Live provider/device E2E | Not executed |
| Real Neon migration | Applied later as the authorized missing-table fix |

Automated coverage includes ready-only confirmation, idempotency, stale-write
rejection, cross-patient isolation, report retrieval, correction audit, session
completion, and proof that clinician notes/follow-up remain unchanged. Provider
tests are mocked/synthetic by default; they do not prove live model accuracy.

## Run on Windows PowerShell

Apply the migration only after authorizing the target database, then run:

```powershell
conda activate careloop-ai
cd A:\CareLoop\CareLoopAI\backend
alembic upgrade head
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

In a second terminal:

```powershell
cd A:\CareLoop\CareLoopAI
npx expo start
```

Isolated tests (never Neon):

```powershell
cd A:\CareLoop\CareLoopAI\backend
.\.venv\Scripts\python.exe -m pytest -q
```

## Synthetic demo after authorized migration deployment

1. Register a synthetic patient/visit through Reception.
2. Upload a synthetic prescription and generate the activation QR.
3. Activate and sign in as that patient.
4. Open Complete Your Profile and continue by voice or text.
5. Reach review, inspect statuses, and correct values.
6. Press **تأكيد وحفظ المعلومات**.
7. Open the dashboard and restart/sign in to verify onboarding does not repeat.
8. Verify the owner can read the report and another patient cannot.

## Final status

```text
CARELOOP — STEP 2 FINAL STATUS

QR Activation: VERIFIED (existing automated tests; no live Task 2.5 run)
Patient First Login: VERIFIED (automated/static flow)
Voice Onboarding UI: VERIFIED (type/lint/build/static; no device E2E)
Whisper STT: VERIFIED (mocked automated tests; no live Task 2.5 call)
GPT-OSS Storytelling: VERIFIED (mocked automated tests; no live Task 2.5 call)
Structured Medical JSON: VERIFIED (automated validation)
Follow-up Questions: VERIFIED (automated tests)
ElevenLabs TTS: VERIFIED (existing tests; no live Task 2.5 call)
Multi-turn Conversation: VERIFIED (automated tests)
Session Persistence: VERIFIED (isolated database tests)
Patient Review Screen: VERIFIED (type/lint/Web build and API tests)
Patient Confirmation: VERIFIED (isolated API tests)
Confirmed Report Persistence: VERIFIED (isolated database tests)
Patient Dashboard Navigation: VERIFIED (static/build; no device E2E)
Automated Tests: PASSED — 163 passed
Live End-to-End Test: NOT TESTED
Real Neon Writes: schema migration 0009 applied later; no clinical rows rewritten
```

Step 2 is implemented and automated/build-verified, and migration 0009 is now
deployed to the configured development database. It is not fully live-verified
until the physical-device, live-provider flow is executed once. Step 3 was not
started.
