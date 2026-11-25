# Assistant and patient follow-up integration review — 2026-11-12

## Actual failure and fixes

The running server logged Groq HTTP 400: a generated call to an unregistered
`json` tool. The earlier SDK/schema fixes alone did not resolve this final-answer
protocol error. The shared doctor text/voice agent now registers a strictly
validated terminal answer tool and its `json` alias. Terminal arguments still go
through source authorization and medical-directive validation. One bounded tool
repair is allowed; a final formatting recovery uses a separate strict JSON call
with serialized authorized results, no tool declarations or role=tool messages.
Unknown tools are never executed and failed provider generations are not trusted.

Additional problems found and repaired:

- The patient extraction adapter also passed `reasoning_effort` directly to the
  older SDK, causing local TypeError and fallback extraction. It now uses
  `extra_body`, tested with the real installed SDK through MockTransport.
- Explicitly naming another linked patient was overridden by the previous
  selected patient. Explicit names now resolve first; link checks still apply.
- Follow-up drafts prefilled current progress/adherence/test answers from the
  previous report. Historical background remains, while current follow-up fields
  start unknown. Resumed legacy drafts clear inherited values only if they lack
  evidence from the current conversation.
- Follow-ups now use the latest completed report for the same patient/visit.
- Review navigation now passes the exact session ID in both directions.
- Review displays follow-up fields and any initial fields newly mentioned during
  this call. Unedited evidence and unnamed-but-mentioned medication facts survive
  confirmation. Historical doctor information is preserved.
- Home follow-up controls, countdown, and Timeline refresh on screen focus.
- The combined development worker previously processed only visit jobs. It now
  drains both visit and confirmed-patient-report queues each cycle.
- Doctor voice errors previously left the microphone loop stalled with only a
  generic message. A retry action, audio-mode switching, cleanup, heartbeat, and
  patient-context synchronization were added.
- Conversation history is bounded to the API's 8 turns / 1000 characters per
  turn. Error bubbles are excluded from model context.
- Multiple follow-up reports for one visit no longer overwrite each other in
  source cards. Empty unknown fact templates are omitted from doctor tool output
  to reduce token load. Visit-date metadata is labeled `visit_metadata`, not a
  doctor-approved clinical record.
- Provider logs contain status/categories only, not provider error bodies or
  SQL exception traces that can contain clinical data.

## Verification actually performed

- Full suite in the actual `careloop-ai` Conda environment: **232 passed**, one
  Starlette/AnyIO deprecation warning. Tests use isolated SQLite and mocked
  providers. The repository `.venv` suite also passed 230 tests before the final
  additions, and focused compatibility tests passed against that older SDK.

- Isolated SQLite automated workflow: start/resume follow-up → process message →
  fetch the exact review session → confirm twice idempotently → completed
  opportunity → Timeline → doctor's confirmed follow-up tool. Initial report
  remains unchanged. Providers are mocked in these automated tests.
- Mocked doctor WebSocket: first provider turn fails, socket responds to ping,
  second turn succeeds and returns audio. No live microphone is involved.
- All seven registered read tools were invoked against existing authorized
  development records. Observed counts: patients 7, visits 10, patient reports 3,
  follow-up reports 2, comparison reports 3, documents 1. The literal structured
  search for `أعراض` returned zero matches; empty results are not a provider error.
- Real semantic search tool: 3 authorized records returned; patient isolation
  checked against the selected patient's actual visit IDs.
- Real doctor GPT-OSS request: report retrieval returned 3 reports, then the model
  invoked the registered `json` terminal tool. Answer was non-abstaining with an
  authorized source. Earlier missing-follow-up requests correctly abstained.
- Final public doctor Answer HTTP request after the last backend restart:
  **200**, answer present, **abstained=false**, **3 distinct report sources**, and
  the returned patient scope matched the authenticated doctor's selected patient.
- Real patient answer endpoint returned HTTP 200 with one source. A later burst
  also encountered provider HTTP 429; rate limits remain an external constraint,
  not a guarantee that all future requests succeed.
- One real synthetic doctor voice test: ElevenLabs synthetic question → ticket-
  authenticated WebSocket → real Whisper transcription → shared doctor agent →
  real ElevenLabs response, 207351 audio bytes. No clinical records were changed
  by this test. This verifies transport/providers, not physical-device playback.
