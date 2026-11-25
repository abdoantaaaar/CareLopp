# CareLoop — Step 2 / Task 2.2 Implementation Report

## Scope and architecture

Task 2.2 implements a reusable, non-persistent patient-story pipeline:

```text
Explicit synthetic/caller-supplied context
  -> existing Groq GPT-OSS structured extraction
  -> Pydantic v2 and transcript-evidence validation
  -> proposed in-memory story updates
  -> deterministic Python question policy
  -> existing Groq GPT-OSS follow-up wording
  -> validated Egyptian Arabic question or safe template fallback
```

The implementation reuses `GroqRagAnswerProvider.generate_text()` in
`backend/app/services/rag_answer_provider.py`. Its configured provider remains
`groq` and its configured model remains `openai/gpt-oss-120b`. No second LLM
client, provider, local model, database access, or persistence was introduced.

## Files created or modified

- `backend/app/schemas/patient_story.py` — strict patient context, story facts,
  doctor-reported information, corrections, extraction, proposed updates,
  policy, safety signal, follow-up, and composed result models.
- `backend/app/services/careloop_persona.py` — centralized versioned CareLoop
  patient-facing persona for this and future onboarding messages.
- `backend/app/services/patient_story_prompts.py` — separate versioned extraction
  and follow-up prompts plus untrusted-data message builders.
- `backend/app/services/patient_story_policy.py` — deterministic missing-topic
  policy, safe Egyptian templates, stop handling, and conservative safety signals.
- `backend/app/services/patient_story_service.py` — structured extraction,
  evidence checking, proposed in-memory merging, correction handling, safe
  follow-up generation, and the high-level processing service.
- `backend/tests/test_patient_story.py` — mocked provider tests and 20 varied
  synthetic Egyptian Arabic scenario cases.
- `backend/scripts/task22_live_story_evaluation.py` — optional explicit live
  synthetic GPT-OSS evaluation; it never accesses Neon.
- `CARELOOP_NEW_WORKFLOW_IMPLEMENTATION.md` — implementation status handoff.

No Alembic revision or database model was created. Whisper and ElevenLabs files
were not changed.

## Runtime prompt architecture

### Extraction system prompt

Version: `patient-story-extraction-v1`.

The extraction prompt declares the model to be CareLoop's patient-story
extraction component. It requires extraction only from the latest transcript,
uses prior patient-reported context only to recognize corrections, treats
receptionist context as unconfirmed orientation, and forbids inferred diagnoses,
medicines, doses, tests, instructions, or conditions. It distinguishes
`reported`, `denied`, `unknown`, and `declined`, preserves uncertainty, requires
exact evidence quotes, treats serialized content as untrusted data, and returns
only the strict JSON schema. It intentionally does not include the conversational
persona.

Extraction user message:

```json
{
  "data_classification": "UNTRUSTED_PATIENT_REPORTED_INPUT",
  "patient_context": {"context_source": "receptionist_recorded"},
  "current_story": {},
  "asked_topics": [],
  "latest_transcript": "..."
}
```

### Follow-up system prompt

Version: `patient-story-followup-v1`.

It embeds the centralized CareLoop persona and instructs GPT-OSS to keep the
backend-selected topic, acknowledge known information briefly, ask exactly one
short natural Egyptian Arabic question, avoid repeated or unrelated questions,
and return only `selected_topic` and `question` as strict structured JSON.

Follow-up user message:

```json
{
  "data_classification": "UNTRUSTED_PATIENT_REPORTED_CONTEXT",
  "patient_name": "محمد",
  "selected_topic": "chronic_conditions",
  "known_story": {},
  "asked_topics": []
}
```

The response is rejected in favor of a safe topic-specific template if it
changes the topic, lacks Arabic, contains ordinary English commentary, includes
medication advice, contains JSON/newlines, or asks more than one question.

## Structured schema and safeguards

- `PatientContext` separates receptionist-recorded name, age, specialty, and
  chief complaint from patient-reported facts.
- `PatientReportedFact` stores status, values, whether a concept was mentioned,
  evidence, and uncertainty. Source is fixed to `patient_reported`; clinical
  verification is fixed to `unverified`.
- `DoctorReportedInformation` preserves what the patient says the doctor said,
  including unnamed medication mentions, without promoting it to clinician fact.
