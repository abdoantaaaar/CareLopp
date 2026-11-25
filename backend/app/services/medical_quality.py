from __future__ import annotations

import re
import unicodedata

from app.schemas.api import FollowUpPlanCandidate, MedicalSummaryPayload, MedicalTaskCandidate, UncertaintyDetail


_ARABIC_MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_PUNCTUATION = re.compile(r"[^\w\s]", re.UNICODE)
_DURATION = re.compile(
    r"(?:بقالي|بقال[ىي]|منذ|لمدة)\s+[^،.؟!\n]{0,24}?(?:يوم|أيام|اسبوع|أسبوع|أسابيع|شهر|شهور|سنة|سنين)",
    re.IGNORECASE,
)
_FOLLOW_UP = re.compile(
    r"(?:ارجع|إرجع|راجع|تعال|المتابعة)\s+[^،.؟!\n]{0,36}?(?:يوم|أيام|اسبوع|أسبوع|أسابيع|شهر|شهور)",
    re.IGNORECASE,
)
_DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:مجم|ملجم|ملغ|جرام|جم|mg)\b", re.IGNORECASE)
_AMBIGUOUS_TREATMENT = re.compile(
    r"[^.؟!\n]{0,45}(?:علاقة|علاقه)\s+جديد(?:ة|ه)[^.؟!\n]{0,45}(?:من\s+نفسك)?",
    re.IGNORECASE,
)
_DISPLAY_ONLY_VALUES = {"غير مذكور", "غير محدد", "لا يوجد بيانات"}


def _normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value).replace("ـ", "")
    text = _ARABIC_MARKS.sub("", text)
    text = _PUNCTUATION.sub(" ", text.lower())
    return " ".join(text.split())


def _canonical_fact(value: str, *, negative: bool = False) -> str:
    text = _normalize_text(value)
    if negative:
        text = re.sub(r"^(?:لا\s+يوجد|لا|بدون)\s+", "", text)
        text = re.sub(r"\bبال(\S+)", r"في ال\1", text)
    return text


