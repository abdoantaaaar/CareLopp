# CareLoop — Prescription Workflow Implementation

Implementation audit date: **2026-11-03**.

## Result

The active application workflow is now prescription-first and supports three roles: doctor, receptionist, and patient. The old audio recording, STT review, visit-summary, appointment, and doctor-created-patient screens were removed from active Expo Router navigation. Their backend data and AI/RAG modules remain intact for historical compatibility.

The operational flow is:

```text
Receptionist login
  → capture front prescription image
  → optionally capture back image
  → select an existing patient or create a medical record
  → save prescription without OCR/AI
  → receive a one-time QR
  → open the OS share sheet or save QR
  → patient scans/uploads QR
  → patient sees name/age and creates email/password
  → patient dashboard and prescription history
```

## Architecture

- `users` stores authenticated doctor, receptionist, and patient accounts.
- `patient_records` remains the medical identity and can exist without an account.
- `clinics` and `clinic_staff_memberships` scope reception and staff access.
- `prescriptions` stores patient, clinic, optional doctor, uploader, date, and `ocr_status=not_started`.
- `prescription_images` stores front/back private file metadata and future crop/OCR fields.
- `patient_activation_tokens` stores only a SHA-256 token hash, expiry, issuer, revoke time, and consume time.
- Images use the repository's actual private local `UPLOAD_DIR` implementation. They are never returned through public permanent URLs; authenticated image routes perform role and relationship checks.

The repository did not contain MinIO or another object-storage client. No unsupported storage integration was claimed or fabricated. Production deployment still needs managed private object storage.

## Receptionist workflow

Reception navigation contains only Home and Patients. Home exposes `+ إضافة روشتة جديدة` as the primary action. The four-step flow provides:

1. Native document scanning for the front image with maximum quality and system cropping/straightening where supported.
2. Optional back image with the same capture/retake flow.
3. Existing-patient search by name, phone, or file identifier, or minimal new record creation with name, optional age/phone, and doctor selection when multiple doctors exist.
4. Confirmation, private upload, database transaction, and QR issuance.

The patient file shows identity, account status, prescription count/history, original images, add-prescription action, nonclinical detail editing, and QR reissue only for unactivated accounts.

## QR activation and security

- Tokens are generated with `secrets.token_urlsafe(32)` and stored only as SHA-256 hashes.
- Default lifetime is 60 minutes through `ACTIVATION_TOKEN_EXPIRE_MINUTES`.
- Reissuing a token revokes previous unused tokens.
- Token redemption uses an atomic conditional claim, preventing two simultaneous activations.
- Invalid, expired, revoked, used, and already-activated states return safe failures.
- Validation returns only patient name, optional age, and token expiry.
- Patient account creation, medical-record linking, and token consumption share one database transaction.
- Activation validation is rate-limited in process. A shared Redis-backed limiter is still recommended for multi-instance production.
- QR is a bearer credential and does not independently verify identity. Reception must confirm the recipient before sharing it.

The patient can scan QR through the camera or decode a QR image selected from the gallery, which supports WhatsApp-received images. After activation, regular email/password login is used and QR reuse is rejected.

Password-reset API behavior is deliberately honest: it returns a generic anti-enumeration response and reports that delivery is not configured. No email is claimed to have been sent.

## Doctor and patient experience

Doctor navigation is reduced to patient search and patient files. A doctor sees only actively linked patients, saved prescription images, and relevant existing approved clinical information. The existing text-based grounded assistant remains available and does not interpret prescription images.

The patient home shows profile fields and prescription count. My Prescriptions displays authenticated front/back images in a full-screen zoomable viewer. The assistant remains available only over existing approved medical records and explicitly does not infer prescription contents.

## APIs

Authentication:

- `POST /api/v1/auth/login`
- `GET /api/v1/auth/me`
- `POST /api/v1/auth/activation/validate`
- `POST /api/v1/auth/activate-qr`
- `POST /api/v1/auth/forgot-password`
- Legacy invitation activation remains backend-compatible but has no active UI.

Reception:

- `GET /api/v1/reception/home`
- `GET /api/v1/reception/doctors`
- `GET /api/v1/reception/patients`
- `POST /api/v1/reception/patients`
- `GET/PATCH /api/v1/reception/patients/{patient_id}`
- `POST /api/v1/reception/prescriptions`
- `POST /api/v1/reception/patients/{patient_id}/activation`
- `POST /api/v1/reception/patients/{patient_id}/activation/revoke`

Doctor/patient:

- `GET /api/v1/doctor/patients/{patient_id}/prescriptions`
- `GET /api/v1/patient/profile`
- `GET /api/v1/patient/prescriptions`
- `GET /api/v1/prescriptions/{prescription_id}/images/{front|back}` with role-aware authorization.

