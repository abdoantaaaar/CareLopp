# CareLoop

CareLoop is an Arabic-first prescription and patient-record application for doctors, receptionists, and patients. Reception can capture a paper prescription, associate it with an account-independent medical record, and issue a secure one-time activation QR. Patients activate once, then use normal email/password login to view private prescription images. Doctors search their linked patients and view prescription history.

See [CARELOOP_NEW_WORKFLOW_IMPLEMENTATION.md](CARELOOP_NEW_WORKFLOW_IMPLEMENTATION.md) for architecture, endpoints, migration evidence, security controls, and test results.

Step 3 adds patient-initiated voice follow-ups, immutable patient-reported timelines, report RAG indexing, hybrid structured/vector retrieval, and role-aware doctor/patient assistants. See [CARELOOP_STEP3_IMPLEMENTATION_REPORT.md](CARELOOP_STEP3_IMPLEMENTATION_REPORT.md). Migration revision `0010_patient_followup_rag` is intentionally not applied automatically to Neon; review it through the approved deployment process first.

## Patient onboarding confirmation

The patient onboarding review is editable and confirms through
`POST /api/v1/patient/onboarding/confirm`. Confirmation creates a separate
`patient_reported_visit_reports` record marked unverified; it never overwrites
clinician-approved notes, plans, prescriptions, or follow-up instructions. The
owner can retrieve it through
`GET /api/v1/patient/onboarding/report?session_id=<uuid>`.

Migration `0009_patient_reports` is additive. It was applied to the configured
Neon development database on 2026-11-05 to resolve the missing-table error; no
clinical rows were rewritten. See
[CARELOOP_STEP2_TASK25_FINAL_REPORT.md](CARELOOP_STEP2_TASK25_FINAL_REPORT.md).

## Hands-free onboarding call

Patient onboarding now supports a one-tap, authenticated WebSocket voice call.
Expo Audio uses metering-based VAD and sends each completed encoded turn as
bounded binary frames through Whisper → Conversation Manager → dynamic GPT-OSS
question generation → ElevenLabs, then returns to listening automatically. The
socket uses a short-lived, single-use ticket issued by
`POST /api/v1/patient/onboarding/voice-ticket`; access JWTs and provider keys are
never placed in the socket URL.

ElevenLabs audio is received from its official HTTP streaming endpoint and
forwarded over the socket. Expo Go's `expo-audio` does not expose real-time PCM
recording callbacks or progressive MP3 playback, so mobile buffers one complete
assistant clip before playback. This is automatic turn-taking, not verified
full-duplex/barge-in. Text fallback, mute, end, reconnect, and final review remain.

Run `npm run check:voice-call` for deterministic VAD/state-machine checks. See
[CARELOOP_STEP2_TASK26_IMPLEMENTATION_REPORT.md](CARELOOP_STEP2_TASK26_IMPLEMENTATION_REPORT.md)
for configuration, limitations, and test evidence.
See [CARELOOP_REALTIME_VOICE_AGENT_REPORT.md](CARELOOP_REALTIME_VOICE_AGENT_REPORT.md)
for the current evidence-recovery, WebSocket, security, and test report.

## Start the application

Backend:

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

Provision a receptionist (password is entered interactively):

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.create_receptionist --email reception@clinic.example --name "موظف الاستقبال" --clinic "CareLoop Clinic"
```

CareLoop AI is an Expo/React Native doctor–patient app backed by FastAPI, SQLAlchemy, and PostgreSQL. Arabic transcription uses Groq Whisper when configured; doctor-reviewed draft summarization uses OpenRouter/NVIDIA Nemotron when enabled. Generated drafts require clinical review before approval.

## Run the backend

The development backend uses the existing Conda environment and starts FastAPI plus the durable RAG worker in one process lifecycle:

```powershell
conda activate careloop-ai
cd A:\CareLoop\CareLoopAI\backend
python -m app.cli.dev_server
```

Alternatively, from the repository root run `powershell -ExecutionPolicy Bypass -File .\scripts\start-careloop-backend.ps1`. `Ctrl+C` stops both the API and worker. Production should still deploy them as separately supervised services.

The API is documented at `http://127.0.0.1:8000/docs`. Neon credentials stay in `backend/.env` and are never included in the mobile app. Local HTTP/LAN access is for development; use HTTPS and a deployment privacy review before handling patient data in production.

## Run the Expo app

From the repository root:

```powershell
cd A:\CareLoop\CareLoopAI
npx expo start --clear
```

The checked-in local development setting is `EXPO_PUBLIC_API_URL=http://192.168.100.9:8000` in `.env.local`.

Use `http://127.0.0.1:8000` for an emulator on the same computer. Bind the backend to `0.0.0.0` for a physical phone and allow port 8000 through the local firewall only on a trusted network.

The unified login is role-neutral. A doctor is provisioned by the backend CLI; the doctor creates a one-time invitation, and the patient activates with the invitation, email, phone, and password. JWTs are persisted with Expo SecureStore, not AsyncStorage. All dashboard, visit, care-plan, task, document, and notification data is refetched from the authenticated API.

