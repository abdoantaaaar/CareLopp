# CareLoop AI — Complete Project Handoff

> **2026-11-12 voice/latency update:** doctor tools now read approved clinical
> notes alongside confirmed patient reports, preserve selected Arabic-name
> context, and avoid redundant patient lists. Compact tool requests and a shorter
> doctor-only silence window reduce avoidable latency. Voice replay, permission
> recovery, shared recording/container handling and conservative Whisper acoustic
> checks were added. See `CARELOOP_VOICE_LATENCY_FIX_REPORT.md` for measured live
> results (agent 2.3–2.4 s, excluding STT/TTS), actual tests and device limitations.

> **2026-11-07 Step 3 update:** patient-initiated follow-up sessions, isolated demo time, immutable patient-reported timelines, confirmed-report RAG jobs/embeddings, hybrid structured/vector retrieval, role-aware tools, and patient/doctor voice questions are implemented in code. Alembic revision `0010_patient_followup_rag` was not applied to Neon. See `CARELOOP_STEP3_IMPLEMENTATION_REPORT.md` for boundaries and verification.

> **2026-11-04 Task 2.1 update:** existing Groq Whisper and Groq GPT-OSS integrations now expose thin reusable adapters, and a backend-only ElevenLabs TTS service plus protected development test endpoint is implemented. No database or frontend onboarding changes were made. See `CARELOOP_STEP2_TASK21_IMPLEMENTATION_REPORT.md`. Live ElevenLabs remains unverified until the key and custom Voice ID are configured and an explicit smoke test is run.

> **2026-11-04 Step 1 update:** structured reception visits, doctor-assigned patient lists, patient-reported chief complaints, visit-linked prescriptions, and operational follow-up scheduling/check-in are implemented. See `CARELOOP_STEP1_IMPLEMENTATION_REPORT.md`. Alembic revision `0007_visit_intake_followups` is code-complete but was intentionally not applied to Neon without separate authorization.

> **2026-11-03 prescription-workflow update:** The active product workflow is now Receptionist → prescription images → one-time QR → patient activation. Doctor audio sessions, STT review, appointment management, and invitation-first onboarding were removed from active Expo navigation while their historical backend data and AI/RAG modules were preserved. Migration `0006_prescription_workflow` is applied and verified on Neon. The complete implementation and validation evidence is in `CARELOOP_NEW_WORKFLOW_IMPLEMENTATION.md`.

> Primary technical reference for the repository state updated through **2026-11-02**.
>
> This document describes code and verification evidence found in the repository. It does not expose credentials, tokens, connection strings, or patient data.

## Status vocabulary

| Status | Meaning |
| --- | --- |
| **Implemented and tested** | Code exists and relevant automated or build checks passed during this audit. |
| **Implemented, configuration-gated** | Code exists, but a feature flag or provider configuration prevents the current environment from running it. |
| **Implemented, not live-verified** | Code and mocked tests exist, but the external provider or full production path was not called during this audit. |
| **Partial** | Some UI/API/data work exists, but the complete user workflow is missing or has a known limitation. |
| **Planned / placeholder** | Interface, model, or UI affordance exists without a working implementation. |
| **Unknown** | The repository does not contain enough evidence to verify the claim. |

---

## Latest UI and assistant update — 2026-11-02

- The global blue palette was replaced with a modern burgundy, warm-neutral design system.
- Login and patient activation were redesigned with mobile-first RTL layouts and constrained Web widths.
- CareLoop AI is now a floating dashboard action that opens a modal chat sheet; it is no longer a large inline dashboard block.
- Suggested-question chips were removed. Users type their own questions.
- The doctor assistant is no longer fixed to the next or first patient. It answers general account questions from synchronized doctor state and requires a unique linked-patient name before calling the patient-specific RAG endpoint.
- Patient ambiguity is handled by clarification; no patient is guessed, and source navigation uses the locally authorized patient ID.
- The doctor assistant now retains the last uniquely identified patient as conversational context for follow-up wording such as “طلبت منه إيه آخر مرة؟”. Full names outrank partial matches, and the resolved ID still comes only from the authenticated linked-patient state.
- Greetings, assistant-name questions, thanks, and role questions have natural role-aware responses without an external provider call.
- Doctor dashboard counts were corrected: appointments are Cairo-date bookings for today, the next card is the next non-completed future appointment today, submitted documents are labeled for review, and due follow-ups are shown separately from booked appointments.
- Confirmed numeric follow-up intervals such as “بعد 3 أيام” can be calculated for the due-follow-up view but never create a booked appointment without an explicit scheduling action.
- The development account-settings control was removed; logout is now beside notifications. Duplicate full-name display in the avatar was replaced with initials.
- Local backend startup is unified through `python -m app.cli.dev_server` in the `careloop-ai` Conda environment. It checks Neon, binds FastAPI to `0.0.0.0:8000`, runs the durable RAG worker, and stops both together. Production separation remains unchanged.
- The previous running API instance was diagnosed as bound to `127.0.0.1:8000`; the unified launcher was verified on both `127.0.0.1:8000` and `192.168.100.9:8000`, with API and database health returning 200.
- Verification after the redesign: TypeScript passed, Expo lint passed, Expo Doctor passed 20/20, Web export passed, chatbot static checks passed, and all 68 backend tests passed.

See `CARELOOP_TASK11_UI_REFINEMENT_REPORT.md` for the complete UI-specific change list.

---

# 1. Project overview

CareLoop AI is an Arabic-first doctor–patient follow-up application. It centralizes patient invitations, appointments, medical visits, clinical notes, prescriptions, follow-up tasks, documents, and in-app notifications. The clinical workflow is designed around explicit doctor review and approval: generated or manually entered data is not published to the patient until a linked doctor approves the visit.

Doctor capabilities currently include:

- Role-based login and an authenticated dashboard.
- One-time patient invitation creation.
- Linked patient list and patient record view.
- Appointment creation and editing.
- Manual visit, note, medication, task, and follow-up entry.
- Consent-gated local audio recording and explicit upload for Arabic transcription.
- Structured medical-summary draft review, correction, confirmation, and approval.
- Viewing patient task/document updates and in-app notifications.

Patient capabilities currently include:

- Invitation-based account activation and login by email or phone.
- Viewing only approved visits, care plans, prescriptions, and tasks.
- Completing eligible follow-up tasks.
- Uploading private image documents.
- Viewing and marking in-app notifications as read.
- Submitting a retrieval-only question to the synthetic-only RAG endpoint when RAG is enabled.

The main AI objective is a safe, doctor-supervised pipeline from Arabic speech to structured clinical data, followed by retrieval of approved history. The current repository implements STT, structured summarization, doctor approval, embeddings, durable indexing, retrieval, and source-validated grounded answers. It does **not** implement autonomous agents, tool calling, diagnosis, or treatment recommendations.

```mermaid
flowchart LR
    D[Doctor Expo App] -->|JWT / HTTPS expected| API[FastAPI]
    P[Patient Expo App] -->|JWT / HTTPS expected| API
    API --> AUTH[Auth + RBAC]
    API --> DB[(Neon PostgreSQL)]
    API --> FS[Private local upload directory]
    API -->|Explicit audio upload| GROQ[Groq Whisper]
    API -->|Transcript when enabled| ORLLM[OpenRouter Nemotron summarization]
    API -->|Durable job only on approval| JOB[(rag_indexing_jobs)]
    WORKER[RAG worker process] --> JOB
    WORKER -->|Synthetic approved document| OREMB[OpenRouter Nemotron embedding]
    WORKER --> VEC[(pgvector visit_embeddings)]
    API -->|Exact cosine retrieval| VEC
```

**Current development stage:** functional development MVP with real FastAPI/Neon persistence and significant automated backend coverage. It is not production-ready because provider/privacy review, secret rotation, managed storage, deployment automation, migration bootstrap hardening, monitoring, and live synthetic RAG validation remain incomplete.

---

# 2. Complete technology stack

