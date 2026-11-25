# CareLoop AI evaluation — Phase 0 + Phase 1

Prepared 2026-11-18; verified 2026-11-19. **Preparation only. No live model evaluation has been run.**

This directory is independent of Expo, FastAPI startup, authentication, clinical persistence and scheduling. No application code or configuration is changed. There are 165 evaluation cases and a separate 50-document RAG corpus, all hand-authored synthetic fixtures. Nothing is loaded from Neon. Prescription fixtures contain metadata only; no image bytes, OCR, public URLs or image embeddings.

## What to read

- [Actual architecture and production integration points](EVALUATION_ARCHITECTURE.md).
- [Dataset coverage, ground-truth limits and validation evidence](DATASET_REPORT.md).
- [Egyptian Arabic recording guide, all 25 prompts](WHISPER_RECORDING_GUIDE_AR.md).
- [Metric definitions and aggregation rules](metrics/DEFINITIONS.md).
- [Human clinical/conversation/listening review rubric](HUMAN_REVIEW.md).
- [Validation evidence](reports/dataset_validation.json) and [import discovery with source hashes/line locations](reports/integration_discovery.json).

## Reproducible offline commands

Run from the existing repository root in Windows PowerShell. Use the existing `careloop-ai` Conda environment; no dependency installation is required when backend dependencies are already installed.

```powershell
Set-Location A:\CareLoop\CareLoopAI
conda activate careloop-ai
python -m evaluation.verify --write-report
python -m unittest evaluation.tests.test_evaluation -v
python -m compileall -q evaluation
python -m evaluation.build_datasets --check
python -m evaluation.run_evaluation --stage all --mode plan --pilot
npx tsc --noEmit
npx expo lint
```

`verify` imports existing pure schemas and provider class interfaces without instantiating clients. It parses all evaluation Python modules and loads all five datasets. `isolated_runtime()` uses a temporary working directory, disables dotenv discovery, shadows secrets with empty values, and blocks SQLAlchemy engine/connection creation, psycopg connections, HTTP sends, sockets and subprocesses. Tests use standard `unittest`, outside backend pytest's database fixtures. Default planning has the same guard. No server needs to be running.

Use `--stage whisper|patient_llm|doctor_agent|rag|tts` independently. Omit `--pilot` for a full **plan**, or choose `--limit N`. Plans generate JSON/CSV rows with `NOT_EXECUTED`, null actual output/metrics/latency and zero requests. They do not measure performance. Output goes to a new directory under `evaluation/reports/`; existing runs are never overwritten. `--output reports/my-new-plan` chooses a directory explicitly.

The default [configuration](config/evaluation.json) has `live_authorized_stages: []`. `--enable-provider-calls` by itself cannot enable requests. The other four stages have documented adapter contracts and deliberately return `LIVE_ADAPTER_NOT_IMPLEMENTED` in live mode. Do not describe them as operational live runners.

## Workspace

```text
evaluation/
  config/                    # Public audit snapshot and disabled-by-default controls; no secrets
  datasets/manifest.json     # Sizes, source version and SHA256 file hashes
  datasets/whisper/          # 25 prompts, individual scripts, separate empty audio references
  datasets/patient_llm/      # 30 strict production-contract conversation references
  datasets/doctor_agent/     # 50 tool cases and shared synthetic relational fixtures
  datasets/rag/             # 50 production-serialized reports, 40 scoped queries/qrels
  datasets/tts/             # 20 sentences, blank human listening CSV
  validators/               # Referential, schema, evidence, scope, coverage checks
  metrics/                  # Offline mathematical metrics, no model grading
  runners/                  # Five-stage interfaces and gated future Whisper adapter
  tests/                    # Offline contract and negative/mutation tests
  reports/                  # Validation/discovery, output schema and unexecuted plan example
  build_datasets.py         # Deterministic fixture source, no LLM or database
  recordings.py             # Future local attachment and optional FFmpeg conversion
  run_evaluation.py         # Plan default; live gates checked before loading credentials
```

