from __future__ import annotations

import re

from app.schemas.patient_story import (
    FollowUpTopic,
    PatientStory,
    QuestionPolicyResult,
    SafetySignal,
)

FOLLOWUP_TOPICS: tuple[FollowUpTopic, ...] = (
    "symptom_duration",
    "symptom_progress",
    "chronic_conditions",
    "current_medications",
    "medication_allergies",
    "doctor_reported_instructions",
)

LONGITUDINAL_TOPICS: tuple[FollowUpTopic, ...] = (
    "symptom_progress",
    "new_symptoms",
    "test_completion",
    "medication_adherence",
    "instruction_difficulties",
    "follow_up_attendance",
    "additional_concerns",
)

_URGENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("breathing", re.compile(r"(?:مش قادر|صعب)\s+(?:أتنفس|اتنفس)|ضيق نفس شديد")),
    ("chest_pain", re.compile(r"ألم شديد (?:في|فى) الصدر|وجع جامد (?:في|فى) صدري")),
    ("major_bleeding", re.compile(r"نزيف شديد|دم كتير مش بيقف")),
    ("loss_of_consciousness", re.compile(r"فقدت الوعي|أغمى عليا|اغمى عليا")),
    ("sudden_neurologic", re.compile(r"ضعف مفاجئ|مش قادر أحرك|لخبطة مفاجئة في الكلام")),
)

_STOP_PATTERN = re.compile(r"(?:مش عايز|مش حابب) (?:أكمل|اكمل)|وقف (?:الكلام|الأسئلة|الاسئلة)|خلينا نوقف")


class PatientStoryQuestionPolicy:
    def __init__(self, max_followup_questions: int = 4):
        if max_followup_questions < 0:
            raise ValueError("max_followup_questions cannot be negative")
        self.max_followup_questions = max_followup_questions

    def evaluate(
        self,
        story: PatientStory,
        asked_topics: list[FollowUpTopic],
        *,
        conversation_type: str = "initial",
        prior_story: PatientStory | None = None,
        stop_requested: bool = False,
        contradictions: list[str] | None = None,
    ) -> QuestionPolicyResult:
        asked = set(asked_topics)
        candidates = self._followup_candidates(prior_story) if conversation_type == "followup" else FOLLOWUP_TOPICS
        missing = [topic for topic in candidates if self._is_missing(story, topic) and topic not in asked]
        clarification_required = bool(contradictions)
        reached_limit = len(asked) >= self.max_followup_questions
        selected = None if stop_requested or clarification_required or reached_limit or not missing else missing[0]
        return QuestionPolicyResult(
            missing_topics=missing,
            selected_topic=selected,
            ready_for_review=selected is None and not clarification_required,
            clarification_required=clarification_required,
        )

    @staticmethod
    def _is_missing(story: PatientStory, topic: FollowUpTopic) -> bool:
        if topic in {
            "doctor_reported_instructions",
            "doctor_reported_diagnosis",
            "doctor_reported_tests",
            "doctor_reported_imaging",
            "doctor_reported_medications",
            "doctor_reported_follow_up",
        }:
            return story.doctor_reported.status == "unknown"
        fact = getattr(story, topic)
        return fact.status == "unknown"

    @staticmethod
    def _followup_candidates(prior: PatientStory | None) -> tuple[FollowUpTopic, ...]:
        if prior is None:
            return ("symptom_progress", "new_symptoms", "additional_concerns")
        topics: list[FollowUpTopic] = ["symptom_progress", "new_symptoms"]
        doctor = prior.doctor_reported
        if doctor.tests_mentioned or doctor.imaging_mentioned:
            topics.append("test_completion")
        if doctor.medication_mentioned or doctor.medications_mentioned:
            topics.append("medication_adherence")
        if doctor.follow_up_instructions or doctor.medication_instructions:
            topics.append("instruction_difficulties")
        if doctor.follow_up_date_text or doctor.follow_up_instructions:
            topics.append("follow_up_attendance")
        topics.append("additional_concerns")
        return tuple(topics)


def detect_safety_signals(transcript: str) -> list[SafetySignal]:
    normalized = " ".join(transcript.strip().split())
    return [
        SafetySignal(code="potential_urgent_symptom", matched_category=category)
        for category, pattern in _URGENT_PATTERNS
        if pattern.search(normalized)
    ]


def patient_requested_stop(transcript: str) -> bool:
    return bool(_STOP_PATTERN.search(" ".join(transcript.strip().split())))