| Area | Technology actually present | Current use | Status / boundary |
| --- | --- | --- | --- |
| Mobile/web frontend | Expo SDK 58.0.22, React Native 0.88.1, React 19.3 | Android/iOS via Expo and Expo Web | Implemented; Web export passed. |
| Routing | Expo Router 58.0.29 | File-based routes in `src/app/`; protected doctor/patient stacks | Implemented. |
| Language | TypeScript 6.0.3 | Frontend types and API client | `tsc --noEmit` passed. |
| UI/animation | React Native, Reanimated 4.7.1, Linear Gradient, Ionicons | Modern burgundy UI and retained animated orb | Implemented. |
| Arabic typography | IBM Plex Sans Arabic | Global app typography | Implemented. |
| Native recording | `expo-audio` 58.0.11 | Local consent-gated session recording | Implemented; real device E2E not run in this audit. |
| Device TTS | `expo-speech` | Scripted Arabic greeting and optional reading of assistant text | Implemented; depends on installed Arabic voice. |
| Image selection | `expo-image-picker` | Patient document image selection | Implemented; Web multipart path has a known limitation. |
| Token storage | `expo-secure-store` native; memory-only Web module | JWT persistence on Android/iOS; no Web persistence | Implemented and Web-safe. |
| Backend | FastAPI 0.115.6, Uvicorn 0.34 | REST/OpenAPI API | Implemented. |
| Validation | Pydantic 2.10.5, pydantic-settings | Request/response schemas and environment configuration | Implemented. |
| ORM/database | SQLAlchemy 2.0.37, psycopg 3.2.3 | Neon PostgreSQL access | Connected; database health returned 200. |
| Migrations | Alembic 1.14.1 | Five revisions through `0005_patient_medical_identity` | Neon is at head; pre-0005 backup retained; fresh-database bootstrap issue documented below. |
| Authentication | JWT HS256 (`python-jose`), Argon2 via `pwdlib` | 30-minute access tokens; role lookup from DB | Implemented; no refresh/revocation endpoint. |
| Primary database | Neon PostgreSQL | Clinical records, accounts, notifications, RAG jobs/vectors | Connected and at migration head. |
| Object/file storage | Local private `UPLOAD_DIR` | Patient uploads | Development-only; no S3/Blob storage, encryption policy, or malware scan. |
| STT provider | Groq SDK 0.26; `whisper-large-v3` | Arabic transcription | Configured and mocked tests pass; real provider not called in this audit. |
| Summarization provider | OpenRouter Chat Completions; `nvidia/nemotron-3.5-lightning:free` | Structured Arabic medical draft | Enabled in current local configuration; mocked tests pass; live provider not called in this audit. |
| Embedding provider | OpenRouter Embeddings; `nvidia/nemotron-3.5-embed-1b:free` | 2048-dimensional passage/query embeddings | Live-verified against the authorized development visit; one current vector is stored. |
| Vector database | Neon PostgreSQL + pgvector 0.5.1 | `VECTOR(2048)`, exact cosine search | Schema deployed and verified; no approximate index. |
| Background processing | Database-backed job table + polling CLI worker | Durable RAG indexing | Implemented but manually started; no service manager/queue dashboard. |
| Notifications | PostgreSQL in-app notifications | Plan/task/document events and read state | Implemented; no push, email, SMS, or scheduler. |
| Backend testing | pytest 8.3.4, FastAPI TestClient, SQLite test DB, mocked providers | 68 automated tests | Passed. |
| Frontend testing | TypeScript, Expo lint, Expo Doctor, Web export | Static/build validation | Passed; no Jest/React Native component/E2E tests. |
| Deployment | Expo configuration only (`app.json`) | Local Expo and Uvicorn startup | No `eas.json`, Dockerfile, CI workflow, or production hosting config. |

Configured does not mean production-approved. Current local Groq/OpenRouter configuration is operational for the owner-authorized development records, while production use still requires provider privacy, retention, residency, and governance review.

---

# 3. Frontend implementation status

| Feature | Status | Files | Backend connection | Notes |
| --- | --- | --- | --- | --- |
| Unified login | Implemented and tested indirectly | `src/app/index.tsx`, `src/state/demo-context.tsx`, `src/services/api-client.ts` | `POST /api/v1/auth/login`, `GET /api/v1/sync/state` | Navigates by returned role. Arabic errors. |
| Patient activation | Implemented and backend-tested | `src/app/auth/activate.tsx` | `POST /api/v1/auth/activate-patient` | Invitation, email, name, phone, password. |
| Session restoration/logout | Implemented | `token-storage.native.ts`, `token-storage.web.ts`, `demo-context.tsx` | JWT bearer | Native SecureStore; Web memory only; logout is client-side token deletion. |
| Doctor dashboard | Implemented | `src/app/doctor/(tabs)/index.tsx` | `/api/v1/sync/state` | Real state; assistant actions are still placeholders. |
| Patient dashboard | Implemented | `src/app/patient/(tabs)/index.tsx` | `/api/v1/sync/state`, RAG search | Shows approved data only. |
| Patient list/search | Implemented | `src/app/doctor/(tabs)/patients.tsx` | Synced state | Local name filter. |
| Doctor-first patient onboarding | Implemented/tested | dashboard, `session/new.tsx`, patient/session screens | `POST /doctor/patients`, visits, delayed invitations | Medical record and sessions work without a patient account; invitation is optional after approval. |
| Patient profile | Implemented | `src/app/doctor/patient/[id].tsx` | Synced state | Lists visits/tasks/documents. Download buttons are not wired. Several display fields are placeholders from `build_state`. |
| Appointments | Implemented | `src/app/doctor/(tabs)/schedule.tsx` | `POST/PATCH/GET /doctor/appointments` | Create/edit date and reason. No delete/cancel UI. |
| Manual medical visit | Implemented | `src/app/doctor/summary/[patientId].tsx` | Create visit → save draft → approve | Functional physician-authored path, despite stale text saying no AI service. |
| Audio session | Implemented, device validation pending | `src/app/doctor/session/[patientId].tsx`, `session-recorder.tsx` | Creates visit and uploads audio on explicit action | Consent checkbox is UI state only; it is not persisted in `audio_recordings`. |
| STT | Implemented, provider-gated | session screen and API client | `POST /doctor/visits/{id}/transcribe` | Web uses Blob/File; native uses URI multipart. |
| Structured summary editor | Implemented | `medical-summary-editor.tsx`, session screen | `GET/PUT .../summary`, retry, approve | Supports warnings, prescriptions, tasks, follow-up and stale-write control. |
| Doctor approval | Implemented | session/manual summary screens | `POST /doctor/visits/{id}/approve` | Patient publication only after server approval. |
| Care plan | Implemented | patient plan/dashboard/history | `/sync/state`, `/patient/care-plans` | Displays approved plan. |
| Medication instructions | Implemented | `medication-card.tsx`, plan/dashboard | Approved state from backend | Structured fields are supported. |
| Follow-up tasks | Implemented | `follow-up-card.tsx`, patient plan/dashboard | `PATCH /patient/tasks/{id}` | UI completes tasks; submitted/reviewed workflows are not fully surfaced. |
| Document upload | Partial | `src/app/patient/upload.tsx`, API client | `POST /patient/documents` | Image-only UI. Native upload path exists; Web uses a React Native URI object rather than a Web Blob and is likely broken. Backend also supports PDF but UI does not. |
| Document download/review | Partial | patient history, doctor profile | Download APIs exist | No frontend download action; no doctor review endpoint/UI. |
| AI assistant — grounded answers | Live in development; refined text-only UI | `assistant-hero.tsx`, patient/doctor dashboards | `POST /patient/assistant/answer`, doctor answer route | Compact light RTL chat, loading/error states, human-readable source dates, no chatbot TTS/mic/large Orb; real Nemotron + Groq flow verified. |
| AI assistant — doctor | Implemented | doctor dashboard, `assistant-service.ts` | General local account answers + linked-patient answer API | No default patient. A unique linked-patient name is required before medical RAG retrieval; ambiguous requests are rejected safely. |
| AI Orb | Implemented | `ai-orb.tsx`, `assistant-hero.tsx` | None | Animated state visualization; not model reasoning. |
| Voice assistant microphone | Deferred to Task 13 | Voice/STT code preserved outside chatbot | None | No microphone control appears in patient or doctor chatbot screens. |
| TTS greeting | Preserved but disconnected from chatbot | `speech-service.ts` | Device TTS only | Chatbot screens never speak automatically on open or after answers. |
| Notifications | Implemented in-app | notification tab/screens | `GET/PATCH /notifications` via synced state | No push notifications or background delivery. |
| Loading/error/empty states | Mostly implemented | screens/components | API client errors | Present on major workflows; not centrally standardized. |

The state container is still named `DemoProvider`/`DemoState`, but it no longer seeds fake clinical data. It maps the authenticated `/api/v1/sync/state` response. The legacy naming and placeholder fields can mislead future maintainers.

---

# 4. Backend implementation status

