# CareLoop — Real-Time AI Voice Agent Implementation Report

Audit date: 2026-11-05 (Africa/Cairo)

## Error diagnosis

- **502 root cause:** the former `PatientStoryExtractionService._validate_evidence` collected every evidence quote returned by GPT-OSS and required each normalized quote to be an exact substring of only the latest transcript. A paraphrase, echoed prior-turn fact, receptionist context, or minor Arabic orthographic difference therefore raised `PatientStoryUnsupportedEvidenceError` and converted the whole turn to `invalid_structured_output`/HTTP 502.
- **Exact implementation:** `backend/app/services/patient_story_service.py`; the replacement begins at line 182 in `_filter_unsupported_evidence`.
- **Fix:** Arabic NFKC/diacritic/tatweel/alef/ya normalization, per-field evidence checks, silent ignoring of unchanged prior-turn echoes, rejection of only unsupported facts/corrections, retention of independent supported facts, and a clarification state instead of a failed call.
- **Prompt fix:** extraction prompt v2 requires verbatim evidence copied from the latest transcript, permits normalized values to differ from evidence, and requires prior facts not repeated in the latest turn to be `unknown` in the delta.
- **Medical boundary:** receptionist context remains orientation only. Rejected values are not merged or persisted. Unknown is never converted to denied.

## WebSocket implementation

- **Ticket endpoint:** `POST /api/v1/patient/onboarding/voice-ticket` (patient JWT required).
- **Socket endpoint:** `WS /api/v1/patient/onboarding/voice?ticket=<short-lived-ticket>`.
- **Authentication:** signed 90-second ticket bound to user, patient, onboarding session, and visit; process-local single-use replay registry; DB ownership is rechecked before accepting. A multi-worker production deployment must replace the process-local registry with shared TTL storage.
- **Client protocol:** JSON control frames plus ordered binary audio frames. Each turn has a unique `turn_id`, monotonically increasing sequence, explicit start/end, bounded chunks, upload-size limit, consent flag, and duplicate-turn DB check.
- **Audio input:** Expo Audio records an encoded file segment. Client-side metering VAD ends the turn after configurable silence, then the segment is split into 64 KiB binary frames. Raw audio is not written to Neon.
- **Whisper:** the existing complete-turn Groq Whisper service is reused. The WebSocket does not pretend Whisper is incremental.
- **Conversation:** the existing Conversation Manager, persisted draft, idempotent client request ID, GPT-OSS extraction, Python topic policy, and GPT-OSS question generator are reused.
- **TTS:** ElevenLabs `eleven_multilingual_v2` and the configured male voice use the official `/text-to-speech/{voice_id}/stream` HTTP endpoint. Provider chunks are forwarded over the CareLoop socket.
- **Playback boundary:** Expo Go supports the current recording/VAD workflow, but `expo-audio` does not provide raw PCM chunk callbacks or a progressive MP3 queue. Native Expo Go therefore buffers one assistant clip before playback. True continuous PCM/full-duplex/barge-in needs a compatible native audio layer and a development build.

## Dynamic AI conversation

- Opening greetings accept validated GPT-OSS wording and use the centralized CareLoop persona; deterministic wording is only a provider/safety fallback.
- The Python policy contains topic selection only. Reviewed fixed wording was moved to `patient_story_fallbacks.py` and is used only if GPT question generation fails or returns unsafe output.
- Follow-up prompts receive the selected topic, latest response, structured story, asked topics, and up to four recent persisted turns.
- Unsupported-evidence clarification wording is generated through GPT-OSS with the same persona; a short generic question is only a bounded fallback.
- The model cannot choose a different topic, grant record access, write arbitrary DB fields, or turn patient-reported information into clinician-approved facts.

## Reliability and performance instrumentation

- Socket events expose audio transport, Whisper transcription, combined conversation processing, ElevenLabs first-chunk, and total TTS timings using monotonic backend clocks.
- Frontend tracks end-of-speech and playback-startup timing without logging transcripts, raw audio, JWTs, or provider credentials.
- Duplicate/stale chunks, oversized audio, empty audio, provider errors, app backgrounding, call termination, and connection loss have bounded recoverable paths.
- No live provider or physical-device run was authorized in this task. Actual latency values and end-to-end device behavior remain **unmeasured**, not estimated.

## Files created or modified

- `backend/app/core/config.py`
- `backend/app/core/security.py`
- `backend/app/schemas/onboarding.py`
- `backend/app/schemas/patient_story.py`
- `backend/app/services/voice_session_tickets.py`
- `backend/app/services/patient_story_fallbacks.py`
- `backend/app/services/patient_story_service.py`
- `backend/app/services/patient_story_prompts.py`
- `backend/app/services/patient_story_policy.py`
- `backend/app/services/onboarding_manager.py`
- `backend/app/services/text_to_speech.py`
- `backend/app/api/patient_onboarding.py`
- `backend/.env.example`
- `backend/tests/test_patient_story.py`
- `backend/tests/test_onboarding_conversation.py`
- `backend/tests/test_ai_services.py`
- `src/services/api-client.ts`
- `src/services/onboarding-voice-socket.ts`
- `src/services/voice-audio-file.ts`
- `src/services/voice-audio-file.native.ts`
- `src/services/voice-audio-file.web.ts`
- `src/app/patient/onboarding/conversation.tsx`
- `scripts/check-hands-free-call.mjs`
- `README.md`

No database model or migration was added. No Neon test record was created or changed by the automated suite.

## Verification

- Backend full suite: **171 passed**, 0 failed, 262 dependency deprecation warnings.
- Evidence/story + onboarding targeted suite: 64 passed.
- TTS service tests: 13 passed.
- `npm run check:voice-call`: passed, including ticket and binary transport checks.
- `npx tsc --noEmit`: passed.
- `npx expo lint`: passed.
- Expo Web export: passed and temporary output removed.
- Real provider calls: not run.
- Physical Android/iOS device: not run.

## Final status

```text
CARELOOP — REAL-TIME AI VOICE AGENT

502 Evidence Error: FIXED
Authenticated WebSocket: IMPLEMENTED
Microphone Audio Streaming: IMPLEMENTED AS VAD-COMPLETED ENCODED CHUNKS; RAW PCM NOT AVAILABLE IN EXPO GO
Automatic VAD: IMPLEMENTED
Automatic Whisper Processing: IMPLEMENTED
Dynamic GPT-OSS Questions: IMPLEMENTED
ElevenLabs Streaming: IMPLEMENTED ON BACKEND TRANSPORT; MOBILE PLAYBACK BUFFERS A COMPLETE CLIP
Automatic Voice Turn-Taking: IMPLEMENTED
Barge-In: NOT IMPLEMENTED
Multi-Turn Conversation: IMPLEMENTED
Patient Review Integration: IMPLEMENTED
Latency Optimization: PARTIAL — INSTRUMENTED, NOT LIVE MEASURED
Automated Tests: PASSED
Real Device End-to-End Test: NOT TESTED
Real Neon Test Writes: NONE
```