Fixtures use stable UUID5 identifiers under `careloop-eval-v1`; JSON ordering and fixed synthetic dates are deterministic. `build_datasets --check` detects drift. Initial creation is idempotent and refuses differing files. `--refresh-unreviewed-fixtures` is for deliberate fixture authoring only and refuses to overwrite recorded/verified or human-approved annotations. Once recordings are attached, source-regeneration checks intentionally differ; preserve annotations and validate the current manifest instead. Human-reviewed labels require a new dataset version rather than an unreviewed overwrite.

## Next task: first five Whisper recordings

**Do not run live commands during Phase 0/1.** In a later explicitly authorized Whisper task:

1. Record W001–W005 from the [guide](WHISPER_RECORDING_GUIDE_AR.md), using synthetic speech only. Keep each original voice note. No need to record the other 20 yet.
2. Listen to every recording and manually type the actual words into five UTF-8 `.txt` files. Include hesitations/corrections that were actually spoken. Do not copy a prompt without listening.
3. Register each original and its reviewed transcript locally:

```powershell
python -m evaluation.recordings attach --id W001 --audio "C:\Recordings\W001.ogg" --reference "C:\Recordings\W001.actual.txt" --reviewer Owner --confirm-listened
# Repeat for W002, W003, W004 and W005 using their own original and reference.
python -m evaluation.verify --write-report
```

This copies the original without altering it, validates the container signature, stores SHA256, sets the verified reference/reviewer/time, and updates the manifest checksum. Supported original inputs: WAV, MP3, M4A, OGG/Opus. Suggested prompts remain separate. Audio is ignored by Git. Do not register real patient recordings.

4. Optionally convert a **copy** locally if FFmpeg is installed:

```powershell
python -m evaluation.recordings convert --input "A:\CareLoop\CareLoopAI\evaluation\datasets\whisper\audio\original\W001.ogg" --output "A:\CareLoop\CareLoopAI\evaluation\datasets\whisper\audio\derived\W001.wav"
```

This makes mono 16 kHz PCM WAV with `-n` (no overwrite) and verifies the original hash. No denoising, trimming, generated speech or provider request occurs. Conversion is optional. The first pilot uses the original files so conversion does not confound results. A future comparison can register derived audio explicitly as a separate experimental condition; never bind a derived recording to the wrong reference/hash.

5. After separate authorization, put `whisper` in `live_authorized_stages` in `evaluation/config/evaluation.json`, keep `max_requests=5`, `max_retries=0`, and ensure the backend's existing `GROQ_API_KEY` is available privately in `backend/.env`. Keep the existing Whisper model. No credential goes in evaluation JSON, CLI arguments or Expo.
6. Run the future opt-in pilot:

```powershell
python -m evaluation.run_evaluation --stage whisper --mode live --pilot --limit 5 --max-requests 5 --enable-provider-calls
```

All five recordings/references/hashes must pass before credentials are loaded. The adapter reuses `SpeechToTextService.transcribe`; the SDK has zero internal retries. Runner retries default to zero, hard cap one, and count against the total HTTP request budget. Authentication or rate-limit failures stop the stage, without repeated requests. Result errors contain categories, not raw SDK exceptions. No database connection is allowed even in this future live path. Other stages need their documented adapters before live testing.

## Current limits

- No audio has been recorded, transcribed, converted, generated or listened to in this phase.
- No embedding, GPT-OSS response, provider health, latency or real-model accuracy has been measured.
- Clinical ambiguity/relevance requires human review. Mechanical evidence quotes do not establish clinical truth.
- Doctor live evaluation still needs a fixture bridge for the real SQLAlchemy-dependent executor; no scripted tool selection substitutes for model selection.
- Patient live evaluation must distinguish model extraction from deterministic policy/templates/degraded fallback.
- RAG no-source behavior requires an explicitly evaluated abstention rule; raw top-K cosine always ranks something in a nonempty scope. No threshold has been tuned here.
- In-memory vector relevance testing does not replace Neon/pgvector integration acceptance.
