# CareLoop AI — Final AI Validation and Project Closure

**Document date:** 2026-11-19, Africa/Cairo.  
**Scope:** consolidation of existing source code, reports, recorded test artifacts and historical experiments. No new AI evaluation, provider request, database connection, application change or audio generation was performed for this report.

**Closure decision:** the project can be presented as an implemented, functionally tested, human-supervised healthcare follow-up application. A new large-scale AI evaluation is not a prerequisite for this documentation closure. Its existing evidence does **not** establish clinical effectiveness, representative real-patient model accuracy or comprehensive live-provider reliability.

The strongest retained evidence is the **273-case passing backend JUnit run**, **12 passing browser scenarios**, and **12 passing real Neon/pgvector read-only checks**. The first two used controlled provider fixtures; the third used an injected query vector, not a live embedding request. Historical live-provider smoke reports are retained with their narrower evidentiary status. The reported 20-document/12-query chunking benchmark has **no original notebook or execution artifact located** and is not independently verified.

Companions: [evidence index with source hashes](CARELOOP_AI_EVIDENCE_INDEX.json) and [historical benchmark table](CARELOOP_HISTORICAL_BENCHMARKS.csv). These organize pre-existing evidence; they contain no new model benchmark results.

## A. Current AI architecture

### A.1 Components and selection rationale

Model identifiers and public flags were checked against current source and an allowlisted read of local configuration. No credential or voice identifier is included. Where no local override exists, the table uses the code default. Selection rationales below describe documented reuse and engineering suitability, **not a measured superiority claim**.

| Component | Current provider/model | Actual responsibility | Selection rationale and boundary |
| --- | --- | --- | --- |
| Speech-to-text | Groq — `whisper-large-v3` | Converts recorded Arabic speech into raw text for patient onboarding/follow-up and Doctor Voice. | Reuses the established hosted Groq STT adapter, explicit Arabic language and Egyptian-style context. The earlier Turbo implementation was superseded. No controlled full-v3-versus-Turbo accuracy comparison was located. |
| Patient AI | Groq — `openai/gpt-oss-120b` | Structured extraction of patient-reported information, evidence-backed corrections, and optional conversational wording. | Reuses the existing GPT-OSS provider and strict JSON-schema interface; no duplicate model client is required. There is no located comparative clinical extraction benchmark establishing superiority. |
| Doctor AI Agent | Groq — `openai/gpt-oss-120b` | Chooses allowlisted tools in the general agent loop, consumes authorized results, and produces a validated answer. | Uses the existing native tool-calling integration and shared provider. Explicit document/latest-report reads also have deterministic shortcuts. Tool-routing accuracy for the live model has not been quantified. |
| Embeddings and RAG | OpenRouter — `nvidia/nemotron-3.5-embed-1b:free`, **2048 dimensions** | Passage/query embedding and retrieval of authorized visit/report evidence. | Reuses the configured document/query embedding client and deployed vector schema. The `:free` identifier is a configuration fact, not a guarantee about future availability or pricing. The historical small retrieval comparison remains unverified. |
| Text-to-speech | ElevenLabs — `eleven_multilingual_v2`, `mp3_44100_128` | Converts permitted assistant messages into audio using the configured voice. | Existing multilingual/custom-voice integration and MP3 playback contract. Retained audio corroborates a working synthesis smoke test, not a rated dialect/naturalness benchmark. |

Primary source locations:

- [STT service](../../backend/app/services/speech_to_text.py): `SpeechToTextService.transcribe` and `transcribe_audio`.
- [Patient processing](../../backend/app/services/patient_story_service.py): extraction, merge, fallback and composed processing.
- [Patient contracts](../../backend/app/schemas/patient_story.py), [versioned prompts](../../backend/app/services/patient_story_prompts.py) and [question policy](../../backend/app/services/patient_story_policy.py).
- [Conversation manager](../../backend/app/services/onboarding_manager.py): initial/follow-up sessions, review and patient confirmation.
- [Doctor agent](../../backend/app/services/doctor_agent_service.py): registry at lines 136/166; dispatch at 284; entry at 728; direct-read path at 890; provider call at 1148.
- [Embedding client](../../backend/app/services/embedding_service.py), [retrieval service](../../backend/app/services/rag_service.py), [patient report builder](../../backend/app/services/patient_report_document_service.py) and [approved visit builder](../../backend/app/services/rag_document_service.py).
- [ElevenLabs service](../../backend/app/services/text_to_speech.py).

