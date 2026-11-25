# Doctor answers and voice reliability — 2026-11-12

## Causes confirmed in the implementation

- The doctor report tool read confirmed patient reports but omitted existing
  doctor-approved clinical visit notes. Semantic results also discarded the
  approved-visit source type. This could produce a false “no information” answer.
- Literal keyword misses were treated as absent history even when the selected
  patient had relevant authorized records. Arabic name spelling and word order
  could unnecessarily lose the selected patient context.
- Tool declarations required optional arguments unnecessarily. Rejected calls,
  verbose duplicated instructions, SDK retries, and a 3.2-second silence window
  for short doctor questions increased latency.
- Voice permission failures could escape initialization; blocked playback had
  no separate replay action. Safari MP4 recordings were mislabeled in several
  Web upload paths.
- STT had no Egyptian dialect hint or acoustic quality checks. A poor recording
  could therefore reach extraction rather than asking the patient to repeat it.

## Changes

- `backend/app/services/doctor_agent_service.py`: combine confirmed reports with
  approved notes, preserve semantic approved sources, read scoped context after
  literal search misses, normalize Arabic name tokens, avoid repeated patient
  choices, and fetch recent visits with database ordering/limits. If only an
  intake complaint exists it is explicitly labeled unverified visit metadata.
  No diagnosis is inferred. Model-directed tool selection remains in use.
- Read tools allow omitted optional arguments; server-side Pydantic validation,
  doctor–patient authorization, source validation, and terminal answer schemas
  remain enforced. Compact prompts and schemas reduce repeated model input.
- The agent disables hidden SDK retries and has a configurable overall budget
  (`DOCTOR_AGENT_DEADLINE_SECONDS`, default 25). Timing logs contain only stage
  durations/counts, never names, transcripts, credentials or answer text.
- `backend/app/core/config.py`, `backend/.env.example`: document that budget.
  No local secret values were changed.
- `backend/app/api/doctor_assistant_voice.py`: retain the last reply in socket
  memory for an explicit audio replay, preserve recoverable errors, and measure
  STT/agent/TTS separately. Replay never reruns the agent or transcription.
- `src/components/doctor-voice-call.tsx` and
  `src/services/doctor-assistant-voice-socket.ts`: catch microphone initialization
  errors, offer replay, detect playback that has not started, and clear the old
  reply on an explicit patient-context change. Local replay reuses the existing
  audio; if synthesis failed, the explicit replay requests TTS again.
- `src/services/voice-call-state.ts`: doctor silence window 1.2 seconds, minimum
  speech 400 ms; patient storytelling retains the existing 3.2-second pause.
- `src/services/voice-recording-options.ts`: shared mono recording options,
  native voice communication source, supported Web MIME selection. Reused by
  doctor voice, chat recording, and patient onboarding conversation.
- `src/services/audio-file-type.ts`, `voice-audio-file.web.ts`,
  `voice-audio-file.ts`, `api-client.ts`: label actual MP4/M4A, WebM, MP3 and other
  supported containers correctly across socket and HTTP uploads.
- `src/components/assistant-hero.tsx` and
  `src/app/patient/onboarding/conversation.tsx`: reuse recording options; chat
  microphone initialization now reports a recoverable permission/setup error.
- `src/components/doctor-voice-call.tsx`: recorder polling can suppress updates
  when the meter level stays constant. The detector now reruns as recording
  duration advances. Playback completion uses a persistent Expo status listener,
  so a one-event `didJustFinish` signal cannot have its resume timer cancelled by
  the next render. Recording starts and call teardown are guarded.
- `src/services/doctor-assistant-voice-socket.ts`: local audio assembly/playback
  failure no longer gets misreported as a dead WebSocket. The same socket can
  continue, closed sessions ignore queued frames, and playback errors remain
  recoverable in the UI.
- `backend/app/services/doctor_agent_service.py`: an invalid citation in the
  model's terminal answer gets one strict final-only repair from already
  authorized tool results; the repaired answer is validated again and unknown
  citations still fail closed.
- `backend/app/services/speech_to_text.py`: retain Whisper Large V3 Turbo,
  Arabic language and temperature zero. Add a neutral Egyptian-Arabic style hint
  and verbose segment metadata. Reject only recordings whose available segments
  all show strong acoustic unreliability. This is a conservative heuristic, not
  a validated speech or clinical classifier. No medical spelling reconstruction,
  invented medication names, model replacement or automatic transcript rewriting.
- Tests: `backend/tests/test_doctor_agent_tool_calling.py`,
  `backend/tests/test_speech.py`, `scripts/check-voice-reliability.mjs`.
- Opt-in diagnostics: `backend/scripts/benchmark_voice_agent.py`.

No migration, patient/visit/report edit, UI redesign or provider/model switch was
performed. Live agent diagnostics read existing authorized development records.

