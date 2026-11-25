from __future__ import annotations

import json
import logging
import re
import unicodedata
from typing import Any, Protocol

from pydantic import ValidationError

from app.core.config import get_settings
from app.schemas.patient_story import (
    DoctorReportedInformation,
    ClarificationGenerationResult,
    FollowUpGenerationResult,
    FollowUpTopic,
    PatientReportedFact,
    PatientStory,
    PatientStoryInput,
    ProposedStoryUpdate,
    StoryCorrection,
    StoryExtractionResult,
    StoryProcessingResult,
)
from app.services.patient_story_policy import (
    PatientStoryQuestionPolicy,
    detect_safety_signals,
    patient_requested_stop,
)
from app.services.patient_story_fallbacks import FOLLOWUP_FALLBACKS
from app.services.patient_story_prompts import (
    CLARIFICATION_SYSTEM_PROMPT,
    EXTRACTION_SYSTEM_PROMPT,
    FOLLOWUP_SYSTEM_PROMPT,
    build_clarification_user_message,
    build_extraction_user_message,
    build_followup_user_message,
)
from app.services.rag_answer_provider import GroqRagAnswerProvider


class StoryLlmProvider(Protocol):
    async def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str,
        response_schema: dict | None = None,
        max_completion_tokens: int | None = None,
        reasoning_effort: str | None = None,
    ) -> str: ...


class PatientStoryError(RuntimeError):
    pass


class PatientStoryProviderError(PatientStoryError):
    pass


class PatientStoryInvalidOutputError(PatientStoryError):
    pass


class PatientStoryUnsupportedEvidenceError(PatientStoryError):
    pass


def _strict_model_schema(model_schema: dict[str, Any]) -> dict[str, Any]:
    """Build the documented Groq strict-schema subset; Pydantic stays authoritative."""
    schema = json.loads(json.dumps(model_schema))
    unsupported_constraints = {
        "default",
        "title",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
    }

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for keyword in unsupported_constraints:
                node.pop(keyword, None)
            if "const" in node:
                node["enum"] = [node.pop("const")]
            properties = node.get("properties")
            if isinstance(properties, dict):
                node["required"] = list(properties)
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(schema)
    return schema


EXTRACTION_RESPONSE_SCHEMA = {
    "name": "careloop_patient_story_extraction_v1",
    "strict": True,
    "schema": _strict_model_schema(StoryExtractionResult.model_json_schema()),
}

FOLLOWUP_RESPONSE_SCHEMA = {
    "name": "careloop_patient_followup_v1",
    "strict": True,
    "schema": _strict_model_schema(FollowUpGenerationResult.model_json_schema()),
}

CLARIFICATION_RESPONSE_SCHEMA = {
    "name": "careloop_patient_clarification_v1",
    "strict": True,
    "schema": _strict_model_schema(ClarificationGenerationResult.model_json_schema()),
}

_FACT_FIELDS = (
    "chief_complaint",
    "symptoms",
    "symptom_duration",
    "symptom_progress",
    "chronic_conditions",
    "current_medications",
    "medication_allergies",
    "visit_experience",
    "medical_history",
    "new_symptoms",
    "test_completion",
    "medication_adherence",
    "instruction_difficulties",
    "follow_up_attendance",
    "additional_concerns",
)
_UNSAFE_QUESTION = re.compile(
    r"(?:ابدأ|خد|تناول|وقف|غيّر|غير|زوّد|زود|قلّل|قلل)\s+(?:دواء|الدوا|جرعة|العلاج)|تشخيصك",
    re.IGNORECASE,
)
_ENGLISH_WORD = re.compile(r"[A-Za-z]{3,}")
_ARABIC = re.compile(r"[\u0600-\u06FF]")
logger = logging.getLogger(__name__)


