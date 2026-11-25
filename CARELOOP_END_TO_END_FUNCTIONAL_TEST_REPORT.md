# CareLoop — End-to-end functional test report

Audit date: **2026-11-14, Africa/Cairo**. This report describes executed checks, not intended capabilities.

**Overall: PARTIALLY VERIFIED.** Safe automated integration checks cover the core workflows. The complete receptionist → QR → real patient voice → confirmation → doctor tools → scheduled follow-up scenario has **not** been performed through live accounts/providers in this audit. It must not be marked PASS on the strength of mocked tests.

The accompanying direct UI request explicitly authorized fixing the orb. Only that presentation layer and test/documentation tooling were changed. No clinical business logic, AI model, provider, database schema, migration, or clinical record was changed. No live Groq, OpenRouter or ElevenLabs request was initiated by audit commands. No patient was created in Neon.

## 1. System readiness

| Check | Executed result | Scope |
| --- | --- | --- |
| FastAPI `/health` | HTTP 200 | Live development API liveness |
| FastAPI `/health/database` | HTTP 200 | Read-only `SELECT 1`; configured Neon reachable |
| Expo `/status` | HTTP 200 | Metro reachable; page rendering checked separately |
| Database dialect/transport | PostgreSQL, SSL requested | Configuration inspected without credentials/host details |
| Migration version | `0010_patient_followup_rag` | Read-only query of `alembic_version`; **no migration applied** |
| Required tables | Present | `patient_records`, `patient_onboarding_sessions`, `patient_reported_visit_reports`, `patient_follow_up_opportunities`, `visit_embeddings`, `rag_indexing_jobs` |
| Runtime environment | `development` | Existing configuration preserved |
| Feature flags | RAG, answer generation, Doctor Agent enabled | Configuration only; not proof of provider success |
| Auto-create tables | Disabled | No startup schema creation requested |
| Groq/OpenRouter/ElevenLabs credentials | Presence confirmed | Values never printed; validity/credit balances not tested |
| GPT-OSS | Groq, `openai/gpt-oss-120b` | Existing model unchanged |
| Whisper | `whisper-large-v3` | Existing model unchanged |
| Embeddings | `nvidia/nemotron-3.5-embed-1b:free`, 2048 dimensions | Existing configuration unchanged; no live embedding call |
| Current LAN CORS | `http://192.168.100.9:8087` returned 200 | Actual development preflight, without credentials |
| Untrusted CORS | `https://untrusted.example` returned 400 | Actual development preflight |

`backend/app/cli/dev_server.py` explicitly starts FastAPI plus the indexing loop when RAG is enabled. Its loop drains both approved-visit jobs and confirmed-patient-report jobs. The existing combined development launcher is running. **Starting plain Uvicorn alone does not start that loop.** No live indexing job was deliberately enqueued or processed for this audit; worker/provider/storage E2E is not newly verified.

PowerShell startup commands, each in its own terminal:

```powershell
# Backend + existing visit/report indexing worker
conda activate careloop-ai
cd A:\CareLoop\CareLoopAI\backend
python -m app.cli.dev_server

# Frontend, repository root
cd A:\CareLoop\CareLoopAI
npx expo start --clear
# Press w, or open http://localhost:8081 for Web.
```

Do not run a second backend on port 8000. These commands are for development; no production configuration was changed.

## 2. Receptionist workflow

**Automated API verification: PASS in isolated SQLite. Live UI scenario: NOT TESTED.**

`test_step1_visit_workflow.py` checks patient-reported intake, existing-record reuse, assigned-doctor scope, visit/prescription linkage, follow-up idempotence, and denial of patient access to staff functions. `test_prescription_workflow.py` checks front/back uploads, existing-patient reuse, clinic scope, QR activation, and image authorization. Provider operations are mocked where needed.

Manual preparation uses **كريم سامي**, a new completely synthetic patient created by the operator through Receptionist UI only. Use the clinic's authorized test doctor, a unique synthetic email such as `kareem.sami.<run>@example.com`, and no real contact information. Leave the optional phone empty when supported. Do not reuse a real patient's record.