### A.2 Connections and provenance

```mermaid
flowchart TD
    Audio[Patient Arabic audio] --> STT[Groq Whisper Large V3]
    STT --> Extract[Groq GPT-OSS structured extraction]
    Extract --> Validate[Pydantic and transcript-evidence validation]
    Validate --> Policy[Python state merge and question policy]
    Policy --> Wording[Current follow-up templates / optional GPT wording]
    Wording --> TTS[ElevenLabs speech]
    Validate --> Review[Patient review and explicit confirmation]
    Review --> Report[Patient-reported, clinically unverified report]
    Report --> Job[Durable indexing job and worker]
    Job --> Embed[OpenRouter Nemotron passage embedding]
    Embed --> Vector[Neon pgvector]
    Doctor[Authenticated doctor text or voice] --> Agent[Doctor Agent / authorized direct-read shortcuts]
    Agent --> SQL[Scoped SQL tools]
    Agent --> Search[Scoped semantic-search tool]
    Search --> Query[Nemotron query embedding]
    Query --> Vector
    SQL --> Ground[Authorized results and source validation]
    Vector --> Ground
    Ground --> Answer[Grounded doctor answer / protected attachment / proposal]
    Answer --> TTS
```

Initial and follow-up reports remain `source=patient_reported`, `clinical_verification=unverified`. Patient confirmation is not doctor approval. The separate clinician-approved visit/care-plan pathway keeps its own approval requirement and source classification. No autonomous diagnosis or treatment decision is inferred from either pathway. Prescription images remain protected attachments; their content is not OCR-extracted or embedded.

### A.3 Patient questioning: the actual Python/LLM split

The current local configuration has:

```text
PATIENT_STORY_DYNAMIC_FOLLOWUP_ENABLED=false
PATIENT_STORY_PROVIDER_FALLBACK_ENABLED=true
```

`PatientStoryExtractionService.extract_patient_story()` calls GPT-OSS for a latest-turn structured delta. Prior patient-reported state helps recognize corrections; receptionist context does not become a patient-confirmed fact merely because it was supplied to the model. Pydantic and evidence checks restrict the output.

`PatientStoryProcessingService.process_patient_story()` then merges proposed state, checks stop/safety signals, and calls `PatientStoryQuestionPolicy.evaluate()`. **Python selects the next topic. With the current flag, Python templates in `FOLLOWUP_FALLBACKS` supply the routine follow-up wording.** This question selection and template wording must not be described as GPT-OSS reasoning or measured model intelligence.

An optional dynamic mode asks GPT-OSS to word the already-selected topic and validates the result, with a safe template fallback. Opening/transition generation can also use the existing provider/persona with fallbacks; that does not change the deterministic selection of routine follow-up topics. Current prompt versions include `patient-story-extraction-v3`, `patient-story-followup-v2` and the centralized Egyptian Arabic assistant persona.

When the extraction provider fails and the configured fallback is enabled, the service can preserve exact transcript text locally with `degraded_mode=true`. This preserves a turn; it is not a successful model extraction and must not count as model accuracy. The deterministic safety signal is not a validated clinical triage classifier.

## B. Historical model experiments and retained evidence

The repository search covered project Markdown, Python experiment scripts, JSON/CSV results, test artifacts and notebook filenames, excluding dependency/build trees and private clinical backup contents. **No `.ipynb` notebook was located.** The older [project handoff](../../CARELOOP_PROJECT_HANDOFF.md) also explicitly states that the Colab embedding experiment was not present. Scripts were inspected as text/AST only; none was executed as an experiment.