The doctor schedule supports creating and editing appointments from the app. FastAPI validates the timestamp and only linked doctor/patient accounts can retrieve the appointment.

Doctor sessions record through `expo-audio`. After stopping, the doctor explicitly submits the recording; the browser sends a WebM `File` (native platforms send the native recording URI) to the protected FastAPI transcription endpoint. When summarization is enabled, the transcript is stored with the private draft so an authorized doctor can retry. It is never published to patients.

Login sends JSON to `POST /api/v1/auth/login` with `identifier` (email or phone) and `password`; email clients may also send `email`. Passwords remain subject to the backend minimum length. Native builds use SecureStore, while Expo Web keeps the token in memory only and requires login again after refresh.

## Medical summarization (opt-in)

After the doctor explicitly requests an Arabic Whisper transcription, the backend creates a structured Arabic draft through OpenRouter/NVIDIA Nemotron when `MEDICAL_SUMMARIZATION_ENABLED=true` and `OPENROUTER_API_KEY` is set in `backend/.env`. This applies to current and future linked patient accounts. The doctor can edit, retry, and approve the draft; approval writes the existing clinical note/care-plan records. Patients receive approved data only. Provider failures preserve the transcript and expose a retry action. This is extraction/summarization, not diagnosis or treatment advice. Audio is sent to Groq for transcription; transcript text is sent to OpenRouter and its selected model provider for summarization after explicit doctor action and patient consent.

The extraction contract preserves symptom qualifiers and duration, medication dose/quantity/timing/provenance, tests, measurements, follow-up, and supporting excerpts. A conservative post-validation pass removes only clear duplicates and flags transcript-backed omissions. Potentially dangerous transcription ambiguity stays visible as an uncorrected source excerpt for doctor review. Drafts containing unresolved warnings require explicit doctor acknowledgement before approval.

Doctor-prescribed medication candidates, medical tasks, and follow-up recommendations are reviewed inside the same summary editor. Each prescription, task, and follow-up must be explicitly confirmed or removed before approval. Patient-reported medication history never becomes a prescription. Approval persists structured prescription tickets, tasks, and follow-up details in one transaction; patients receive only the approved plan and can complete eligible tasks without marking their results as clinically reviewed.

## Medical-history retrieval (synthetic development only)

Task 9 adds pgvector-backed retrieval without turning the orb into a chatbot. Doctor approval can atomically enqueue a durable indexing job; a separate worker embeds one deterministic approved visit document and stores a 2048-dimensional vector. Patient search returns relevant approved source records only. It does not generate an answer or medical advice.

The feature is intentionally `RAG_ENABLED=false` by default and the backend rejects every non-`@example.com` account before contacting the free external embedding provider. Never enable this path for real patient data. See [backend/README.md](backend/README.md) for migration, worker, endpoints, privacy boundaries, and configuration.

## Operational boundaries

- Doctor access is limited to active doctor–patient links; patients can access only their own records.
- Manual draft notes and medication instructions remain physician-authored. AI drafts require doctor review and explicit approval, which publishes the plan plus an in-app database notification.
- Documents use authenticated multipart upload, MIME/size validation, and an ignored private local folder for this development MVP. Production requires private encrypted object storage, scanning, retention, and backups.
- The animated orb and scripted device TTS greeting remain. The assistant surface is not an AI reasoning feature; transcription and summarization are explicit doctor tools and are clearly marked as drafts.
- When synthetic RAG is enabled, the patient assistant field is a retrieval-only view of approved records with loading, empty, and error states. It is not an LLM answer.
- Audio is uploaded only after the doctor submits it. The audio file is not stored by FastAPI; transcripts and draft summaries are stored privately for retry and review.

## Verification

```powershell
# backend
cd backend
.\.venv\Scripts\python.exe -m pytest -q
# optional real Neon workflow check (hidden password prompt; synthetic rows are cleaned up)
.\.venv\Scripts\python.exe scripts/neon_e2e.py

# mobile (repository root)
npx expo lint
npx tsc --noEmit
npx expo-doctor
npx expo export --platform web --output-dir .expo-web-check
```

To enable transcription, add `GROQ_API_KEY` to `backend/.env` (never to Expo variables). `GROQ_STT_MODEL` defaults to `whisper-large-v3` for Arabic transcription accuracy; the backend sends `language=ar` and `temperature=0`. To enable draft summaries, set `OPENROUTER_API_KEY` and `MEDICAL_SUMMARIZATION_ENABLED=true` in `backend/.env`; the default model is `nvidia/nemotron-3.5-lightning:free`. Routine tests mock both providers and do not call the network.

After setting `MEDICAL_SUMMARIZATION_ENABLED=true`, restart FastAPI so it reloads the configuration. A developer can separately check the provider using `cd backend; .\.venv\Scripts\python.exe -m scripts.openrouter_smoke --confirm-synthetic`; that command sends only its fixed synthetic transcript.