1. Sign in with an existing authorized Receptionist account; no credentials are supplied or invented here.
2. Open **تسجيل زيارة جديدة** (`src/app/reception/visit/new.tsx`). Search first to avoid duplicate synthetic records; create كريم سامي if this test run is new.
3. Select the test doctor, record **ألم في البطن** as the patient-reported reason, and save the initial visit.
4. Use **إضافة روشتة لهذه الزيارة** to attach an image containing only synthetic content.
5. Generate/view the clinic-issued QR invitation and privately record only opaque test record/visit references.
6. In the patient's file, verify the visit, prescription, and selected doctor are linked to this same record.

Expected API path: `/api/v1/workflow/visits`, Receptionist prescription/activation routes under `/api/v1/reception`. No automatic Neon creation was executed.

## 3. Patient activation

**Automated API verification: PASS in isolated SQLite. Live QR/camera/device: NOT TESTED.**

Tests cover claiming an existing patient record, no duplicate record, valid subsequent login, expired/revoked/invalid QR denial, concurrent redemption, activation rate limiting, and cross-account prescription denial.

Manually open the QR activation flow, validate the invitation, choose the synthetic account's email/password, and activate. Sign in as the patient and open **روشتاتي**. Check that the existing prescription appears and the clinic's patient count did not grow by an extra duplicate record. Keep QR tokens and passwords out of screenshots and logs. Camera scanning and mobile deep links still require device testing.

## 4. Initial patient voice call and extraction

**Automated service/WebSocket verification: PASS with mocked AI and synthetic audio. Real microphone/STT/GPT-OSS/TTS chain: NOT TESTED in this audit.**

Existing components remain `speech_to_text.py`, the patient-story service/prompts/Pydantic schemas, `PatientOnboardingConversationManager`, the onboarding WebSocket routes, and ElevenLabs service. Tests verify evidence-backed extraction, unknown/denied distinctions, no invented medication names, corrections, topic tracking, error preservation, idempotent requests, authorized WebSocket tickets, and structured-output rejection.

Manually open the patient's initial session and explicitly start voice. Let the existing question policy choose its own questions; do not substitute a scripted assistant. Provide these synthetic answers only when relevant:

| Topic | Patient statement |
| --- | --- |
| Initial story | أنا بقالي تلات أيام بطني بتوجعني، والوجع بيزيد بعد الأكل. |
| Severity | الوجع حوالي ستة من عشرة. |
| Investigation | الدكتور طلب مني صورة دم كاملة، بس لسه ما عملتهاش. |
| Medication | الدكتور كتبلي علاج بس أنا مش فاكر اسمه. |
| Follow-up | قالي أرجع بعد أسبوع. |

Check that the draft preserves the duration, post-meal pattern, 6/10 severity when reported, CBC not yet performed, and an unnamed medication. An unknown medication must not gain a fabricated name/dose. Doctor statements repeated by the patient must remain unverified patient reports.

## 5. Report review and confirmation

**Automated isolated persistence: PASS. Live Neon workflow: NOT TESTED.**

`test_onboarding_confirmation.py` checks ownership, stale-write rejection, review changes, idempotent completion, and preserving clinician-authored notes. The full mocked follow-up integration test verifies a separately confirmed report and unchanged initial report.

Manually finish the initial conversation, open the new report review screen, verify/correct the extracted values, and confirm once. Reopening should show a confirmed patient-reported report tied to the original patient and visit. It must not appear as a clinician-approved diagnosis. In **Timeline**, verify its type, date and provenance. No claim about new Neon persistence is made until this manual scenario is completed.

## 6. Doctor Agent and tool trace

The current implementation is **hybrid**:

- `DoctorAgentService._run_doctor_agent_request` calls `_handle_direct_read_request` first (`doctor_agent_service.py`, around lines 743–756 and 890 onward). Authorized prescription opening and certain latest-report requests can return through deterministic Python paths without a model round trip.
- The remaining enabled agent path calls `_complete` with registered definitions, `tool_choice="auto"`, and `parallel_tool_calls=False` (around lines 1160–1175).
- Returned tool calls are parsed/validated, executed through `DoctorAgentToolExecutor.execute`, appended as tool-result messages, and the loop can request sequential tools using previous results (around lines 789–869).
- The terminal answer and citations are validated against actual authorized results. A generated ID cannot expand access.

