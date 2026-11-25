# CareLoop automated system verification

> Subsequent APP-01 fix, 2026-11-18: the original 257 backend cases now pass,
> along with 16 added regressions (273/273); the isolated browser rerun passed
> 12/12. See [APP-01 fix report](CARELOOP_APP01_FIX_REPORT.md). Actual
> PostgreSQL/pgvector acceptance remains blocked. The audit below is preserved
> as the historical pre-fix result; AI evaluation has not started.

Audit date: **2026-11-18, Africa/Cairo**. Scope: autonomous functional testing only.

## 1. Executive summary

**Decision: NOT READY for complete pipeline AI evaluation.** The doctor/patient
clinical workflow and browser voice integration are operational with controlled
provider fixtures, but automatic report indexing has a reproducible failure in
the disposable SQLite environment, and actual PostgreSQL/pgvector acceptance is
blocked by the missing local runtime. This is not evidence of a Neon failure.

Actual final execution:

- Backend: **256 PASS, 1 FAIL**, 257 pytest cases, 452.39 seconds.
- Browser: **12 PASS**, using the actual Expo app, actual FastAPI routes and an
  isolated database. This included fake-microphone initial/follow-up calls and a
  three-turn Doctor Voice call opening a protected prescription modal.
- Offline frontend checks: **11 PASS**; cache concurrency unit tests: **6 PASS**.
- TypeScript and Expo lint: **PASS**, exit 0.
- Real PostgreSQL/pgvector group: **BLOCKED**. Docker/Desktop, PostgreSQL binaries
  and WSL were unavailable. No existing Neon migration or test write was made.
- Live Whisper, GPT-OSS, ElevenLabs and Nemotron calls: **SKIPPED**, as required.

The failed indexing assertion is preserved as an ordinary failing test. No
application fix, schema change, model change, UI change or AI evaluation was
performed in this task.

## 2. Test environment and architecture

| Area | Inspected implementation / actual environment |
| --- | --- |
| Frontend | Expo 58.0.23, React Native 0.88.1, React 19.3; Expo Router routes in `src/app` |
| Backend | Conda `careloop-ai`, Python 3.11.18; FastAPI 0.115.6, SQLAlchemy 2.0.37, Pydantic 2.10.5, pytest 8.3.4 |
| JavaScript runtime | Node 22.17.0; existing cached Playwright and installed Chrome, headless, 430×900 |
| Persistent configuration | A sanitized read-only metadata probe confirmed PostgreSQL/Neon configuration. Its URL/credentials were not recorded or used by tests |
| Executed test database | A fresh disposable **SQLite** file for each pytest run; another fresh marked SQLite file for each browser run |
| PostgreSQL and pgvector | Not available/executed. SQLite vector JSON and Python cosine calculations are explicitly distinguished below |
| Providers | Scripted GPT JSON/tool-call boundary, deterministic STT boundary, valid generated WAV TTS, controlled 2048-dimensional embedding boundary |
| Audio | Original generated PCM tone/silence WAV fixtures, 16kHz mono 16-bit; Chromium fake capture produces real recorded audio segments; these are not recorded Arabic speech |
| API/worker test process | Real `app.cli.dev_server.main()` on `127.0.0.1:8821`, including its actual polling worker |
| Expo test process | Separate `127.0.0.1:8084`, test-only API URL, `.env` loading disabled and dedicated fresh Metro cache |

The test process checks an atomically created workspace, unique marker token,
marker path and absence of a pre-existing database before importing the app or
creating tables. It forces database URLs to that file and blocks non-loopback
Python socket connections. Browser requests to external hosts are also blocked.
Provider keys are empty in the browser-backend process; providers are injected
at their boundaries. The backend `.env` is not loaded by either test environment.
No database is declared disposable merely because of its name or an environment
flag. Test processes and temporary files were removed; test ports 8821/8084 were
verified closed afterward. Existing development servers were not stopped.

### Source architecture map — LEVEL 1, STATIC

