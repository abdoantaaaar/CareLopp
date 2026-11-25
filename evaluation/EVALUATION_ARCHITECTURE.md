# Actual CareLoop AI architecture

Audit: 2026-11-18/19, local source inspection and import-only verification. [Public configuration snapshot](config/architecture_snapshot.json) records model names/flags only. [Discovery report](reports/integration_discovery.json) gives exact current source locations, signatures and SHA256 values, so future runs can detect source drift. Configured does not imply live availability.

| Component | Actual provider/model | Primary implementation | Evaluation boundary |
| --- | --- | --- | --- |
| STT | Groq / `whisper-large-v3` | [`SpeechToTextService`](../backend/app/services/speech_to_text.py), [`audio_validation`](../backend/app/services/audio_validation.py) | Audio→raw transcript; distinct from downstream clinical extraction. |
| Patient conversation/extraction | Groq / `openai/gpt-oss-120b` | [`patient_story_service`](../backend/app/services/patient_story_service.py), [`onboarding_manager`](../backend/app/services/onboarding_manager.py), [`GroqRagAnswerProvider`](../backend/app/services/rag_answer_provider.py) | Model extraction versus Python merge/policy/fallback must be scored separately. |
| Doctor agent | Groq / `openai/gpt-oss-120b` | [`DoctorAgentService`](../backend/app/services/doctor_agent_service.py) | Native model tool loop plus deterministic direct-read shortcuts, authorization and final grounding. |
| Embedding/retrieval | OpenRouter / `nvidia/nemotron-3.5-embed-1b:free`, 2048 dimensions | [`embedding_service`](../backend/app/services/embedding_service.py), [`rag_service`](../backend/app/services/rag_service.py) | Real future embeddings; scoped cosine rank benchmark without Neon. |
| TTS | ElevenLabs / `eleven_multilingual_v2`, `mp3_44100_128` | [`ElevenLabsTextToSpeechService`](../backend/app/services/text_to_speech.py) | Audio generation and human listening; HTTP first byte differs from first audible playback. |

## Whisper

`SpeechToTextService.transcribe(filename, content_type, data)` lazily creates the existing Groq client with `max_retries=0`, sends `audio.transcriptions.create`, and returns `TranscriptionResult(text, language, model)`. Current request: `model=whisper-large-v3`, `language=ar`, `temperature=0`, `response_format=verbose_json`, and an Egyptian Arabic/style prompt. The prompt is not a patient record or a hidden list of expected medication names. `transcribe_audio` is the async/threadpool wrapper.

The shared validation service recognizes WAV (`RIFF/WAVE`), MP3 (`ID3`/frame header), M4A (`ftyp`), OGG (`OggS`), WebM (EBML) and FLAC signatures, MIME/extensions and nonempty content. Routes additionally bound uploads; configured STT limit defaults to 20 MB. OGG containing Opus can use `audio/ogg`; `.opus` is normalized to `.ogg` in the future evaluation request, without re-encoding. No learned denoising or server FFmpeg preprocessing occurs in this STT service. Frontend voice flows perform recording/segmentation; native commonly produces M4A, Web WebM. Evaluation conversion is an optional local copy, not an application change.

Empty or acoustically unclear responses are rejected. Segment no-speech/log-probability/compression checks are acoustic heuristics, not medical confidence. Provider authentication, rate limit, timeout and availability errors are mapped. Doctor session transcription, Doctor Voice and patient onboarding voice reuse this service. The backend does not medically interpret the transcript here.

## Patient GPT-OSS: model versus Python

```mermaid
flowchart LR
  I[Explicit context + current story + latest transcript] --> E[GPT-OSS extraction]
  E --> V[Pydantic + evidence validation]
  V --> M[Python proposed-state merge/corrections]
  M --> P[Python question policy / stop / safety signal]
  P --> Q[Current config: predefined follow-up question]
  P --> D[Optional config: GPT-OSS wording + validation/fallback]
  Q --> C[Future conversation manager caller]
  D --> C
```

`PatientStoryExtractionService.extract_patient_story` calls `GroqRagAnswerProvider.generate_text` through the existing Groq chat completion interface with strict JSON Schema. `patient-story-extraction-v3` asks for **latest-turn delta only**; earlier current-story data helps detect corrections rather than being re-extracted. `PatientStoryInput` separates receptionist context from patient-reported current/prior information and includes recent conversation/asked topics. System instructions treat all contextual/transcript data as untrusted. Fact evidence is checked against the utterance; unsupported outputs are rejected/filtered by the service.

