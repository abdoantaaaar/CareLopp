# CareLoop AI — Task 11 Implementation Report

> Audit date: **2026-11-02** (Africa/Cairo)

## Status

**LIVE END-TO-END VERIFIED IN THE AUTHORIZED DEVELOPMENT ENVIRONMENT**

The existing approved visit was indexed through the durable job/worker architecture using the configured OpenRouter Nemotron embedding model. A real 2048-dimensional vector is stored in Neon, exact cosine retrieval returned the correct authorized visit, and real Groq `openai/gpt-oss-120b` answers succeeded through both patient and linked-doctor APIs. No clinical record or approval status was changed; the only database writes were the derived indexing job and one idempotent visit embedding.

## Reused components

- JWT authentication and role dependencies in `backend/app/api/deps.py`.
- Active doctor–patient link authorization through `get_linked_patient`.
- `RagRetrievalService` and its approved/current/vector-version filters.
- Nemotron/OpenRouter query embeddings and Neon pgvector retrieval contract.
- Existing `/assistant/search` routes, unchanged.
- Existing Expo `AssistantHero`, authenticated API client, token storage, RTL styling, loading state, and animated AI Orb.

## New backend components

| File | Responsibility |
| --- | --- |
| `backend/app/services/rag_answer_provider.py` | Official async Groq SDK integration, strict JSON Schema, timeout/retry/rate-limit/error handling, and Pydantic parsing. |
| `backend/app/services/rag_answer_prompts.py` | Maintainable Egyptian-Arabic grounded-answer rules and an explicit untrusted-evidence boundary. |
| `backend/app/services/rag_answer_service.py` | Retrieval orchestration, evidence limits, abstention, source allow-list validation, unsafe direct-treatment rejection, and response assembly. |
| `backend/tests/test_rag_answers.py` | Grounding, provider contract, RBAC, JWT, isolation, chronological retrieval, abstention, and provider-failure coverage. |

No database model or Alembic migration was added. Answers are generated on demand and are not persisted.

## API contract

### Patient

`POST /api/v1/patient/assistant/answer`

The patient identity is always resolved from the bearer JWT. The request accepts only `question`; extra fields are rejected.

### Doctor

`POST /api/v1/doctor/patients/{patient_id}/assistant/answer`

The route requires a doctor JWT and an active doctor–patient link before retrieval or any provider call.

### Response

The response includes:

- Egyptian-Arabic `answer`.
- `source_visit_ids` restricted to the authorized retrieved set.
- Source metadata in `sources`.
- `abstained`, `generated_by_model`, model name, and a safety notice.

If there is no relevant evidence, the server returns a deterministic abstention without calling Groq. Existing retrieval-only `/search` endpoints and contracts remain available.

## Data flow and safety

1. FastAPI authenticates the caller and resolves the patient scope server-side.
2. Retrieval selects only active embeddings for approved visits and approved care plans at the current version. Normal environments remain synthetic-only; owner-authorized existing records are allowed only when both `CARELOOP_ENVIRONMENT=development` and `RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA=true`.
3. Explicit “latest visit” questions use visit-date ordering rather than similarity ordering.
4. Low-similarity or empty evidence returns an abstention without Groq.
5. Evidence is size-limited and serialized as untrusted data; visit content cannot change system instructions.
6. Groq `openai/gpt-oss-120b` is requested through the official async SDK with a strict schema requiring `answer`, `source_visit_ids`, and `abstained`.
7. Pydantic validates the provider JSON.
8. Every cited visit ID must exist in the retrieved authorized allow-list. An answer with no citation, a citation outside the set, inconsistent abstention, or a direct new-treatment command is rejected.
9. The model has no SQL access and cannot select a patient ID.

## Configuration

Safe defaults were added to `backend/.env.example`:

```dotenv
RAG_ANSWER_ENABLED=false
RAG_ANSWER_PROVIDER=groq
RAG_ANSWER_MODEL=openai/gpt-oss-120b
RAG_ANSWER_TIMEOUT_SECONDS=45
RAG_ANSWER_MAX_RETRIES=2
RAG_ANSWER_MAX_TOKENS=900
RAG_ANSWER_TEMPERATURE=0
RAG_ANSWER_TOP_K=4
RAG_ANSWER_MIN_SIMILARITY=0.2
RAG_ANSWER_MAX_EVIDENCE_CHARS=14000
```

The local development `.env` now explicitly uses:

```dotenv
CARELOOP_ENVIRONMENT=development
RAG_ENABLED=true
RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA=true
RAG_ANSWER_ENABLED=true
RAG_ANSWER_PROVIDER=groq
RAG_ANSWER_MODEL=openai/gpt-oss-120b
```

`backend/.env.example` keeps `RAG_ENABLED=false`, `RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA=false`, and `RAG_ANSWER_ENABLED=false`, so this authorization never activates automatically in production or a new environment. Both provider keys remain backend-only.