```text
Expo Router + DemoProvider (real authenticated API state, legacy name)
  auth/login, auth/activate -> token storage -> protected role stacks
  reception/visit/new -> reception/prescription/new -> QR activation
  patient/onboarding/conversation -> review -> patient timeline/notifications
  doctor homepage -> FloatingAssistant/AssistantHero + DoctorVoiceCall
       |
FastAPI app.main:app
  api/auth.py + api/deps.py: JWT and database-backed role/link checks
  api/reception.py + clinic_workflow.py: patients, visits, prescriptions, QR
  api/patient_onboarding.py: HTTP + authenticated voice WebSocket
       -> PatientOnboardingConversationManager
       -> PatientStoryProcessingService / extraction / Python question policy
  api/rag.py: DoctorAgentService (also used by doctor_assistant_voice.py)
       -> native model tools, bounded rounds, source validation
       -> DoctorAgentToolExecutor -> authorized SQL or RAG search
  patient_longitudinal_service.py: due opportunities, reports, timeline, clock
  report confirmation -> patient_report_indexing_jobs
  dev_server/rag_worker -> report and approved-visit indexing services
       -> embedding provider -> report/visit embeddings
  RagRetrievalService -> PostgreSQL <=> query, or separate SQLite cosine fallback
```

Database models in `backend/app/models/entities.py` include users/roles, clinics
and memberships, patient records/doctor links, activation tokens, visits,
prescriptions/images, onboarding sessions/turns, patient-reported reports,
follow-up opportunities, demo clocks, notifications, clinical notes/care plans,
visit embeddings/jobs and patient-report embeddings/jobs. PostgreSQL uses
`VECTOR(2048)`; SQLite uses the model's JSON compatibility representation.
Alembic's current source head is `0010_patient_followup_rag`. Its full replay was
**not executed**, and no migration was applied to Neon.

Doctor execution is **hybrid**: general requests use GPT-native tool definitions
and a bounded sequential tool loop; explicit document/latest-report requests can
take Python shortcuts through the same authorized executor. The older
`assistant_orchestrator.py` is not the native Doctor Agent implementation.
See `doctor_agent_service.py:166` (definitions), `:284` (dispatch), `:728` (entry),
`:751` and `:890` (direct-read path), and the loop starting around `:769`.

## 3. Complete test matrix

The full case/check inventory, with a level and status for every entry, is
[artifacts/test-matrix.csv](artifacts/test-matrix.csv). Raw pytest cases are in
[artifacts/backend-final.xml](artifacts/backend-final.xml). Legacy mixed tests
are conservatively tagged LEVEL 2; the additional real route/database scenarios
are LEVEL 3, and the real browser scenarios are LEVEL 4. Database isolation does
not promote mocked provider quality into live-provider verification.

| ID | Feature | Scenario | Verification level | Status | Evidence | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| ARCH | Architecture | Current API, models, routes, worker and orb inspection | 1 STATIC | PASS | Source map above | Current code, not historical claims |
| AUTH | Authentication | Real login, role navigation, activation, invalid payloads/credentials and isolation | 3 ISOLATED INTEGRATION | PASS | New system case + API tests | Disposable SQLite |
| REC | Reception | Create/link patient and visit, store image, issue one-time activation | 3 ISOLATED INTEGRATION | PASS | `test_system_voice_to_reports_agent_followup_worker_cycle` | No OCR |
| PVOICE | Initial patient voice | WAV chunks reach real authenticated WebSocket; four STT/extraction turns | 3 ISOLATED INTEGRATION | PASS | Same system case | STT/LLM/TTS provider boundaries mocked |
| REVIEW | Review/confirmation | Persist reviewed initial report; duplicate confirmation | 3 ISOLATED INTEGRATION | PASS | System and confirmation tests | Provenance remains unverified |
| TOOLS | Doctor domain tools | All eight tools, sequential model rounds and context | 3 ISOLATED INTEGRATION | PASS | System case + native-tool tests | Scripted tool selection, not GPT-OSS accuracy |
| DVOICE | Doctor Voice | Three turns through same agent; prescription action; continuation | 3 ISOLATED INTEGRATION | PASS | System case | Real socket, generated WAV, mocked providers |
| FOLLOW | Full follow-up | Proposal has no writes; explicit confirmation; notice; injected due clock; distinct second report | 3 ISOLATED INTEGRATION | PASS | System case | Initial 6/10, follow-up 3/10, CBC still incomplete |
| SCOPE | Patient isolation | Karim and Salma reports stay separate | 3 ISOLATED INTEGRATION | PASS | System and retrieval fixtures | No claims of medical relevance from test vectors |
| AUTOIDX | Automatic RAG enqueue/worker | Unchanged confirmed report should reach ready | 3 ISOLATED INTEGRATION | **FAIL** | `automatic-indexing.json`; failing pytest case | SQLite hash changes after commit |
| IDX | Controlled post-commit indexing | Explicit enqueue after commit, worker, dimensions and scoped retrieval | 3 ISOLATED INTEGRATION | PASS | `rag-sqlite-evidence.json` | SQLite; does not repair/prove automatic enqueue |
| PG01 | Real PostgreSQL/pgvector | Provisioning, migrations, vector insertion and actual `<=>` service path | 3 requested | **BLOCKED** | `postgres-environment.json` | No Docker, local PostgreSQL or WSL |
| FAILPATH | Reliability | Provider failures, empty/invalid audio, tool errors, missing records, socket interruption and duplicate confirmations | 2 MOCKED | PASS | Existing suite, named tests below | No real provider outage was induced |
| ORB | Current voice visual | Local orb/state pipeline and cleanup do not block calls | 2 + 4 | PASS | Offline orb checks + browser calls | No active Sketchfab dependency |
| UI01–12 | Browser | Forms, files, QR, both patient calls, doctor chat/voice, modal, notifications, recovery | 4 BROWSER E2E | PASS | `browser-e2e.json` | Twelve actual scenarios |
| TS/LINT | Frontend validation | TypeScript and Expo lint | 1 STATIC | PASS | Executed exit 0 | No runtime/provider quality claim |
| LIVE1–4 | External AI | Whisper, GPT-OSS, ElevenLabs, Nemotron | 5 LIVE PROVIDER | SKIPPED | Explicit task restriction | Zero live-provider calls |