Isolated tests explicitly cover tool definitions reaching the installed SDK, model-directed sequential calls with injected model responses, invalid names/arguments, unauthorized patient access, source checks, bounded recovery, and shared text/voice service entry points. **These prove the protocol and authorization implementation, not real GPT-OSS accuracy or live tool choices.**

### Manual tool matrix

| Scenario | Expected valid tool(s) or authorized fast path | Actual live model-selected tool | Execution/final answer/source status |
| --- | --- | --- | --- |
| A. مين المرضى اللي عندي؟ | `list_doctor_patients` | NOT TESTED | Isolated executor/model-loop tests PASS; live NOT TESTED |
| B. مين آخر مريض جالي؟ | `get_doctor_visits` | NOT TESTED | Isolated tests PASS; live NOT TESTED |
| C. مين المريض اللي كان بيشتكي من وجع بطن بعد الأكل؟ | `search_patient_reports`, possibly patient-list resolution first | NOT TESTED | Structured/semantic selection and scope tested with mocks; live NOT TESTED |
| D. كريم سامي كان بيعاني من إيه؟ | Patient resolution plus `get_patient_reports` / `search_patient_reports` | NOT TESTED | Isolated evidence/source tests PASS; live NOT TESTED |
| E. كريم عمل آخر متابعة إمتى؟ | `get_patient_followups`, or latest-report fast path when matched | NOT TESTED | Latest confirmed follow-up tests PASS; live NOT TESTED |
| F. حالة كريم اتحسنت ولا لأ؟ | `compare_patient_progress` with appropriate confirmed reports | NOT TESTED | Authorized executor test PASS; real comparison wording/accuracy NOT TESTED |
| G. هاتلي آخر روشتة لكريم. | `get_patient_documents`, possibly deterministic open path | NOT TESTED / may legitimately bypass model | Trusted UI-action and attachment tests PASS; real modal NOT TESTED |
| H. اعملي متابعة لكريم بعد يومين. | `propose_patient_followup` | NOT TESTED | Proposal-without-write tests PASS; live NOT TESTED; **do not confirm this additional schedule** |

Different authorized tool sequences may be valid. Do not manufacture a model-selected-tool result when Python handled the request directly. Existing logs include tool-round counts, timing, and sanitized failure categories; they are not a complete successful-tool-name audit trail. For a manual trace, inspect only the tool name, validation result, round number and opaque source references in a local debugger at `_tool_call_parts` / `execute`. Never save raw arguments, medical results, transcripts, credentials or tickets in logs. If the trace cannot be observed safely, mark that matrix field NOT TESTED.

## 7. Doctor-scheduled follow-up

**Isolated proposal/confirmation/persistence/notification: PASS. Live one-minute schedule: NOT TESTED.**

Ask **اعملي متابعة لكريم سامي بعد دقيقة.** Check that it produces a proposal and confirmation card, not an already-saved schedule. Manually confirm this one intended test schedule. The frontend then calls `POST /api/v1/doctor/assistant/followups`. Verify one opportunity and one in-app notification; repeat refresh/return without generating duplicates. Do not confirm the later two-day proposal from matrix H.

Tests cover no writes from the proposal tool, explicit doctor confirmation, role restrictions, report ownership, idempotence, and patient notification. No follow-up schedule was written to Neon by this audit.

## 8. Patient follow-up and Timeline

**Isolated injected-clock/manager/report/Timeline integration: PASS. Real timed call: NOT TESTED.**

Return to the same synthetic patient's dashboard, open notifications and the follow-up action, and verify the displayed due date/time. Availability is based on the existing clock abstraction. No server/database timestamp was changed. In-app notifications do not imply background push delivery, and no microphone or call should start automatically.

When available, explicitly start the follow-up. Say:

- الحمد لله وجع البطن خف شوية.
- بقى تلاتة من عشرة بدل ستة.
- لسه ساعات بيوجعني بعد الأكل، بس أقل من الأول.
- لأ، لسه ما عملتش التحليل.

Check that questions use the prior confirmed report, that the review form contains this **new** conversation's values, and that confirmation creates a distinct follow-up report. The original report must remain unchanged. Both must appear in Timeline with their own types/dates and unverified patient-report provenance. `test_followup_call_review_confirmation_timeline_and_doctor_tools_are_connected` verifies this chain with an injected manager and isolated persistence, including retrieval by the assigned doctor.