## Migration and Neon verification

Migration: `0006_prescription_workflow`.

Before applying it, the public Neon schema was copied server-side to:

`careloop_backup_0006_20261103_122107`

The migration was applied from `0005_patient_medical_identity` to `0006_prescription_workflow`. Verification after migration and again after live E2E cleanup reported:

- all 20 preserved table counts match the backup;
- one clinic exists;
- one existing doctor membership was backfilled;
- zero patients have a missing clinic;
- zero doctors lack an active clinic membership;
- no row content or credentials were printed.

No existing patient, account, visit, clinical record, document, embedding, or RAG job was modified or deleted.

## Verification performed

- Backend suite: **83 passed, 0 failed**, with one third-party Starlette deprecation warning.
- New prescription workflow tests: **8 passed**, including front-only, front/back, existing patient reuse, QR activation, reinstall-style login, invalid/expired/revoked/reused QR, atomic concurrent redemption, clinic isolation, image authorization, and rate limiting.
- TypeScript: `npx tsc --noEmit` passed.
- Expo lint: `npx expo lint` passed.
- Expo Web export passed with the new routes and dependencies.
- Expo SDK 58's bundled-native-module manifest matches `expo-camera ~58.0.14`, `expo-media-library ~58.0.13`, `expo-sharing ~58.0.21`, and `react-native-view-shot 6.1.1`, preserving Expo Go compatibility.
- `EXPO_OFFLINE=1 npx expo install --check` reported dependencies up to date, with Expo's expected warning that offline validation is less reliable.
- Token-storage and chatbot static smoke checks passed after being updated for the three-role navigation and prescription-first doctor UI.
- Live Neon synthetic E2E passed for reception save, QR activation, patient login/history, doctor prescription access, private image retrieval, and OCR independence. Temporary rows and the synthetic image were removed, then preserved counts were rechecked.

Real provider calls were not used because this workflow must not depend on OCR, LLM, embeddings, RAG indexing, or STT.

`expo-doctor` could not be rerun in the final pass because the execution environment could not reach/cache the npm package and the escalation reviewer was unavailable. This is not reported as a passing check. SDK-compatible packages were installed through `npx expo install`; TypeScript, Expo lint, and a production Web export all passed.

## Provision a receptionist

Receptionists are not publicly registered. Create one through the admin CLI and enter the password interactively:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.create_receptionist --email reception@clinic.example --name "موظف الاستقبال" --clinic "CareLoop Clinic"
```

## Run locally

Backend (includes the existing RAG worker when configured, although prescriptions do not depend on it):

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

Use `EXPO_PUBLIC_API_URL=http://192.168.100.9:8000` on a phone connected to the same network.

## Remaining limitations

- Managed MinIO/S3-compatible storage, malware scanning, encryption/retention policy, and signed delivery are not present; current storage is private local disk behind authenticated APIs.
- Web falls back to the image picker; automatic document straightening/cropping is provided by the native document scanner on supported Android/iOS devices.
- Password-reset email delivery is not configured.
- Rate limiting is process-local and must become shared for multi-instance production.
- QR share opens the OS share sheet; the application cannot truthfully confirm that WhatsApp sent the message.
- Physical-device camera, photo-library save, WhatsApp share, and pinch-zoom should receive final manual QA on target Android/iOS devices.
- OCR and prescription interpretation are intentionally not implemented.

## Step 2 / Task 2.2 — patient story understanding

Task 2.2 is implemented as a backend-only, non-persistent component. It reuses
the existing Groq `openai/gpt-oss-120b` adapter for two separate strict-output
operations: patient-story extraction and wording one backend-selected follow-up
question. A deterministic Python policy owns topic selection; the model cannot
choose the clinical topic.

The new centralized patient persona requires concise, warm Egyptian Arabic,
masculine assistant phrasing, one question per turn, and a clear non-doctor
identity. Structured Pydantic v2 models preserve reported/denied/unknown/declined
states, evidence, uncertainty, corrections, and fixed patient-reported/unverified
metadata. Results are proposed in memory only and are not written to clinical
records or Neon.

See `CARELOOP_STEP2_TASK22_IMPLEMENTATION_REPORT.md` for prompts, schema,
synthetic walkthrough, test evidence, and the opt-in live evaluation command.

Verification for this task: 144 backend tests passed, including 43 Task 2.2
tests; TypeScript and Expo lint also passed. The optional live GPT-OSS evaluation
was intentionally not run and no live-model accuracy claim is made.

## Step 2 / Task 2.3 — persistent onboarding conversation

Task 2.3 adds authenticated, resumable patient onboarding sessions around the
Task 2.2 extraction and question-policy pipeline. Sessions are bound to the JWT
patient's existing `patient_records` identity and an owned visit UUID. If no
visit is explicitly supplied, the latest owned visit is selected by date; names
are never used to select a visit.