## 4. Receptionist results

The browser submitted the real new-patient/visit form and received HTTP 201. It
selected a synthetic PNG through Chrome's file chooser, submitted the real
multipart upload, displayed the returned QR, and verified `ocrStatus=not_started`.
Backend integration additionally created Karim and Salma in one synthetic clinic,
linked them to Dr. Omar Test, activated both accounts and retrieved prescriptions.
No prescription image contents were extracted or embedded.

## 5. Patient onboarding results

The browser activated a new account from the issued token and entered the initial
call directly. It reviewed and confirmed the actual generated draft. Assertions
verified persistence of severity **6/10**, the patient-reported CBC request, and
`clinical_verification=unverified`. The follow-up review later preserved the exact
initial story while saving a different follow-up report at **3/10**.

Existing tests also cover one-time/revoked/expired activation, duplicate requests,
stale review timestamps, role restrictions and cross-patient denial. The two
synthetic patients in backend acceptance are `كريم Karim Test` (abdominal pain)
and `سلمى Salma Test` (headache/dizziness). Contents are deterministic; opaque IDs
and timestamps are generated afresh for each disposable run.

## 6. Patient voice results

Real endpoints: `POST /api/v1/patient/onboarding/voice-ticket` followed by
`WS /api/v1/patient/onboarding/voice`. The ticket is sent in the authenticated
socket protocol, not stored in test logs.

Backend acceptance sends valid WAV bytes in two ordered binary chunks per turn,
with consent, `turn_start`, chunk sequence controls and `turn_end`. It verifies
transcription/processing/response/audio events and call termination. The real
extraction parser, evidence filter, story merge, Python question policy,
conversation manager and confirmation logic execute.

Browser acceptance uses Chromium fake capture and the existing Expo recorder/VAD.
It completed **four initial turns and three follow-up turns** without manual text
fallback in the final run. Generated WAV responses were played through the
application's audio path. STT returned scripted Egyptian-Arabic transcripts;
therefore **real Whisper recognition, dialect accuracy and real speech quality
are not verified**. The fixture is tone/silence, not spoken Arabic.

## 7. Doctor Agent results

The actual domain registry contains:

1. `list_doctor_patients`
2. `get_doctor_visits`
3. `search_patient_reports`
4. `get_patient_reports`
5. `get_patient_followups`
6. `compare_patient_progress`
7. `get_patient_documents`
8. `propose_patient_followup`

`submit_doctor_answer` and `json` are output/terminal tools, not extra domain
operations. A trace wrapper observes the real executor without replacing it.
The new integration scenario exercises every domain tool, including patient list
→ choose the returned patient ID → compare reports in successive model rounds.
The scripted model receives actual definitions and actual tool results.

