# CareLoop — Step 2 / Task 2.1 implementation report

Status: implemented and covered by mocked automated tests. No live ElevenLabs request was made because `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` are not configured in the local backend environment. No provider credits were consumed.

## A. Existing services found and reused

### Existing Whisper STT

- File: `backend/app/services/speech_to_text.py`
- Provider: Groq.
- Model: `whisper-large-v3-turbo` through `GROQ_STT_MODEL`.
- Existing synchronous transcription, provider error mapping and doctor transcription endpoints remain unchanged.
- Added only `transcribe_audio(...)`, a thin async adapter that delegates to the existing `transcribe(...)` implementation and returns its text.

### Existing GPT-OSS

- File: `backend/app/services/rag_answer_provider.py`
- Provider: Groq through the existing `AsyncGroq` client.
- Model: `openai/gpt-oss-120b` through `RAG_ANSWER_MODEL`.
- Existing strict structured RAG answer generation remains unchanged.
- Added `generate_text(...)` to the same provider so later services can reuse the configured GPT-OSS model for plain text or an explicitly supplied JSON schema. No onboarding prompt or medical extraction was added.

## B. ElevenLabs implementation

New service: `backend/app/services/text_to_speech.py`

- Calls `POST /v1/text-to-speech/{voice_id}` with the backend-only `xi-api-key` header.
- Uses configurable custom voice, model and output format.
- Defaults to `eleven_multilingual_v2` and `mp3_44100_128` (`audio/mpeg`), suitable for React Native playback.
- Validates blank/oversized input and applies a configurable timeout.
- Separately handles missing configuration, timeout, invalid credentials, unavailable voice, insufficient credits/quota, rate/concurrency limits and provider failure.
- Does not log text, keys, voice IDs or provider response bodies.
- Does not persist generated audio.
- Potentially sensitive text is never cached by default. A bounded process-memory cache is available only when a future caller explicitly sets `cacheable=True` for a reviewed, non-sensitive reusable phrase.

The implementation follows the official ElevenLabs synchronous speech endpoint and default MP3 contract. ElevenLabs documents `xi-api-key`, the custom `voice_id` path, `model_id`, and `mp3_44100_128`; it also documents `insufficient_credits` and 429 rate/concurrency errors.

## C. Protected diagnostic endpoint

New router: `backend/app/api/ai_services.py`

```http
POST /api/v1/ai/tts/test
Authorization: Bearer <doctor JWT>
Content-Type: application/json

{"text":"إزيك يا محمد، عامل إيه النهارده؟"}
```

Controls:

- Doctor JWT required.
- Available only when `CARELOOP_ENVIRONMENT` is `development`, `synthetic-staging`, or `test`; production receives 404.
- Maximum request text is 500 characters.
- Process-local limit of 5 requests per doctor per minute.
- Returns `audio/mpeg`, `Cache-Control: no-store, private` and an inline MP3 filename.
- Does not expose the API key or voice ID.
- Arbitrary endpoint input is never cached.
- TTS failure does not affect any text-generation or application route.

## D. Files changed

- `backend/app/core/config.py` — ElevenLabs settings.
- `backend/.env.example` — safe variable names/defaults only.
- `backend/app/services/text_to_speech.py` — reusable ElevenLabs service.
- `backend/app/api/ai_services.py` — protected development diagnostic endpoint.
- `backend/app/main.py` — registers the diagnostic router.
- `backend/app/services/speech_to_text.py` — async adapter around existing Whisper.
- `backend/app/services/rag_answer_provider.py` — reusable plain/structured GPT-OSS text method.
- `backend/scripts/task21_provider_smoke.py` — explicit optional live checks that never touch the database.
- `backend/tests/test_ai_services.py` — mocked provider, security, cache and adapter tests.
- `CARELOOP_PROJECT_HANDOFF.md` — current handoff status.

No Alembic revision, database table or frontend screen was added.

## E. Environment variables

Configure only in `backend/.env`:

```env
ELEVENLABS_API_KEY=
ELEVENLABS_VOICE_ID=
ELEVENLABS_MODEL_ID=eleven_multilingual_v2
ELEVENLABS_BASE_URL=https://api.elevenlabs.io/v1
ELEVENLABS_OUTPUT_FORMAT=mp3_44100_128
ELEVENLABS_TIMEOUT_SECONDS=30
ELEVENLABS_MAX_TEXT_CHARS=1000
```

Keep the existing values for:

```env
GROQ_API_KEY=
GROQ_STT_MODEL=whisper-large-v3-turbo
RAG_ANSWER_PROVIDER=groq
RAG_ANSWER_MODEL=openai/gpt-oss-120b
```

Never put these keys in `.env.local`, Expo public variables or frontend code.

## F. Run and test

Start the backend:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python -m app.cli.dev_server --host 0.0.0.0 --port 8000
```

Obtain a doctor token and save synthetic TTS audio without printing the token:

```powershell
$loginBody = @{ identifier = "YOUR_DOCTOR_EMAIL"; password = "YOUR_PASSWORD" } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/auth/login" -ContentType "application/json" -Body $loginBody
$headers = @{ Authorization = "Bearer $($login.access_token)" }
$ttsBody = @{ text = "إزيك يا محمد، عامل إيه النهارده؟" } | ConvertTo-Json
Invoke-WebRequest -Method Post -Uri "http://127.0.0.1:8000/api/v1/ai/tts/test" -Headers $headers -ContentType "application/json" -Body $ttsBody -OutFile ".\careloop-tts-test.mp3"
Start-Process ".\careloop-tts-test.mp3"
```

Optional explicit provider smoke checks use fixed synthetic prompts and do not touch Neon. They may consume provider quota:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai

# ElevenLabs
python -m scripts.task21_provider_smoke --tts-output .\careloop-tts-test.mp3

# Existing GPT-OSS
python -m scripts.task21_provider_smoke --llm

# Existing Whisper; supply only a synthetic Arabic recording
python -m scripts.task21_provider_smoke --stt-file .\synthetic-arabic.mp3
```

Automated tests never make these calls:

```powershell
python -m pytest -q
```

## G. Verification status

- Full backend suite: `101 passed` (`192` dependency deprecation warnings, no failures).
- Frontend regression validation: `npx tsc --noEmit` and `npx expo lint` passed.
- Mocked ElevenLabs success/custom voice/model/MP3: passed.
- Mocked cache opt-in and default no-cache behavior: passed.
- Missing configuration, timeout, auth, insufficient credits/quota and rate limit: passed.
- Protected development endpoint and production hiding: passed.
- Existing Whisper adapter using the configured model: passed with a fake provider.
- Existing GPT-OSS plain-text adapter using `openai/gpt-oss-120b`: passed with a fake provider.
- Live ElevenLabs: not tested; key and voice are not configured.
- Live Whisper/GPT-OSS: not called during Task 2.1; existing Groq key is configured, but this task did not make external calls without a separate live-test action.
- Database changes: none.

## Final status

```text
STEP 2 — TASK 2.1

Existing Whisper: REUSED
Existing GPT-OSS: REUSED
ElevenLabs Service: IMPLEMENTED
TTS Test Endpoint: READY
Automated Tests: PASSED
Live TTS Test: NOT TESTED
Database Changes: NONE
```

## Next-task boundary

The three services are independently reusable. Task 2.1 does not connect them into a patient conversation, store conversation state, create onboarding tables, perform medical extraction, index RAG data or add frontend voice screens.