`PatientStoryProcessingService.process_patient_story` applies deterministic merge/proposed updates, contradiction handling and `PatientStoryQuestionPolicy`. The policy selects at most one relevant missing topic, avoids already asked/denied/declined topics, bounds follow-ups (default four) and respects stop requests. Regex safety signals route to a separate workflow; they are not validated autonomous triage.

The **audited local config has `PATIENT_STORY_DYNAMIC_FOLLOWUP_ENABLED=false`**. Normal follow-up wording is therefore from `FOLLOWUP_FALLBACKS`, not GPT-generated prose. When enabled, `PatientFollowUpGenerator` uses GPT-OSS with `patient-story-followup-v2`/clarification prompts and the centralized `careloop-patient-persona-v1`, then validates topic, Arabic, brevity and safety; unusable outputs fall back to a template. Opening messages use the shared provider/persona with a scripted fallback. The persona is a masculine Egyptian Arabic AI assistant, never a doctor.

`PATIENT_STORY_PROVIDER_FALLBACK_ENABLED=true` means extraction provider failures can produce a **degraded exact-transcript fallback**, mapped to the last asked topic/additional concerns, with `degraded_mode=true`. This is preserved speech, not evidence of model extraction accuracy. Evaluation must report schema validity, model success, fallback frequency and task success separately.

`PatientOnboardingConversationManager` (`start_or_resume`, `start_or_resume_followup`, `process_message`, `summary`, `confirm`) is database-backed. Confirmation validates state/version and writes a `PatientReportedVisitReport` classified `patient_reported/unverified`; it enqueues report indexing in the existing transaction and handles duplicate confirmations. Patient confirmation is not clinician approval. These persistence methods are discovered/imported, **never invoked by preparation**.

Production schema: [`app/schemas/patient_story.py`](../backend/app/schemas/patient_story.py). `PatientReportedFact`/`DoctorReportedInformation` distinguish `reported`, `denied`, `unknown`, `declined`; unknown/declined cannot acquire invented values. Facts retain evidence/provenance. Corrections have previous/corrected values and quotes. There is no separate severity scalar: explicit severity is preserved in a supported fact value (e.g. `symptoms`/`symptom_progress`). Do not invent an evaluation-only clinical field.

The separate doctor-session OpenRouter medical summarizer is an additional implemented pipeline, **not** the Patient GPT-OSS extraction component. This phase does not reconfigure or benchmark it.

## Doctor native agent and exact registry

`TOOL_ARGUMENT_MODELS` and `DOCTOR_AGENT_TOOL_DEFINITIONS` in `doctor_agent_service.py` are the source of truth. Current registry: **eight domain tools plus two terminal definitions**.

| Tool | Important argument/scope behavior |
| --- | --- |
| `list_doctor_patients` | `limit` 1–50; active doctor-linked choices/counts. |
| `get_doctor_visits` | `patient_name`, `date_from`, `date_to`, `limit` 1–50. **No `patient_id` argument.** |
| `search_patient_reports` | Optional patient ID/name, `query`, `structured`/`semantic`, optional dates and limit 1–20. Semantic requires one authorized patient. |
| `get_patient_reports` | ID/name or selected context; patient-confirmed reports and clinician-approved visit records. |
| `get_patient_followups` | Confirmed follow-up reports; a scheduled opportunity is not a report. |
| `compare_patient_progress` | Chronological initial/follow-up evidence, preserving source types. |
| `get_patient_documents` | Authorized protected attachment metadata/actions; no OCR or image analysis. |
| `propose_patient_followup` | Authorized patient + positive `delay_minutes`; proposal only, no scheduling persistence. |
| `submit_doctor_answer` | Terminal structured answer/source visit IDs/abstention; no data access. |
| `json` | Registered output-only alias of `submit_doctor_answer`, same schema/grounding. |

`DoctorAgentService.handle_doctor_agent_request`→`_run_doctor_agent_request`→`_complete` sends these function definitions to Groq with `tool_choice=auto`, `parallel_tool_calls=false`, low reasoning effort. Python validates and executes requested calls via `DoctorAgentToolExecutor.execute`; tool results are appended before later model calls. Sequential multi-tool use is supported within six iterations/default 25-second deadline. Groq SDK retry count is zero for this agent. There is bounded recovery for malformed tool protocol, not an unlimited loop.

The path is **hybrid**: `_handle_direct_read_request` can handle explicit document/latest-report requests using the same authorized executor before the general native model loop. Tool traces must record which path ran; shortcut success must not be described as model-directed tool-choice accuracy. `_build_final_answer` and evidence normalization check authorized source IDs; `_select_document_attachments` emits protected UI references. A generated ID grants no authorization. Selected patient/context and recent history are validated, ambiguous names lead to choices, and an unlinked patient remains inaccessible.