| Module | Status | Main files | Endpoints/models | Known problems |
| --- | --- | --- | --- | --- |
| Settings/database | Implemented | `core/config.py`, `db/session.py`, `alembic/env.py` | `DATABASE_URL`, `DIRECT_DATABASE_URL` | Secrets depend on local `.env`; no secret manager. |
| Authentication | Implemented/tested | `api/auth.py`, `core/security.py` | login, me, patient activation; `User`, profiles, invitations | No refresh token, server logout, rate limiting, lockout, or password-reset flow. |
| JWT/RBAC | Implemented/tested | `api/deps.py`, `core/security.py` | doctor/patient dependencies | Token role claim is decoded but authorization ultimately uses current DB role, which is safer. |
| Doctor provisioning | Implemented CLI | `cli/create_doctor.py` | `User`, `DoctorProfile` | No admin API/UI; appropriate for MVP but operationally manual. |
| Patient management | Implemented/tested | auth/doctor routers | invitations and `DoctorPatientLink` | No unlink/deactivate/update-profile APIs. |
| Appointments | Implemented/tested | `api/doctor.py`, `services/state.py` | create/list/patch | No delete route; status patch exists but frontend does not expose it. |
| Visits/clinical notes | Implemented/tested | `api/doctor.py` | create/list/draft/approve; `Visit`, `ClinicalNote` | No approval-revocation or approved-note amendment workflow. |
| Care plans/prescriptions/tasks | Implemented/tested | doctor/patient routers, schemas | `CarePlan`, `MedicationInstruction`, `FollowUpTask` | Task clinical review and result interpretation are not implemented. |
| Doctor approval | Implemented/tested | `approve_visit` in `api/doctor.py` | locks visit/summary, validates confirmations, publishes | Strong central integration point; must be preserved. |
| File upload/download | Implemented/tested backend | `api/patient.py`, `api/doctor.py` | `Document` | Local disk only; no scan/encryption/retention/object storage. |
| Notifications | Implemented/tested | `api/notifications.py` | `Notification` | Database/in-app only; no delivery worker or push provider. |
| State synchronization | Implemented/tested | `api/sync.py`, `services/state.py` | `/sync/state` | Returns broad untyped dicts; some patient display fields are hardcoded/empty. |
| STT | Implemented/tested with mocks | `speech_to_text.py`, doctor router | Groq Whisper | Real provider not called in this audit. Audio is memory-held and not persisted. |
| Medical summarization | Implemented/tested with mocks | `medical_summarization.py`, prompts, quality, schemas | `MedicalSummary` | Enabled locally and applies to all linked accounts; privacy/provider governance remains a production blocker. |
| Embeddings/RAG | Live in development | embedding/RAG services, RAG router, worker | `VisitEmbedding`, `RagIndexingJob` | Real OpenRouter passage/query embeddings, Neon storage, and retrieval verified; worker remains a local process. |
| `ai.py` abstraction | Stale placeholder | `services/ai.py` | Placeholder classes only | Contradicts actual service files and should be removed or updated. |
| Audit log | Schema only | `AuditLog` model | No endpoints/writes | Not operational. |
| Audio recording record | Schema only | `AudioRecording` model | No endpoints/writes | Consent/duration/storage metadata are not persisted. |

---

# 5. Database architecture

FastAPI builds a SQLAlchemy engine from `DATABASE_URL`; Alembic uses `DIRECT_DATABASE_URL` when available. PostgreSQL URLs are normalized to the psycopg dialect. Neon requires SSL in the local environment configuration. The latest verification returned `/health/database` 200 and Alembic reported `0005_patient_medical_identity (head)` without printing connection details.

## Tables

| Table | Primary key | Main foreign keys | Purpose / important columns |
| --- | --- | --- | --- |
| `users` | `id` UUID | — | Email, display name, Argon2 hash, role, active flag. |
| `doctor_profiles` | `user_id` | `users.id` | Doctor specialty. |
| `patient_profiles` | `user_id` | `users.id` | Unique phone and optional DOB. |
| `patient_records` | `id` | optional portal user / creator doctor → `users.id` | Independent clinical identity; exists before and without patient activation. |
| `doctor_patient_links` | `id` | doctor → `users.id`; patient → `patient_records.id` | Active clinical relationship; unique doctor/patient pair. |
| `patient_invitations` | `id` | doctor → `users.id` | Hashed one-time code, optional intended email, expiry/claim time. |
| `appointments` | `id` | doctor/patient → `users.id` | Start time, status, reason. |
| `visits` | `id` | doctor/patient → `users.id`; appointment → `appointments.id` | Synthetic flag, visit status, completion/approval timestamps. |
| `medical_summaries` | `visit_id` | visit, doctor, patient, approver | Private transcript, structured JSON, provider model, draft/failure/approval state. |
| `clinical_notes` | `visit_id` | visit, approver | Symptoms, previous medications, physician notes, follow-up, source. |
| `care_plans` | `id` | visit, patient, doctor, approver | Approval state, follow-up details, version used by RAG freshness checks. |
| `medication_instructions` | `id` | care plan, approver | Structured prescription ticket, confirmation and approval metadata. |
| `follow_up_tasks` | `id` | care plan, patient | Task title/category/type/detail/due/status/completion. |
| `documents` | `id` | owner/uploader → users; optional visit | Private file metadata and local storage key. |
| `notifications` | `id` | recipient → users | In-app event title/body/type/read state. |
| `audio_recordings` | `id` | visit, doctor | Intended consent/audio metadata; currently unused. |
| `audit_logs` | `id` | optional actor → users | Intended audit trail; currently unused. |
| `visit_embeddings` | `id` | visit, patient | Approved text, SHA256, model, `VECTOR(2048)`, source version, active flag. |
| `rag_indexing_jobs` | `id` | visit, patient | Durable pending/processing/ready/failed/superseded job state and retry metadata. |

```mermaid
erDiagram
    USERS ||--o| DOCTOR_PROFILES : has
    USERS ||--o| PATIENT_PROFILES : has
    USERS ||--o{ DOCTOR_PATIENT_LINKS : doctor
    USERS ||--o{ DOCTOR_PATIENT_LINKS : patient
    USERS ||--o{ PATIENT_INVITATIONS : creates
    USERS ||--o{ APPOINTMENTS : participates
    USERS ||--o{ VISITS : participates
    APPOINTMENTS ||--o{ VISITS : may_start
    VISITS ||--o| MEDICAL_SUMMARIES : has
    VISITS ||--o| CLINICAL_NOTES : has
    VISITS ||--o| CARE_PLANS : publishes
    CARE_PLANS ||--o{ MEDICATION_INSTRUCTIONS : contains
    CARE_PLANS ||--o{ FOLLOW_UP_TASKS : contains
    USERS ||--o{ DOCUMENTS : owns
    USERS ||--o{ NOTIFICATIONS : receives
    VISITS ||--o| VISIT_EMBEDDINGS : indexed_as
    VISITS ||--o{ RAG_INDEXING_JOBS : queues
```

## Alembic history

| Revision | Purpose | Verified state |
| --- | --- | --- |
| `0001_initial` | Creates schema using `Base.metadata.create_all`. | Applied historically. |
| `0002_medical_summaries` | Adds `visits.is_synthetic` and `medical_summaries`. | Applied. |
| `0003_structured_care_plan` | Adds structured medication/task/follow-up/version fields. | Applied. |
| `0004_rag_pgvector` | Enables pgvector and adds embeddings/jobs. | Applied to Neon; head verified. |
| `0005_patient_medical_identity` | Adds independent patient medical records, retargets clinical FKs, delayed account link, and recording-consent fields. | Applied to Neon; backup/count/orphan verification passed. |

### Critical migration limitation

`0001_initial` imports the **current** model metadata instead of declaring the historical schema. On a brand-new database, revision 0001 can create tables/columns that later revisions attempt to add again; revision 0003 is especially likely to fail with duplicate columns, and revision 0004 can encounter already-created RAG tables. Existing Neon upgraded incrementally successfully, but fresh-database migration replay has not been proven and is structurally unsafe. Fix this before production/staging reproducibility work, ideally by replacing the mutable baseline strategy with an immutable baseline or a new reviewed squash migration for empty databases.

---

# 6. Complete AI implementation status

## 6.1 Speech-to-Text

- Service: `backend/app/services/speech_to_text.py`.
- Provider/model: Groq, `whisper-large-v3` by default.
- Input: authenticated doctor multipart audio upload; MP3/WAV/M4A/WebM/OGG/FLAC with size, extension, MIME, and signature checks.
- Provider request: Arabic language, temperature 0, JSON response.
- Output: raw Arabic transcript, provider model, timing, and summary status.
- Integration: `POST /api/v1/doctor/visits/{visit_id}/transcribe` checks visit ownership and sends audio only after explicit frontend action.
- Persistence: raw audio is not stored; transcript is stored in `medical_summaries` when summarization processing is attempted.
- Verification: mocked success/error/authorization tests passed. A real Groq call was not made in this audit.

## 6.2 Medical summarization

