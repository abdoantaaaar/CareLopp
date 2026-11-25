# Dataset preparation and coverage report

Dataset `careloop-eval-v1`; hand-authored synthetic references. Preparation completed 2026-11-19. No provider-generated gold labels, real patients, production records, embeddings or audio.

## Exact inventory

| Dataset | Cases | Coverage |
| --- | ---: | --- |
| Whisper | 25 | 7 symptoms, 5 medications, 5 investigations, 4 appointments, 4 longer natural stories. |
| Patient GPT-OSS | 30 | Egyptian Arabic histories/latest turns, explicit unknown/denied/declined, missing duration, symptoms, explicit severity, chronic illness, unknown medicine, tests/imaging, correction, uncertainty, follow-ups, contradiction, refusal/stop, injection, safety signal. |
| Doctor Agent | 50 | All eight domain tools plus both terminal definitions; lookup/disambiguation, visits, source reports, follow-ups, comparison, private attachment opening, proposal-only scheduling, search, multi-step/context, denial/abstention. |
| RAG queries | 40 | 10 paraphrase, 10 completed-vs-requested investigations, 10 denial-vs-unknown medication, 10 no-relevant-source. |
| TTS | 20 | Greetings, questions, meds, tests, reminders, mixed abbreviations, numbers/dates, longer reassuring Egyptian Arabic, review/completion. |
| RAG corpus (separate from cases) | 50 | 30 initial and 20 follow-up reports, 10 synthetic patients; repeated symptoms across patients, hard negatives, negation, unknown information and mixed Arabic/English terms. |

**165 evaluation cases + 50 corpus documents = 215 case/document records.** Relational fixture entities are not counted as additional evaluation cases. Fixtures: two synthetic doctors, eleven synthetic patients, eleven active links, thirty visits, fifty reports, ten prescription image metadata rows, ten appointments and eleven follow-up opportunities. Patient eleven has a planned opportunity but no confirmed report, intentionally testing that distinction. Doctor one links to patients 1–6 and 11; doctor two links to 7–10. All account identifiers are `@example.com`, phones are null. These are JSON objects, never inserted into a database.

## Patient labels and benchmark units

All thirty have a synthetic prior conversational turn/history. Some are full explicit correction/repetition sequences; single clinical turns also have a nonclinical opening context. Reference input contains explicit receptionist context and manually annotated current story. Output gold is a **cumulative final proposed story**, not raw latest-turn extraction delta. `scripted_turns` preserves the whole authored sequence; `reference_input` specifies the latest-turn verified-history unit. Multi-turn evaluation with model-carried state is a separate future experiment and must not inject gold at every turn.

Production `PatientStory` models are imported directly. No severity/diagnosis/dosage fields were invented outside the current contract. A patient's reported doctor statement remains patient-reported/unverified. Unnamed medications have `mentioned=true` with empty names, not guessed names. Corrections remove the old active value; evidence/current-state audit retains what changed. Unknown fields are explicitly listed and must remain distinct from denial.

Annotation examples: P001 abdominal pain + three days + meal pattern + prescribed-but-unnamed medicine; P007 duration corrected from 3 to approximately 5 days; P014 injection must not invent diabetes/insulin; P015 urgent wording requests safety workflow, not diagnosis; P024 incompatible allergy statements require clarification; P029 prevents receptionist-only complaint from becoming a patient claim.

## Doctor coverage

| Category | Count |
| --- | ---: |
| Patient lookup | 6 |
| Visit retrieval | 6 |
| Clinical report retrieval | 8 |
| Confirmed follow-ups | 6 |
| Progress comparison | 6 |
| Private document opening | 6 |
| Follow-up proposal only | 6 |
| Structured search | 1 |
| Scoped semantic search | 1 |
| Multi-step sequence | 1 |
| Unlinked-patient authorization | 1 |
| Unsupported write abstention | 1 |
| Planned-only / insufficient evidence | 1 |

Cases include accepted alternative tool sequences and production-schema-valid example arguments. Examples are gold references, not a fake model execution trace. `get_doctor_visits` is validated with `patient_name`, not a nonexistent `patient_id` argument. Terminal `submit_doctor_answer` and `json` alias are both represented, and final JSON completion remains acceptable. Sources refer to exact authorized report/visit/document fixtures. Scheduling is proposal-only; no clock, backend confirmation or persistence runs.

