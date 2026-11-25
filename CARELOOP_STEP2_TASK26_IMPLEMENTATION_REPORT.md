# CareLoop — Step 2 / Task 2.6 Implementation Report

Date: 2026-11-05 (Africa/Cairo)

## Result

The patient onboarding screen now provides a one-tap, hands-free, half-duplex
voice call. After **Start Call**, CareLoop plays the opening/last response,
starts listening automatically, detects speech and end-of-turn silence, sends
the temporary recording to the existing Whisper route, sends the transcript to
the existing persistent Conversation Manager, plays the existing ElevenLabs
response, and returns to listening. The loop stops at review, pause, end, or a
blocking error.

This is intentionally not full-duplex realtime audio. Barge-in and simultaneous
patient/assistant speech are not supported.

## Root cause of the previous manual flow

Task 2.4 explicitly implemented push-to-talk and transcript approval per turn:

- recording started only inside a microphone button handler;
- stopping moved the UI to an editable transcript state;
- a separate Send button called the Conversation Manager;
- playback completion returned the screen to `ready`, not to microphone capture;
- no metering/VAD or call state machine existed.

The backend services were already reusable; the missing part was frontend
turn-taking orchestration.

## Files created

- `src/services/voice-call-state.ts` — typed call states, deterministic event
  transitions, configurable metering-based VAD, and latency types.
- `scripts/check-hands-free-call.mjs` — executable VAD/state-machine behavioral
  checks plus integration wiring checks.
- `CARELOOP_STEP2_TASK26_IMPLEMENTATION_REPORT.md` — this report.

## Files modified

- `src/app/patient/onboarding/conversation.tsx` — one-tap call loop, automatic
  listening/submission/playback, mute/end, background pause, status/error UI,
  transcript transparency, latency capture, fallback text, and review routing.
- `scripts/check-onboarding-voice.mjs` — delegates to the new call checks.
- `package.json` — adds `npm run check:voice-call`.
- `README.md` and `CARELOOP_NEW_WORKFLOW_IMPLEMENTATION.md` — usage/status.

No backend, model, database, migration, QR, review, or confirmation code was
changed for Task 2.6.

Post-implementation deployment note: the pre-existing Task 2.5 migration was
later applied to the configured Neon development database to resolve a missing
`patient_reported_visit_reports` table. Its revision identifier was shortened to
`0009_patient_reports` to fit the existing 32-character Alembic version column.
This was a schema deployment/fix, not a Task 2.6 clinical-data change.

## Audio and VAD choice

The project uses Expo SDK 58 and `expo-audio ~58.0.11`. Its recording options
support `isMeteringEnabled`, and recorder state exposes live dBFS `metering` on
Android, iOS, and Web. It is included in Expo Go. Therefore Task 2.6 uses the
existing Expo Audio stack rather than adding a native dependency.

Default policy:

- speech threshold: `-42 dBFS`;
- two consecutive speech samples required;
- minimum detected speech: `900 ms`;
- end-of-turn silence: `3200 ms` (increased after real UX feedback so natural
  pauses do not cut the patient off);
- silence/no-speech recycle: `30 s` without provider submission;
- maximum spoken turn: `55 s`;
- status sampling: `100 ms`.

The recorder begins before speech so leading words are retained. Silent turns
are discarded locally and restarted. A terminal VAD decision is one-shot, and
separate audio/message in-flight guards prevent duplicate submission.

The microphone is always stopped before assistant playback. Listening resumes
only after playback finishes, preventing the assistant voice from being sent to
Whisper. Android/iOS/Web use the same half-duplex policy.

## Call state machine

```text
idle → connecting → generating_speech → assistant_speaking
  → listening → patient_speaking → processing_audio
  → assistant_thinking → generating_speech → assistant_speaking → listening
```

Additional states are `paused`, `error`, and `ended`. Backgrounding the app
stops playback/recording and pauses the call. Unmuting resumes listening. Ending
the call cleans temporary audio and playback but preserves the backend draft.

## Existing service reuse

- STT: existing authenticated `/api/v1/patient/onboarding/transcribe`.
- Story processing: existing authenticated `/api/v1/patient/onboarding/message`.
- TTS: existing authenticated `/api/v1/patient/onboarding/speech`.
- Session resume: existing `/start`, session ownership, persisted turns, and
  idempotent `client_request_id` behavior.
- Review/confirmation: existing Task 2.5 screen and confirmation endpoint.

No provider credential is sent to the client and raw audio remains temporary.

## ElevenLabs streaming evaluation

The existing backend currently awaits the complete ElevenLabs MP3, and the
authenticated frontend downloads it to a protected temporary local file/Blob
before Expo Audio playback. The route name contains `stream`, but its response
is not progressive provider streaming.