- Service: `backend/app/services/medical_summarization.py`.
- Prompt: `medical_prompts.py` requests strict Arabic medical JSON and forbids diagnosis, invention, silent correction, and model confirmation.
- Model: `nvidia/nemotron-3.5-lightning:free` through OpenRouter by default.
- Input: stored transcript.
- Output: validated `MedicalSummaryPayload`; failures preserve transcript and a retryable status.
- Quality layer: `medical_quality.py` normalizes display-only values, removes clear duplicates, preserves medication provenance, and adds transcript-backed uncertainty warnings without inventing facts.
- Integration: fully connected to transcription, edit, retry, stale-write detection, doctor confirmation, and approval.
- Current configuration: key configured and `MEDICAL_SUMMARIZATION_ENABLED=true`; live call intentionally not made because the visible credential must be rotated.

## 6.3 Structured medical JSON

`MedicalSummaryPayload` includes positive/negative symptoms, duration, medical history, patient-reported medications, doctor-prescribed medication candidates, requested tests, instructions, follow-up, uncertainty details, medical tasks, follow-up plan, and Arabic summary. Pydantic uses strict schemas and forbids extra fields. AI candidates are forced to `confirmed_by_doctor=false`; the server refuses approval until prescriptions, tasks, and follow-up are confirmed or removed. Approval maps data into the existing clinical note, care plan, medication, and task tables.

## 6.4 Embedding model

- Actual configured model: `nvidia/nemotron-3.5-embed-1b:free`.
- Endpoint: `https://openrouter.ai/api/v1/embeddings`.
- Dimensions: 2048, validated exactly.
- Document mode: `input_type="passage"`.
- Query mode: `input_type="query"`.
- Validation: empty input, response structure, vector length, numeric type, NaN/infinity, authentication, timeout, rate limit, and transient provider errors.
- Status: implemented and live-verified in development; passage/query requests returned successfully and a 2048-dimensional vector is stored in Neon.

## 6.5 RAG / semantic search

Implemented components:

1. Deterministic approved-visit document builder with one visit = one document.
2. SHA256 and care-plan version tracking.
3. Durable database job creation during doctor approval.
4. Separate polling worker; no embedding API call inside the clinical approval transaction.
5. Synthetic-account checks before provider calls.
6. Idempotent vector upsert and stale/superseded job protection.
7. Exact pgvector cosine distance; no HNSW because the current vector is 2048-dimensional.
8. Patient self-search and linked-doctor search with patient/model/approval/version filters.
9. Retrieval-only structured response with source and similarity metadata.

Current development operation: `RAG_ENABLED=true`; the configured OpenRouter model, durable worker, Neon vector storage, and exact-cosine retrieval were executed successfully. Owner-authorized non-synthetic development rows are allowed only with the development-only guard; other environments remain synthetic-only by default.

## 6.6 LLM question answering

Implemented and live-verified in Task 11 using Groq `openai/gpt-oss-120b`, strict structured output, the existing authorized retrieval service, source-ID allow-list validation, deterministic no-evidence abstention, prompt-injection isolation, and a direct-treatment guard. Real patient and linked-doctor API calls both returned HTTP 200, non-abstained grounded answers, and the correct authorized source visit.

## 6.7 AI agent

Not implemented. There is no intent classifier, function/tool calling, agent loop, planner, database tool registry, reminder tool, or agent authorization layer. `backend/app/services/ai.py` contains disabled placeholder classes and is stale relative to the real summarization/RAG services. `src/services/assistant-service.ts` is only an interface.

## 6.8 Text-to-Speech

Implemented locally through `expo-speech`. It selects `ar-EG` or another Arabic device voice, speaks a once-per-session greeting, and can read assistant text when enabled. It is scripted device TTS, not an AI voice model. The assistant microphone is disabled; session recording is a separate doctor/STT workflow.

## 6.9 Automation

- In-app notifications are created synchronously for approved plans, task updates, and document uploads.
- RAG indexing has a durable polling worker, but it must be started manually.
- There are no scheduled reminders, cron jobs, push notifications, email/SMS providers, automatic follow-up escalation, or managed background worker deployment.

## AI status summary

| AI component | Model/provider | Status | Main files | Tested | Remaining |
| --- | --- | --- | --- | --- | --- |
| Arabic STT | Groq Whisper Large V3 Turbo | Implemented/configured | `speech_to_text.py`, doctor session | Mocked tests | Real provider/device E2E and privacy review. |
| Medical summarization | OpenRouter Nemotron 3.5 Lightning free | Implemented/configured | summarization, prompts, quality | Mocked tests | Rotate key; provider accuracy/evaluation and governance. |
| Structured extraction | Same LLM + Pydantic | Implemented | `schemas/api.py`, editor, approval mapping | Automated tests | Clinical evaluation dataset. |
| Embeddings | OpenRouter Nemotron 3.5 Embed 1B free | Implemented, disabled | `embedding_service.py` | Mocked tests | Rotate key and run synthetic staging smoke. |
| Durable indexing | DB worker | Implemented, disabled | `rag_indexing_service.py`, worker | Automated tests | Managed worker process/monitoring. |
| Semantic retrieval | pgvector exact cosine | Implemented, disabled | `rag_service.py`, `api/rag.py` | Automated tests; schema verified | Live synthetic Neon/provider E2E. |
| RAG-generated answer | Groq GPT-OSS 120B | Live-verified in development | answer provider/service/prompts, RAG routes, Expo assistant | Real patient/doctor API plus mocked safety tests | Clinical evaluation and physical-device UX QA. |
| AI agent/tool calling | None | Placeholder only | `services/ai.py`, assistant interface | No | Intent/tools/auth/audit/evaluation. |
| Device TTS | Expo Speech | Implemented scripted TTS | `speech-service.ts` | Build/type checks only | Real-device QA and privacy UX. |
| Voice assistant | None | Not implemented | disabled UI control | No | STT → intent → tools → grounded response → TTS. |
| Smart follow-up automation | None | Not implemented | current DB notifications only | No | Scheduler, rules, delivery, opt-outs, escalation. |

Google Colab embedding experiments are mentioned in task history but no notebook is present. They are externally reported and cannot be independently verified from this repository.

---

# 7. Task 9 implementation report

## Files created for Task 9

- `backend/app/api/rag.py` — protected retrieval routes.
- `backend/app/schemas/rag.py` — search request/result/response schemas.
- `backend/app/services/embedding_service.py` — OpenRouter embedding client and validation.
- `backend/app/services/rag_document_service.py` — deterministic approved-visit document and hash.
- `backend/app/services/rag_indexing_service.py` — enqueue, claim, retry, supersede, and upsert logic.
- `backend/app/services/rag_service.py` — authorized exact cosine retrieval.
- `backend/app/cli/rag_worker.py` — polling worker CLI.
- `backend/alembic/versions/0004_rag_pgvector.py` — pgvector/tables migration.
- `backend/scripts/verify_rag_schema.py` — read-only schema check.
- `backend/tests/test_embeddings.py` — embedding contract/failure tests.
- `backend/tests/test_rag.py` — indexing, retrieval, permissions, staleness, retry tests.

## Existing files modified for Task 9

- `backend/app/core/config.py`, `.env.example`, `requirements.txt`.
- `backend/app/models/entities.py`, `app/main.py`, `app/api/doctor.py`.
- `src/services/api-client.ts`, `src/components/assistant-hero.tsx`, `src/app/patient/(tabs)/index.tsx`.
- Root/backend README files and backend test fixture cleanup.
- Expo patch dependencies were aligned to SDK 58 in `package.json`/lockfile during verification.

Because the working tree already contains extensive uncommitted and untracked work, Git cannot independently isolate every Task 9 line. The list above is based on the implementation present and the completed task workflow.

## Database and indexing design

- `visit_embeddings`: one current record per visit/model, approved content, hash, model, vector, source version, active flag.
- `rag_indexing_jobs`: unique visit/model/version/hash work item with durable status, attempt count, availability, lock, and sanitized error class.
- pgvector extension enabled; exact cosine search only.
- Neon is at migration `0004_rag_pgvector` and `VECTOR_TYPMOD=2048` was verified during Task 9.

```mermaid
sequenceDiagram
    participant Doctor
    participant API as FastAPI approval
    participant DB as Neon
    participant Worker
    participant OR as OpenRouter embeddings

    Doctor->>API: Approve visit
    API->>DB: Lock visit/summary
    API->>DB: Publish note/plan/meds/tasks
    API->>DB: Insert RAG job (same transaction, synthetic only)
    API-->>Doctor: Approval success
    Worker->>DB: Claim pending job
    Worker->>DB: Read deterministic approved document
    Worker->>OR: passage embedding (outside DB transaction)
    OR-->>Worker: 2048-vector
    Worker->>DB: Recheck approval/hash/version
    Worker->>DB: Upsert visit embedding; mark ready
```