The test checks A–H equivalents: linked names, complaint, keyword symptom search,
confirmed follow-ups, 6/10→3/10 progress and incomplete CBC, protected prescription,
uncommitted scheduling proposal, and a subsequent pronoun-based question.
Existing native-tool tests cover invalid names/arguments, unauthorized scopes,
citation repair, unsafe output rejection and explicitly selected semantic mode.
These establish orchestration and authorization, **not real model tool choice or
Egyptian-Arabic answer quality**.

## 8. Doctor voice results

`WS /api/v1/doctor/assistant/voice` invokes the same `DoctorAgentService` used by
the text answer route. Backend and browser acceptance both completed three turns:
read the patient report, open the prescription, then ask whether the patient
improved. The protected modal opened in the browser, closed, and the conversation
continued. Source actions survived STT → agent → socket → frontend rendering.

The final browser snapshot records **three doctor STT fixture calls**, seven model
fixture calls across chat/voice, and **13 TTS fixture calls** across all calls.
These numbers are integration traces, not provider latency measurements.

## 9. Full follow-up cycle results

The initial confirmed report stores 6/10 pain after eating and an incomplete CBC.
The Doctor Agent returns a one-minute proposal; assertions show this alone adds
neither an opportunity nor a notification. Explicit confirmation persists the
linked opportunity and one in-app scheduled notice. Duplicate confirmation does
not create duplicate opportunities/notices; the API currently updates the existing
schedule rather than implementing a separate request-idempotency protocol.

An injected application clock advances two minutes. No system or persisted
timestamps are rewritten. The patient sees the notice/due state, starts the
existing follow-up conversation manager, reports 3/10 pain with CBC incomplete,
and confirms. Distinct reports, patient linkage, report type, initial immutability,
timeline entries and doctor comparison are verified. No push notification or
new product scheduler was introduced.

## 10. RAG indexing results

Configured code default: `nvidia/nemotron-3.5-embed-1b:free`, 2048 dimensions.
The actual combined development launcher started the polling worker in the
isolated browser run. Confirmation created jobs, and the real worker processed
them. **Processing did not mean success**: both browser report jobs ended as
`superseded`, with **zero embeddings**.

The independent failing regression records unchanged source version, a changed
document hash after commit, and a reloaded SQLite timestamp without timezone.
See [automatic-indexing.json](artifacts/automatic-indexing.json).

An explicitly separate test enqueues already committed confirmed reports through
the existing enqueue service. Two controlled 2048-dimensional vectors are stored
and queried successfully. It preserves the failed automatic jobs; it does not
rewrite them or claim the normal automatic workflow succeeded. Existing approved
clinical-visit worker tests also pass with fixtures/SQLite. PostgreSQL storage,
locking and fresh migration replay remain blocked.

## 11. RAG retrieval results

Actual query path in `rag_service.py`: PostgreSQL executes cast-to-`VECTOR(2048)`
cosine distance (`<=>`) for visit/report rows. SQLite deliberately loads the
eligible candidates and computes cosine in Python.

**Only the SQLite branch executed here.** The controlled retrieval evidence has
two stored vectors, dimensions `[2048, 2048]`, expected similarities 1.0 and 0.0,
opaque returned report IDs and successful patient scoping. See
[rag-sqlite-evidence.json](artifacts/rag-sqlite-evidence.json). These vectors prove
storage/scoping/ranking mechanics only, not Nemotron semantic quality. No ordinary
SQL result or SQLite score is represented as a real pgvector result.

Structured SQL retrieval is separately verified through the Doctor tools and is
appropriate for report/date/document questions. Not every Doctor question uses RAG.

## 12. Browser E2E results

All twelve final scenarios passed through actual application routes:

| ID | Actual scenario | Level | Status |
| --- | --- | --- | --- |
| UI01 | Reception login; patient and visit form submission | 4 | PASS |
| UI02 | Synthetic file chooser upload; prescription; QR display | 4 | PASS |
| UI03 | QR activation; initial-call navigation | 4 | PASS |
| UI04 | Initial fake-media voice call; real WebSocket/VAD; review navigation | 4 | PASS |
| UI05 | Review confirmation; 6/10/CBC/provenance persisted | 4 | PASS |
| UI06 | Doctor login; chat submission; real tool result cards | 4 | PASS |
| UI07 | Patient selection; protected prescription modal | 4 | PASS |
| UI08 | Scheduling proposal; explicit confirmation | 4 | PASS |
| UI09 | Notification; injected due clock; follow-up entry | 4 | PASS |
| UI10 | Follow-up voice; distinct review; 3/10 report; unchanged initial report | 4 | PASS |
| UI11 | Three-turn Doctor Voice; document modal; resume and cleanup | 4 | PASS |
| UI12 | Injected browser connection failure; displayed error; successful login retry | 4 | PASS |