The future Doctor evaluation must invoke this actual orchestration with GPT-OSS and a safe fixture-backed execution bridge. No live bridge is claimed here because the actual executor depends on SQLAlchemy sessions. Dataset path alternatives are scoring references, **not scripted model decisions**. No scheduling confirmation endpoint is invoked.

## Nemotron, documents and retrieval

`OpenRouterEmbeddingService.generate_document_embedding` uses `input_type=passage`; `generate_query_embedding` uses `query`. Both call OpenRouter `/api/v1/embeddings` with configured model, 2048 dimensions and float encoding. Vector length, finite numeric entries, response shape and provider errors are validated. The production client can attempt up to **three HTTP requests** for transient/rate-limit failures. A future evaluation adapter needs a transport-level total-request budget; counting only method calls would undercount credits. No embeddings are generated in preparation.

Two source families exist:

- `build_approved_visit_document` in `rag_document_service.py`: clinician-approved visit/plan content.
- `build_patient_report_document` in `patient_report_document_service.py`: canonical sorted JSON for confirmed initial/follow-up reports, source `patient_reported`, verification `unverified`, report/visit IDs, timestamps and story. SHA256 and report version track freshness. This evaluation reuses that **actual builder** with a tiny in-memory object store returning synthetic objects; no Session, engine or DB is created.

`patient_report_indexing_service`/`rag_indexing_service` enqueue durable jobs, generate embeddings outside clinical transactions, recheck source version/hash, and upsert active vectors. The existing `app.cli.rag_worker` processes both source families. Neither worker nor jobs are executed here.

`RagRetrievalService.search_patient_history` checks RAG/data policy, generates a query vector, and applies patient/model/active/current-source-version filters before ranking. Approved visits require approved visit/care-plan status; patient reports retain their confirmed-but-unverified provenance. PostgreSQL uses pgvector exact cosine distance, sorts ascending, combines report/visit candidates by similarity (`1-distance`) and returns top K. Non-Postgres has an existing Python cosine path; it is not used as proof of pgvector acceptance. `latest_patient_history` is a chronological branch (visit `created_at` / report `confirmed_at`), not semantic rank; chronology and semantic relevance are different tasks.

No arbitrary doctor-wide semantic search exists: Doctor tools resolve active linked patient scope. Prescription images stay private attachments and are absent from the corpus. Future relevance evaluation can use live Nemotron vectors with a scoped in-memory cosine index. It does not test Neon transactions, row-level database semantics or pgvector persistence. Raw top-K retrieval does not automatically abstain on a no-relevant query; future threshold/abstention policy needs separate held-out evaluation, not an invented perfect score.

## ElevenLabs and playback

`ElevenLabsTextToSpeechService.synthesize_speech` calls `/v1/text-to-speech/{voice_id}` with configured voice/model and `mp3_44100_128`. Returns bytes, media type, format, model/voice and cache status. The configured voice identifier is deliberately withheld. Optional short reusable phrase caching is in memory (32 entries); patient-specific text is not cached by default. Authentication, credits, rate limit, voice, timeout and provider errors are distinct.

`stream_speech` supports `/stream` and yields audio chunks. Doctor/patient websocket paths forward them. However [`doctor-assistant-voice-socket.ts`](../src/services/doctor-assistant-voice-socket.ts) and [`onboarding-voice-socket.ts`](../src/services/onboarding-voice-socket.ts) currently combine binary chunks and create playable audio on **`assistant_audio_end`**. [`voice-audio-file.ts`](../src/services/voice-audio-file.ts) supplies `createPlayableVoiceAudio`: Web uses a Blob and native a cached audio file through the existing audio integration. Server streaming support does not imply progressive audible playback. Measure HTTP first byte, full audio completion, and device playback separately.

Device `expo-speech` scripted greeting is a separate service from ElevenLabs. No audio playback/voice quality is tested here.

## Evaluation boundaries and next adapters

All code in this task lives under `evaluation/`. The offline guard prevents provider/DB calls even when production service modules are imported. Interface discovery stores signatures/hashes, never instantiated Settings or credentials. Current public configuration is an audit snapshot; future live runs must record their actual public model/prompt/version/flags without dumping `.env`.

Whisper has a prepared future adapter reusing the actual STT service, gated by explicit authorization/config/CLI and reviewed audio hashes. Patient, Doctor, RAG and TTS have honest contracts/planners, not fabricated working live adapters. Remaining requirements are in [`runners/contracts.py`](runners/contracts.py). No authentication, orchestration, routes, migrations, UI, scheduling or application AI settings were changed.