```mermaid
sequenceDiagram
    participant Patient
    participant API
    participant OR as OpenRouter embeddings
    participant DB as pgvector

    Patient->>API: JWT + question
    API->>API: Resolve patient from token; enforce synthetic restriction
    API->>OR: query embedding
    OR-->>API: 2048-vector
    API->>DB: Exact cosine search filtered by patient/model/approval/version
    DB-->>API: Relevant approved visits
    API-->>Patient: Retrieval-only JSON records
```

## Security controls

- Patient identity comes from JWT; the patient endpoint accepts no patient ID.
- Doctor endpoint checks active doctor–patient linkage.
- Normal environments remain synthetic-only. Existing owner-authorized records are accepted only when the explicit development-only flag is enabled.
- Draft, revoked, inactive, wrong-model, wrong-version, and cross-patient rows are filtered.
- Old jobs cannot overwrite new approved content.
- External provider is never called while the clinical approval transaction is open.
- Provider errors do not roll back approval.
- No keys are sent to React Native or returned by APIs.

## Task 9 verification and completion assessment

- Implementation and automated acceptance: **complete**.
- Database migration on configured Neon: **complete and verified**.
- Frontend retrieval display: **implemented**.
- Live external embedding + real pgvector retrieval: **executed successfully during Task 11 activation**.
- Current development runtime feature flag: **enabled** with an explicit development-only authorization guard.
- Managed background worker deployment: **not implemented**.

The original Task 9 disabled-by-default assessment is historical. Task 11 has now made the existing development pipeline operational end-to-end; production readiness remains separate.

## Task 10 verification update — 2026-11-01

Task 10 originally stopped before the real provider call and verified the Neon workflow with a local deterministic test double. That historical limitation was resolved by Task 11 live activation: the current backend suite has 68 passing tests, and TypeScript, Expo lint, Expo Doctor (20/20), and Web export pass.

## Task 11 implementation update — 2026-11-02

Task 11 is **live end-to-end verified in the authorized development environment**. The existing approved visit was backfilled idempotently; the OpenRouter passage request returned HTTP 200 and stored one 2048-dimensional vector, the job reached `ready`, and real query embedding + exact-cosine retrieval returned the correct visit at similarity `0.502564`. Real Groq GPT-OSS patient and linked-doctor answers returned HTTP 200, were non-abstained, and cited only the authorized visit. Role misuse returned 403 and an invalid JWT returned 401. Full evidence and startup commands are in `CARELOOP_TASK11_IMPLEMENTATION_REPORT.md`.

The subsequent Task 11 UI refinement replaced the dark voice-oriented assistant with a compact light text-only chatbot. Voice/TTS/Orb behavior was removed only from chatbot screens, source labels now use real visit dates without UUID clutter, successful responses no longer repeat the same disclaimer, and the prompt uses server-selected patient/doctor wording. TypeScript, lint, Expo Doctor, Web export, 68 backend tests, and the real patient/doctor provider pipeline passed. See `CARELOOP_TASK11_UI_REFINEMENT_REPORT.md`.

The earlier Task 10 report remains historical evidence. The active development `.env` now enables RAG and grounded answers with an explicit development-only authorization guard; `.env.example` remains disabled by default for other environments.

---

# 8. Complete API documentation

All endpoints are generated in FastAPI OpenAPI at `/docs`.

## Health and authentication

| Method | Endpoint | Purpose | Authentication | Status |
| --- | --- | --- | --- | --- |
| GET | `/health` | API liveness | None | Implemented |
| GET | `/health/database` | Executes `SELECT 1` | None | Implemented; consider restricting in production |
| POST | `/api/v1/auth/login` | Email/phone + password login | None | Implemented/tested |
| GET | `/api/v1/auth/me` | Current user | Bearer JWT | Implemented/tested |
| POST | `/api/v1/auth/activate-patient` | Claim invitation and create linked patient | None + invitation | Implemented/tested |

## Doctor, patients, appointments, visits, documents

| Method | Endpoint | Purpose | Authentication | Status |
| --- | --- | --- | --- | --- |
| GET | `/api/v1/doctor/dashboard` | Doctor state | Doctor | Implemented |
| GET | `/api/v1/doctor/patients` | Linked patients | Doctor | Implemented |
| GET | `/api/v1/doctor/patients/{patient_id}` | Linked patient detail | Doctor + active link | Implemented |
| POST | `/api/v1/doctor/patient-invitations` | Create one-time invitation | Doctor | Implemented/tested |
| POST | `/api/v1/doctor/appointments` | Create appointment | Doctor + active link | Implemented/tested |
| GET | `/api/v1/doctor/appointments` | List doctor appointments | Doctor | Implemented/tested |
| PATCH | `/api/v1/doctor/appointments/{appointment_id}` | Update time/reason/status | Owning doctor | Implemented/tested |
| POST | `/api/v1/doctor/patients/{patient_id}/visits` | Create visit | Doctor + active link | Implemented/tested |
| GET | `/api/v1/doctor/patients/{patient_id}/visits` | List linked patient visits | Doctor + active link | Implemented |
| PUT | `/api/v1/doctor/visits/{visit_id}/draft` | Save manual clinical draft | Owning doctor | Implemented/tested |
| POST | `/api/v1/doctor/visits/{visit_id}/approve` | Approve/publish and optionally enqueue RAG | Owning doctor | Implemented/tested |
| GET | `/api/v1/doctor/documents` | List linked-patient documents | Doctor | Implemented/tested |
| GET | `/api/v1/doctor/documents/{document_id}/download` | Download linked-patient document | Doctor + active link | Implemented/tested |

## STT and medical summarization

| Method | Endpoint | Purpose | Authentication | Status |
| --- | --- | --- | --- | --- |
| POST | `/api/v1/doctor/visits/{visit_id}/transcribe` | Validate/transcribe audio and optionally summarize | Owning doctor | Implemented; mocked provider tests |
| GET | `/api/v1/doctor/visits/{visit_id}/summary` | Load private draft/transcript | Owning doctor | Implemented/tested |
| PUT | `/api/v1/doctor/visits/{visit_id}/summary` | Save reviewed structured draft with optimistic timestamp | Owning doctor | Implemented/tested |
| POST | `/api/v1/doctor/visits/{visit_id}/summary/retry` | Retry summary from stored transcript | Owning doctor | Implemented/tested |

## Patient

| Method | Endpoint | Purpose | Authentication | Status |
| --- | --- | --- | --- | --- |
| GET | `/api/v1/patient/dashboard` | Patient state | Patient | Implemented |
| GET | `/api/v1/patient/care-plans` | Approved plans | Patient | Implemented/tested |
| GET | `/api/v1/patient/visits` | Approved visits | Patient | Implemented/tested |
| GET | `/api/v1/patient/tasks` | Approved-plan tasks | Patient | Implemented/tested |
| PATCH | `/api/v1/patient/tasks/{task_id}` | Complete/submit eligible own task | Patient owner | Implemented/tested |
| POST | `/api/v1/patient/documents` | Upload PDF/JPEG/PNG | Patient | Implemented/tested backend |
| GET | `/api/v1/patient/documents` | List own documents | Patient | Implemented |
| GET | `/api/v1/patient/documents/{document_id}/download` | Download own document | Patient owner | Implemented/tested |

## Notifications, synchronization, RAG

| Method | Endpoint | Purpose | Authentication | Status |
| --- | --- | --- | --- | --- |
| GET | `/api/v1/notifications` | List own in-app notifications | Any active user | Implemented |
| PATCH | `/api/v1/notifications/{notification_id}/read` | Mark own notification read | Recipient | Implemented/tested |
| GET | `/api/v1/sync/state` | Hydrate role-specific frontend state | Any active user | Implemented/tested |
| POST | `/api/v1/patient/assistant/search` | Search own approved authorized history | Patient | Live-verified in development |
| POST | `/api/v1/doctor/patients/{patient_id}/assistant/search` | Search linked synthetic patient history | Doctor + active link | Implemented; no frontend integration |
| POST | `/api/v1/patient/assistant/answer` | Generate a grounded answer from own approved evidence | Patient | Live-verified |
| POST | `/api/v1/doctor/patients/{patient_id}/assistant/answer` | Generate a grounded answer for a linked patient | Doctor + active link | Live-verified |

## Important schemas

