# CareLoop — Step 2 / Task 2.4 Implementation Report

## Result

Task 2.4 implements the application and backend code for a turn-based
voice-to-voice patient onboarding flow. It reuses Task 2.1 Whisper and
ElevenLabs services, Task 2.2 story processing, and Task 2.3 persistent
conversation sessions. No final patient confirmation was added.

## Files created or modified

### Backend

- `backend/app/services/audio_validation.py` — shared audio format/signature validation.
- `backend/app/api/doctor.py` — reuses shared validation without changing doctor STT behavior.
- `backend/app/api/patient_onboarding.py` — authenticated patient transcription and speech delivery.
- `backend/app/schemas/onboarding.py` — transcription and speech request schemas.
- `backend/app/services/onboarding_manager.py` — prevents further story turns after review readiness.
- `backend/tests/test_onboarding_conversation.py` — patient STT/TTS authorization, caching, persistence, and failure tests.

### Expo application

- `package.json` / `package-lock.json` — SDK-compatible `expo-audio ~58.0.11`
  and `expo-file-system ~58.0.13`.
- `app.json` — microphone permission and no background recording/playback.
- `src/services/api-client.ts` — onboarding status/session/message, multipart STT, and protected speech URL.
- `src/services/protected-audio.native.ts` / `.web.ts` — explicit authenticated
  MP3 fetch followed by local cache/Blob playback and cleanup.
- `src/services/onboarding-prompt-session.ts` — per-login Continue Later prompt state.
- `src/services/temporary-audio.native.ts` / `.web.ts` — delete native cache
  recordings and revoke Web Blob URLs after upload, cancellation, or unmount.
- `src/state/demo-context.tsx` — resets the onboarding prompt after patient login/activation.
- `src/app/patient/_layout.tsx` — registers onboarding routes.
- `src/app/patient/(tabs)/index.tsx` — patient-only incomplete-onboarding entry check.
- `src/app/patient/onboarding/_layout.tsx` — onboarding stack.
- `src/app/patient/onboarding/welcome.tsx` — Complete Your Profile entry.
- `src/app/patient/onboarding/conversation.tsx` — push-to-talk, transcript review, multi-turn messages, playback, and text fallback.
- `src/app/patient/onboarding/review.tsx` — read-only unverified review transition.
- `scripts/check-onboarding-voice.mjs` — static frontend integration smoke check.

No doctor/receptionist onboarding route was added. QR activation and patient
prescription access remain available.

## Routes and flow

```text
/patient
  -> /patient/onboarding/welcome
  -> /patient/onboarding/conversation
  -> /patient/onboarding/review
```

The patient dashboard checks the authenticated onboarding status. Completed
patients remain on the dashboard. Incomplete patients see the welcome screen.
Continue Later dismisses the prompt for the current login session and returns
to the normal patient dashboard; the welcome screen also links directly to
prescriptions.

The conversation screen displays the persisted opening and previous turns. It
prevents recording while assistant audio is playing, requests microphone
permission, records for at most 60 seconds into Expo's temporary cache, uploads
the recording, allows transcript correction, then sends only confirmed text to
the Task 2.3 endpoint. The temporary recording is explicitly cleaned up after
upload or cancellation; a stop lock prevents duplicate uploads when the
60-second timer and user action coincide. The frontend never calls Groq or
ElevenLabs directly.

## Authenticated APIs

Existing Task 2.3 APIs:

- `GET /api/v1/patient/onboarding/status`
- `POST /api/v1/patient/onboarding/start`
- `POST /api/v1/patient/onboarding/message`
- `GET /api/v1/patient/onboarding/session`
- `GET /api/v1/patient/onboarding/summary`

Task 2.4 APIs:

- `POST /api/v1/patient/onboarding/transcribe` — multipart `session_id`, explicit
  `consent_confirmed`, and audio file. It validates ownership, active state,
  size, MIME/extension, and file signature, then reuses `SpeechToTextService`.