## Verification actually executed

### Real providers, not mocks

| Case | Actual result |
| --- | --- |
| “مين آخر مريض جالي؟” | Non-abstaining answer, one authorized source, no patient choices; 2304 ms agent total, three provider calls. |
| “كان بيعاني من إيه؟”, selected patient | Non-abstaining answer, one authorized source, no repeated patient list; 2435 ms agent total, two provider calls after prompt compaction. |
| One synthetic Egyptian sentence, ElevenLabs → Whisper | TTS 972 ms; STT 953 ms; normalized character error rate 0.039, word error rate 0.111. |
| A second agent request during the initial diagnostic burst | Real Groq rate limit (429); stopped without an automatic retry. The selected-patient check above succeeded in a later separate invocation. |
| Live doctor text API, 3 consecutive questions | All HTTP 200: linked-patient list (7 choices), latest visit (one source), selected patient's symptoms (one source). No repeated list. Agent turn times 1.6 s, 2.0 s and 2.8 s. |
| All doctor data tools | Live authorized checks passed: patient list (7), visits (10), reports (3), follow-ups (2), comparison (3), structured search (3), document metadata (1), semantic RAG (3). Counts only; no medical content printed. |
| Same-socket doctor voice | Greeting, then two synthetic spoken questions in one connection. Both completed Whisper transcription, agent response and non-empty ElevenLabs audio; backend turn times 2.86 s and 2.88 s, with no disconnect. |

Agent timings exclude end-of-speech detection, transcription, synthesis and
device playback. The speech measurement uses generated speech and one sentence;
it is not evidence of accuracy for real patient microphones or clinical cases.

### Automated/build checks

- Full sequential backend suite in Conda `careloop-ai`: **241 passed**, one
  Starlette/AnyIO deprecation warning.
- Backend tests cover approved notes without patient reports, scoped keyword
  fallback, intake provenance, authorization, bounded deadline, WebSocket
  provider-error recovery and reply replay, acoustic rejection, and short denial.
- TypeScript and Expo lint: passed after the final MIME helper changes.
- `node scripts/check-voice-reliability.mjs`: passed executable doctor/patient
  pause and Web recording MIME checks.
- `node scripts/check-hands-free-call.mjs`: passed existing checks.
- `node scripts/check-doctor-voice-loop.mjs`: the actual component lifecycle with
  mocked Expo ports passed two turns under constant meter silence and a transient
  playback-end event.
- `node scripts/check-doctor-voice-socket.mjs`: playback failure recovered on
  the same WebSocket and closed sessions ignored queued audio.
- `node scripts/check-onboarding-review.mjs`,
  `node scripts/check-token-storage.mjs`, and
  `node scripts/check-chatbot-ui.mjs`: passed.
- TypeScript and Expo lint: passed after the final voice playback cleanup.
- Expo Web export: passed after the final voice playback cleanup. Temporary
  export output was removed after verification.

Backend automated tests mock providers and use SQLite. Never run two backend
pytest processes simultaneously: their fixtures share a local test database.

## Commands

Backend (first PowerShell terminal):

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.dev_server
```

Frontend (second terminal):

```powershell
cd A:\CareLoop\CareLoopAI
npx expo start --clear
```

Normal checks, without provider usage:

```powershell
cd A:\CareLoop\CareLoopAI\backend
python -m pytest -q
cd ..
npx tsc --noEmit
npx expo lint
node scripts/check-voice-reliability.mjs
node scripts/check-doctor-voice-loop.mjs
node scripts/check-doctor-voice-socket.mjs
node scripts/check-hands-free-call.mjs
npx expo export --platform web --output-dir .expo-voice-check
```

Optional explicit live diagnostic (consumes provider usage; never in pytest):

```powershell
cd A:\CareLoop\CareLoopAI\backend
python scripts/benchmark_voice_agent.py --live --case selected_patient_symptoms
python scripts/verify_doctor_multiturn.py --live-text --live-semantic
python scripts/verify_doctor_multiturn.py --live-voice --pause-seconds 15
```

`--synthetic-speech` additionally permits one ElevenLabs synthesis and one
Whisper transcription of the script's fixed synthetic sentence. The script
requires the existing development configuration and active authorized accounts.
It prints counts, timings, categories and error rates only.

## Remaining device/provider verification

Test microphone permission, turn pauses, speech recognition, playback and replay
on the actual phone/browser. Browser microphone access requires a secure context
(HTTPS or localhost); LAN HTTP Web previews may be denied by the browser.
No physical-device conversation was run in this change. A short recording that
still transcribes poorly is needed to diagnose that specific acoustic error.
Provider quotas/network outages can still cause recoverable failures. These
changes cannot guarantee a fixed response time or eliminate external rate limits.
Servers were previously stopped at the user's request; diagnostics do not start
persistent servers. Restart with the commands above to load the changes.