Final run: **zero uncaught JavaScript runtime errors**, 98 sanitized voice protocol
events, seven patient STT fixture calls and three doctor STT fixture calls. Auth
and clinical API requests were **not** intercepted with fake responses; the
backend is real. Only the explicit UI12 network fault is injected at the browser
request boundary. No screenshot/HAR containing tokens or complete medical records
was retained.

The current voice orb is local SVG-projected ribbon geometry in
`careloop-voice-orb.tsx`. Sketchfab-named compatibility modules re-export it.
The live UI does not rely on a remote Sketchfab model. Calls and cleanup passed;
this task did not assess visual styling or redesign the orb.

## 13. Automated summary and reproduction

| Category | Executed | PASS | FAIL | BLOCKED | SKIPPED |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pytest cases | 257 | 256 | 1 | 0 | 0 |
| Node unit cases | 6 | 6 | 0 | 0 | 0 |
| Offline frontend scripts | 11 | 11 | 0 | 0 | 0 |
| Browser scenarios | 12 | 12 | 0 | 0 | 0 |
| TypeScript/lint commands | 2 | 2 | 0 | 0 | 0 |
| Real PostgreSQL verification group | 0 | 0 | 0 | 1 | 0 |
| Live provider groups | 0 | 0 | 0 | 0 | 4 |
| **Total verification entries** | **288** | **287** | **1** | **1** | **4** |

Counts are heterogeneous verification entries, not a fabricated count of unit
assertions. Retries and focused reruns are not double-counted. The pytest/Node-unit/
browser subset comprises 275 cases/scenarios: 274 PASS and 1 FAIL. The remaining
13 executed entries are frontend/static command checks.

Final source hashes, counts and browser snapshot:
[summary.json](artifacts/summary.json). The additional `rag-evidence.xml` focused
rerun reproduced the same failure and successful post-commit control case.

From the repository root:

```powershell
conda activate careloop-ai
python scripts/run-isolated-backend-tests.py --tb=short --junitxml=A:/CareLoop/CareLoopAI/docs/testing/artifacts/backend-final.xml
python scripts/run-frontend-smoke-checks.py
npx tsc --noEmit
npx expo lint
python scripts/run-isolated-browser-e2e.py
python scripts/provision-disposable-postgres.py
python scripts/summarize-automated-e2e.py
```

The backend command intentionally exits nonzero for the preserved indexing
regression. The PostgreSQL probe returns BLOCKED when Docker is absent.
The browser runner requires installed Chrome and an existing cached Playwright
package; it discovers that package without adding application dependencies.
It refuses occupied test ports. It creates/cleans its own API+worker and Expo
processes, uses generated fixture files, and never reads a persistent database
connection for its database. Do not replace its generated URLs with backend `.env`.

For actual PostgreSQL work, install/start Docker Desktop with a Linux-container
engine and rerun `provision-disposable-postgres.py`. Its optional branch creates a
uniquely labelled container with tmpfs data and a loopback-only port, checks that
identity before starting it, verifies a unique SQL marker and empty schema before
running Alembic, and removes only that labelled container afterward. That branch
was **not executable or verified on this host**. It is a provisioning/migration
probe, not yet a substitute for application pgvector acceptance. Do not run
migrations against the configured Neon connection.

## 14. Failures, infrastructure corrections and suggested fixes

### APP-01 — unchanged report automatic job becomes superseded

- **Test:** `test_system_automatic_indexing_preserves_unchanged_report_job`.
- **Expected:** confirmed unchanged report job reaches `ready`, one linked vector.
- **Actual:** `superseded`; message `A newer confirmed report exists`; no vector.
- **Reproduction:** isolated pytest runner with `-k system_automatic_indexing`;
  create/activate patient through real routes, collect/confirm story, invoke the
  existing worker, assert job state.