## 9. Doctor Voice, prescriptions, chat and local orb

Text uses `/api/v1/doctor/assistant/answer`. Doctor Voice authenticates through a short-lived ticket and `/api/v1/doctor/assistant/voice`; both invoke the same DoctorAgentService. Tests cover patient context, prescription voice aliases, trusted modal actions, recoverable provider errors, audio replay, two-turn listening recovery, and closing a call.

Manually repeat this continuous dialogue after the follow-up is confirmed:

1. مين آخر مريض جالي؟
2. طب كان بيعاني من إيه؟
3. طب عمل آخر متابعة إمتى؟
4. طب اتحسن ولا لأ؟
5. افتحلي الروشتة بتاعته.

Verify the selected patient remains the same, each answer cites the correct authorized report, the prescription image actually opens, and voice remains usable after closing it. Record STT text accuracy and latency privately using synthetic data; do not infer live success from transport mocks.

### Directly requested orb fix

The active UI now uses **CareLoopVoiceOrb**, an original local parametric 3D ribbon projected through `react-native-svg`. It is **not the exact Sketchfab asset**. Removing the hosted player entirely eliminates its loading interstitial, black rectangle, branding, click-to-pause UI, and external requests without cropping/masking or bypassing account restrictions.

The initial geometry is synchronous; once the app screen renders, the visual needs no further network/model load. App JS/font startup still takes its normal time. Idle loops; listening freezes; processing and actual audio playback select their existing visual states. Background/reduced-motion pauses animation. Updates are bounded to 24fps. Welcome, Doctor Voice, and Patient initial/follow-up voice reuse the same component. No AI logic was changed.

Offline SSR/geometry tests PASS. Final browser acceptance at **390×844** PASS with intercepted synthetic login/state endpoints, a mocked voice WebSocket, a fake microphone, and a previously generated synthetic MP3 reused from disk. Measured hosted requests: **0**. No iframe/loading text was present. Listening and reduced-motion freeze/resume checks passed; cached-file playback completed and returned to listening. The visual center was Y=384px and the chat button retained its 29px radius. This is a real frontend-render/playback test with mocked backend/device inputs, not live clinical E2E. Screenshots are ignored local artifacts under `.expo/orb-visual-test/`.

Android/iOS physical-device behavior and performance remain NOT TESTED, though the shared renderer uses the SDK-58-compatible installed `react-native-svg` module. No new dependency was added.

## 10. Executed automated checks

| Check | Result | Evidence boundary |
| --- | --- | --- |
| Entire backend suite in fresh temporary SQLite, outbound sockets blocked | **253 passed, 1 failed**, one deprecation warning | 254 cases; no backend `.env`, no existing test DB reused; failure detailed below |
| Focused CORS without local env configuration | 1 passed, 1 failed, 252 deselected | Reproduces the suite's configuration dependence |
| Focused CORS with explicit test-only LAN regex | **2 passed**, 252 deselected | Process-local fixture; no application config changed |
| TypeScript `npx tsc --noEmit` | PASS | Static validation |
| Expo `npx expo lint` | PASS | Static validation |
| Expo Web export to `.expo/local-orb-final-export` | PASS | Current production Web bundle compiled; cold-cache fallback warning did not fail the export |
| `check-token-storage.mjs` | PASS | Web memory/native storage ports |
| `check-hands-free-call.mjs`, `check-onboarding-voice.mjs` | PASS | State/VAD/mocked and source checks; no real STT |
| `check-onboarding-review.mjs` | PASS | Review behavior and bounded history |
| `check-patient-dashboard.mjs` | PASS | Dashboard action policy / server-gated test mode |
| `check-doctor-voice-loop.mjs`, `check-doctor-voice-socket.mjs` | PASS | Mocked playback and WebSocket recovery |
| `check-voice-reliability.mjs`, `check-chatbot-ui.mjs` | PASS | Timing/container and source checks |
| `check-voice-orb.mjs` | PASS | Synchronous SSR geometry, no external URL/iframe/loading UI, state speeds and projection bounds |
| Isolated mobile-size browser: local orb, chat launcher and cached-audio playback | PASS | Zero hosted requests, no real account/microphone/provider calls; final clean Expo instance |
| `check-sketchfab-orb.mjs` | PASS | Historical SDK/controller checks plus new local-orb test; hosted code is no longer mounted |
| Real AI provider evaluation | NOT TESTED | Prohibited from automatic execution by this task |
| Live Neon clinical scenario | NOT TESTED | Must be performed manually through authorized UI |