- `LoginIn`: `identifier` or `email`, plus password of 8–200 characters.
- `TokenOut`: bearer `access_token` and `UserOut`.
- `ActivatePatientIn`: invitation code, email, display name, phone, password.
- `DraftIn`: manual note, medications, task strings, optional follow-up date.
- `MedicalSummaryPayload`: strict structured clinical extraction described in Section 6.
- `MedicalSummaryUpdateIn`: payload plus `expected_updated_at` for stale-write protection.
- `MedicalSummaryApprovalIn`: expected timestamp and explicit uncertainty acknowledgement.
- `RagSearchIn`: question length 2–1000 and `top_k` 1–10.
- `RagSearchOut`: original question, approved source results, retrieval-only flag, and safety notice.
- `RagAnswerIn`: strict question-only request; extra client fields are rejected.
- `RagModelAnswer`: strict provider JSON with answer, source visit IDs, and abstention.
- `RagAnswerOut`: grounded answer, authorized source metadata, abstention/model flags, and safety notice.

---

# 9. End-to-end application flow

| Step | Actual status | Evidence / limitation |
| --- | --- | --- |
| 1. Doctor login | Implemented/tested | JWT login and role navigation. |
| 2. Patient selection | Implemented | Synced linked-patient list/profile. |
| 3. Visit creation | Implemented/tested | Protected create endpoint. |
| 4. Audio recording | Implemented; device QA pending | Local Expo Audio with UI consent. |
| 5. Speech transcription | Implemented/configured; live call not audited | Groq service and mocked tests. |
| 6. Medical summarization | Implemented/configured; live call not audited | OpenRouter service and mocked tests. |
| 7. Structured extraction | Implemented/tested | Strict Pydantic and quality pass. |
| 8. Draft creation | Implemented/tested | Transcript preserved, private draft stored. |
| 9. Doctor approval | Implemented/tested | Confirmation and uncertainty checks. |
| 10. Clinical persistence | Implemented/tested | Notes, plan, prescriptions, tasks, notification. |
| 11. Automatic embedding enqueue | Implemented and enabled in development | Runs on approval; existing approved visits can use the idempotent backfill command. |
| 12. Vector storage | Implemented, mocked; schema verified | Requires worker and live embedding call. |
| 13. Patient login | Implemented/tested | Email/phone auth and own state. |
| 14. Patient question | UI/API implemented but disabled | Current backend returns RAG unavailable. |
| 15. Semantic retrieval | Implemented/mocked | Exact cosine and filters; no live external E2E. |
| 16. LLM answer generation | Implemented, configuration-gated | Strict Groq JSON, authorized sources, abstention; no live provider E2E. |
| 17. Text-to-Speech | Scripted device TTS implemented | Not a grounded answer voice pipeline. |
| 18. Follow-up automation | Partial | DB tasks/notifications exist; no scheduler or push. |

```mermaid
flowchart TD
    A[Doctor login: implemented] --> B[Select linked patient: implemented]
    B --> C[Create visit: implemented]
    C --> D[Record with consent: implemented, device QA pending]
    D --> E[Groq STT: implemented/configured]
    E --> F[OpenRouter structured draft: implemented/configured]
    F --> G[Doctor review and confirmation: implemented]
    G --> H[Approve and persist: implemented]
    H --> I{RAG enabled and synthetic?}
    I -- No, current config --> X[No indexing job]
    I -- Yes --> J[Durable RAG job]
    J --> K[Worker embedding]
    K --> L[pgvector storage]
    L --> M[Patient retrieval query]
    M --> N[Relevant approved source records]
    N --> O[Grounded Groq answer: implemented, disabled]
    O --> P[Voice assistant: planned]
```

---

# 10. Project file structure

```text
CareLoopAI/
├── src/
│   ├── app/                         # Expo Router screens and protected layouts
│   │   ├── index.tsx                # Unified login
│   │   ├── auth/activate.tsx        # Patient activation
│   │   ├── doctor/                  # Dashboard, patients, schedule, session, summary
│   │   └── patient/                 # Dashboard, plan, history, notifications, upload
│   ├── components/
│   │   ├── ai-orb.tsx               # Animated visual orb
│   │   ├── assistant-hero.tsx       # Text/retrieval surface and TTS controls
│   │   ├── session-recorder.tsx     # Expo Audio recording
│   │   └── medical-summary-editor.tsx
│   ├── services/
│   │   ├── api-client.ts            # Authenticated REST client
│   │   ├── token-storage.native.ts  # SecureStore
│   │   ├── token-storage.web.ts     # Memory-only Web token
│   │   ├── speech-service.ts        # Device TTS
│   │   └── assistant-service.ts     # Future agent interface only
│   ├── state/demo-context.tsx       # Real API-backed app state (legacy name)
│   ├── theme/                       # Blue design system/fonts
│   └── types/                       # Frontend contracts
├── backend/
│   ├── app/
│   │   ├── api/                     # FastAPI auth/doctor/patient/RAG routers
│   │   ├── core/                    # Settings and JWT/password security
│   │   ├── db/                      # SQLAlchemy engine/base/session
│   │   ├── models/entities.py       # All ORM entities
│   │   ├── schemas/                 # Pydantic API and RAG schemas
│   │   ├── services/
│   │   │   ├── speech_to_text.py
│   │   │   ├── medical_summarization.py
│   │   │   ├── medical_prompts.py
│   │   │   ├── medical_quality.py
│   │   │   ├── embedding_service.py
│   │   │   ├── rag_document_service.py
│   │   │   ├── rag_indexing_service.py
│   │   │   └── rag_service.py
│   │   └── cli/                     # Doctor provisioning and RAG worker
│   ├── alembic/versions/            # 0001–0005 migrations
│   ├── scripts/                     # Neon E2E, provider smoke, schema verification
│   ├── tests/                       # 67 backend tests
│   ├── .env.example                 # Safe variable names/defaults
│   └── README.md
├── assets/images/ai-orb-reference.png
├── app.json                         # Expo configuration/plugins
├── package.json
└── README.md
```

There is no actual agent implementation folder. Agent-related code is limited to disabled placeholders/interfaces.

---

# 11. Testing and verification

## Executed during this audit

| Check | Command | Result |
| --- | --- | --- |
| Backend tests | `backend/.venv/Scripts/python.exe -m pytest -q` | **68 passed, 0 failed, 0 skipped**; 122 deprecation warnings. |
| TypeScript | `npx tsc --noEmit` | Passed, exit 0. |
| Expo lint | `npx expo lint` | Passed, exit 0. |
| Expo Doctor | `npx expo-doctor` | **20/20 checks passed**. |
| Expo Web build | `npx expo export --platform web --output-dir .expo-web-check` | Passed; temporary export removed. |
| Neon migration state | `alembic current` | `0005_patient_medical_identity (head)`. |
| Runtime health | FastAPI TestClient `/health` and `/health/database` | Both returned 200; database query reached configured Neon. |

## Test coverage evidence

- Authentication, invalid payloads, role protection, invitation expiry/claiming.
- Patient activation and doctor–patient linkage.
- Draft visibility, approval publication, tasks, documents, and notifications.
- Audio validation, STT provider errors, authorization, and unconfigured state.
- Structured prompt contract, schema validation, ambiguity/uncertainty, retry, persistence, confirmation, and approval.
- Embedding request modes, dimensions, response validation, NaN/infinity, missing key, timeout, and rate limiting.
- RAG enqueue/index/retry, provider failure isolation, patient/model filtering, cosine order, top-k, stale versions, old job superseding, disabled/privacy behavior, and doctor linkage.
- Task 11 strict Groq schema, grounded source validation, abstention, prompt-injection isolation, unsafe treatment-directive rejection, latest-visit ordering, JWT scope, doctor linkage, and safe provider errors.

## Not executed / cannot claim

- `backend/scripts/neon_e2e.py`: not run because it requires an existing doctor password and creates/deletes temporary synthetic rows.
- `backend/scripts/openrouter_smoke.py`: not run separately; the real embedding endpoint was exercised successfully through the production RAG worker and answer pipeline instead.
- Real Groq transcription call: not run in this audit.
- Real OpenRouter summarization call: not run in this audit.
- Real OpenRouter passage/query embedding + worker + Neon retrieval E2E: passed for the authorized existing development visit.
- Real Groq GPT-OSS grounded patient and doctor answers: passed with strict JSON and valid sources; answer text was not logged.
- Task 10 authorized-development verifier: database authorization, exact identity, backup, real Neon job/vector/retrieval/RBAC, and cleanup passed with a local deterministic test double; the real provider remained blocked.
- Android/iOS physical-device UI, microphone, SecureStore, image upload, and TTS E2E: not run.
- Frontend unit/component/navigation tests: none exist.
- Fresh empty PostgreSQL migration replay: not run and expected to be unsafe due to revision 0001 design.

The pytest warnings come primarily from Starlette's deprecated AnyIO alias and `python-jose` using `datetime.utcnow`; they do not fail the suite but should be tracked.

---

# 12. Known issues and limitations