def _normalize_quote(value: str) -> str:
    value = unicodedata.normalize("NFKC", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = value.replace("ـ", "")
    value = re.sub("[أإآٱ]", "ا", value)
    value = value.replace("ى", "ي")
    value = re.sub(r"[^\w\u0600-\u06FF]+", " ", value, flags=re.UNICODE)
    return " ".join(value.casefold().split())


def _fact_matches_existing(incoming: PatientReportedFact, existing: PatientReportedFact) -> bool:
    """Ignore a model echo of an already stored fact without trusting old evidence as new evidence."""
    return (
        incoming.status == existing.status
        and incoming.values == existing.values
        and incoming.mentioned == existing.mentioned
        and incoming.uncertainty == existing.uncertainty
    )


class PatientStoryExtractionService:
    def __init__(self, provider: StoryLlmProvider | None = None):
        self.provider = provider or GroqRagAnswerProvider()

    async def extract_patient_story(self, story_input: PatientStoryInput) -> StoryExtractionResult:
        settings = get_settings()
        try:
            raw = await self.provider.generate_text(
                build_extraction_user_message(story_input),
                system_prompt=EXTRACTION_SYSTEM_PROMPT,
                response_schema=EXTRACTION_RESPONSE_SCHEMA,
                max_completion_tokens=settings.patient_story_max_tokens,
                reasoning_effort=settings.patient_story_reasoning_effort,
            )
        except Exception as exc:
            raise PatientStoryProviderError("Patient story extraction provider failed") from exc
        try:
            result = StoryExtractionResult.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise PatientStoryInvalidOutputError("Patient story extraction returned invalid structured output") from exc
        return self._filter_unsupported_evidence(result, story_input)

    @staticmethod
    def _filter_unsupported_evidence(
        result: StoryExtractionResult,
        story_input: PatientStoryInput,
    ) -> StoryExtractionResult:
        """Reject unsupported fields independently instead of failing the complete turn."""
        filtered = result.model_copy(deep=True)
        normalized_transcript = _normalize_quote(story_input.new_transcript)
        rejected: list[str] = []

        def supported(quotes: list[str]) -> bool:
            return bool(quotes) and all(
                len(normalized := _normalize_quote(quote)) >= 2
                and normalized in normalized_transcript
                for quote in quotes
            )

        for field in _FACT_FIELDS:
            fact: PatientReportedFact = getattr(filtered.extracted_story, field)
            if fact.status == "unknown" or supported(fact.evidence):
                continue
            existing: PatientReportedFact = getattr(story_input.current_story, field)
            repeated_prior_fact = _fact_matches_existing(fact, existing)
            setattr(filtered.extracted_story, field, PatientReportedFact())
            if not repeated_prior_fact:
                rejected.append(field)

        doctor_report = filtered.extracted_story.doctor_reported
        if doctor_report.status != "unknown" and not supported(doctor_report.evidence):
            repeated_prior_report = (
                doctor_report.model_copy(update={"evidence": []})
                == story_input.current_story.doctor_reported.model_copy(update={"evidence": []})
            )
            filtered.extracted_story.doctor_reported = DoctorReportedInformation()
            if not repeated_prior_report:
                rejected.append("doctor_reported")

        accepted_corrections: list[StoryCorrection] = []
        for correction in filtered.corrections:
            if supported([correction.evidence]):
                accepted_corrections.append(correction)
            else:
                rejected.append(f"correction:{correction.field}")
        filtered.corrections = accepted_corrections

        if rejected:
            filtered.contradictions = list(
                dict.fromkeys(
                    [*filtered.contradictions, *(f"unsupported_evidence:{field}" for field in rejected)]
                )
            )[:20]
            logger.warning(
                "Patient story extraction rejected unsupported evidence fields=%s",
                ",".join(rejected),
            )
        return filtered


class PatientFollowUpGenerator:
    def __init__(self, provider: StoryLlmProvider | None = None):
        self.provider = provider or GroqRagAnswerProvider()

    async def generate_followup_question(
        self,
        selected_topic: FollowUpTopic,
        story_input: PatientStoryInput,
        proposed_story: PatientStory,
    ) -> str:
        fallback = FOLLOWUP_FALLBACKS[selected_topic]
        try:
            raw = await self.provider.generate_text(
                build_followup_user_message(selected_topic, story_input, proposed_story.model_dump(mode="json")),
                system_prompt=FOLLOWUP_SYSTEM_PROMPT,
                response_schema=FOLLOWUP_RESPONSE_SCHEMA,
            )
            result = FollowUpGenerationResult.model_validate(json.loads(raw))
        except Exception:
            return fallback
        return result.question.strip() if self._is_safe(result, selected_topic) else fallback

    async def generate_clarification_question(
        self,
        story_input: PatientStoryInput,
        issues: list[str],
    ) -> str:
        fallback = "تمام، ممكن تقول المعلومة دي تاني بكلامك عشان أفهمها صح؟"
        try:
            raw = await self.provider.generate_text(
                build_clarification_user_message(story_input, issues),
                system_prompt=CLARIFICATION_SYSTEM_PROMPT,
                response_schema=CLARIFICATION_RESPONSE_SCHEMA,
            )
            result = ClarificationGenerationResult.model_validate(json.loads(raw))
        except Exception:
            return fallback
        question = result.question.strip()
        if (
            not _ARABIC.search(question)
            or _ENGLISH_WORD.search(question)
            or _UNSAFE_QUESTION.search(question)
            or question.count("؟") + question.count("?") != 1
            or "{" in question
            or "}" in question
            or "\n" in question
        ):
            return fallback
        return question

    @staticmethod
    def _is_safe(result: FollowUpGenerationResult, selected_topic: FollowUpTopic) -> bool:
        question = result.question.strip()
        return bool(
            result.selected_topic == selected_topic
            and _ARABIC.search(question)
            and not _ENGLISH_WORD.search(question)
            and not _UNSAFE_QUESTION.search(question)
            and question.count("؟") + question.count("?") == 1
            and "{" not in question
            and "}" not in question
            and "\n" not in question
        )


class PatientStoryProcessingService:
    def __init__(
        self,
        extraction_service: PatientStoryExtractionService | None = None,
        question_policy: PatientStoryQuestionPolicy | None = None,
        followup_generator: PatientFollowUpGenerator | None = None,
    ):
        provider = None
        settings = get_settings()
        if extraction_service is None or followup_generator is None:
            provider = GroqRagAnswerProvider(
                timeout_seconds=settings.patient_story_timeout_seconds,
                max_retries=settings.patient_story_provider_max_retries,
            )
        self.extraction_service = extraction_service or PatientStoryExtractionService(provider)
        self.question_policy = question_policy or PatientStoryQuestionPolicy()
        self.followup_generator = followup_generator or PatientFollowUpGenerator(provider)
        self.dynamic_followups = (
            True
            if followup_generator is not None
            else settings.patient_story_dynamic_followup_enabled
        )
        self.provider_fallback_enabled = settings.patient_story_provider_fallback_enabled

    async def process_patient_story(self, story_input: PatientStoryInput) -> StoryProcessingResult:
        degraded_mode = False
        try:
            extraction = await self.extraction_service.extract_patient_story(story_input)
        except (PatientStoryProviderError, PatientStoryInvalidOutputError) as exc:
            if not self.provider_fallback_enabled:
                raise
            degraded_mode = True
            extraction = self._conservative_local_extraction(story_input)
            logger.warning(
                "Patient story provider degraded to exact-transcript fallback error_type=%s cause_type=%s",
                type(exc).__name__,
                type(exc.__cause__).__name__ if exc.__cause__ else "none",
            )
        proposed_story, updates = self._merge_and_propose(story_input.current_story, extraction)
        stop_requested = extraction.stop_requested or patient_requested_stop(story_input.new_transcript)
        safety_flags = detect_safety_signals(story_input.new_transcript)
        policy = self.question_policy.evaluate(
            proposed_story,
            story_input.asked_topics,
            conversation_type=story_input.conversation_type,
            prior_story=story_input.prior_confirmed_story,
            stop_requested=stop_requested or bool(safety_flags),
            contradictions=extraction.contradictions,
        )
        next_question = None
        if policy.selected_topic:
            if self.dynamic_followups:
                next_question = await self.followup_generator.generate_followup_question(
                    policy.selected_topic,
                    story_input,
                    proposed_story,
                )
            else:
                next_question = FOLLOWUP_FALLBACKS[policy.selected_topic]
        elif policy.clarification_required:
            if self.dynamic_followups:
                next_question = await self.followup_generator.generate_clarification_question(
                    story_input,
                    extraction.contradictions,
                )
            else:
                next_question = "تمام، ممكن تقول المعلومة دي تاني بكلامك عشان أفهمها صح؟"
        return StoryProcessingResult(
            extracted_data=extraction,
            proposed_story=proposed_story,
            proposed_updates=updates,
            missing_topics=policy.missing_topics,
            selected_topic=policy.selected_topic,
            next_question=next_question,
            ready_for_review=policy.ready_for_review,
            clarification_required=policy.clarification_required,
            safety_flags=safety_flags,
            degraded_mode=degraded_mode,
        )

    @staticmethod
    def _conservative_local_extraction(story_input: PatientStoryInput) -> StoryExtractionResult:
        """Preserve an unavailable-provider turn without inferring any medical meaning.

        The exact transcript is stored as patient-reported and unverified. When the
        backend knows which question was asked, it can place that verbatim answer in
        the corresponding topic; otherwise it remains an additional concern.
        """
        transcript = story_input.new_transcript.strip()
        story = PatientStory()
        topic = story_input.asked_topics[-1] if story_input.asked_topics else None
        fact_topics = {
            "symptom_duration",
            "symptom_progress",
            "chronic_conditions",
            "current_medications",
            "medication_allergies",
            "visit_experience",
            "new_symptoms",
            "test_completion",
            "medication_adherence",
            "instruction_difficulties",
            "follow_up_attendance",
            "additional_concerns",
        }
        doctor_topic_fields = {
            "doctor_reported_instructions": "statements",
            "doctor_reported_diagnosis": "diagnoses_mentioned",
            "doctor_reported_tests": "tests_mentioned",
            "doctor_reported_imaging": "imaging_mentioned",
            "doctor_reported_medications": "medications_mentioned",
            "doctor_reported_follow_up": "follow_up_instructions",
        }
        if topic in fact_topics:
            setattr(
                story,
                topic,
                PatientReportedFact(
                    status="reported",
                    values=[transcript],
                    mentioned=True,
                    evidence=[transcript],
                    uncertainty=True,
                ),
            )
        elif topic in doctor_topic_fields:
            field = doctor_topic_fields[topic]
            values: dict[str, Any] = {field: [transcript]}
            if topic == "doctor_reported_medications":
                values["medication_mentioned"] = True
            story.doctor_reported = DoctorReportedInformation(
                status="reported",
                evidence=[transcript],
                uncertainty=True,
                **values,
            )
        else:
            story.additional_concerns = PatientReportedFact(
                status="reported",
                values=[transcript],
                mentioned=True,
                evidence=[transcript],
                uncertainty=True,
            )
        return StoryExtractionResult(
            extracted_story=story,
            patient_uncertain=True,
            stop_requested=patient_requested_stop(transcript),
        )

    @classmethod
    def _merge_and_propose(
        cls,
        current: PatientStory,
        extraction: StoryExtractionResult,
    ) -> tuple[PatientStory, list[ProposedStoryUpdate]]:
        proposed = current.model_copy(deep=True)
        updates: dict[str, ProposedStoryUpdate] = {}
        for field in _FACT_FIELDS:
            incoming: PatientReportedFact = getattr(extraction.extracted_story, field)
            if incoming.status == "unknown":
                continue
            existing: PatientReportedFact = getattr(proposed, field)
            operation = "add" if existing.status == "unknown" else "replace"
            setattr(proposed, field, incoming.model_copy(deep=True))
            updates[field] = ProposedStoryUpdate(
                field=field,
                operation=operation,
                status=incoming.status,
                values=incoming.values,
                evidence=incoming.evidence,
            )
        cls._merge_doctor_report(proposed, current, extraction.extracted_story.doctor_reported, updates)
        for correction in extraction.corrections:
            cls._apply_correction(proposed, correction, updates)
        return proposed, list(updates.values())

    @staticmethod
    def _merge_doctor_report(
        proposed: PatientStory,
        current: PatientStory,
        incoming: DoctorReportedInformation,
        updates: dict[str, ProposedStoryUpdate],
    ) -> None:
        if incoming.status == "unknown":
            return
        operation = "add" if current.doctor_reported.status == "unknown" else "replace"
        proposed.doctor_reported = incoming.model_copy(deep=True)
        mappings = {
            "doctor_reported_instructions": incoming.statements,
            "tests_mentioned": incoming.tests_mentioned,
            "doctor_reported_medications": incoming.medications_mentioned,
            "follow_up_instructions": incoming.follow_up_instructions,
        }
        for field, values in mappings.items():
            if values or field == "doctor_reported_instructions":
                updates[field] = ProposedStoryUpdate(
                    field=field,
                    operation=operation,
                    status=incoming.status,
                    values=values,
                    evidence=incoming.evidence,
                )

    @staticmethod
    def _apply_correction(
        proposed: PatientStory,
        correction: StoryCorrection,
        updates: dict[str, ProposedStoryUpdate],
    ) -> None:
        if correction.field in _FACT_FIELDS:
            fact = PatientReportedFact(
                status="reported",
                values=[correction.corrected_value],
                mentioned=True,
                evidence=[correction.evidence],
            )
            setattr(proposed, correction.field, fact)
            updates[correction.field] = ProposedStoryUpdate(
                field=correction.field,
                operation="replace",
                status="reported",
                values=[correction.corrected_value],
                evidence=[correction.evidence],
            )
            return
        doctor = proposed.doctor_reported.model_copy(deep=True)
        doctor.status = "reported"
        doctor.evidence = [correction.evidence]
        if correction.field == "tests_mentioned":
            doctor.tests_mentioned = [correction.corrected_value]
        elif correction.field == "doctor_reported_medications":
            doctor.medications_mentioned = [correction.corrected_value]
            doctor.medication_mentioned = True
        elif correction.field == "follow_up_instructions":
            doctor.follow_up_instructions = [correction.corrected_value]
        else:
            doctor.statements = [correction.corrected_value]
        proposed.doctor_reported = doctor
        updates[correction.field] = ProposedStoryUpdate(
            field=correction.field,
            operation="replace",
            status="reported",
            values=[correction.corrected_value],
            evidence=[correction.evidence],
        )