Safe full-suite command, from the repository root:

```powershell
conda activate careloop-ai
python scripts/run-isolated-backend-tests.py
```

The runner creates a unique disposable folder under `.expo`, clears provider credentials in its own process, blocks non-loopback socket connections, runs tests with their SQLite fixtures, disposes the SQLAlchemy pool, and removes only that disposable folder. Initial runner cleanup encountered a Windows open-handle error after pytest finished; the runner now releases the pool first, and focused reruns completed cleanup correctly. No important local database was overwritten.

To reproduce the configuration dependence without editing `.env`:

```powershell
python scripts/run-isolated-backend-tests.py -k development_cors
# Expected current result: one failure without a test-only LAN regex.
$env:ALLOWED_ORIGIN_REGEX = '^http://(localhost|127\.0\.0\.1|192\.168\.100\.9)(:\d+)?$'
python scripts/run-isolated-backend-tests.py -k development_cors
# Observed: 2 passed. This variable applies only to this terminal/process tree.
Remove-Item Env:ALLOWED_ORIGIN_REGEX
```

## 11. Confirmed issues and recommended follow-up

| Feature | Observed failure / cause | Relevant location | Severity / action |
| --- | --- | --- | --- |
| Hosted orb startup | Sketchfab loading screen and logo could not be removed by current embed entitlements | Former hosted Web component | User-authorized UI fix implemented: active visual is now local, not a hosted player |
| Independent CORS test | Expects LAN origin to pass without supplying `allowed_origin_regex`; default Settings only allows localhost | `backend/tests/test_cors.py:16`, `backend/app/core/config.py`, test fixture | P2 test reproducibility issue. Add explicit CORS settings/dependency fixture in a separate targeted change; **not silently fixed here**. Current configured server passes LAN and denies remote origin |
| Metro development rendering | Observed `Got unexpected undefined` / `Requiring unknown module` after long-running HMR/module changes; an isolated page probe returned 500 | Metro development graph / SSR cache | P2 development-runtime issue. Restarted Expo with `--clear`, without an automatic browser launch. Final full frontend fixture test passed; recurrence under future HMR edits is not ruled out. No dependency reinstall or application config change made |
| Successful tool trace | Logs show round counts but not a complete name-by-name successful tool audit | `doctor_agent_service.py` logging around tool rounds | P2 auditability limitation. Use a local redacted debugger trace for manual testing; dedicated safe instrumentation can be added in a later task |
| Real voice/model quality | No current real STT/LLM/TTS extraction or clinical conversation executed | Existing provider services | NOT TESTED, not a confirmed defect. Manual synthetic evaluation remains required |
| Device coverage | No physical QR, microphone, audio route or SVG performance acceptance | Native application | NOT TESTED; use authorized synthetic accounts on actual devices |

## 12. Completion record for the manual scenario

The operator should fill this table after performing the steps above. Store only synthetic/opaque references; do not copy passwords, JWTs, QR tokens, keys or complete records into the report.

| Stage | Result now | Manual evidence to record |
| --- | --- | --- |
| Receptionist creates كريم سامي + initial visit + prescription + QR | NOT TESTED | Existing synthetic record reused or new unique test reference; linked doctor/visit checked |
| Patient activates without duplicate record | NOT TESTED | Same record reference, successful patient login |
| Initial real voice/extraction/review/confirmation | NOT TESTED | Confirmed report reference, expected fields/provenance checked |
| Doctor chat A–H and actual tool trace | NOT TESTED | Tool names/rounds, source correctness, correct abstentions |
| One-minute proposal confirmed once | NOT TESTED | One opportunity and one notification; proposal alone made no write |
| Patient starts and confirms follow-up | NOT TESTED | New report reference and original report unchanged |
| Timeline and doctor latest-report/progress retrieval | NOT TESTED | Both distinct reports visible with correct provenance |
| Continuous Doctor Voice + prescription modal + resume | NOT TESTED | Correct patient context, successful playback, image opens and call resumes |