Task 2.6 does not pretend this is streaming and does not replace it with an
untested implementation. True progressive playback needs a tested authenticated
streaming/proxy path compatible with Expo Audio on Android, iOS, and Web. The
current full-file path preserves bearer authorization, error mapping, retry
cache, and Expo Go compatibility.

## Latency

The client measures internally the last completed turn's:

- Whisper upload/transcription time;
- Conversation Manager/GPT-OSS processing time;
- TTS fetch/synthesis time;
- playback startup time internally;
- end-of-speech handoff time.

Latency remains measured internally without showing spoken/transcribed medical
text or timing clutter in the call UI. No live provider/device call was
authorized in Task 2.6, so no real latency numbers are claimed. The configured
end-of-turn delay is now 3.2 seconds.

## Post-QA conversation privacy and recovery adjustment

The call screen no longer renders the opening script, patient transcript,
assistant response bubbles, or previous spoken turns. The persistent backend
conversation remains unchanged and the final structured review remains
available before confirmation.

Transient Conversation Manager errors now receive exactly one automatic retry
using the same `client_request_id`. This preserves idempotency if the first
request committed but its network response was lost. If the bounded retry also
fails, the UI offers a retry of the same hidden turn. TTS failures similarly
retain the server-selected response reference and provide a voice retry instead
of reopening the microphone without the patient hearing the question.

## Error and interruption behavior

- Microphone denial: call does not start; text fallback remains available.
- Patient silence: local recording is discarded/restarted without Whisper.
- Whisper/GPT-OSS/network failure: state becomes error; transcript/text remains
  visible for recovery and the persisted draft is untouched.
- ElevenLabs failure/quota: assistant text stays visible; listening can continue
  or the user can use text/retry later.
- App background: capture/playback stop and call pauses.
- Mute: capture stops; unmute resumes automatic listening.
- End/Continue Later: playback and capture stop; persisted session remains.
- Ready for review: no further listening; final response plays, then the existing
  review screen opens. Confirmation is still explicit.

## Verification executed

| Check | Result |
| --- | --- |
| Hands-free/VAD script | 28 passed |
| TypeScript | Passed |
| Expo lint | Passed |
| Expo Doctor | 20/20 passed |
| Expo Web production export | Passed |
| Backend tests | 163 passed |
| Live provider call | Not executed |
| Physical Android/iOS call | Not executed |
| Real Neon writes | None |

The call script executes real deterministic VAD transitions for quiet lead-in,
consecutive speech, short pauses, silence end-of-turn, duplicate-terminal
protection, no-speech timeout, and a two-turn state loop. It also checks the
frontend wiring for automatic STT/message/TTS/listening, feedback separation,
duplicate guards, mute/end/background, fallback, review, and latency capture.

These automated checks do not prove real microphone calibration, acoustic echo
behavior, network latency, or provider quality on a physical device.

## Run and test

Backend:

```powershell
conda activate careloop-ai
cd A:\CareLoop\CareLoopAI\backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Frontend:

```powershell
cd A:\CareLoop\CareLoopAI
npx expo start
```

Automated checks:

```powershell
cd A:\CareLoop\CareLoopAI
npm run check:voice-call
npx tsc --noEmit
npx expo lint
```

On a phone: sign in as an activated patient, open Complete Your Profile, tap
**ابدأ المكالمة** once, allow microphone permission, wait for CareLoop to finish
speaking, and answer naturally. Use headphones for the first acoustic test.

## Known limitations

- Half-duplex only; no barge-in or simultaneous speech.
- Fixed dBFS threshold may require device/noise calibration after real QA.
- TTS is full-file buffered, not true progressive streaming.
- A backgrounded call pauses rather than recording in the background.
- A provider error may require text fallback or restarting the call; retries are
  deliberately not uncontrolled.
- Actual device/provider E2E remains unverified.

## Final status

```text
CARELOOP — TASK 2.6

One-Tap Start Call: IMPLEMENTED
Automatic Microphone Listening: IMPLEMENTED
Voice Activity Detection: IMPLEMENTED
Automatic End-of-Turn Detection: IMPLEMENTED
Automatic Whisper Transcription: IMPLEMENTED
Automatic GPT-OSS Processing: IMPLEMENTED
Automatic ElevenLabs Playback: IMPLEMENTED
Automatic Return to Listening: IMPLEMENTED
Multi-Turn Voice Conversation: IMPLEMENTED
Call End / Pause: IMPLEMENTED
Session Persistence: VERIFIED (existing isolated automated tests)
Final Review Integration: VERIFIED (build/static/API tests)
Frontend Tests: PASSED
Backend Tests: PASSED — 163
Actual Device Call Test: NOT TESTED
Real Neon Writes: NONE during Task 2.6 implementation; Task 2.5 schema migration applied later
```

No Expo development build is required for this implementation because it only
uses the already-installed Expo Audio module included in Expo Go. A development
build would become necessary if a future phase adds a non-Expo native streaming
audio/VAD module.
