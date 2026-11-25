# CareLoop — Step 2 / Task 2.3 Implementation Report

## Result

Task 2.3 adds an authenticated, database-backed, resumable patient onboarding
conversation manager around the existing Task 2.2 story-processing pipeline.
It does not add a React Native voice interface, does not call ElevenLabs, and
does not finalize or clinically verify patient statements.

## Files created or modified

- `backend/app/models/entities.py` — onboarding session and turn ORM models.
- `backend/app/schemas/onboarding.py` — strict API/session/message/summary schemas.
- `backend/app/services/patient_story_prompts.py` — versioned opening prompt that
  reuses the centralized CareLoop persona.
- `backend/app/services/onboarding_manager.py` — visit resolution, opening,
  start/resume, multi-turn persistence, corrections, idempotency, and review state.
- `backend/app/api/patient_onboarding.py` — authenticated patient endpoints.
- `backend/app/main.py` — registers the onboarding router.
- `backend/alembic/versions/0008_patient_onboarding_sessions.py` — additive migration.
- `backend/tests/test_onboarding_conversation.py` — isolated SQLite integration tests.
- `CARELOOP_NEW_WORKFLOW_IMPLEMENTATION.md` — workflow handoff update.

No frontend, Whisper, ElevenLabs, QR activation, prescription, or existing
clinical table implementation was changed.

## Database design

### `patient_onboarding_sessions`

- UUID primary key.
- `patient_id -> patient_records.id`.
- `visit_id -> visits.id`.
- backend-owned `status` and `stage`.
- structured `draft_story`, `asked_topics`, `corrections`, and `uncertainty` JSON.
- one persisted opening message.
- created/updated timestamps.
- a partial unique index prevents more than one active
  (`not_started`, `in_progress`, `ready_for_review`) session for the same
  patient and visit.

### `patient_onboarding_turns`

- UUID primary key and `session_id -> patient_onboarding_sessions.id`.
- patient message, assistant response, selected topic, and response snapshot.
- `(session_id, client_request_id)` is unique for idempotency.
- reusing an ID with different message content returns a conflict instead of
  silently replaying an unrelated response.

The migration is additive and is the single Alembic head after
`0007_visit_intake_followups`. It was **not applied to Neon**. The schema was
exercised through SQLAlchemy `create_all` using the repository's isolated SQLite
test database. A PostgreSQL staging migration replay remains separate from this
implementation verification.

## Patient and visit authorization

- Every endpoint requires the existing patient JWT role dependency.
- The medical identity is derived from `PatientRecord.portal_user_id`; the API
  never accepts a patient ID.
- A supplied visit UUID must belong to that patient.
- Without a visit UUID, selection is deterministic: newest `visit_date`, then
  newest `created_at`, then UUID. Patient names are never used for selection.
- Session reads and message writes filter by both session UUID and the current
  authenticated patient record.
- Specialty comes from the visit, falling back to the linked doctor's profile.
- First name, complaint, and visit date come only from authorized stored context.

## Conversation lifecycle

```text
not_started (reserved)
  -> in_progress / storytelling
  -> in_progress / clarification
  -> in_progress / paused
  -> ready_for_review / review
  -> completed / completed (reserved for Task 2.5)
```

Starting the same patient/visit again resumes the active session and returns the
stored opening rather than calling the opening generator again. Explicit stop
requests pause the session without discarding the draft. Provider or validation
failures return an unavailable response while leaving the saved draft and turns
unchanged.

Each successful message calls the existing `PatientStoryProcessingService`,
persists only validated proposed state, appends patient-reported corrections and
uncertainty, tracks the backend-selected asked topic, and returns at most one
assistant question. No LLM output can issue arbitrary database updates.

## Opening message

The opening prompt reuses `CARELOOP_PATIENT_PERSONA`. It receives only the
authenticated first name and authorized visit specialty/complaint. The provider
uses the existing Groq GPT-OSS adapter and strict JSON. Publication is
conservative: free generated wording is accepted only when it exactly matches
the deterministic context-derived safe wording; otherwise the safe Egyptian
fallback is stored. The greeting is generated once per session and returned as
text for future Task 2.4 TTS integration.

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/patient/onboarding/status` | Current active status, optionally for an authorized visit UUID. |
| `POST` | `/api/v1/patient/onboarding/start` | Start or resume; optional authorized `visit_id`. |
| `POST` | `/api/v1/patient/onboarding/message` | Process one text turn through Task 2.2. |
| `GET` | `/api/v1/patient/onboarding/session` | Load structured state and ordered turn history. |
| `GET` | `/api/v1/patient/onboarding/summary` | Review-ready patient-reported, unverified summary. |

Clients should provide a stable `client_request_id` for every message. If it is
omitted, the server creates one, but a network retry cannot then be correlated
by the client.

## Synthetic example

1. The authenticated patient starts onboarding for an owned visit.
2. The backend returns the persisted greeting:
   `إزيك يا محمد، عامل إيه؟ ... احكيلي براحتك إيه اللي حصل معاك.`
3. Patient: `أنا بطني بتوجعني بقالي تلات أيام والوجع بيزيد بعد الأكل.`
4. Task 2.2 returns validated patient-reported duration/progression and selects
   `chronic_conditions`.
5. Assistant: `تمام يا محمد، عندك أي أمراض مزمنة بتتابع معاها؟`
6. The selected topic is stored so it cannot be asked again.
7. A later correction replaces the proposed duration and is also retained in
   the corrections list with patient-reported/unverified metadata.
8. When no more suitable topics remain, status becomes `ready_for_review`; the
   structured summary preserves unknown and declined fields and is not a final
   medical record.

## Verification and safety boundary

- Task 2.3 integration tests use synthetic identities and the isolated SQLite
  database configured in `tests/conftest.py`.
- Task 2.3 tests: **11 passed**, 0 failed.
- Full backend suite: **155 passed**, 0 failed (220 third-party deprecation warnings).
- `npx tsc --noEmit`: passed.
- `npx expo lint`: passed.
- Alembic graph inspection: `0008_patient_onboarding_sessions (head)`.
- GPT-OSS/opening behavior is mocked; no provider credits are consumed.
- No raw messages or credentials are written to application logs by this flow.
- No migration command was run against the configured Neon database.
- No real patient record, visit, or clinical record was changed.

Remaining production work:

- Apply and verify migration 0008 only in an explicitly isolated PostgreSQL
  staging database before any development Neon rollout.
- Task 2.4 must send stable request IDs and build the voice/text UI.
- Task 2.5 must implement explicit patient review/confirmation and the completed
  transition; this task intentionally does not finalize information.
- Define retention/encryption policy for stored conversation text before production.

## Final status

```text
STEP 2 — TASK 2.3

Conversation Manager: IMPLEMENTED
Patient Context: IMPLEMENTED
Session Persistence: IMPLEMENTED
Multi-turn State: IMPLEMENTED
Correction Handling: IMPLEMENTED
Question Tracking: IMPLEMENTED
Opening Message: IMPLEMENTED
Onboarding APIs: IMPLEMENTED
Automated Tests: PASSED
Synthetic DB Integration: VERIFIED
Real Neon Writes: NONE
```

