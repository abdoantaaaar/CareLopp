# Metrics: definitions and interpretation

These modules implement deterministic calculations. **No real-model result has been measured.** Unit tests use hand-calculated strings/tiny vectors only to validate formulas; these are not Whisper/Nemotron outputs.

| Area | Definition | Important boundary |
| --- | --- | --- |
| WER | Word Levenshtein edits / reference words | May exceed 1. Empty reference yields null, not a perfect score. |
| CER | Character Levenshtein edits / reference characters, spaces excluded | Raw and normalized scores kept separately. |
| Arabic normalization | NFC, remove harakat/tatweel/punctuation, alef variants→alef, ya variant→ya, Arabic digits→ASCII, whitespace/case normalization | No stemming, semantic rewrite or deletion of negation/numbers/units. A spelling normalization is not medication correction. |
| Field precision/recall/F1 | Exact annotated fact/status/value atoms in actual vs expected | Unknown defaults are excluded from positive fact P/R so many empty fields do not inflate F1. Evidence/provenance are checked separately. Exact text match does not recognize every valid paraphrase. |
| Unsupported-field rate | Distinct predicted paths with reference-mismatching atoms / distinct populated predicted paths | A **reference-mismatch proxy**, not clinician-verified hallucination rate. Human adjudication decides whether an alternative value is truly unsupported. |
| Unknown handling | Fraction of gold-unknown fields kept unknown without values | Unknown is distinct from denial/decline; validate production schema first. |
| Follow-up relevance | Selected backend topic belongs to allowed annotation set | Topic proxy only. Naturalness, safety and wording require human review. |
| Question repetition | Selected topic already in asked topics (0/1 per turn) | Report mean across eligible turns; distinguish clarification from repeated questionnaire. |
| Completion decision | Expected review vs ask_missing compared with returned ready flag | Stop/safety/clarification excluded rather than equated with medical completeness. |
| Correction precision/recall | Exact (field, previous, corrected) triples | Evidence/provenance and removal of obsolete active values also checked. |
| Tool sequence | Actual domain-tool trace matches any accepted alternative (terminal aliases excluded) | Contract proxy. A different valid sequence can be human-adjudicated and versioned; do not require one canonical path. |
| Tool arguments | Schema-valid call fraction; required argument/constraint matches, missing required calls count as misses | Schema validity alone does not establish correct patient scope or task success. |
| Sources | Authorized-source fraction, expected-source recall, unauthorized source count | Valid IDs do not prove the answer is supported; record-level citations matter when multiple reports share one visit. |
| Task/grounding/context success | Boolean human decisions, only reviewed cases in denominator | Never infer grounded correctness from matching tools or keyword substring overlap. Unreviewed = null. |
| Unsupported claim rate | Human-adjudicated unsupported claims / reviewed claims | Split atomic claims first; count supported+unsupported=reviewed. No self-grading LLM. |
| Recall@1/3/5 | Relevant IDs in top K / all relevant IDs | Macro-average only answerable queries. No-source recall null. |
| Precision@K | Relevant IDs in top K / K | Missing rank positions count as misses; duplicate ranked IDs rejected. |
| MRR | Reciprocal rank of first relevant result | 0 for missed answerable query; null for no-source query. Grades retained for future graded analysis. |
| No-source behavior | Correct empty retrieval/abstention indicator for no-relevant query | Raw cosine top K returns neighbors regardless of relevance. No threshold is fitted in preparation. Report this stratum separately. |
| Latency | Monotonic wall-clock elapsed around an actual call; nearest-rank p50/p95 | No latency for plan/unexecuted cases; include retry time in end-to-end latency and attempts separately. |
| API success | Successful actual HTTP attempts / actual HTTP attempts | SDK retries and internal embedding retries must be counted; zero attempts = null. |
| TTS first audio | Time to first nonempty HTTP audio chunk | Distinct from complete generation and first audible device playback. Cache hits need a separate stratum. |
| TTS duration | Duration of actual audio container via local decode/probe | Not inferred from text, byte size, or model speed. No duration generated now. |

## Aggregation and experiment metadata

Store dataset version/file hashes, case ID, code hashes, public provider/model/prompt versions, dynamic-followup/fallback configuration, run timestamp, seed/order, limits and retry policy. Keep per-case records before aggregation. Report failures/invalid schemas and fallback frequency rather than silently removing them. WER/CER should include corpus micro totals as well as macro means in the future runner; the current metric primitive returns per-case rates. This task has no live corpus aggregates.

Patient dataset gold is a **final cumulative proposed story**, while the production extraction service emits a **latest-turn delta**. Use final `PatientStoryProcessingService` output for cumulative scores. An extraction-only benchmark needs a delta reference derived/reviewed independently; do not compare a delta to cumulative gold. For full multi-turn runs, feed the model's proposed state forward, not the verified reference state at every turn. A verified-history last-turn experiment is a separate benchmark unit.

RAG positive/negative strata should be reported separately: colloquial paraphrase, completed-versus-requested test, denial-versus-unknown medication, and no relevant source. Patient filtering happens **before** top-K. A cross-patient nearest neighbor is a scope failure, not a near miss. No cosine score is medical confidence.

Subjective results use [HUMAN_REVIEW.md](../HUMAN_REVIEW.md). No fabricated accuracy, latency, API availability, dialect or pronunciation score belongs in a preparation report.
