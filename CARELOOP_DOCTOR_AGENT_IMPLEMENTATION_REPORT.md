# CareLoop Doctor AI Agent — Implementation Report

Date: 2026-11-12

## Status

The doctor assistant is implemented as a shared, read-only native Groq tool-calling path. Text and voice both enter `DoctorAgentService.handle_doctor_agent_request`; voice adds Whisper input and ElevenLabs output only. The agent sends seven strict function definitions to `openai/gpt-oss-120b`, parses `tool_calls`, validates arguments with Pydantic, executes authorized tools, returns `role=tool` messages with matching `tool_call_id`, and repeats until a final JSON answer or the bounded iteration limit.

`MedicalAssistantOrchestrator` remains as a legacy deterministic selector for the patient answer service and explicit fallback. It is no longer the primary doctor tool selector.

## Task 2.3 interaction fixes

- Doctor voice now emits the deterministic one-time greeting `إزيك يا دكتور، تحب أساعدك في إيه النهارده؟`; repeated `call_start` messages are ignored for the same WebSocket session. Patient onboarding greetings were not changed.
- Doctor answer instructions now require concise Egyptian Arabic and prohibit internal JSON keys, retrieval metadata, citation IDs, and generic uncertainty boilerplate. Meaningful uncertainty remains attributed naturally to the patient.
- `get_patient_followups` now joins completed onboarding sessions and filters `source=patient_reported` plus `clinical_verification=unverified`. Results are ordered by the actual report `confirmed_at` timestamp and include report type, report/visit IDs, provenance, and content. Scheduled opportunities, planned dates, and drafts are not returned as completed reports.
- Authorized document retrieval can emit a trusted `open_document` UI action only when exactly one authorized attachment is returned and the question explicitly asks to open/view it. The action contains only the document ID and modal presentation; no storage URL is exposed.
- The voice response event carries `ui_actions`; the Doctor Home opens the existing authenticated document viewer without closing the active voice WebSocket. Multiple matching attachments produce no automatic open action.

The follow-up root cause was not a missing database table: confirmation already persists rows in `patient_reported_visit_reports` linked to `patient_onboarding_sessions`, `visits`, and (for follow-ups) `patient_follow_up_opportunities`. The native tool previously exposed too little report metadata and did not explicitly require the completed-session join, which made “latest follow-up” ambiguous to the model. No migration or Neon write was needed.

## Registered capabilities

| Tool | File | Authorization | Text | Voice |
| --- | --- | --- | --- | --- |
| `list_doctor_patients` | `backend/app/services/doctor_agent_service.py` | Active doctor-patient links | Model-selected | Shared text/voice |
| `get_doctor_visits` | `backend/app/services/doctor_agent_service.py` | Doctor-owned/linked visits and dates | Model-selected | Shared text/voice |
| `search_patient_reports` | `backend/app/services/doctor_agent_service.py` | Structured or authorized semantic report search | Model-selected | Shared text/voice |
| `get_patient_reports` | `backend/app/services/doctor_agent_service.py` | Patient-scoped authorized reports | Model-selected | Shared text/voice |
| `get_patient_followups` | `backend/app/services/doctor_agent_service.py` | Confirmed patient-reported follow-up rows only | Model-selected | Shared text/voice |
| `compare_patient_progress` | `backend/app/services/doctor_agent_service.py` | Chronological authorized reports | Model-selected | Shared text/voice |
| `get_patient_documents` | `backend/app/services/doctor_agent_service.py` | Protected document/prescription metadata | Model-selected | Attachment event sent to voice UI |

No tool accepts SQL, a frontend-supplied unrestricted patient scope, a provider-generated file path, or a model-created tool name. The native agent validates the final JSON with `RagModelAnswer`, allow-lists every cited `visit_id` against evidence returned by authorized tools, and rejects unsupported treatment directives before constructing `RagAnswerOut`. The older patient-answer route still uses `RagAnswerService`.

## Fixes

- Doctor voice now calls the same agent method as text after Whisper transcription.
- Global questions resolve actual visit dates, not patient creation timestamps.
- Report questions use confirmed patient-report rows even when a report vector is not yet available.
- Completed follow-ups are separated from scheduled follow-up opportunities and `follow_up_date_text`.
- A selected patient is retained in the text request state and voice WebSocket history; explicit patient references cannot be overridden by a global latest-follow-up branch.
- Doctor Home is an AI-only workspace. The Patients tab remains unchanged and retains the patient list.
- Diagnostic logs contain only modality, role, selected tool names, source types, and status; they do not log narratives, transcripts, secrets, or private file URLs.
- Native tool use is disabled for parallel execution (`parallel_tool_calls=false`) and bounded by `DOCTOR_AGENT_MAX_TOOL_ITERATIONS` (default six).

## RAG state and safety

The existing Nemotron embedding/pgvector services remain the retrieval path when vectors are populated and feature flags allow it. Structured patient-report fallback is used for confirmed reports without an embedding; it is labeled `confirmed_patient_report` and `clinical_verification=unverified`. No migration, live provider call, or Neon clinical write was performed for this task.

## Verification

- Full backend suite: **214 passed, 269 warnings**.
- Focused doctor/RAG regression suite after the final context-routing and diagnostics patch: **32 passed, 15 warnings**.
- Native model-directed and Task 2.3 tests: **11 passed** (tool calling, safety, greeting, confirmed follow-up filtering, and trusted document action).
- `npx tsc --noEmit`: passed (exit 0).
- `npx expo lint`: passed (exit 0).
- Static chatbot and hands-free checks: passed.
- Expo Web export for Task 2.3: passed; temporary output removed.
- Development server was previously restarted with `python -m app.cli.dev_server`; Neon/database health returned **200/200** and the combined worker reported `started poll_seconds=2`.
- `npx expo-doctor`: not rerun successfully in this environment because `npx` attempted a registry fetch and was denied with `EACCES`; the previous repository audit recorded 20/20 checks passed.
- Real Groq/OpenRouter/ElevenLabs calls and physical-device microphone/audio playback were intentionally not run.

## Manual smoke path

1. Start the backend from `backend` with `python -m app.cli.dev_server` (this starts FastAPI and the development worker together).
2. Start Expo with `npx expo start`.
3. Sign in as a doctor and open Home. The page shows the AI workspace only; patient records remain under Patients.
4. Ask `مين المرضى بتوعي؟`, then select a returned patient choice.
5. Ask `كان بيعاني من إيه؟`, `آخر متابعة قال فيها إيه؟`, or `هاتلي آخر روشتة.`
6. Start the voice card and repeat the same questions. The voice transcript goes through the same backend agent and attachments are surfaced in the UI.

Provider, physical-device, and populated-vector behavior must be verified separately before production claims are made.