| Existing item | What can be established | Classification and limitation |
| --- | --- | --- |
| `test_groq_whisper_turbo.py`, `groq_turbo_verbose.json`, `groq_turbo_transcript.txt`, `medical_conversation.mp3` | The script selects `whisper-large-v3-turbo`. Retained JSON contains Arabic transcription, 8 segments and duration **63.631187968 seconds**. | Recorded legacy STT output, not a current-v3 accuracy benchmark. The response itself has no model field, so script/filename association is not an immutable runtime model attestation. No manually verified reference or saved WER/CER result was located for this artifact. |
| `test_local_stt.py` | Contains the experimental local identifier `Omar10lfc/whisper-large-v3-turbo-arabic-ct2-int8`. | Experiment code only; no supporting run output or comparative score located. This local model is not the current application STT. |
| `careloop_two_voices_test.py` | Contains a Turbo transcription/error-rate experiment and explicitly notes that Whisper does not identify doctor/patient speakers automatically. | Code is not proof that it ran or that speaker diarization exists. No new execution or reference reconstruction was performed. |
| [Doctor voice latency report, 2026-11-12](../../CARELOOP_VOICE_LATENCY_FIX_REPORT.md) | Records live agent timings **2304/2435 ms**, a single generated-speech TTS/STT check (**972/953 ms**, normalized WER **0.111**, CER **0.039**), and two same-socket voice turns (**2.86/2.88 s**). | Historical live functional measurements reported in Markdown. No original per-request trace/reference/prediction bundle was located to independently recompute these numbers. The report explicitly retained **Whisper Turbo**; its error rates are **not** results for current `whisper-large-v3`. Agent times exclude STT/TTS/VAD/playback. |
| [Task 11 live verification report](../../CARELOOP_TASK11_IMPLEMENTATION_REPORT.md) and `backend/scripts/task11_live_verify.py` | Records HTTP 200 passage/query embeddings, 2048-dimensional storage, one retrieved approved visit at similarity **0.502564**, patient/doctor grounded answers, 403 role denial and 401 invalid JWT. | Historically documented live smoke, not Recall/MRR/answer-accuracy evaluation. The original sanitized network trace/result JSON was not located; the script establishes methodology but does not by itself prove execution. This older approved-visit workflow does not prove all later patient-report workflows were live-tested. |
| [Assistant integration fix report](../../CARELOOP_ASSISTANT_INTEGRATION_FIX_REPORT.md) | Records real authorized tool reads, one native GPT-OSS terminal answer, one patient structured extraction and one synthetic voice round trip returning **207351 audio bytes**; also records 429 failures. | Historical live functional report; no independent retained per-turn scoring dataset or complete raw execution artifact was located. Not a measured extraction, grounding or tool-choice accuracy. |
| [ElevenLabs speech smoke report](../../CARELOOP_SKETCHFAB_VOICE_ORB_REPORT.md) and existing `.expo/orb-visual-test/doctor-tts-once.mp3` | Report records exactly one synthetic request: HTTP 200, `audio/mpeg`, **38496 bytes**, about **1297 ms**. The retained file independently matches **38496 bytes**, MP3, **44100 Hz**, mono, **2.403250 s** on local metadata inspection. | Historical live functional smoke, corroborated by retained audio properties. HTTP status and request latency remain report-derived; MP3 metadata cannot prove the historical model/voice identifier. No listening-quality score is claimed. The report's obsolete Sketchfab UI details do not describe the current local orb. |
| Existing `backend/careloop-elevenlabs-live-test.mp3` | Independently inspected local artifact: **86560 bytes**, MP3, **44100 Hz**, mono, **5.340590 s**. | Additional audio artifact only. No original HTTP result was found binding this file to a particular request; do not invent status, latency or model-quality claims for it. |
| [Task 2.2 report](../../CARELOOP_STEP2_TASK22_IMPLEMENTATION_REPORT.md) and optional live-evaluation script | Historical implementation report says its optional GPT-OSS evaluation was **not run**. The later retained full suite contains patient schema/policy/provider-contract tests. | Mocked integration evidence, not live extraction precision/recall/F1. A script with evaluation code is not an executed benchmark. |

Early [Task 2.1 documentation](../../CARELOOP_STEP2_TASK21_IMPLEMENTATION_REPORT.md) says ElevenLabs was unconfigured/not live-tested **at that time**. Later retained speech smoke evidence advances that status. Similarly, early indexing-failure reports and subsequent APP-01 success describe different runs; they are not averaged or silently overwritten.

## C. Nemotron chunking benchmark

### C.1 Reported comparison — original source not located

The closure brief reports an experiment with **20 synthetic medical documents**, **12 retrieval questions**, and full-document versus chunk-based retrieval. The original Colab notebook, ranked-result list, query/relevance labels, embedding output, chunk configuration and execution artifact were **not found** in the inspected repository.

| Metric | Without chunking, historically reported | With chunking, historically reported | Verification status |
| --- | ---: | ---: | --- |
| Recall@3 | 100% | 100% | Historically reported; **not independently verified** |
| MRR | 95.83% | 91.67% | Historically reported; **not independently verified** |
| Top-1 Accuracy | 91.67% | 83.33% | Historically reported; **not independently verified** |