| Priority | Issue | Impact / evidence |
| --- | --- | --- |
| **P0** | Production provider governance is incomplete. | Development authorization exists, but production still needs retention/residency/DPA/consent review and managed secrets. |
| **P0** | Fresh database migration chain is not immutable. | `0001_initial` uses current metadata; clean replay can duplicate later schema changes. |
| **P0** | External handling of real medical data lacks documented production governance. | Summarization is enabled for all linked accounts and sends transcript text to OpenRouter; audio is sent to Groq after UI consent. DPA/retention/residency/legal review is absent. |
| **P1** | RAG development operation depends on a manually supervised worker. | Live provider E2E passed; use the provided combined startup script or deploy a managed worker before production. |
| **P1** | RAG worker is a manually launched polling process. | No supervised deployment, health metric, dead-letter UI, alerting, or automatic startup. |
| **P1** | Local document storage is development-only. | No encryption-at-rest policy, private object storage, malware scanning, backup, retention, or signed URL strategy. |
| **P1** | No server-side refresh/revocation/logout/rate limiting. | Stolen access tokens remain valid until expiration; login/invitation endpoints lack abuse controls. |
| **P1** | Audit model is unused. | Sensitive actions are not recorded in an immutable audit trail. |
| **P1** | No production deployment configuration. | No EAS config, CI/CD, Docker, secrets manager, observability, HTTPS/reverse proxy, or backup runbook. |
| **P2** | Document Web upload likely fails. | API client appends a native URI object rather than a Web `Blob/File`. |
| **P2** | Document download/review UI is absent. | Backend endpoints exist, but doctor/patient lists have no download action or review workflow. |
| **P2** | “Add patient” form discards entered name/phone. | The operation only creates an invitation; activation collects identity again. |
| **P2** | State response contains placeholders. | `lastVisitDate`, `followUpStatus`, `invitationCode`, static visit title, and missing DOB can mislead UI. |
| **P2** | `DemoProvider`/`DemoState` naming is obsolete. | Real backend state is used, but naming suggests mock data. |
| **P2** | `services/ai.py` and some UI copy are stale. | They claim AI/RAG is unavailable even though specific services exist. |
| **P2** | `AudioRecording` and `AuditLog` tables are unused. | Consent and audit evidence are not persisted. |
| **P2** | No approved-record amendment/revocation workflow. | RAG filters support revocation status conceptually, but no clinical API performs it. |
| **P2** | No push/scheduled follow-up automation. | Notifications are created only during direct API actions. |
| **P2** | No frontend automated tests. | Type/lint/build pass, but interaction regressions are not covered. |
| **P3** | Dependency test warnings. | Starlette/AnyIO and python-jose deprecations should be resolved during upgrades. |
| **P3** | Exact vector search has no scale plan. | Appropriate for current small data, but performance must be measured before growth. |

---

# 13. Remaining AI roadmap

Already completed and therefore removed from the future queue: STT backend integration, medical summarization backend integration, strict structured JSON, doctor draft/review/approval, RAG storage/index/retrieval code, database notifications, and device TTS greeting.

| Priority | Task | Current status | Required changes | Dependencies | Expected output |
| --- | --- | --- | --- | --- | --- |
| 0 | Provider-governance hardening | Development authorization exists; production governance is incomplete | Review Groq/OpenRouter retention, consent, DPA, residency, and production data policy | Security/legal/provider accounts | Approved external inference policy. |
| 0 | Migration/bootstrap hardening | Unsafe for fresh DB | Create immutable reviewed baseline/squash path; test clean upgrade/downgrade in dedicated PostgreSQL DB | Database review | Reproducible empty database deployment. |
| 1 | Synthetic live RAG validation | Code complete, disabled | Enable only in isolated synthetic environment; run worker/provider/Neon E2E; capture latency/errors/cost | Rotated key, worker, test DB/accounts | Verified indexed visit and retrieval result. |
| 1 | Managed background AI processing | CLI exists | Deploy supervised worker, health/metrics, graceful shutdown, retry/dead-letter operations | Hosting/observability | Reliable durable indexing service. |
| 1 | AI evaluation harness | Unit tests only | Curate synthetic Arabic clinical cases; evaluate STT WER, extraction fidelity, safety omissions, retrieval recall@k | Clinical reviewer and synthetic corpus | Versioned evaluation report and release thresholds. |
| 2 | RAG + LLM grounded answering | Live-verified in development | Build a versioned clinical evaluation set and complete physical-device UX QA | Clinical reviewer | Measured grounding/safety quality and release thresholds. |
| 2 | Frontend grounded-answer UX | Retrieval records only | Separate source cards from generated answer; loading/error/empty/abstention; feedback capture | Answer API | Safe patient assistant experience. |
| 2 | AI intent detection and tool calling | Not implemented | Define allowlisted intents/tools, Pydantic inputs, RBAC per tool, confirmations, audit logs | Auth/audit hardening | Controlled non-autonomous tool execution. |
| 2 | Patient-history/reminder tools | Not implemented | Read-only history tool first; reminder/task tools with explicit confirmation | Tool framework, scheduler | Authorized tool results without cross-patient access. |
| 3 | Voice assistant | Partial building blocks | Assistant STT capture, intent/answer orchestration, cancellation, device TTS, privacy indicators | Grounded QA and tool safety | End-to-end Arabic voice interaction. |
| 3 | Smart follow-up automation | Not implemented | Scheduler, patient timezone, rules, opt-in/out, push provider, escalation and delivery logs | Notification infrastructure | Timely reminders and traceable delivery. |
| 3 | Final clinical E2E and deployment | Development MVP | Staging/prod environments, object storage, monitoring, backups, penetration/privacy testing, device E2E | All P0–P2 items | Production readiness decision. |

**Exact next recommended AI implementation task:** build a versioned Arabic clinical evaluation baseline for the now-live grounded answer pipeline, then harden provider governance and worker operations. Do not move to agents or tools before release thresholds exist.

---

# 14. Next task handoff

## Most recently completed

Task 10 stabilized Task 9 and verified the real Neon integration, but live-provider completion is blocked on credential rotation: owner authorization is recorded; a private verified backup and exact database fingerprint exist; the guarded authorized-development mode uses only new disposable fixtures; real approval/jobs/worker-service/vector storage/exact retrieval/RBAC/cleanup passed with a local deterministic test double; expanded safety tests and frontend checks pass. The OpenRouter/Nemotron network call was not made because key rotation is unconfirmed.

## What works now

- Real FastAPI/Neon persistence and JWT/RBAC.
- Doctor/patient invitations, activation, appointments, visits, manual and AI-assisted drafts, approval, care plans, prescriptions, tasks, documents, and in-app notifications.
- Configured Groq STT and OpenRouter structured summarization services.
- RAG code and schema with mocked end-to-end tests.
- Expo Android/iOS/Web-compatible project structure; Web build succeeds.

## What does not work now

- Agent reasoning, tool calls, assistant microphone, smart reminders, or push notifications.
- Production-grade managed worker, provider governance, and physical Android/iOS chatbot QA.
- Production file storage, managed worker deployment, audit logging, and refresh-token lifecycle.
- Safe fresh-database migration replay.
- Document upload on Web is not reliable; frontend download/review is missing.

## Files to inspect before the next AI change

1. `backend/app/api/doctor.py` — transcription, summary persistence, approval transaction, RAG enqueue.
2. `backend/app/schemas/api.py` — structured clinical contract.
3. `backend/app/services/medical_summarization.py`, `medical_prompts.py`, `medical_quality.py`.
4. `backend/app/services/rag_document_service.py`, `rag_indexing_service.py`, `rag_service.py`.
5. `backend/app/api/rag.py` and `backend/app/schemas/rag.py`.
6. `backend/app/models/entities.py` — `MedicalSummary`, `CarePlan`, `VisitEmbedding`, `RagIndexingJob`.
7. `src/app/doctor/session/[patientId].tsx` — doctor review UX.
8. `src/components/assistant-hero.tsx` and `src/services/api-client.ts` — patient retrieval UX.
9. `backend/tests/test_medical_summarization.py`, `test_embeddings.py`, `test_rag.py`.

## Reuse requirements

- Reuse `MedicalSummaryPayload`; do not create a parallel extraction schema.
- Reuse the central `approve_visit` transaction; do not bypass doctor confirmation.
- Reuse `VisitEmbedding` and authorized `RagRetrievalService`; do not query vectors by frontend-supplied patient identity.
- Keep retrieval and generated answers separate in the response model so sources remain inspectable.
- Keep RAG synthetic-only until an explicit privacy/provider decision changes the server-side policy.
- Do not expose provider keys, JWTs, transcripts, or connection strings to Expo logs or frontend environment variables.
- Do not reintroduce fake clinical data into production flows.
- Do not interpret vector similarity as medical confidence.