See [backend/README.md](backend/README.md) for the schema, migration, RAG worker, API workflow, and deployment notes. Grounded LLM answer generation and agent reasoning remain later phases.
# Assistant/follow-up integration verification

See [the integration fix report](CARELOOP_ASSISTANT_INTEGRATION_FIX_REPORT.md) for
the 2026-11-12 diagnosis, verified provider calls, follow-up confirmation tests,
and commands. Start the combined API/report-indexing worker with
`python -m app.cli.dev_server` inside Conda `careloop-ai`, and Expo in a separate
terminal with `npx expo start --clear`. Normal tests never call AI providers.

See [the voice and latency fix report](CARELOOP_VOICE_LATENCY_FIX_REPORT.md) for
approved-record retrieval fixes, selected-patient questions, audio replay,
recording/container handling, measured provider timings, and device QA limits.

See [the Sketchfab orb report](CARELOOP_SKETCHFAB_VOICE_ORB_REPORT.md) for the
white-background material fix, real hosted-animation verification, listening
pause and speaking transitions. Run `node scripts/check-sketchfab-orb.mjs` for
offline regression checks. The current Sketchfab embed still enforces its
account-tier controls; complete player-UI removal is not verified or claimed.
Welcome and clinical voice screens share the hosted Web visual; native retains
its fallback. Doctor speech errors distinguish provider credits/configuration
from local audio playback failures, and loading audio has a separate deadline.

The current voice visual is now local on Web/native: `CareLoopVoiceOrb` uses
original SVG-projected 3D ribbon geometry with no hosted player, external model
load or branding. It appears synchronously when its screen renders and consumes
the existing voice state. This supersedes the earlier Sketchfab implementation;
it is not the same hosted asset. Run `node scripts/check-voice-orb.mjs`.

See [the current functional test report](CARELOOP_END_TO_END_FUNCTIONAL_TEST_REPORT.md)
for safe automated results, the known isolated CORS-test configuration failure,
provider/device limits, and the complete manual synthetic clinic scenario.
`python scripts/run-isolated-backend-tests.py` runs backend tests in a fresh
temporary SQLite workspace with external sockets blocked; it never reuses Neon
or an existing local test database.

## Patient first-call entry

QR activation now opens the initial conversation directly. Login/session
restoration also opens an unfinished initial conversation before any follow-up
timer; completed initial reports keep the normal follow-up dashboard. Existing
sessions are resumed by ID. A report awaiting confirmation opens review instead.
"أكمّل بعدين" returns to the dashboard without immediately reopening the call.
The microphone and voice socket start only after tapping "ابدأ المكالمة".

Run `node scripts/check-patient-dashboard.mjs` to check first-call priority and
existing follow-up states. TypeScript and lint remain `npx tsc --noEmit` and
`npx expo lint`. The latest isolated browser results and their limitations are
recorded in `CARELOOP_END_TO_END_FUNCTIONAL_TEST_REPORT.md`.

`metro.config.js` preserves Expo defaults while excluding the Python backend,
private uploads and local browser/export artifacts from Metro's file map.
Restart Expo after changing this configuration:

```powershell
# Terminal 1 (skip if the backend is already running)
conda activate careloop-ai
cd A:\CareLoop\CareLoopAI\backend
python -m app.cli.dev_server

# Terminal 2
cd A:\CareLoop\CareLoopAI
npx expo start --clear --max-workers 2
```

### Windows Metro `EMFILE` recovery

`metro.config.js` now caps Windows worker pools at two and wraps Expo's existing
transform cache with a shared 32-operation read/write queue. Cache reads happen
before transform workers, so `maxWorkers` alone does not limit those file opens.
Transient `EMFILE`/`ENFILE` errors have at most two additional attempts; other
cache failures remain visible. The original Expo cache format/reset behavior is
preserved. No `node_modules` patch or additional dependency is required.

After updating, stop the old Expo terminal once and start it with
`npx expo start --clear --lan`. The limits also apply to plain `npx expo start`.
Hard-refresh existing Web tabs (`Ctrl+Shift+R`) or reload Expo Go so they reconnect
to the new Metro runtime. Web sessions are memory-only, so sign in again with
the existing account after refreshing; QR reactivation is not required.

Run `node --test scripts/metro-cache-store.test.cjs` for the offline concurrency,
retry and error-handling regression tests. The latest evidence is in section 15
of `CARELOOP_END_TO_END_FUNCTIONAL_TEST_REPORT.md`.

## Autonomous automated system verification

See [the 2026-11-18 automated E2E report](docs/testing/CARELOOP_AUTOMATED_E2E_REPORT.md)
for actual API/worker/browser results, the preserved SQLite automatic-indexing
regression and the PostgreSQL environment blocker. The isolated browser runner
uses a fresh marked test database, fake provider boundaries and Chrome fake
media; it never connects its test database to Neon. Run
`python scripts/run-isolated-browser-e2e.py` from Conda `careloop-ai`.
This testing phase does not call live AI providers or perform model evaluation.