Two additive tables persist session draft state and idempotent conversation
turns. The new migration is `0008_patient_onboarding_sessions`; it was initially
generated without deployment and is now part of the configured Neon development
database's applied migration chain. Isolated SQLite integration tests verify
start/resume, context, multi-turn updates, correction persistence, question
tracking, request replay, cross-patient denial, provider failure preservation,
pausing, and ready-for-review transitions.

The patient endpoints are under `/api/v1/patient/onboarding`. The summary remains
patient-reported and clinically unverified. Patient confirmation/completion and
the React Native voice interface remain Task 2.5 and Task 2.4 respectively.

See `CARELOOP_STEP2_TASK23_IMPLEMENTATION_REPORT.md` for the database schema,
selection rule, API contracts, lifecycle, safety boundaries, and verification.

Final verification: 11 Task 2.3 tests and 155 backend tests passed; TypeScript
and Expo lint passed. Alembic reports revision 0008 as the single head. Migration
application to PostgreSQL/Neon was intentionally not performed.

## Step 2 / Task 2.4 — voice-to-voice onboarding

Task 2.4 connects the patient application to the Task 2.3 session APIs with an
Expo SDK 58 `expo-audio` push-to-talk experience. The patient-only flow includes
an incomplete-profile welcome, persisted opening and history, microphone
permission, 60-second temporary recordings, existing Whisper transcription,
editable transcript confirmation, GPT-OSS/Question Policy processing, private
ElevenLabs playback, text fallback, Continue Later, and a read-only review
transition. Native cache files and Web Blob URLs are explicitly cleaned up
after upload/cancellation. It does not implement final confirmation.

New patient endpoints authorize both the JWT patient and owned onboarding
session. Audio uploads are validated and never persisted; speech audio is served
directly with bearer authentication and no-store headers. Patient-specific TTS
uses only server-stored assistant text and a short bounded memory retry cache.
The real-device 401 path was fixed by explicitly fetching protected speech with
the bearer token before local cache/Blob playback. Provider-facing GPT-OSS
schemas are normalized to Groq's strict Structured Outputs subset while full
Pydantic validation remains authoritative.

See `CARELOOP_STEP2_TASK24_IMPLEMENTATION_REPORT.md` for routes, API contracts,
platform boundaries, test evidence, and startup instructions. Migration 0008
remains unapplied to Neon, and live provider/physical-device end-to-end testing
remains explicitly unverified.

Task 2.4 verification after the voice fixes: 58 targeted story/onboarding tests
and 159 full backend tests passed; TypeScript, Expo lint, Expo Doctor 20/20, the
16 frontend static voice
checks, and an Expo Web production export passed. Android/iOS hardware and live
provider voice-to-voice execution were not tested.

## Step 2 / Task 2.5 — patient review and confirmation

Task 2.5 adds an editable Arabic RTL review screen and an authenticated
confirmation flow. Confirmed information is stored in
`patient_reported_visit_reports`, not clinician-approved tables, and remains
explicitly `patient_reported` and `unverified`. The server checks ownership,
ready state, optimistic draft version, and duplicate confirmations, creates the
correction audit server-side, and completes the session transactionally.

Protected routes:

- `POST /api/v1/patient/onboarding/confirm`
- `GET /api/v1/patient/onboarding/report?session_id=<uuid>`

Migration `0009_patient_reports` is the single code head. It was applied to the
configured Neon development database on 2026-11-05 after explicit error-fix
authorization; the change only created the report table/index. Verification:
163 backend tests, TypeScript, Expo lint,
Expo Doctor 20/20, voice static checks 16/16, and Web export passed. Live
device/provider E2E was not run. See `CARELOOP_STEP2_TASK25_FINAL_REPORT.md`.

## Step 2 / Task 2.6 — hands-free AI voice call

The onboarding conversation is now a one-tap half-duplex voice call. Expo Audio
metering drives a configurable local VAD; silence automatically finalizes the
temporary recording, then the existing Whisper, Conversation Manager/GPT-OSS,
and ElevenLabs routes run without per-turn Record/Stop/Send/Play actions. After
playback, listening resumes automatically. Mute, End Call, background pause,
text fallback, duplicate guards, latency measurement, and review transition are
included.

No native dependency or backend/database change was introduced, so the feature
remains Expo Go compatible. True full-duplex interruption and progressive TTS
streaming are not implemented. Verification: 28 hands-free/VAD checks, 163
backend tests, TypeScript, lint, Expo Doctor 20/20, and Web export passed. A real
device/provider call was not run. See
`CARELOOP_STEP2_TASK26_IMPLEMENTATION_REPORT.md`.
