# CareLoop — Step 1 implementation report

Status: implemented in code and verified against the isolated SQLite test environment. The new Alembic revision has **not** been applied to the configured Neon database because this task explicitly requires separate authorization before mutating it.

## Existing architecture reused

- FastAPI, SQLAlchemy, Alembic, JWT/RBAC and clinic memberships.
- The existing `PatientRecord`, `DoctorPatientLink`, `Visit`, `Prescription`, `PrescriptionImage`, QR activation and secure image-download flows.
- Expo Router, the existing mobile-first UI components, token storage and API client.
- Existing doctor/reception/patient navigation and prescription-image cards.

No parallel patient table or second prescription system was created. Existing RAG/answer services remain present but are not called by the Step 1 intake or follow-up workflow.

## Data model changes

Migration: `backend/alembic/versions/0007_visit_intake_followups.py`

- Extends `visits` with `clinic_id`, specialty, chief complaint, complaint source, operational visit date and intake status.
- Adds nullable `prescriptions.visit_id`, keeping legacy prescriptions valid while new prescriptions can be attached to a visit.
- Adds `follow_up_schedules`, one operational schedule per source visit, with clinic/patient/doctor ownership, due time, status, optional note and explicit checked-in visit link.
- Backfills existing visit clinic IDs from their patient records and aborts if any visit cannot be assigned safely.
- Does not delete or rewrite clinical records, prescriptions, accounts or QR tokens.

Follow-up scheduling is deliberately separate from arrival. A due follow-up stays scheduled until staff explicitly checks the patient in; check-in creates one new waiting visit and is idempotent.

## Backend API

New router: `backend/app/api/clinic_workflow.py`

- `GET /api/v1/workflow/doctors`
- `POST /api/v1/workflow/visits`
- `GET /api/v1/workflow/visits`
- `GET /api/v1/workflow/visits/{visit_id}`
- `PATCH /api/v1/workflow/visits/{visit_id}`
- `PUT /api/v1/workflow/visits/{visit_id}/follow-up`
- `GET /api/v1/workflow/follow-ups?bucket=all|due|upcoming|overdue`
- `PATCH /api/v1/workflow/follow-ups/{follow_up_id}`
- `POST /api/v1/workflow/follow-ups/{follow_up_id}/check-in`

Modified:

- `POST /api/v1/reception/prescriptions` accepts optional `visit_id`, validates clinic/patient/doctor consistency and returns `visitId`.
- Existing doctor visit creation now always sets the doctor clinic and operational intake metadata, so it remains compatible after migration 0007.
- Prescription payloads for doctor, patient, reception and sync state include optional `visitId`.

Security boundaries:

- Receptionists can see and modify operational intake/follow-up data only in their clinic.
- Doctors only see visits and follow-ups assigned to them.
- Patients are denied all staff workflow endpoints.
- Reception responses do not return clinical notes, AI summaries or restricted care-plan content.
- Existing secure prescription-image authorization and one-time QR rules are unchanged.

## Frontend changes

- `src/app/reception/visit/new.tsx`: fast new/returning-patient intake, doctor and specialty selection, patient-reported complaint, visit date and waiting-list creation.
- `src/app/reception/(tabs)/index.tsx`: waiting-list dashboard plus due/overdue counts.
- `src/app/reception/(tabs)/follow-ups.tsx`: due, upcoming and overdue lists; explicit check-in and cancellation.
- `src/app/reception/patient/[id].tsx`: visit history and explicit new visit/check-in action.
- `src/app/reception/prescription/new.tsx`: can associate captured prescription images with the selected visit.
- `src/app/doctor/(tabs)/index.tsx`: assigned patient cards show latest intake complaint/date/status.
- `src/app/doctor/patient/[id].tsx`: authorized visit history, prescription images and follow-up scheduling after N days or on an exact date.
- `src/services/api-client.ts`: typed Step 1 API integration.

Patient QR activation and prescription access screens were preserved. No OCR, STT, TTS, SOAP generator, AI agent or new AI interface was introduced.

## Automated verification

Isolated tests use `sqlite:///./careloop-tests.db`; `backend/tests/conftest.py` prevents Neon/network use.

- Full backend suite: `89 passed` after the final Step 1 test addition (run command below).
- Step 1 tests cover new patient intake, returning record reuse, a second visit, doctor assignment visibility, five-day scheduling, due/upcoming/overdue buckets, explicit idempotent check-in, patient/clinic denial, visit-linked prescription upload and preserved QR issuance.
- TypeScript: `npx tsc --noEmit` passed.
- Expo lint: `npx expo lint` passed.
- Expo Doctor: `20/20 checks passed` after aligning the SDK 58 patch versions with `npx expo install --fix`.
- Expo Web export: passed with the new visit and follow-up routes bundled.
- Static regression checks: chatbot UI and platform token storage passed.

`npm install` reported 19 dependency-audit findings (18 moderate, 1 high). No unsafe `npm audit fix --force` was run; dependency remediation should be reviewed separately rather than mixed into Step 1.

## Apply and run

First run tests without touching Neon:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m pytest -q

cd A:\CareLoop\CareLoopAI
npx tsc --noEmit
npx expo lint
```

After reviewing backup/target and explicitly authorizing the Neon schema change:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m alembic upgrade head
```

Start development services:

```powershell
# terminal 1
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.dev_server --host 0.0.0.0 --port 8000

# terminal 2
cd A:\CareLoop\CareLoopAI
npx expo start -c
```

## Remaining/manual checks

- Migration 0007 still needs an explicitly authorized backup and application to Neon.
- Physical-device QA remains for camera capture, QR activation and prescription-image viewing.
- Clinic timezone is fixed to `Africa/Cairo` in Step 1; a configurable per-clinic timezone can be introduced later if multi-region clinics are required.
- No automated WhatsApp/push reminders were added; Step 1 only schedules and lists follow-ups.

## Step 2 handoff

Future work should treat `visits.chief_complaint` as patient-reported intake context, not a diagnosis. Use `follow_up_schedules` for operational due dates and never infer arrival from its due state. Any later AI feature must preserve clinic/doctor authorization and must not interpret prescription images unless a separately approved OCR phase is implemented.