- Real synthetic patient extraction: valid schema, symptoms and duration reported,
  zero evidence contradictions. No database write.
- TypeScript, Expo lint, Web export and existing frontend smoke checks passed.
  `check-onboarding-review.mjs` additionally exercises review field selection,
  status handling, preservation of unnamed medication facts, and history bounds.

## Runtime and test commands

Backend (PowerShell, separate terminal):

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.dev_server
```

Frontend:

```powershell
cd A:\CareLoop\CareLoopAI
npx expo start --clear
```

Automated checks (no live provider calls):

```powershell
cd A:\CareLoop\CareLoopAI\backend
python -m pytest -q
cd ..
npx tsc --noEmit
npx expo lint
node scripts/check-onboarding-review.mjs
node scripts/check-hands-free-call.mjs
node scripts/check-token-storage.mjs
node scripts/check-chatbot-ui.mjs
```

Explicit live diagnostics (consume provider usage; never run in normal tests):

```powershell
cd A:\CareLoop\CareLoopAI\backend
python scripts/verify_assistant_integration.py
python scripts/verify_assistant_integration.py --live
python scripts/verify_assistant_integration.py --live-voice
```

The live script requires `CARELOOP_ENVIRONMENT=development`, existing accounts,
and configured providers. It prints counts/status only. It does not create or
edit patient, visit, or confirmed-report records. The running worker can write
derived embeddings and indexing-job state as intended.

Open the app at http://192.168.100.9:8081 and API health at
http://192.168.100.9:8000/health. Backend is launched with the `careloop-ai` Conda
Python, not the repository's older `.venv` interpreter.
Final running processes: backend PID 15136, Expo PID 2000. Final loopback checks
returned API=200, database=200, frontend=200. These PIDs are session-specific.

## Limits of the evidence

No full live patient onboarding/follow-up confirmation was performed on Neon:
that would create a new medical report. That mutation workflow was tested against
isolated SQLite with synthetic data. Physical-device microphone, permissions,
speaker routing, and real-time conversation usability still need a user/device
test. Provider quotas and network outages can still return recoverable errors.
No migration or original clinical-record rewrite was performed.

## Files changed in this review

- `backend/app/services/doctor_agent_service.py`: terminal tool protocol,
  bounded recovery, explicit-name switching, compact evidence, distinct report
  sources, administrative metadata provenance, safe logs.
- `backend/app/services/rag_answer_provider.py`: shared SDK keyword compatibility.
- `backend/app/services/rag_answer_service.py`, `backend/app/schemas/rag.py`:
  preserve report sources and distinguish visit metadata.
- `backend/app/api/doctor_assistant_voice.py`: processing/context events, bounded
  history, recoverable provider error categories.
- `backend/app/services/onboarding_manager.py`: fresh current follow-up facts and
  repair of inherited, unsupported legacy values.
- `backend/app/services/patient_longitudinal_service.py`: latest completed parent.
- `backend/app/cli/dev_server.py`: process both indexing queues.
- `backend/scripts/verify_assistant_integration.py`: opt-in live diagnostics.
- `backend/tests/test_doctor_agent_tool_calling.py`, `test_step3_longitudinal.py`,
  `test_dev_server.py`, `test_ai_services.py`: protocol, SDK, voice recovery,
  tool authorization, report confirmation, timeline and worker checks.
- `src/services/doctor-assistant-voice-socket.ts`,
  `src/components/doctor-voice-call.tsx`: voice lifecycle/retry/heartbeat/context.
- `src/services/assistant-service.ts`, `src/services/api-client.ts`,
  `src/components/assistant-hero.tsx`: bounded conversation context.
- `src/services/onboarding-review.ts`,
  `src/app/patient/onboarding/review.tsx`, `conversation.tsx`, `welcome.tsx`:
  exact-session review and correct follow-up fields.
- `src/components/patient-follow-up-card.tsx`, `follow-up-test-mode.tsx`,
  `src/app/patient/(tabs)/timeline.tsx`: refresh on return/navigation.
- `src/app/doctor/(tabs)/index.tsx`: metadata source label.
- `scripts/check-onboarding-review.mjs`: executable pure frontend behavior checks.
- This report, `README.md` and `CARELOOP_PROJECT_HANDOFF.md`: verified runbook.
