# CareLoop — Patient Voice Onboarding Fix Report

## Root cause

### Speech 401

The JWT and patient role were valid: the same session successfully called
`/start` and `/transcribe`. The failing request was issued by the native audio
loader. Although an `Authorization` header was attached to the remote
`AudioSource`, the real device request reached FastAPI without a usable bearer
token and was rejected by `require_patient`.

Playback now performs an explicit authenticated fetch first. Android/iOS write
the validated MP3 response to a temporary Expo cache file; Web creates a Blob
URL. Expo Audio receives only that local URI. Files and Blob URLs are removed
after playback, replacement, or unmount. The protected backend endpoint remains
authenticated and no token is placed in the URL.

### Message 503

The 503 was produced inside the story-processing branch, after authentication,
session ownership, and transcription had succeeded. The extraction schema sent
to Groq contained Pydantic validation metadata outside the documented strict
Structured Outputs subset, including `const`, length, and item-count keywords.
The old exception handling then collapsed provider rejection, invalid JSON,
unsupported evidence, and validation failures into the same generic 503, so the
historical provider status/body cannot be recovered from the supplied log.

The provider-facing schema is now normalized to the supported subset: singleton
`const` values become enums and unsupported validation constraints are removed.
The complete Pydantic v2 models still validate the returned JSON locally, so
medical validation was not weakened. Errors are now safely classified as rate
limit (429), invalid provider output (502), unavailable/not configured (503),
or timeout (504), without logging transcripts, keys, or provider bodies.

Story extraction now has an independent 3000-token completion budget and uses
GPT-OSS `reasoning_effort=low`; the previous shared 900-token budget could end a
large extraction response before its required JSON was complete. The configured
provider and `openai/gpt-oss-120b` model remain unchanged.

### Duplicate transcription

The two log entries alone do not prove the same recording was submitted twice.
The UI now has an imperative `stopInFlight` guard, in addition to visual state,
so a timer/manual-stop race or double tap cannot upload one recording twice.
Message submission has a separate `messageInFlight` guard. Two deliberately
recorded turns still produce two transcription requests as intended.

## Files changed

- `src/services/protected-audio.native.ts` — authenticated Expo fetch, MP3
  validation, temporary native cache, and cleanup.
- `src/services/protected-audio.web.ts` — authenticated Web fetch, Blob URL, and
  cleanup.
- `src/services/protected-audio.ts` — TypeScript/Web fallback contract.
- `src/services/api-client.ts` — secure speech URL builder and onboarding-specific
  error messages.
- `src/app/patient/onboarding/conversation.tsx` — local authenticated playback,
  expired-token handling, cleanup, and duplicate request guards.
- `backend/app/services/patient_story_service.py` — Groq-compatible strict schema
  normalization while retaining full Pydantic validation.
- `backend/app/services/onboarding_manager.py` — sanitized failure classification
  and logging.
- `backend/app/api/patient_onboarding.py` — bounded HTTP mapping for processing
  failure categories.
- `backend/tests/test_patient_story.py` — provider-schema regression coverage.
- `backend/tests/test_onboarding_conversation.py` — missing JWT, ownership,
  delivery, provider, invalid-output, and persistence regression coverage.
- `scripts/check-onboarding-voice.mjs` — authenticated fetch and duplicate-guard
  checks.

## Verification

- TypeScript: passed.
- Expo lint: passed.
- Frontend voice integration checks: 16/16 passed.
- Patient story/onboarding/AI targeted tests: 70 passed.
- Final onboarding endpoint tests: 15 passed.
- Full backend suite: 159 passed, 0 failed.
- Expo Web production export: passed; temporary export removed.
- Live Groq/Whisper/ElevenLabs request: not run. Automated tests used mocked
  providers and consumed no provider credits.
- Physical Android/iOS playback: not rerun by the coding environment.

## Expected behavior

The patient sees the persisted opening message while its protected MP3 is
fetched with the JWT and played from a local URI. After recording, only one STT
request is allowed for that stop action. The editable transcript is sent once,
GPT-OSS extraction is validated, the next Egyptian Arabic question is persisted,
and its protected ElevenLabs audio is fetched and played. If TTS fails, the text
turn remains visible. If the token expires, the patient receives an explicit
login message instead of a misleading credential or transcription error.
An unfinished resumed session with no saved turns replays its opening, and a
visible replay control is available. Existing `Internal medicine` context is
localized to `باطنة` for patient display/TTS, while the stored clinical value is
left unchanged. `CareLoop` is rendered as `كير لوب` only for speech synthesis.

## Final status

```text
Patient Session Start: WORKING
Speech Authentication: FIXED
Whisper Transcription: WORKING
GPT-OSS Storytelling: FIXED IN CODE; LIVE PROVIDER NOT RETESTED
Conversation Manager: WORKING
ElevenLabs Playback: READY; PHYSICAL DEVICE NOT RETESTED
Multi-turn Voice-to-Voice: READY; LIVE END-TO-END NOT TESTED
Automated Tests: PASSED
Live End-to-End Test: NOT TESTED
```