- `GET|POST /api/v1/patient/onboarding/speech` — reads only the server-stored
  opening or assistant turn text, reuses `ElevenLabsTextToSpeechService`, and
  returns private `audio/mpeg` with `Cache-Control: no-store, private`.

Expo playback explicitly fetches the GET endpoint with the JWT, then gives
Expo Audio a temporary local cache URI on native or Blob URL on Web. No public
media URL or provider credential is created. Patient-specific audio is not
persisted. A bounded 120-second process-memory retry cache
prevents ordinary repeated requests from consuming another TTS call; the
underlying TTS service remains `cacheable=false`.

## UI states and recovery

Arabic status labels cover: preparing, ready, listening, transcribing,
reviewing transcript, thinking, generating voice, and speaking. The UI includes:

- large accessible microphone start/stop control;
- recording duration and cancellation;
- assistant/patient history bubbles;
- editable transcript before processing;
- always-available text fallback;
- microphone-denied, STT, network, GPT-OSS, TTS, and playback errors;
- urgent safety warning without diagnosis;
- Continue Later;
- ready-for-review transition without final confirmation.

TTS failure occurs after the Task 2.3 text turn has committed, so the assistant
text and persistent draft remain visible. Retrying speech uses the same stored
assistant response rather than accepting arbitrary patient-supplied TTS text.

## Expo compatibility

The repository uses Expo SDK 58.0.23. The implementation follows the matching
Expo Audio API: `useAudioRecorder`, `RecordingPresets.HIGH_QUALITY`,
`requestRecordingPermissionsAsync`, `setAudioModeAsync`, `useAudioPlayer`, and
authenticated fetch and local playback. `expo-audio` is included in Expo Go.

Web recording is supported by Expo Audio/MediaRecorder, but browsers require a
secure context for microphone access (HTTPS, or localhost during development),
and browser encoding behavior varies. The UI always retains the text path.

## Verification

- Provider integrations were mocked in automated tests; no Groq or ElevenLabs
  credits were consumed.
- Patient onboarding/STT/TTS targeted backend tests passed.
- Targeted onboarding/STT/TTS backend checks: **32 passed**, 0 failed.
- Full backend suite after the voice error fixes: **159 passed**, 0 failed
  (239 dependency deprecation warnings).
- TypeScript passed.
- Expo lint passed.
- Expo Doctor passed 20/20.
- Frontend static voice integration checks passed 16/16.
- Expo Web production export passed and the temporary output was removed.
- No physical Android or iOS device test was run.
- No real provider voice-to-voice test was run.
- No migration or onboarding write was performed on Neon.

## How to open the experience

After applying migration 0008 only to an approved environment:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.dev_server --host 0.0.0.0 --port 8000
```

In another terminal:

```powershell
cd A:\CareLoop\CareLoopAI
npx expo start -c
```

Log in with an activated synthetic patient that owns a visit. The patient home
route checks onboarding status and opens Complete Your Profile. Choose Next for
voice/text conversation, or Continue Later to retain dashboard/prescription access.

## Remaining unverified work

- Migration 0008 is still not applied to Neon by design, so this flow cannot run
  against that database until an approved migration rollout occurs.
- Android/iOS microphone, file upload, authenticated MP3 playback, interruptions,
  and device audio routing need physical-device QA.
- A live synthetic Whisper -> GPT-OSS -> ElevenLabs multi-turn test was not run.
- Web microphone testing needs HTTPS/localhost and a supported browser.
- Task 2.5 must implement explicit patient confirmation and completion.

## Final status

```text
STEP 2 — TASK 2.4

First-Login Entry: IMPLEMENTED
Voice Onboarding UI: IMPLEMENTED
Patient Microphone Recording: IMPLEMENTED
Existing Whisper Integration: IMPLEMENTED
GPT-OSS Conversation Integration: IMPLEMENTED
ElevenLabs Audio Playback: IMPLEMENTED
Multi-turn Voice Conversation: IMPLEMENTED
Text Fallback: IMPLEMENTED
Frontend Tests: PASSED
Backend Tests: PASSED
Live End-to-End Voice Test: NOT TESTED
Real Neon Writes: NONE
```