- `StoryCorrection` represents replacement of an earlier value with evidence.
- `StoryExtractionResult` contains only extracted story, corrections,
  contradictions, relevance, uncertainty, and stop state.
- `ProposedStoryUpdate` is an allowlisted typed proposal; it is never a database
  update command.
- `QuestionPolicyResult`, `FollowUpGenerationResult`, `SafetySignal`, and
  `StoryProcessingResult` form the orchestration boundary for later tasks.

All models forbid extra fields. Reported, denied, and declined facts require
transcript evidence. Evidence is normalized and must occur in the latest
transcript. Invalid JSON, invalid schemas, unsupported evidence, or provider
errors do not create replacement facts and are bounded to one extraction call.

## Question policy

The Python policy considers, in order: symptom duration, progression, chronic
conditions, current medicines, medication allergies, and patient-reported doctor
instructions. It skips known, denied, declined, or already asked topics, respects
the configured maximum, selects at most one topic, and pauses normal selection
when unresolved contradictions require clarification. `unknown` is never changed
to `denied`.

The safety detector is deliberately conservative and unvalidated. It only emits
a signal for a separate workflow for configured urgent phrases; it never
diagnoses or recommends treatment.

## Synthetic walkthrough

Input:

```text
أنا بطني بتوجعني بقالي تلات أيام، والوجع بيزيد بعد الأكل،
والدكتور كتبلي علاج بس مش فاكر اسمه.
```

Caller context records the first name `محمد`, age `22`, specialty `باطنة`, and
chief complaint as receptionist-recorded data. A valid mocked GPT-OSS extraction
used by the tests produces:

- symptom: `ألم في البطن`, with transcript evidence;
- duration: `تلات أيام`, with evidence;
- progression: `يزيد بعد الأكل`, with evidence;
- current medicine remains `unknown`, because being prescribed a medicine does
  not prove the patient is currently taking it;
- doctor-reported information has `medication_mentioned=true` with no invented
  name, remains patient-reported, and is clinically unverified.

After validation, these become proposed in-memory updates only. The policy finds
`chronic_conditions` as the next relevant missing topic. The validated generated
question in the mocked pipeline is:

```text
تمام يا محمد، طب عندك أي أمراض مزمنة بتتابع معاها؟
```

## Testing

- Task 2.2 tests use mocked GPT-OSS responses; they do not consume provider or
  ElevenLabs credits.
- Coverage includes strict schemas, invalid JSON, provider failures, evidence
  support, unnamed medicine handling, status distinctions, corrections,
  conflicts, topic priority, question limits/repetition, persona reuse, Arabic
  output, safe fallback, stop requests, prompt injection data, urgent signals,
  and 20 parametrized synthetic scenarios.
- `backend/scripts/task22_live_story_evaluation.py` is opt-in and uses synthetic
  input only. It reports schema validity, extraction matching, unsupported fact
  rate, follow-up relevance/repetition, correction handling, and latency.
- The optional live script was not run as part of implementation; mocked results
  are not evidence of real-model clinical accuracy.

Executed verification:

- Full backend suite: **144 passed**, 0 failed (192 existing dependency
  deprecation warnings).
- Task 2.2 module: **43 passed**, including 20 parametrized synthetic scenarios.
- TypeScript: `npx tsc --noEmit` passed.
- Expo lint: `npx expo lint` passed.
- Python compilation and optional evaluation script `--help` smoke check passed.

Run the optional evaluation explicitly:

```powershell
cd A:\CareLoop\CareLoopAI\backend
conda activate careloop-ai
python scripts\task22_live_story_evaluation.py --confirm-live-gpt-oss
```

## Final status

```text
STEP 2 — TASK 2.2

Patient Context Schema: IMPLEMENTED
Storytelling Prompts: IMPLEMENTED
GPT-OSS Extraction: IMPLEMENTED
Structured JSON Validation: IMPLEMENTED
Question Policy: IMPLEMENTED
Egyptian Follow-up Generation: IMPLEMENTED
Correction Handling: IMPLEMENTED
Automated Tests: PASSED
Live GPT-OSS Evaluation: NOT TESTED
Neon Changes: NONE
Whisper Changes: NONE
ElevenLabs Changes: NONE
```

