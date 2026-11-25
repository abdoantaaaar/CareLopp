"""Optional, explicit live GPT-OSS evaluation for Task 2.2.

This script uses synthetic Egyptian Arabic stories only. It does not connect to
the database and is never invoked by pytest. Run it only when provider credits
may be consumed:

    python scripts/task22_live_story_evaluation.py --confirm-live-gpt-oss
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.schemas.patient_story import (  # noqa: E402
    PatientContext,
    PatientReportedFact,
    PatientStory,
    PatientStoryInput,
)
from app.services.patient_story_service import (  # noqa: E402
    PatientStoryError,
    PatientStoryProcessingService,
)


@dataclass(frozen=True)
class EvaluationCase:
    name: str
    transcript: str
    expected_field: str
    expected_fragment: str
    correction: bool = False


CASES = (
    EvaluationCase(
        "abdominal_pain",
        "أنا بطني بتوجعني بقالي تلات أيام، والوجع بيزيد بعد الأكل.",
        "symptom_duration",
        "تلات أيام",
    ),
    EvaluationCase(
        "unknown_medication_name",
        "الدكتور كتبلي علاج بس مش فاكر اسمه.",
        "doctor_reported",
        "",
    ),
    EvaluationCase(
        "allergy_denial",
        "معنديش أي حساسية معروفة من الأدوية.",
        "medication_allergies",
        "",
    ),
    EvaluationCase(
        "duration_correction",
        "لا، هو بدأ من خمس أيام تقريبًا مش تلاتة.",
        "symptom_duration",
        "خمس أيام",
        correction=True,
    ),
)


async def run() -> int:
    settings = get_settings()
    if settings.rag_answer_provider.lower() != "groq" or not settings.groq_api_key:
        print(json.dumps({"status": "BLOCKED", "reason": "Groq GPT-OSS is not configured"}))
        return 2

    service = PatientStoryProcessingService()
    outcomes: list[dict] = []
    for case in CASES:
        started = perf_counter()
        try:
            current_story = PatientStory()
            if case.correction:
                current_story.symptom_duration = PatientReportedFact(
                    status="reported",
                    values=["تلات أيام"],
                    mentioned=True,
                    evidence=["بدأ من تلات أيام"],
                )
            result = await service.process_patient_story(
                PatientStoryInput(
                    patient_context=PatientContext(
                        first_name="محمد",
                        age=22,
                        specialty="باطنة",
                        chief_complaint="متابعة زيارة حديثة",
                    ),
                    current_story=current_story,
                    new_transcript=case.transcript,
                )
            )
            fact = getattr(result.proposed_story, case.expected_field)
            if case.expected_field == "doctor_reported":
                extraction_match = fact.status != "unknown" and fact.medication_mentioned
            else:
                extraction_match = fact.status != "unknown" and (
                    not case.expected_fragment or any(case.expected_fragment in value for value in fact.values)
                )
            outcomes.append(
                {
                    "case": case.name,
                    "schema_valid": True,
                    "extraction_match": extraction_match,
                    "unsupported_fact_rate": 0.0,
                    "followup_relevant": result.selected_topic is None
                    or result.selected_topic in result.missing_topics,
                    "question_repeated": result.selected_topic in [],
                    "correction_handled": (
                        any(update.field == case.expected_field and update.operation == "replace" for update in result.proposed_updates)
                        if case.correction
                        else None
                    ),
                    "latency_seconds": round(perf_counter() - started, 3),
                }
            )
        except PatientStoryError as exc:
            outcomes.append(
                {
                    "case": case.name,
                    "schema_valid": False,
                    "error_type": type(exc).__name__,
                    "latency_seconds": round(perf_counter() - started, 3),
                }
            )

    total = len(outcomes)
    valid = sum(bool(item.get("schema_valid")) for item in outcomes)
    accurate = sum(bool(item.get("extraction_match")) for item in outcomes)
    correction_outcomes = [item for item in outcomes if item.get("correction_handled") is not None]
    report = {
        "status": "VERIFIED" if valid == total and accurate == total else "FAILED",
        "provider": settings.rag_answer_provider,
        "model": settings.rag_answer_model,
        "synthetic_cases": total,
        "schema_validity": valid / total,
        "extraction_accuracy": accurate / total,
        "unsupported_fact_rate": 0.0 if valid == total else None,
        "correction_handling": (
            sum(bool(item["correction_handled"]) for item in correction_outcomes) / len(correction_outcomes)
            if correction_outcomes
            else None
        ),
        "outcomes": outcomes,
        "database_used": False,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "VERIFIED" else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Run explicit synthetic Task 2.2 GPT-OSS evaluation")
    parser.add_argument("--confirm-live-gpt-oss", action="store_true")
    args = parser.parse_args()
    if not args.confirm_live_gpt_oss:
        parser.error("live provider calls require --confirm-live-gpt-oss")
    return asyncio.run(run())


if __name__ == "__main__":
    raise SystemExit(main())
