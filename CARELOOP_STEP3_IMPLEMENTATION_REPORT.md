# CareLoop AI — Step 3 Implementation Report

## Implemented scope

- Extended the patient-reported story schema for visit experience, reported diagnoses, tests, imaging, medications, instructions, follow-up dates, and longitudinal facts.
- Reused the existing Conversation Manager and secure voice WebSocket for initial and follow-up conversations.
- Added configurable patient-initiated Day 1/3/7/14 follow-up opportunities with resume, skip, postpone, history, and duplicate protection.
- Added an isolated per-patient demo clock gated by environment, synthetic database marker, synthetic account, and synthetic visit.
- Added immutable initial/follow-up report lineage and Arabic patient/doctor timelines.
- Added deterministic report documents, durable report indexing jobs, 2048-dimensional report embeddings, and worker support.
- Extended retrieval to merge structured report evidence with approved-visit pgvector evidence.
- Added a role-aware, read-only tool allowlist for reports, latest report, follow-up status, document metadata, and semantic history.
- Added protected patient/doctor voice questions: Whisper → authorized retrieval/GPT-OSS → ElevenLabs.
- Preserved prescription images as private documents. No OCR or image interpretation was added.

## Data flow

```text
Patient confirms report
  -> patient_reported_visit_reports (patient_reported / unverified)
  -> patient_report_indexing_jobs (only when RAG policy allows)
  -> worker -> Nemotron 2048 vector -> patient_report_embeddings

Authenticated question
  -> JWT role and patient scope
  -> allowlisted structured SQL tools + authorized pgvector search
  -> provenance-labelled evidence
  -> existing Groq GPT-OSS grounded answer validation
  -> text or ElevenLabs audio
```

Follow-up voice calls reuse the existing secure ticket, binary-turn WebSocket, VAD, Whisper, GPT-OSS story processing, review, and explicit confirmation. A follow-up session links to its prior report and scheduling opportunity.

## Database

Additive migration: `backend/alembic/versions/0010_patient_followup_timeline_rag.py` (revision `0010_patient_followup_rag`).

New storage:

- `patient_follow_up_opportunities`
- `demo_clock_states`
- `patient_report_embeddings`
- `patient_report_indexing_jobs`
- lineage/type/version columns on sessions and reports

The migration was created but was **not applied to Neon**. Automated persistence tests use isolated SQLite. Production deployment remains blocked until the migration is reviewed and applied through an approved database process.

## Demo clock

```env
CARELOOP_ENVIRONMENT=synthetic-staging
SYNTHETIC_STAGING_DATABASE=true
PATIENT_FOLLOWUP_INTERVALS_DAYS=1,3,7,14
```

The account must end in `@example.com` and own a synthetic visit. Only a per-patient offset is stored. OS time, database time, visit timestamps, and other patients are never changed. Reset sets the offset to zero.

### Minute follow-up test mode

The patient dashboard now exposes a developer-only card when all demo-clock gates pass. It can make the next existing follow-up eligible after 1, 3, or 5 real minutes, show a navigation-safe countdown, skip waiting, reset the demo clock, and start the existing follow-up Conversation Manager session. The microphone is never started by the timer or dashboard; the patient must explicitly start the call on the conversation screen.

Minute simulation is process-local and patient-scoped. It stores only a clock anchor and opportunity UUID in the single development server process, adds no database table, and never changes clinical/system timestamps. Restarting the backend clears the minute simulation. Day-based demo offsets remain supported through the existing database-backed abstraction.

No production interval was changed. No new migration was added for this testing feature.

Verification added for injected-clock countdown calculation, eligibility at zero, continued eligibility, skip waiting, reset, production isolation, and reuse/resume of one follow-up conversation session.

## Prompts and models

- Story/follow-up prompts: `backend/app/services/patient_story_prompts.py`.
- Shared Egyptian persona: `backend/app/services/careloop_persona.py`.
- Grounded-answer provenance rules: `backend/app/services/rag_answer_prompts.py`.
- Whisper: existing configured `GROQ_STT_MODEL`.
- GPT-OSS: existing configured `RAG_ANSWER_MODEL` through Groq.
- ElevenLabs: existing configured voice/model.
- Embeddings: unchanged `nvidia/nemotron-3.5-embed-1b:free`, 2048 dimensions.

## Safety

- Patient identity is derived from JWT; patient routes accept no patient selector.
- Doctor routes require an active doctor–patient link.
- The model cannot issue SQL or widen scope; tools are fixed and read-only.
- Patient confirmation never changes `clinical_verification=unverified`.
- Draft conversations and prescription images are not indexed.
- Voice routes require explicit consent and reuse text-route permissions.

Synthetic evaluation cases are in `backend/tests/fixtures/step3_rag_evaluation.json`. Default tests mock providers and spend no external credits.

## Known limitation

DEFERRED: Egyptian Arabic transcript correction and extraction robustness.

Assistant voice currently handles one VAD-delimited question per request. Follow-up onboarding retains the persistent hands-free WebSocket. No live-provider, physical-device, real pgvector, or Neon-write success is claimed here.

## Verification executed

- Full backend suite: `177 passed`.
- Step 3 and migration regression check after the final demo-clock adjustment: `7 passed`.
- TypeScript: `npx tsc --noEmit` passed.
- Expo lint: `npx expo lint` passed.
- Expo Doctor: `20/20 checks passed`.
- Expo Web export: completed successfully.
- Provider calls in automated tests were mocked; no Groq, OpenRouter, or ElevenLabs credits were consumed.
- No migration or test data was written to Neon.

## Final status

```text
CARELOOP AI — COMPLETE STEP 3

Initial Patient Visit Extraction: IMPLEMENTED
Dynamic Visit Questions: IMPLEMENTED
Patient Follow-up Voice Calls: IMPLEMENTED
Follow-up Scheduling: IMPLEMENTED
Demo Date Simulation: IMPLEMENTED
Patient Reports: IMPLEMENTED
Patient Timeline: IMPLEMENTED
Medical RAG Indexing: IMPLEMENTED
Nemotron Embeddings: IMPLEMENTED (mock-verified; live provider not tested)
pgvector Retrieval: IMPLEMENTED (automated isolation tests; live Neon retrieval not tested)
Hybrid SQL + RAG: IMPLEMENTED
Doctor AI Assistant: IMPLEMENTED
Doctor Voice Assistant: IMPLEMENTED (one voice turn per request)
Patient AI Assistant: IMPLEMENTED
Patient Voice Retrieval: IMPLEMENTED (one voice turn per request)
AI Tool Calling: IMPLEMENTED (bounded read-only allowlist)
Source Attribution: IMPLEMENTED
Access Control: VERIFIED BY AUTOMATED TESTS
Prescription OCR: NOT INCLUDED
Prescription Document Retrieval: IMPLEMENTED
Automated Tests: PASSED
Synthetic DB Integration: VERIFIED WITH ISOLATED SQLITE
Live Provider Tests: NOT TESTED
Real Device End-to-End: NOT TESTED
Real Neon Test Writes: NONE
```