def _deduplicate(values: list[str], *, negative: bool = False) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = value.strip()
        if not cleaned:
            continue
        key = _canonical_fact(cleaned, negative=negative)
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def _optional_value(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned or _normalize_text(cleaned) in _DISPLAY_ONLY_VALUES:
        return None
    return cleaned


def normalize_and_check_summary(payload: MedicalSummaryPayload, transcript: str) -> MedicalSummaryPayload:
    """Apply lossless cleanup and flag transcript-backed inconsistencies.

    This function never creates a medical fact. It only removes clear duplicates,
    records field provenance, and adds doctor-review warnings using raw transcript
    excerpts as evidence.
    """

    transcript = transcript.strip()
    details = list(payload.uncertainty_details)
    uncertain = _deduplicate(payload.uncertain_information)

    def add_warning(category: str, message: str, source_text: str) -> None:
        excerpt = source_text.strip()[:1000]
        if not excerpt:
            return
        if not any(item.category == category and _normalize_text(item.source_text) == _normalize_text(excerpt) for item in details):
            details.append(UncertaintyDetail(category=category, message=message, source_text=excerpt))
        if message not in uncertain:
            uncertain.append(message)

    duration = _optional_value(payload.symptoms_duration)
    follow_up = _optional_value(payload.follow_up)
    if duration is None and (match := _DURATION.search(transcript)):
        add_warning("duration", "ذُكرت مدة في النص الخام لكنها غير موجودة في حقل مدة الأعراض. راجعها يدويًا.", match.group(0))
    if follow_up is None and (match := _FOLLOW_UP.search(transcript)):
        add_warning("follow_up", "ذُكرت متابعة زمنية في النص الخام لكنها غير موجودة في حقل المتابعة. راجعها يدويًا.", match.group(0))

    patient_medications = []
    for medication in payload.patient_medications:
        source = _optional_value(medication.source_text)
        dose = _optional_value(medication.dose)
        quantity = _optional_value(medication.quantity)
        if source and dose is None and (match := _DOSE.search(source)):
            add_warning("medication", f"يحتوي النص الداعم للدواء {medication.name} على جرعة لم تصل إلى حقل الجرعة.", match.group(0))
        if source and quantity is None and re.search(r"\b(?:قرص|قرصين|كبسولة|كبسولتين)\b", source):
            add_warning("medication", f"يحتوي النص الداعم للدواء {medication.name} على كمية لم تصل إلى حقل الكمية.", source)
        patient_medications.append(medication.model_copy(update={
            "strength": _optional_value(medication.strength),
            "dose": dose,
            "dose_unit": _optional_value(medication.dose_unit),
            "quantity": quantity,
            "frequency": _optional_value(medication.frequency),
            "duration": _optional_value(medication.duration),
            "administration_instructions": _optional_value(medication.administration_instructions),
            "start_date": _optional_value(medication.start_date),
            "end_date": _optional_value(medication.end_date),
            "time_taken": _optional_value(medication.time_taken),
            "source_text": source,
            "provenance": medication.provenance or "patient_reported",
            "confirmed_by_doctor": False,
        }))

    prescribed_medications = [
        medication.model_copy(update={
            "strength": _optional_value(medication.strength),
            "dose": _optional_value(medication.dose),
            "dose_unit": _optional_value(medication.dose_unit),
            "quantity": _optional_value(medication.quantity),
            "frequency": _optional_value(medication.frequency),
            "duration": _optional_value(medication.duration),
            "administration_instructions": _optional_value(medication.administration_instructions),
            "start_date": _optional_value(medication.start_date),
            "end_date": _optional_value(medication.end_date),
            "time_taken": _optional_value(medication.time_taken),
            "source_text": _optional_value(medication.source_text),
            "provenance": medication.provenance or "doctor_prescribed",
            "confirmed_by_doctor": False,
        })
        for medication in payload.doctor_prescribed_medications
    ]

    tasks = [
        task.model_copy(update={
            "description": _optional_value(task.description),
            "due_date": _optional_value(task.due_date),
            "source_text": _optional_value(task.source_text),
            "confirmed_by_doctor": False,
        })
        for task in payload.medical_tasks
    ]
    if not tasks:
        tasks = [
            MedicalTaskCandidate(
                title=test,
                description=None,
                category="medical_investigation",
                due_date=None,
                source_text=None,
                confirmed_by_doctor=False,
            )
            for test in _deduplicate(payload.requested_tests)
        ]

    follow_up_plan = payload.follow_up_plan
    if follow_up_plan:
        follow_up_plan = follow_up_plan.model_copy(update={
            "interval_text": _optional_value(follow_up_plan.interval_text),
            "instructions": _optional_value(follow_up_plan.instructions),
            "follow_up_date": _optional_value(follow_up_plan.follow_up_date),
            "confirmed_by_doctor": False,
        })
    elif follow_up:
        follow_up_plan = FollowUpPlanCandidate(
            interval_text=None,
            instructions=follow_up,
            follow_up_date=None,
            confirmed_by_doctor=False,
        )

    instructions = _deduplicate(payload.doctor_instructions)
    if match := _AMBIGUOUS_TREATMENT.search(transcript):
        suspicious = [item for item in instructions if re.search(r"علاج|علاقة|علاقه", item) and re.search(r"نفسك", item)]
        if suspicious:
            instructions = [item for item in instructions if item not in suspicious]
        add_warning(
            "transcription",
            "قد يحتوي النص الخام على التباس بين «علاقة» و«علاج». لم تُعتمد العبارة كتعليمات طبية وتحتاج تصحيح الطبيب.",
            match.group(0),
        )

    normalized = payload.model_copy(update={
        "symptoms_positive": _deduplicate(payload.symptoms_positive),
        "symptoms_negative": _deduplicate(payload.symptoms_negative, negative=True),
        "symptoms_duration": duration,
        "medical_history": _deduplicate(payload.medical_history),
        "patient_medications": patient_medications,
        "doctor_prescribed_medications": prescribed_medications,
        "requested_tests": _deduplicate(payload.requested_tests),
        "doctor_instructions": instructions,
        "follow_up": follow_up,
        "uncertain_information": uncertain,
        "uncertainty_details": details,
        "medical_tasks": tasks,
        "follow_up_plan": follow_up_plan,
        "summary_ar": payload.summary_ar.strip(),
    })
    return MedicalSummaryPayload.model_validate(normalized.model_dump())