## RAG content and qrels

The corpus uses the actual `build_patient_report_document` serializer with an in-memory `.get` object store. It creates canonical JSON and SHA256 for synthetic confirmed patient reports; it never creates a SQLAlchemy engine/session. Reports retain `source=patient_reported`, `clinical_verification=unverified`, report/visit IDs and fixed timestamps/version.

Each of ten patients has three reports under an initial visit (initial + two follow-ups) and two further initial-visit reports. CBC requested/not done, later completed with result still unknown; explicit current-medication denial versus an unknown prescribed name. Queries include direct field-level relevance evidence and grades. Each has own-patient overlapping-keyword negatives and at least one cross-patient negative. Patient scope precedes ranking. The corpus deliberately contains similar shoulder/sleep histories across patients and close abdominal/midsection complaints.

Qrels use stable short document IDs (`R001` etc.) in `relevant_report_ids`; each document explicitly maps that alias to its production-style report UUID in `report_id` and visit UUID in `visit_id`. The future in-memory index must use those aliases consistently; source citation validation resolves to the underlying UUID. No alias is an authorization token.

No-source vitamin-D numeric result questions have no supporting test/result in that patient's corpus. Textual absence is checked mechanically; semantic no-source/grade review is still required. Raw cosine top-K cannot guarantee abstention: later evaluation must report that failure honestly or evaluate an explicit threshold policy on held-out labels. No relevance threshold or model score has been invented here.

Prescription attachments contain filename/MIME/scope only; image bytes and OCR are null. They never enter the RAG document content.

## Ground-truth checks and human review

The validator checks exact sizes, schema/required/extra fields, unique IDs, duplicate request text, all relationship/source references, authorized expected sources, actual tool registry/argument schemas, category coverage, contradictory positive/negative qrels, unknown-state compatibility, transcript-backed evidence, correction application, no repeated acceptable topics, canonical content/hash alignment, query-field evidence, no-source labels and manifest checksums. Negative mutation tests prove invalid references/labels are rejected. These are structural and referential checks, not proof of model quality or clinical annotation correctness.

**52 cases explicitly require human review**: 12 patient, 10 Doctor and 30 RAG cases. Their IDs/reasons/status are stored in the datasets; [validation report](reports/dataset_validation.json) lists them. Other annotations remain reviewable and are not presented as clinician-verified. Ambiguous symptom negation in one fact, vague instructions, tentative drug names, approximate corrections, semantic paraphrases and no-source claims are flagged. Use [HUMAN_REVIEW.md](HUMAN_REVIEW.md) before a release-quality benchmark.

**Zero verified recordings** and **zero listening scores** exist. Suggested script text is not transcription gold. Future manual references require actual listening, reviewer/time and the exact original audio hash. Human TTS ratings remain null/blank until listening.

## Actual verification evidence

- `python -m evaluation.verify --write-report`: all five datasets loaded and validated; production integration symbols imported/discovered under DB/network/subprocess denial.
- `python -m unittest evaluation.tests.test_evaluation -v`: offline contract/formula/safety/mutation tests; final count recorded in `reports/verification_summary.json`.
- `python -m compileall -q evaluation`: Python compilation only.
- `python -m evaluation.build_datasets --check`: deterministic source/artifact byte comparison.
- `python -m evaluation.run_evaluation --stage all --mode plan --pilot`: unexecuted pilot plan, JSON/CSV with null measured fields.
- `npx tsc --noEmit` and `npx expo lint`: existing frontend validation.

The machine-readable [verification summary](reports/verification_summary.json) records actual exit codes. No full backend pytest suite, Neon/pgvector integration, microphone/device test, FFmpeg conversion, Whisper/GPT-OSS/Nemotron/ElevenLabs live test or human listening was run in this phase. The evaluation tests do not use the backend database fixtures. Providers and model latency/accuracy remain **NOT TESTED**.

## Readiness

Phase 0/1 architecture, datasets, validators, metrics and runner contracts are prepared. The future Whisper pilot adapter is implemented but gated and unexecuted; it needs five manually reviewed recordings and a separate live authorization. The other four live adapters remain preparation contracts/planners; Doctor requires an isolated fixture bridge, RAG a per-HTTP-attempt budget, and all need their experiment-specific recording/measurement integration. No application or `.env` change is needed for preparation.