These values may be mentioned in the thesis only with this qualification. They are not promoted to verified experimental results and are not used to claim that the current production embedding model outperforms another model or chunking strategy. The exact historical model revision/provider configuration cannot be independently established without the original source.

The reported pattern is arithmetically plausible for twelve questions, but plausibility is not provenance. Top-1 changes by about **8.33 percentage points per question** on such a small sample. Synthetic vocabulary, repeated clinical patterns, small patient coverage and unknown chunk/aggregation settings limit generalization. Identical Recall@3 does not establish equivalent clinical usefulness. No confidence interval, significance test or invented per-query ranking is supplied.

### C.2 What is actually verified about current retrieval

- The production adapter defines passage/query embeddings with the configured **2048** dimensions and validates vector shape/finiteness.
- Retained mocked tests verify storage, patient scope, model/version/hash freshness and deterministic cosine mechanics.
- The retained real Neon read-only artifact verifies the actual `<=>` operator and existing stored dimensions. Controlled SQL similarities are **1.0**, **0.6000000238418579**, **0.0**, in that order. These are mathematical control values, not Nemotron semantic scores.
- A recorded Task 11 smoke reports one real embedding/retrieval/answer path; a single similarity **0.502564** is neither an accuracy metric nor medical confidence.

There is **no independently verified current-model Recall@K/MRR/Top-1 benchmark** in the retained evidence. The optional `evaluation/` corpus and queries remain future research assets and have not generated model scores.

## D. Doctor Agent verification

### D.1 The eight domain tools

The current `TOOL_ARGUMENT_MODELS` and provider definitions register the following eight operations. `submit_doctor_answer` and `json` are terminal response definitions, not additional clinical tools.

| Tool | Function | Existing integration coverage |
| --- | --- | --- |
| `list_doctor_patients` | Lists actively linked patients for counting/disambiguation. | Patient list, ambiguous names, authorized selection and multi-step lookup. |
| `get_doctor_visits` | Retrieves authorized visits with date/name filters. | Visit history and recent-visit questions. Its argument contract uses `patient_name`, not `patient_id`. |
| `search_patient_reports` | Structured report search or explicitly selected scoped semantic retrieval. | Search mode selection, query arguments, semantic provider boundary and patient isolation. |
| `get_patient_reports` | Retrieves confirmed patient reports and approved clinical notes. | Symptoms/history, source provenance and selected-patient follow-up questions. |
| `get_patient_followups` | Reads actual confirmed follow-up reports. | Latest confirmed follow-up; scheduled-only opportunities are not misrepresented as reports. |
| `compare_patient_progress` | Returns chronological evidence for comparison. | Initial/follow-up comparison, including multiple report references under one visit. |
| `get_patient_documents` | Returns protected prescription/document metadata and actions. | Text/voice prescription aliases, authorized modal action, closing modal and continuing the call; no OCR. |
| `propose_patient_followup` | Prepares a linked-patient follow-up proposal. | No persistence before explicit confirmation; correct proposed delay and source scope. |

### D.2 Native model loop and deterministic shortcuts

`DoctorAgentService._complete()` sends actual tool definitions to Groq with `tool_choice="auto"` and `parallel_tool_calls=False`. The general loop accepts a model-selected call, validates arguments, executes the authorized tool and appends its result for subsequent model calls. Multiple sequential tools are supported within bounded rounds/deadline. Generated source IDs do not grant record access.

The overall path is **hybrid**. `_handle_direct_read_request()` can handle explicit document/latest-report reads before the general native loop, through the same scoped executor. Direct shortcuts, template answers and native model-selected answers must not be conflated in a tool-choice accuracy claim.

### D.3 Strength of the existing test evidence

The retained 273-case JUnit artifact includes **43 Doctor native-agent cases**, **9 Doctor assistant cases**, and **3 system integration cases**. Source inspection of `test_system_voice_to_reports_agent_followup_worker_cycle` confirms all eight domain tools are exercised through actual routes/executor with scripted model choices. Separate tests cover sequential calls using prior results, invalid tools/arguments, unlinked patients, native protocol/terminal aliases, citation repair, unsupported treatment directives and recoverable voice errors.