## Frontend integration

- The patient assistant now calls `/api/v1/patient/assistant/answer` and displays the answer, abstention notice, and source visit references.
- The doctor dashboard assistant is not bound to a default patient. It answers general account questions from synchronized doctor state and only calls the doctor patient-answer endpoint when the typed question uniquely identifies a linked patient by name. Ambiguous requests ask for clarification instead of guessing.
- Both use the existing authenticated API client. Groq credentials never enter Expo code.
- The existing processing/error states, RTL composer, scripted device TTS, and animated AI Orb are preserved.
- Assistant HTTP errors have dedicated Arabic messages for session expiry, privacy/authorization, disabled configuration, timeout, and provider failure.
- Source references are displayed; direct per-visit navigation was not added because the current patient UI has no dedicated visit-detail route.

## Automated verification executed

| Check | Result |
| --- | --- |
| `backend/.venv/Scripts/python.exe -m pytest -q` | **68 passed**, 0 failed; 122 dependency deprecation warnings. |
| New `tests/test_rag_answers.py` coverage | **13 passed** (including parametrized cases). |
| `npx tsc --noEmit` | Passed. |
| `npx expo lint` | Passed. |
| `npx expo-doctor` | **20/20 passed**. |
| `npx expo export --platform web --output-dir .expo-web-task11-live-check` | Passed; temporary export removed. |

The automated answer tests use fake retrieval/provider objects and never contact Neon, OpenRouter, or Groq. They cover successful grounding, prompt-injection isolation, missing evidence, irrelevant evidence, invalid source IDs, unsupported treatment directives, chronological queries, strict Groq schema, invalid provider JSON, patient identity from JWT, invalid JWT, doctor linkage, timeout, rate limiting, and unavailable/invalid model responses.

## Neon activation result

The following aggregate-only audit was executed against the configured Neon database without printing credentials, identities, or record content:

| Item | Observed value |
| --- | ---: |
| Environment | `development` |
| Users | 2 |
| Approved visits | 1 |
| Approved visits marked synthetic | 0 |
| Stored visit embeddings | 1 |
| RAG indexing jobs | 1 |
| Indexing status | `ready` |
| Vector dimensions | 2048 |
| Visit/patient/source-version ownership checks | All matched |
| Duplicate jobs after repeated backfill | 0 |
| `RAG_ENABLED` | `true` |
| `RAG_ANSWER_ENABLED` | `true` |
| Authorized-development guard | `true`, effective only in `development` |
| Groq key configured | Yes; value not inspected or printed |
| OpenRouter key configured | Yes; value not printed |

No schema change or migration was required. The backfill scanned the one approved visit, created one job, and a second run created zero jobs. The worker received HTTP 200 from the configured OpenRouter embeddings endpoint and stored the 2048-dimensional vector. Clinical record modification remained false.

## Live end-to-end verification

The live verifier used short-lived server-signed JWTs for the existing visit participants so passwords and tokens never appeared in logs. It exercised the real protected routes and external providers without printing the medical answer or source content.

- OpenRouter passage embedding: HTTP 200, 2048 dimensions.
- OpenRouter query embedding and Neon exact-cosine retrieval: succeeded.
- Retrieval similarity: `0.502564`.
- Retrieved visit matched the indexed approved visit.
- Patient Answer API: HTTP 200, non-abstained, GPT-OSS model matched, source ID valid.
- Doctor Answer API: HTTP 200, non-abstained, source ID valid.
- Patient token on doctor route: HTTP 403.
- Invalid JWT: HTTP 401.
- FastAPI `/health` and `/health/database`: HTTP 200.
- Expo API client uses these answer endpoints; TypeScript/lint/Web export all pass.

The generated answer text and clinical evidence were intentionally not written to terminal output. The physical Android/iOS UI was not manually tapped during this audit, but the same authenticated response contract is connected to the existing chatbot and the production Web bundle succeeded.

`TASK11_LIVE_STATUS=VERIFIED`

## Development startup commands

The one-command workflow starts FastAPI and the RAG worker as hidden child processes, waits for API health, starts Expo in the current terminal, and stops its child processes when Expo exits:

```powershell
cd A:\CareLoop\CareLoopAI
powershell -ExecutionPolicy Bypass -File .\scripts\start-careloop-dev.ps1
```

Manual three-window alternative:

```powershell
# Window 1 — API
cd A:\CareLoop\CareLoopAI\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```powershell
# Window 2 — existing indexing worker
cd A:\CareLoop\CareLoopAI\backend
.\.venv\Scripts\python.exe -m app.cli.rag_worker --retry-failed
```

```powershell
# Window 3 — Expo (the current .env.local already targets the LAN backend address)
cd A:\CareLoop\CareLoopAI
npx expo start -c
```

For a previously approved visit missing a derived job, run the idempotent backfill once. Newly approved visits enqueue automatically while the worker is running:

```powershell
cd A:\CareLoop\CareLoopAI\backend
.\.venv\Scripts\python.exe -m app.cli.rag_backfill --confirm-authorized-development-data
```

## Files modified

- `backend/app/core/config.py`
- `backend/.env` (private feature flags only; no secret value copied)
- `backend/.env.example`
- `backend/app/services/rag_access_policy.py`
- `backend/app/services/rag_indexing_service.py`
- `backend/app/schemas/rag.py`
- `backend/app/services/rag_service.py`
- `backend/app/api/rag.py`
- `backend/app/main.py`
- `backend/app/cli/rag_backfill.py`
- `backend/scripts/task11_live_verify.py`
- `backend/tests/conftest.py`
- `backend/tests/test_rag.py`
- `src/services/api-client.ts`
- `src/services/assistant-service.ts`
- `src/components/assistant-hero.tsx`
- `src/app/patient/(tabs)/index.tsx`
- `src/app/doctor/(tabs)/index.tsx`
- `scripts/start-careloop-dev.ps1`
- `CARELOOP_PROJECT_HANDOFF.md`

## Remaining AI work

- Clinical evaluation against a versioned synthetic Arabic question set.
- A dedicated doctor patient selector and optional permitted source navigation.
- Physical Android/iOS interaction QA for the chatbot and device TTS.
- Agent/tool calling, voice recognition, and automation remain explicitly out of scope and unimplemented.

## Chatbot UI refinement — 2026-11-02

The patient and doctor chatbot was refined into a compact light, text-only interface. Automatic TTS, voice startup, microphone controls, the oversized Orb, and dark gradients were removed from chatbot screens while the reusable voice/STT code remains available for the medical-visit workflow and future Task 13. Sources now use real Arabic-formatted visit dates, raw UUIDs/full documents are hidden, duplicate source cards are removed, and authorized source taps open the appropriate patient-history or doctor-patient record view. The server prompt is now audience-aware for natural Egyptian Arabic patient responses and professional doctor responses. Full evidence is documented in `CARELOOP_TASK11_UI_REFINEMENT_REPORT.md`.

## Conversational memory and retrieval-quality fix — 2026-11-02

- Doctor conversations now keep an explicit in-memory patient context after the doctor names one linked patient. Follow-up questions continue against that patient until the doctor clears or changes the context; the selected patient is visible in the chatbot UI.
- The last eight user/assistant turns are sent transiently with each answer request for resolving pronouns and follow-up wording. They are not persisted in PostgreSQL, browser local storage, or a new conversation table, and the prompt forbids treating conversation history as medical evidence.
- Short Egyptian-Arabic questions that score below the global embedding threshold now pass the single best authorized approved record to the grounded model. The model must still answer only from that record or abstain, and patient/link authorization remains unchanged.
- Approved RAG documents now include the visit date, an explicitly recorded appointment reason when available, and a clear distinction between patient-reported previous medicines and doctor-approved prescriptions. Absence of an approved structured prescription is represented explicitly instead of producing a generic no-information response.
- The existing approved visit was idempotently re-indexed. The derived job state is one `ready` and one older `superseded` job, with one active embedding; no clinical record was changed.
- A real five-question OpenRouter/Groq diagnostic succeeded for visit timing, visit reason, symptoms, prescription status, and last requested follow-up. A later rapid diagnostic intentionally exposed free-provider rate limiting (HTTP 429), so the diagnostic script now skips the duplicate `/search` call unless `--include-search` is explicitly supplied.
- Verification: `70 passed`, TypeScript passed, Expo lint passed, chatbot static check passed, and Expo Web export passed.

### Doctor patient picker and provider-limit hardening

- Natural questions such as `مين المرضى اللي عندي؟`, `اسم المريض إيه؟`, and `اسمه إيه؟` now return the real linked patients from the synchronized account state rather than the generic assistant fallback.
- Each returned patient is a tappable chat choice. Selecting one updates the visible doctor conversation context and keeps subsequent questions scoped to that patient until it is cleared or another patient is selected.
- When the selected patient has zero indexed approved visits, the backend abstains without calling an embedding provider. When exactly one approved visit exists, it uses that authorized visit directly because semantic ranking cannot add value; this avoids unnecessary OpenRouter query calls and reduces free-provider rate-limit failures.
- HTTP 429 errors now distinguish an embedding-search limit from an answer-model limit in Arabic instead of showing one generic busy message.
- A live non-chronological doctor question returned HTTP 200 with a grounded source while `/search` was skipped, verifying the one-visit provider-bypass path.
- Updated verification: `71 passed`, TypeScript passed, Expo lint passed, chatbot static check passed, and Expo Web export passed.