**Final readiness:** infrastructure connectivity and isolated workflow implementation are verified within the bounds above. Full live functional acceptance remains **NOT TESTED / PARTIALLY VERIFIED**. Do not begin a claimed final AI-accuracy evaluation until the manual synthetic scenario and its tool/source checks have actually completed.

## 13. Subsequent icon-only UI request

Patient dashboard account/notification controls, four shortcut icon containers,
the follow-up card icon, and account-modal avatar/close control now use the
shared `radii.icon` circular token. The reusable `IconButton` uses it as well.
Action buttons and shortcut cards retain their previous rectangular shape.
This changes presentation only. TypeScript, lint, the dashboard-policy checks,
local-orb checks and mocked Doctor voice loop passed after the change.
An isolated 390px browser check confirmed all seven visible icon containers
(account, notifications, calendar, and four shortcuts) are circular. The test
used intercepted synthetic account/follow-up data and made no backend writes.
Screenshot: `.expo/orb-visual-test/patient-circular-icons.png`.

Files for this request: `src/theme/index.ts`, `src/app/patient/(tabs)/index.tsx`,
`src/components/patient-home-action-card.tsx`, and
`src/components/ui/icon-button.tsx`.

## 14. Patient QR / initial-call entry correction — 2026-11-14

The dashboard previously chose a scheduled follow-up before checking whether
the patient had confirmed an initial report. QR activation also navigated to
that dashboard. The initial call now takes precedence: QR activation navigates
directly to the conversation, and an unfinished initial session redirects from
the dashboard to the same session. Review-ready sessions go to review;
completed initial reports retain their follow-up dashboard. Continuing later
suppresses the redirect for that account in the current login session.

The small subtitle under "جلسة صوتية مع CareLoop" was removed. Initial entry
shows "عندك مكالمة أولى مع CareLoop" with "ابدأ المكالمة". No microphone or voice
socket starts automatically.

The onboarding layout now lets Expo Router discover its screens in its default
order. Redundant explicit screen ordering caused an internal
`ROUTE_NAMES_CHANGED` warning during the tested direct entry; the final browser
run asserted zero unhandled navigation actions in all three scenarios.

During startup the old Metro process had exited with `EMFILE`. A new
`metro.config.js` keeps Expo defaults and excludes the Python backend, uploads
and local browser/export folders from its file map. Frontend sources and
Expo-generated runtime files remain available. Expo restarted with a cleared
cache and two workers; the subsequent browser tests bundled successfully.

Executed after the routing changes:

- `npx tsc --noEmit`: PASS, exit 0.
- `npx expo lint`: PASS, exit 0.
- `node scripts/check-patient-dashboard.mjs`: PASS, including new-patient timer
  priority, resume-by-ID, review, completed/history and existing follow-up cases.
- `node scripts/check-hands-free-call.mjs`: PASS (offline state/VAD/source checks).
- `node scripts/check-onboarding-review.mjs`: PASS (offline behavior checks).
- Isolated Playwright check at 390×844: PASS for QR activation → initial call →
  continue later; login → existing initial session; completed initial → follow-up
  dashboard. All auth/clinical API requests used intercepted synthetic fixtures.
  QR created one mocked session, resume created zero, completed created zero;
  all three recorded zero automatic microphone requests/voice sockets and zero
  unhandled navigation warnings. No follow-up timer appeared before initial entry.
- Screenshot: `.expo/orb-visual-test/patient-initial-call-entry.png`.
- Running services: FastAPI `/health` and Expo `:8081/status` returned HTTP 200.

Files changed for this request: `src/app/auth/activate.tsx`,
`src/app/patient/onboarding/conversation.tsx`,
`src/app/patient/onboarding/_layout.tsx`,
`src/components/patient-home-action-card.tsx`,
`src/services/patient-dashboard.ts`, `scripts/check-patient-dashboard.mjs`,
`metro.config.js`, this report and `README.md`. The browser fixture runner is a
local ignored artifact at `.expo/orb-visual-test/check-patient-entry.mjs`.