The browser artifact proves text/voice integration with real tool execution. Its snapshot records five distinct domain tools (list, report read, document read, comparison, proposal), not all eight. All-eight coverage comes from the backend integration/tests, not from claiming every tool ran in the browser.

This verifies orchestration, authorization, argument/source handling and UI actions with **mocked model output**. It does not quantify live GPT-OSS tool selection accuracy, answer fidelity or clinical reasoning. Historical live successes are separately classified in Section B.

## E. Voice pipeline verification

Patient path: recorded audio → shared Whisper adapter → GPT-OSS extraction → validation/Python policy → assistant wording → ElevenLabs audio → patient review/confirmation. Follow-up reuses prior confirmed patient-reported context and the existing conversation manager.

Doctor path: recorded audio → shared Whisper adapter → the same Doctor Agent used by text → authorized tools/source validation → reply/attachment/proposal → ElevenLabs audio. Text and voice do not implement separate clinical permission systems.

Existing endpoint-level/browser tests used valid WAV tone/silence fixtures, a Chromium fake microphone, actual WebSocket framing and actual frontend playback/VAD. They completed **four initial patient turns**, **three follow-up turns**, and **three Doctor Voice turns**, including prescription modal opening and conversation continuation. Provider-boundary transcript/LLM/audio results were fixtures. These tests do not establish recognition of natural Egyptian speech, real microphone quality or model response quality.

Backend ElevenLabs supports streamed chunks, but the current Doctor/patient socket clients assemble them before creating playable audio on `assistant_audio_end`. HTTP time-to-first-byte and first audible device response are therefore different measures. No comprehensive current STT→agent→TTS→device latency distribution is available.

The retained ElevenLabs MP3 confirms a prior output's local audio properties. No new speech was generated, no new recording was made, no Whisper transcription was run, and no human listening scores were assigned for closure.

## F. Functional test results and database evidence

### F.1 Recorded backend/browser runs

These counts were checked by parsing the **existing** XML/JSON artifacts, not by rerunning the suites.

| Existing run | Artifact-verified result | Interpretation |
| --- | --- | --- |
| Original pre-APP-01 backend run | **257 cases: 256 pass, 1 failure**, no errors/skips | Historical automatic-indexing defect preserved in `backend-final.xml`. |
| Post-APP-01 full backend run, 2026-11-18 | **273 pass**, zero failures/errors/skips; JUnit duration **462.422 s** | `app01/backend-full.xml` has 273 actual testcase elements matching its counters. Includes original 257 plus 16 added regressions, not 273 additional tests. |
| APP-01 targeted run | **17 pass** | Sixteen new timestamp/indexing regressions plus one retrieval control, already represented in the full suite. |
| Post-APP-01 browser run | **12 pass**, zero runtime errors | Actual Expo app, FastAPI routes and disposable SQLite, with mocked AI providers and fake capture. |
| Later retained Neon-related regression artifact | **53 pass**, no failures/errors/skips | Existing targeted regression XML; not a new full-suite count and not 53 live Neon/model experiments. |

Relevant module counts in the full JUnit include 49 patient-story, 17 onboarding-conversation, 4 onboarding-confirmation, 16 longitudinal-follow-up, 8 STT, 15 shared AI-service, 9 embedding, 7 RAG, 16 report-indexing and 1 worker case. These overlap component discussions and are subsets of 273; they must not be added to that total.

Browser UI01–UI12 verify reception login/intake; synthetic prescription upload/QR; activation/initial-call entry; initial voice; reviewed report confirmation; Doctor text/tools; patient choice/protected document modal; proposal confirmation; notification/due-clock entry; follow-up voice/distinct review; three-turn Doctor Voice; and temporary network failure/recovery. Per-scenario browser milliseconds include UI waits/test harness overhead and are **not model latency benchmarks**.

### F.2 APP-01 indexing repair

The [APP-01 report](../testing/CARELOOP_APP01_FIX_REPORT.md) and before/after artifacts identify a canonical timestamp issue: SQLite reloading removed timezone suffixes, changing deterministic document JSON/hash without a clinical/source-version change. The worker correctly rejected the mismatch. The repair serialized stored times consistently as UTC; it did not bypass freshness checks or mark jobs successful manually.

Retained post-fix evidence shows:

- The original automatic-confirmation/worker regression reaches `ready`, one linked 2048-dimensional vector, unchanged hash/version.
- The browser snapshot contains **2 confirmed reports, 2 embeddings and 2 ready jobs**, with dimensions `[2048, 2048]`, processed by the actual polling worker after confirmation.
- The embedding boundary is a fixture; SQLite stores its compatibility vector representation and uses Python cosine. This is not live Nemotron or PostgreSQL storage acceptance.
- Legacy incompatible/superseded jobs are not automatically repaired by this result.

### F.3 Real Neon/pgvector read-only verification

The existing [Neon report](../testing/CARELOOP_NEON_RAG_ACCEPTANCE.md) and `read-only.json` record **12/12 PASS** with `writes=0`, `external_ai_calls=0`, and read-only state verified at the end. The recorded environment is PostgreSQL **18.7**, pgvector **0.8.6**, migration head **`0010_patient_followup_rag`**.

The actual database catalog confirms `vector(2048)` on both visit/report embedding columns. Its snapshot has **1 visit embedding and 7 report embeddings**. All eight nonzero active vectors have self-distance 0 under actual `<=>`. Eight ready-job/vector metadata links have no missing vector, patient mismatch or hash/version mismatch. These are metadata observations as of that historical snapshot, not a fresh database health check today.

Real retrieval and the Doctor semantic-search executor also ran on an authorized scope with **no stored evidence**, returning zero sources through actual PostgreSQL queries; an unlinked scope was denied. Query embedding was injected/deterministic, and no GPT-OSS call occurred. Thus the check verifies the real SQL path/authorization, not semantic relevance or grounded answer quality on nonempty clinical records.

The separate synthetic **write-pipeline acceptance remained BLOCKED**: the branch artifact records 12 blocked acceptance checks, not 12 passes. Fresh initial/follow-up insertion→worker→new vector persistence, stale-source mutations and a complete model-directed answer were not executed in that acceptance environment. A later read-only report-gap investigation found **one of eight confirmed reports without any indexing job**, currently eligible but historically unexplained. No automatic backfill or status repair was performed; the report does not hide that limitation.

The older Task 11 live approved-visit smoke and this later acceptance audit have different dates/scopes. The former does not convert the latter's unexecuted synthetic write cases into passes.

## G. Evidence classification and traceability

| Result/claim | Required classification | Verification available at closure |
| --- | --- | --- |
| 20-document/12-query full/chunk comparison | Historically reported benchmark, **not independently verified** | Only the supplied historical values; original source absent. |
| Current-model WER/CER, extraction P/R/F1, live tool-choice accuracy, retrieval Recall/MRR, subjective TTS scores | **Not measured / no independently verified result located** | No representative evaluated current-model dataset found. |
| Legacy one-sentence WER 0.111/CER 0.039 and provider timings | Historical reported live experiment | Markdown record; original scoring bundle unavailable; Turbo scope cannot be transferred to full V3. |
| Task 11 embedding/retrieval/answer success and later live agent/voice successes | Historical documented live functional smoke | Reports and scripts; no newly replayed providers or independently recovered raw network trace. |
| ElevenLabs prior synthetic output | Historical live functional smoke with corroborating local audio artifact | MP3 existence/size/codec/duration independently checked; HTTP/timing remain report-derived. |
| 273 backend cases / 12 browser scenarios | **Automated mocked-provider integration tests** | Existing JUnit/JSON parsed and source boundaries inspected. Real API/UI execution does not make providers real. |
| Neon 12 read-only checks | **Database verification** | Existing machine-readable SQL/catalog/control evidence; no new DB request. |
| Owner's iterative application testing | **Manual application testing, owner-reported** | Historical feedback and report narratives; no retained standardized scored clinical/user study. Not added to automated counts. |
| Prepared `evaluation/` datasets / opt-in scripts | Preparation only, **not measured** | Existence/code is not an executed experiment. |

The evidence index records exact source paths and SHA256 for traceability. It copies neither credentials nor medical transcripts/records. Private database backups were not used as benchmark material. Local inspection of existing audio metadata is artifact verification, not a new synthesis/transcription evaluation.

## H. Explicit limitations