- **Locations:** `onboarding_manager.py:658–660` enqueues before commit;
  `patient_report_document_service.py:41–42` serializes timestamps with
  `.isoformat()`; `patient_report_indexing_service.py:96` rejects changed hashes.
- **Likely cause:** aware Python default datetime during enqueue vs naive SQLite
  datetime after reload changes JSON/hash without a clinical source change.
  Evidence confirms equal versions, changed hashes and a naive reloaded timestamp.
- **Severity:** P1 for isolated automatic-indexing acceptance; PostgreSQL impact
  **unknown**, not asserted to affect Neon.
- **Suggested targeted fix:** canonical UTC timestamp serialization before hashing;
  regression across commit/reload on both SQLite and isolated PostgreSQL. Do not
  remove stale-version/hash protection. **Not implemented in this testing task.**

### ENV-01 — initial Metro development graph failure

- **Expected:** login page and subsequent SSR navigation load.
- **Actual initial attempt:** `Requiring unknown module "857"` in Expo SSR; Doctor
  login-page request returned HTTP 500. No patient records were created in that run.
- **Evidence:** `browser-initial-attempt.json` and `expo-initial-attempt.log`.
- **Location:** Expo's `getStaticRenderFunctions.js:147` / generated renderer graph.
- **Likely cause:** stale/shared development module/cache state. It is an Expo
  development-runtime limitation, not an authentication failure proved here.
- **Severity:** P2 development reproducibility.
- **Test-infrastructure correction:** dedicated new Metro cache per run, cleared
  startup, detached stdin/CI mode and adequate cold-build waits. Final browser
  acceptance passed. Product startup/SDK behavior was not changed; recurrence in
  other development sessions is not ruled out.

### TEST-01 — CORS test depended on undeclared local configuration

- **Baseline:** 253 PASS, 1 FAIL; LAN preflight expected HTTP 200 with default
  localhost-only settings. See `backend-baseline.xml`.
- **Cause:** test infrastructure/configuration, not proof of a production defect.
- **Correction:** `backend/tests/test_cors.py` supplies an explicit isolated LAN
  middleware fixture and restores the original middleware afterward. The remote
  unlisted-origin denial remains tested. Product CORS defaults were not broadened.
- **Final:** both CORS tests PASS in the complete suite.

Early test-authoring errors (route prefix, request-ID minimum length, protocol
ready event, duplicate text selectors and scripted model argument selection) were
corrected in test code. Intermediate artifacts are retained for provenance and
are not counted as outstanding application failures or extra final tests.

Missing Docker/PostgreSQL/WSL is an environment blocker, not an application bug.
No external provider outage, credit availability or live rate limit was tested.

## 15. Remaining tests that could not genuinely be automated here

- **Real PostgreSQL/pgvector:** unavailable runtime; migration replay, actual
  application `<=>` query execution, PostgreSQL transaction/locking behavior and
  automatic indexing on that database remain BLOCKED.
- **Real external provider integration/quality:** explicitly prohibited in this
  phase. Whisper recognition, GPT-OSS selection/extraction quality, actual
  ElevenLabs delivery and Nemotron semantic quality remain SKIPPED.
- **Physical Android/iOS acceptance:** real microphones, speakers, permission UX,
  interruptions/backgrounding, hardware QR scanning and device audio routing
  require actual hardware. Fake Chrome media does not establish these results.

No manual checklist is being substituted for automatable tests. The actual API,
provider-boundary, browser and synthetic audio tests above were executed.

## 16. Readiness and delivered files

**NOT READY for complete end-to-end AI Model Evaluation.** Close APP-01 in a
separate targeted task and obtain isolated PostgreSQL/pgvector evidence before
treating the entire indexing/retrieval chain as verified. The tested clinical,
voice-orchestration and UI workflows provide a reusable foundation for that work.
No subsequent AI evaluation was started.

Created: `backend/tests/system_runtime.py`, `backend/tests/test_system_e2e.py`,
`tests/e2e/careloop.mjs`, `scripts/isolated-system-server.py`,
`scripts/run-isolated-browser-e2e.py`, `scripts/run-frontend-smoke-checks.py`,
`scripts/provision-disposable-postgres.py`, `scripts/summarize-automated-e2e.py`,
this report and its sanitized artifacts. Modified: the CORS test fixture and the
README testing link. Application files, existing records, model choices,
credentials, migrations and the existing working tree were preserved.