These are frontend routing checks, not a new live QR/Neon/provider acceptance
test. No database changes, backend code changes, physical QR scan or live AI
provider calls were made for this request. Real-device microphone/playback and
the complete confirmed-report workflow still require manual testing.

## 15. Patient-entry Metro `EMFILE` correction — 2026-11-14

The supplied error identifies `EMFILE` while opening a file under Windows'
temporary `metro-cache` directory. `fetchThenEvalJs.js` is the route-bundle loader
reporting that failure, not the authentication endpoint. Before the fix, an
isolated activation-page request also reproduced an Expo server error:
`Requiring unknown module "59"`, before any registration request was made.
That damaged runtime was stopped and restarted after the cache fix.

The installed Metro transformer reads cached results **before** submitting
transforms to its worker farm. Expo's default binary cache uses asynchronous
file reads/writes without its own concurrency bound. The observed Windows
configuration selected eight workers, but reducing workers alone would not
bound cache reads. The final configuration now:

- Caps the Windows worker pools at two, including plain `npx expo start`.
- Wraps Expo's existing cache stores with one shared queue allowing at most 32
  outstanding get/set operations across the stores in that Metro instance.
- Retries only `EMFILE`/`ENFILE`, with 25ms and 75ms delays (three total attempts).
  Persistent errors and other error codes are propagated rather than converted
  into successful results. Failed operations release the queue slot.
- Preserves the existing store's values, misses, receiver and synchronous cache
  reset. Existing backend/upload/browser-artifact exclusions remain in place.

The final application still uses `web.output=server` and the original SDK 58
async-route defaults. No dependency, authentication, UI, backend or database
changes were needed for the final fix. No `node_modules` files were edited.

Final changed source files: `metro.config.js`, `scripts/metro-cache-store.cjs`,
and `scripts/metro-cache-store.test.cjs`. Documentation: `README.md` and this
report. The ignored browser fixture script was extended to check HTTP statuses,
JavaScript exceptions, failed bundles and repeated full-page reloads.

Executed with the final cache configuration:

| Check | Result |
| --- | --- |
| `node --test scripts/metro-cache-store.test.cjs` | 6 passed. Includes 2,000 mixed operations across two fake stores, exact concurrency limit, transient and persistent file-limit failures, queue recovery, cache values/misses/reset and unrelated-error propagation. No provider calls. |
| `npx tsc --noEmit` | PASS, exit 0 |
| `npx expo lint` | PASS, exit 0 |
| Dashboard, hands-free call and token-storage scripts | PASS; offline policy/state/source/storage checks |
| Cold-start isolated localhost browser | QR activation, initial-session resume and completed-initial dashboard all PASS |
| LAN browser, three rounds | 9 scenario runs PASS. Each page was fully reloaded before form submission. Zero JavaScript runtime errors, failed bundles, unhandled navigation actions, automatic mic requests or voice sockets. |
| `npx expo export --platform web --output-dir .expo/orb-visual-test/patient-entry-export/web` | PASS, including server renderer and 36 Web bundles |
| `npx expo export --platform android --output-dir .expo/orb-visual-test/patient-entry-export/android` | PASS, 2,238 modules and a 5.5MB Hermes bundle |
| Backend `/health` and LAN Expo `/status` after testing | Both HTTP 200; one listener each on 8000 and 8081 |

Browser commands used:

```powershell
node .expo/orb-visual-test/check-patient-entry.mjs
$env:CARELOOP_CHECK_URL = 'http://192.168.100.9:8081'
$env:CARELOOP_CHECK_REPEATS = '3'
node .expo/orb-visual-test/check-patient-entry.mjs
```

All browser auth/clinical requests were intercepted synthetic fixtures. These
results verify frontend entry/loading, not new account creation in Neon or real
voice/provider accuracy. No records were modified and no AI credits were used.
Physical-device playback/recording still requires manual testing. This is a
bounded Windows file-pressure fix, not a guarantee against unrelated future
Metro or operating-system resource failures.

The Expo server was restarted with `npx expo start --clear --lan --port 8081`.
Existing browser tabs must hard-refresh to discard the old runtime; native
clients should reload. Memory-only Web authentication requires signing in with
the existing account again, without trying to reactivate a claimed QR code.