1. No independently verified representative quality metrics exist for the current full `whisper-large-v3`, Patient GPT-OSS extraction, live Doctor tool choice, Nemotron relevance or ElevenLabs Egyptian-dialect quality.
2. Historical generated-speech recognition is one sentence, not real patient microphone speech. Legacy Turbo results do not characterize the current full V3 model.
3. Schema validity, correct source IDs and passing software assertions do not establish factual/clinical correctness. No clinical-outcome, diagnostic-accuracy or autonomous triage claim is made.
4. Patient question selection is deterministic; current routine question wording is templated. Degraded extraction fallback is not model success.
5. Backend/browser provider fixtures verify integration and failure handling, not model intelligence. Browser audio is synthetic fake capture; physical Android/iOS microphone/playback reliability was not certified by these artifacts.
6. No current end-to-end voice latency distribution or human listening rubric scores are available. Isolated historical timings exclude important stages or include harness overhead.
7. The small Nemotron comparison lacks the original source and has limited synthetic coverage. Similarity is not medical confidence.
8. Read-only Neon checks do not prove a newly written full pipeline, fresh migration replay, exhaustive concurrency or full real-provider clinical workflow. The retained one-report indexing gap remains disclosed and was not altered for closure.
9. Passing test counts describe the retained 2026-11-18 runs. They are not a claim that every subsequent working-tree revision was rerun. The repository has uncommitted work and no single release commit is asserted here.
10. The optional evaluation workspace is retained. Its recently interrupted audio-ingestion preparation is not used as executed validation evidence; no recording pilot is required or started for this closure.

These boundaries qualify the conclusions; they do not require a new benchmark before academic project documentation can be completed.

## I. Graduation-project summary

CareLoop integrates Arabic speech recognition, structured language-model extraction, a role-scoped tool-calling assistant, vector retrieval and speech synthesis within a doctor–patient follow-up workflow. Patient statements are explicitly distinguished from clinician-approved information, and generated outputs are constrained through schemas, evidence validation, authorization and confirmation steps. A shared GPT-OSS integration supports patient extraction and the Doctor Agent, while Python handles deterministic conversation policy and protected execution. Nemotron embeddings support retrieval from authorized visit/report evidence stored in Neon pgvector, and ElevenLabs provides the speech output layer.

The retained evidence demonstrates substantial software-level validation: 273 passing backend tests, 12 passing browser scenarios with controlled AI providers, and 12 real database read-only checks. Historical live-provider smoke tests additionally demonstrate selected integrations, with the documentary limitations stated above. This supports the conclusion that the system's principal application workflows and safeguards have been implemented and functionally exercised. It does not support a claim of clinically validated AI accuracy or superiority over alternative models. The reported small synthetic chunking comparison is retained transparently as unverified historical evidence.

**Arabic presentation summary:** كيرلوب بيربط تحويل الكلام العربي لنص، وتنظيم رواية المريض، ومساعد الطبيب المزوّد بأدوات وصلاحيات، والبحث في السجل، وتحويل الرد لصوت. الاختبارات المحفوظة بتثبت تشغيل وترابط أجزاء التطبيق وحدود الوصول، بينما دقة النماذج الطبية الشاملة ما اتقاستش بقياس مستقل على بيانات ممثلة. لذلك المشروع يُعرض كنظام متابعة طبي مساعد خاضع للمراجعة، وليس بديلًا للطبيب أو نموذج تشخيص مثبت الدقة.

## J. Closure record and remaining documentation only

- The final validation report, historical benchmark table and hashed evidence index are the closure deliverables.
- No new full-scale evaluation is requested or needed to close this documentation task. No provider was called, no record/migration/configuration was changed, and no pending Whisper evaluation was resumed.
- `evaluation/` remains available for optional future research. It is not deleted and its unexecuted cases are not converted into results.
- Optional documentation follow-up: attach the original Colab notebook/results if the owner later locates them, then revise the benchmark's evidence status from that source; otherwise keep the qualification.
- Optional documentation follow-up: add owner-approved existing screenshots/manual-test dates and reviewer sign-off to the graduation submission, without inventing a new test run.
- Optional documentation follow-up: incorporate this report and the architecture diagram into the thesis/presentation, preserving the distinction between functional validation, historical smoke tests and unmeasured model quality.

### Verification activity performed for this report

Only local evidence inventory, XML/JSON parsing, source/configuration allowlist inspection, SHA256 calculation, Markdown-link checks and metadata probing of two **already existing** MP3s were used. Static frontend checks required by repository instructions both passed (`npx tsc --noEmit`, `npx expo lint`, exit 0), as recorded in the [closure check artifact](CARELOOP_CLOSURE_CHECKS.json). Backend/browser suites, live AI experiments and database acceptance were **not rerun**. No new benchmark or subjective audio score was generated.