## APIs for the next grounded-answer phase

Prefer a new endpoint such as `POST /api/v1/patient/assistant/answer` instead of silently changing the retrieval-only contract. It should authenticate the patient, call the existing retrieval service, pass only authorized sources to an approved LLM, return answer + source visit references + abstention/safety metadata, and never invent an answer when retrieval is empty. A linked-doctor variant can follow later.

## Tests that must continue to pass

- All current backend tests (203 passing in the latest full run).
- Cross-patient and unlinked-doctor denial.
- Draft/revoked/stale record exclusion.
- Provider failure without clinical transaction rollback.
- Unconfirmed prescription/task/follow-up rejection.
- TypeScript, Expo lint, Expo Doctor, and Web export.
- New grounded-answer tests for no-source abstention, source citation, prompt injection isolation, provider failure, real-account restriction, and no cross-patient leakage.

The previously anticipated “Medical Summarization + Structured JSON integration” is already present and tested. The next assistant must extend it, not recreate it.

---

# 14A. Doctor-first onboarding implementation — 2026-11-03

The clinical identity is now `patient_records.id`, independent of the optional patient portal `users.id`. Existing activated patients were backfilled using the same UUID, preserving all historical foreign-key values. Doctors can create a record with name and optional phone, start repeated visits, document manually or record after explicit persisted consent, approve care, and enqueue RAG before account activation. Invitations now target an existing record; activation sets its unique `portal_user_id` and exposes prior approved records without duplication.

Neon was backed up to `careloop_backup_0005_20261103_092243` before applying revision `0005_patient_medical_identity`. Post-migration and post-live-test verification found one preserved activated record, matching row counts for every protected table, and zero orphaned patient references. The temporary live workflow was cleaned completely. Full details are in `CARELOOP_PATIENT_ONBOARDING_WORKFLOW_REPORT.md`.

# 14B. Doctor AI Agent — shared text/voice implementation (2026-11-12)

The doctor homepage now uses one read-only assistant pipeline for both text and voice. Text requests enter `DoctorAgentService.handle_doctor_agent_request`; the authenticated voice WebSocket sends the Whisper transcript into that same method, then streams the answer through the existing ElevenLabs service. Patient scope is resolved only from active doctor links, and a selected patient is carried between turns by the existing text history/voice session state.

The seven registered capabilities are `list_doctor_patients`, `get_doctor_visits`, `search_patient_reports`, `get_patient_reports`, `get_patient_followups`, `compare_patient_progress`, and `get_patient_documents`. `DoctorAgentService` now sends strict native Groq function definitions to `openai/gpt-oss-120b`, parses model-selected `tool_calls`, validates Pydantic arguments, executes only authorized read-only tools, returns matching `role=tool` messages, and loops up to the configured maximum. The legacy deterministic router remains for patient answers and explicit fallback; it is no longer the primary doctor selector.

Actual completed follow-up reports are read from `patient_reported_visit_reports` with `report_type="followup"`, `source="patient_reported"`, and `clinical_verification="unverified"`. Scheduled opportunities and doctor-entered follow-up dates are not used as substitutes. Conversational report questions also use the structured report path when a report embedding is not yet present, while the existing authorized pgvector RAG path remains available when vectors are populated.

Task 2.3 interaction fixes add the one-time short doctor greeting `إزيك يا دكتور، تحب أساعدك في إيه النهارده؟`, concise doctor-facing Egyptian Arabic presentation rules, completed-session filtering for follow-up reports, and trusted `open_document` actions for a single authorized prescription/document. Voice carries the action over the existing WebSocket and the Doctor Home opens the authenticated in-app viewer without ending the call. No patient greeting or onboarding workflow was changed.

The doctor Home tab contains only the AI workspace and voice entry card. Patient cards remain in the Patients tab. No patient, receptionist, migration, or database records were changed by this implementation. No live Groq, OpenRouter, or ElevenLabs calls were made during verification.

# 15. Final project status summary

| Component | Status | Evidence | Next action |
| --- | --- | --- | --- |
| Expo UI/navigation | Implemented | TypeScript/lint/Web export/Doctor pass | Add automated component/E2E tests. |
| Authentication/RBAC | Implemented/tested | API tests and protected routes | Refresh/revocation/rate limiting/security audit. |
| Neon persistence | Connected | Database health 200; Alembic head | Fix clean migration bootstrap. |
| Doctor/patient core workflow | Implemented/tested | API and integration tests | UX polish and broader E2E. |
| Clinical approval | Implemented/tested | Central transactional endpoint | Add amendment/revocation workflow and audit log. |
| Documents | Backend implemented, frontend partial | Upload/download API tests | Object storage, Web upload, downloads/review UI. |
| Notifications | In-app implemented | DB events and tests | Push/scheduler/delivery tracking. |
| Groq STT | Implemented/configured, not live-audited | Mocked provider tests | Rotate/review credentials and run synthetic provider QA. |
| Medical summarization | Implemented/configured, not live-audited | Mocked tests and doctor editor | Clinical evaluation and provider governance. |
| Structured JSON | Implemented/tested | Strict schemas, quality pass, approval mapping | Maintain as canonical clinical draft schema. |
| Embeddings | Live in development | OpenRouter passage/query HTTP success; 2048-dimensional Neon vector | Add monitoring and production governance. |
| RAG indexing/retrieval | Live in development | OpenRouter HTTP 200, one ready job, one 2048-dimensional Neon vector, real exact-cosine retrieval | Deploy/manage the worker and add monitoring. |
| RAG answer generation | Live in development | Real patient and doctor Groq GPT-OSS calls, valid strict JSON and sources; transient 8-turn context and five-question quality diagnostic verified | Clinical evaluation, provider-rate monitoring, and physical-device QA. |
| AI agent/tool calling | Native model-directed doctor tools implemented | Seven strict Groq function schemas, bounded sequential loop, linked-patient authorization, structured report fallback, document attachments | Live Groq tool-call smoke test and physical-device voice QA. |
| Device TTS | Scripted implementation | Expo service/build checks | Real-device QA; integrate only with safe answers later. |
| Doctor voice assistant | Implemented/configured | Shared native agent path after Whisper; ElevenLabs output in the authenticated WebSocket | Real provider/device smoke test. |
| Deployment/operations | Incomplete | No EAS/Docker/CI/monitoring | Create staging/production runbook and automation. |

## Repository metadata

- **Branch:** `master`
- **Current Git commit:** `18892ac6e4b3a28d25611c038a74132a4eba31f8`
- **Working tree:** dirty, with many modified/deleted/untracked application files; the commit does not represent the complete current implementation.
- **Documentation generated:** 2026-11-02, Africa/Cairo.
- **Last implemented task:** doctor-first patient onboarding — independent medical records, optional delayed activation, persisted recording consent, and preserved RAG linkage.
- **Next implementation task:** clinical grounding evaluation, physical-device chatbot QA, and managed worker/monitoring hardening for the doctor agent.
- **Current blockers:** no managed RAG worker deployment, unsafe fresh migration baseline, incomplete production provider/data governance, and development-only file storage/deployment. These do not block the current authorized development pipeline.

## Required environment variable names

`CARELOOP_ENVIRONMENT`, `DATABASE_URL`, `DIRECT_DATABASE_URL`, `JWT_SECRET_KEY`, `ALLOWED_ORIGINS`, `UPLOAD_DIR`, `GROQ_API_KEY`, `GROQ_STT_MODEL`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `MEDICAL_SUMMARIZATION_ENABLED`, `OPENROUTER_EMBEDDING_MODEL`, `OPENROUTER_EMBEDDINGS_URL`, `EMBEDDING_DIMENSIONS`, `RAG_ENABLED`, `RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA`, `RAG_ANSWER_ENABLED`, `RAG_ANSWER_PROVIDER`, and `RAG_ANSWER_MODEL`.

Never copy actual values into documentation, frontend code, Git, logs, screenshots, or issue trackers.
# 2026-11-12 assistant/follow-up integration correction

The previous statement that fixing SDK keywords/tool schemas alone resolved the
doctor assistant was incomplete. Live logs subsequently showed a generated
unregistered `json` tool call. See
[CARELOOP_ASSISTANT_INTEGRATION_FIX_REPORT.md](CARELOOP_ASSISTANT_INTEGRATION_FIX_REPORT.md)
for the actual protocol fix, live tool/voice/extraction evidence, report-worker
integration, exact-session review navigation, tests, and remaining device/provider
limits. New `visit_metadata` source cards represent dates/administrative metadata,
not clinician-approved medical content. Multiple patient report sources sharing a
visit are preserved individually. No schema migration was needed.

