from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    DoctorProfile,
    PatientOnboardingSession,
    PatientOnboardingTurn,
    PatientFollowUpOpportunity,
    PatientReportedVisitReport,
    PatientRecord,
    Visit,
)
from app.core.config import get_settings
from app.schemas.onboarding import (
    ConfirmedPatientReportOut,
    OnboardingConfirmIn,
    OnboardingConfirmationOut,
    OnboardingMessageOut,
    OnboardingSessionOut,
    OnboardingStatusOut,
    OnboardingSummaryOut,
    OnboardingTurnOut,
    OnboardingVisitContextOut,
    OpeningMessageResult,
)
from app.schemas.patient_story import ConversationHistoryTurn, PatientContext, PatientStory, PatientStoryInput
from app.services.careloop_persona import localize_patient_facing_text
from app.services.patient_story_policy import patient_requested_stop
from app.services.patient_story_prompts import (
    FOLLOWUP_OPENING_SYSTEM_PROMPT,
    OPENING_SYSTEM_PROMPT,
    build_followup_opening_user_message,
    build_opening_user_message,
)
from app.services.patient_story_service import (
    PatientStoryError,
    PatientStoryInvalidOutputError,
    PatientStoryProcessingService,
    PatientStoryProviderError,
    PatientStoryUnsupportedEvidenceError,
    StoryLlmProvider,
)
from app.services.rag_answer_provider import (
    RagAnswerNotConfiguredError,
    RagAnswerRateLimitError,
    RagAnswerTimeoutError,
)
from app.services.rag_answer_provider import GroqRagAnswerProvider


class OnboardingError(RuntimeError):
    pass


class OnboardingNotFoundError(OnboardingError):
    pass


class OnboardingStateError(OnboardingError):
    pass


class OnboardingProcessingError(OnboardingError):
    def __init__(self, message: str, *, code: str = "provider_unavailable"):
        super().__init__(message)
        self.code = code


logger = logging.getLogger(__name__)


OPENING_RESPONSE_SCHEMA = {
    "name": "careloop_patient_onboarding_opening_v1",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {"message": {"type": "string", "minLength": 2, "maxLength": 700}},
        "required": ["message"],
        "additionalProperties": False,
    },
}
_ARABIC = re.compile(r"[\u0600-\u06FF]")
_UNSAFE_OPENING = re.compile(
    r"(?:خد|تناول|ابدأ|وقف|غي[ّ]?ر|زو[ّ]?د|قل[ّ]?ل)\s+(?:دواء|الدوا|العلاج|الجرعة)|تشخيصك",
    re.IGNORECASE,
)


class PatientOnboardingOpeningGenerator:
    def __init__(self, provider: StoryLlmProvider | None = None):
        settings = get_settings()
        self.provider = provider or GroqRagAnswerProvider(
            timeout_seconds=settings.patient_story_timeout_seconds,
            max_retries=settings.patient_story_provider_max_retries,
        )

    async def generate(self, *, first_name: str, specialty: str | None, chief_complaint: str | None) -> str:
        fallback = self.fallback(first_name, specialty, chief_complaint)
        try:
            raw = await self.provider.generate_text(
                build_opening_user_message(
                    first_name=first_name,
                    specialty=specialty,
                    chief_complaint=chief_complaint,
                ),
                system_prompt=OPENING_SYSTEM_PROMPT,
                response_schema=OPENING_RESPONSE_SCHEMA,
            )
            result = OpeningMessageResult.model_validate(json.loads(raw))
        except Exception:
            return fallback
        message = result.message.strip()
        if (
            not _ARABIC.search(message)
            or first_name not in message
            or message.count("؟") + message.count("?") != 1
            or _UNSAFE_OPENING.search(message)
        ):
            return fallback
        if "{" in message or "}" in message or "\n" in message:
            return fallback
        return message

    async def generate_followup(
        self, *, first_name: str, prior_story: PatientStory, interval_days: int
    ) -> str:
        symptom = prior_story.symptoms.values[0] if prior_story.symptoms.values else None
        fallback = (
            f"إزيك يا {first_name}، عامل إيه النهارده؟ "
            + (f"آخر مرة إنت قلت إنك كنت بتشتكي من {symptom}. " if symptom else "")
            + "احكيلي براحتك حالتك اتغيرت إزاي من وقتها؟"
        )
        try:
            raw = await self.provider.generate_text(
                build_followup_opening_user_message(
                    first_name=first_name,
                    prior_story=prior_story.model_dump(mode="json"),
                    interval_days=interval_days,
                ),
                system_prompt=FOLLOWUP_OPENING_SYSTEM_PROMPT,
                response_schema=OPENING_RESPONSE_SCHEMA,
            )
            message = OpeningMessageResult.model_validate(json.loads(raw)).message.strip()
        except Exception:
            return fallback
        if not _ARABIC.search(message) or first_name not in message or message.count("؟") + message.count("?") != 1:
            return fallback
        return message

    @staticmethod
    def fallback(first_name: str, specialty: str | None, chief_complaint: str | None) -> str:
        spoken_specialty = localize_patient_facing_text(specialty or "") or None
        context = ""
        if spoken_specialty and chief_complaint:
            context = f" عرفت إن زيارتك كانت عند دكتور {spoken_specialty} بسبب {chief_complaint}."
        elif spoken_specialty:
            context = f" عرفت إن زيارتك كانت عند دكتور {spoken_specialty}."
        elif chief_complaint:
            context = f" عرفت إن سبب زيارتك كان {chief_complaint}."
        return (
            f"إزيك يا {first_name}، عامل إيه؟ أنا مساعد CareLoop، وهساعدك تنظم اللي حصل في زيارتك الأخيرة."
            f"{context} احكيلي براحتك إيه اللي حصل معاك."
        )


class PatientOnboardingConversationManager:
    ACTIVE_STATUSES = ("not_started", "in_progress", "ready_for_review")

    def __init__(
        self,
        story_service: PatientStoryProcessingService | None = None,
        opening_generator: PatientOnboardingOpeningGenerator | None = None,
    ):
        self.story_service = story_service or PatientStoryProcessingService()
        self.opening_generator = opening_generator or PatientOnboardingOpeningGenerator()

    async def start_or_resume(
        self,
        db: Session,
        patient: PatientRecord,
        visit_id: UUID | None = None,
    ) -> OnboardingSessionOut:
        visit = self._resolve_visit(db, patient.id, visit_id)
        existing = (
            db.query(PatientOnboardingSession)
            .filter(
                PatientOnboardingSession.patient_id == patient.id,
                PatientOnboardingSession.visit_id == visit.id,
                PatientOnboardingSession.conversation_type == "initial",
                PatientOnboardingSession.status.in_(self.ACTIVE_STATUSES),
            )
            .order_by(PatientOnboardingSession.updated_at.desc())
            .first()
        )
        if existing:
            return self._session_out(db, existing, patient, visit, resumed=True)

        first_name = self._first_name(patient.full_name)
        specialty = self._visit_specialty(db, visit)
        opening = await self.opening_generator.generate(
            first_name=first_name,
            specialty=specialty,
            chief_complaint=visit.chief_complaint,
        )
        session = PatientOnboardingSession(
            patient_id=patient.id,
            visit_id=visit.id,
            status="in_progress",
            stage="storytelling",
            draft_story=PatientStory().model_dump(mode="json"),
            asked_topics=[],
            corrections=[],
            uncertainty={},
            opening_message=opening,
        )
        db.add(session)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = (
                db.query(PatientOnboardingSession)
                .filter(
                    PatientOnboardingSession.patient_id == patient.id,
                    PatientOnboardingSession.visit_id == visit.id,
                    PatientOnboardingSession.conversation_type == "initial",
                    PatientOnboardingSession.status.in_(self.ACTIVE_STATUSES),
                )
                .first()
            )
            if not existing:
                raise
            return self._session_out(db, existing, patient, visit, resumed=True)
        db.refresh(session)
        return self._session_out(db, session, patient, visit, resumed=False)

    async def start_or_resume_followup(
        self,
        db: Session,
        patient: PatientRecord,
        opportunity: PatientFollowUpOpportunity,
        prior_report: PatientReportedVisitReport,
    ) -> OnboardingSessionOut:
        if opportunity.patient_id != patient.id:
            raise OnboardingNotFoundError("Follow-up opportunity not found")
        visit = self._resolve_visit(db, patient.id, opportunity.visit_id)
        prior_story = PatientStory.model_validate(prior_report.report_json)
        if opportunity.active_session_id:
            existing = db.get(PatientOnboardingSession, opportunity.active_session_id)
            if existing and existing.patient_id == patient.id and existing.status in self.ACTIVE_STATUSES:
                # A follow-up draft is a continuation of the last confirmed report.
                # Backfill only unknown fields so answers already collected in this
                # follow-up remain untouched, including sessions from older builds.
                merged_story = self._merge_prior_story(existing.draft_story, prior_story)
                # Repair inherited current-status answers in drafts created by
                # older builds. Keep anything actually supported by a turn in
                # this session, including repeated wording from the patient.
                turns = db.query(PatientOnboardingTurn).filter_by(session_id=existing.id).all()
                for field in ("symptom_progress", "new_symptoms", "test_completion", "medication_adherence", "instruction_difficulties", "follow_up_attendance", "additional_concerns"):
                    original = getattr(prior_story, field)
                    fact = merged_story[field]
                    if original.status != "unknown" and fact == original.model_dump(mode="json"):
                        supported_now = any(quote and quote in turn.patient_message for turn in turns for quote in fact.get("evidence", []))
                        if not supported_now:
                            merged_story[field] = PatientStory().model_dump(mode="json")[field]
                if merged_story != existing.draft_story:
                    existing.draft_story = merged_story
                    existing.updated_at = datetime.now(timezone.utc)
                    db.add(existing)
                    db.commit()
                    db.refresh(existing)
                return self._session_out(db, existing, patient, visit, resumed=True)
        opening = await self.opening_generator.generate_followup(
            first_name=self._first_name(patient.full_name),
            prior_story=prior_story,
            interval_days=opportunity.interval_days,
        )
        session = PatientOnboardingSession(
            patient_id=patient.id,
            visit_id=visit.id,
            conversation_type="followup",
            follow_up_opportunity_id=opportunity.id,
            prior_report_id=prior_report.id,
            status="in_progress",
            stage="storytelling",
            # Preserve background history, but never pre-answer this call's
            # progress/adherence/test questions with the previous call's answers.
            draft_story=self._merge_prior_story({}, prior_story),
            asked_topics=[],
            corrections=[],
            uncertainty={},
            opening_message=opening,
        )
        db.add(session)
        db.flush()
        opportunity.active_session_id = session.id
        opportunity.status = "in_progress"
        db.add(opportunity)
        db.commit()
        db.refresh(session)
        return self._session_out(db, session, patient, visit, resumed=False)

    @staticmethod
    def _story_is_empty(story: dict | None) -> bool:
        if not story:
            return True
        try:
            parsed = PatientStory.model_validate(story)
        except ValidationError:
            return False
        facts = (
            parsed.chief_complaint,
            parsed.symptoms,
            parsed.symptom_duration,
            parsed.symptom_progress,
            parsed.chronic_conditions,
            parsed.current_medications,
            parsed.medication_allergies,
            parsed.visit_experience,
            parsed.medical_history,
            parsed.new_symptoms,
            parsed.test_completion,
            parsed.medication_adherence,
            parsed.instruction_difficulties,
            parsed.follow_up_attendance,
            parsed.additional_concerns,
        )
        return all(item.status == "unknown" and not item.values for item in facts) and parsed.doctor_reported.status == "unknown"

    @staticmethod
    def _merge_prior_story(current: dict | None, prior: PatientStory) -> dict:
        """Carry background history only; current follow-up answers stay fresh."""
        draft = PatientStory.model_validate(current or {}).model_copy(deep=True)
        for field in (
            "chief_complaint", "symptoms", "symptom_duration",
            "chronic_conditions", "current_medications", "medication_allergies",
            "visit_experience", "medical_history",
        ):
            existing = getattr(draft, field)
            original = getattr(prior, field)
            if existing.status == "unknown" and original.status != "unknown":
                setattr(draft, field, original.model_copy(deep=True))
        if draft.doctor_reported.status == "unknown" and prior.doctor_reported.status != "unknown":
            draft.doctor_reported = prior.doctor_reported.model_copy(deep=True)
        return draft.model_dump(mode="json")

    async def process_message(
        self,
        db: Session,
        patient: PatientRecord,
        *,
        session_id: UUID,
        message: str,
        client_request_id: str | None,
    ) -> OnboardingMessageOut:
        request_id = client_request_id or str(uuid4())
        session = (
            db.query(PatientOnboardingSession)
            .with_for_update()
            .filter_by(id=session_id, patient_id=patient.id)
            .first()
        )
        if not session:
            raise OnboardingNotFoundError("Onboarding session not found")
        duplicate = db.query(PatientOnboardingTurn).filter_by(
            session_id=session.id,
            client_request_id=request_id,
        ).first()
        if duplicate:
            if duplicate.patient_message != message.strip():
                raise OnboardingStateError("The client request ID was already used for different content")
            return OnboardingMessageOut.model_validate(duplicate.response_json)
        if session.status in {"ready_for_review", "completed"}:
            raise OnboardingStateError("This onboarding session is no longer accepting story messages")

        visit = db.query(Visit).filter_by(id=session.visit_id, patient_id=patient.id).first()
        if not visit:
            raise OnboardingNotFoundError("Authorized visit not found")
        try:
            current_story = PatientStory.model_validate(session.draft_story)
            story_input = PatientStoryInput(
                patient_context=self._patient_context(db, patient, visit),
                current_story=current_story,
                asked_topics=list(session.asked_topics or []),
                recent_conversation=[
                    ConversationHistoryTurn(
                        patient_message=turn.patient_message,
                        assistant_message=turn.assistant_message,
                        selected_topic=turn.selected_topic,
                    )
                    for turn in (
                        db.query(PatientOnboardingTurn)
                        .filter_by(session_id=session.id)
                        .order_by(PatientOnboardingTurn.created_at.desc(), PatientOnboardingTurn.id.desc())
                        .limit(4)
                        .all()
                    )[::-1]
                ],
                new_transcript=message.strip(),
                conversation_type=session.conversation_type,
                prior_confirmed_story=(
                    PatientStory.model_validate(db.get(PatientReportedVisitReport, session.prior_report_id).report_json)
                    if session.prior_report_id and db.get(PatientReportedVisitReport, session.prior_report_id)
                    else None
                ),
            )
            result = await self.story_service.process_patient_story(story_input)
        except (PatientStoryError, ValidationError) as exc:
            db.rollback()
            cause = exc.__cause__
            if isinstance(cause, RagAnswerNotConfiguredError):
                error_code = "provider_not_configured"
            elif isinstance(cause, RagAnswerTimeoutError):
                error_code = "provider_timeout"
            elif isinstance(cause, RagAnswerRateLimitError):
                error_code = "provider_rate_limit"
            elif isinstance(exc, (PatientStoryInvalidOutputError, PatientStoryUnsupportedEvidenceError)):
                error_code = "invalid_structured_output"
            elif isinstance(exc, PatientStoryProviderError):
                error_code = "provider_unavailable"
            else:
                error_code = "invalid_story_state"
            logger.warning(
                "Patient onboarding processing failed code=%s error_type=%s cause_type=%s",
                error_code,
                type(exc).__name__,
                type(cause).__name__ if cause else "none",
            )
            raise OnboardingProcessingError(
                "Patient story processing failed; the saved draft was preserved",
                code=error_code,
            ) from exc

        stop_requested = patient_requested_stop(message) or result.extracted_data.stop_requested
        asked_topics = list(session.asked_topics or [])
        selected_topic = result.selected_topic
        ready_for_review = result.ready_for_review
        clarification_required = result.clarification_required
        if stop_requested:
            status, stage = "in_progress", "paused"
            selected_topic, ready_for_review = None, False
            assistant_message = f"تمام يا {self._first_name(patient.full_name)}، مفيش مشكلة. هنكمل من نفس المكان وقت ما تحب."
        elif result.safety_flags:
            status, stage = "in_progress", "paused"
            selected_topic, ready_for_review = None, False
            assistant_message = "اللي قلته مهم، فمش هكمل الأسئلة العادية دلوقتي. من فضلك اطلب مساعدة عاجلة من مقدم رعاية."
        elif clarification_required:
            status, stage = "in_progress", "clarification"
            selected_topic, ready_for_review = None, False
            assistant_message = result.next_question or "تمام، ممكن تقول المعلومة دي تاني بكلامك عشان أفهمها صح؟"
        elif ready_for_review:
            status, stage = "ready_for_review", "review"
            assistant_message = "تمام، سجلت اللي حكيته كمعلومات منك ولسه مش مراجعة طبيًا. تقدر تراجعها قبل التأكيد النهائي."
        else:
            status, stage = "in_progress", "storytelling"
            assistant_message = result.next_question or "تمام، احكيلي أي تفاصيل تانية فاكرها عن الزيارة."
            if selected_topic and selected_topic not in asked_topics:
                asked_topics.append(selected_topic)

        if result.degraded_mode and not stop_requested and not result.safety_flags:
            assistant_message = f"سجلت إجابتك زي ما قلتها. {assistant_message}"

        session.status = status
        session.stage = stage
        session.draft_story = result.proposed_story.model_dump(mode="json")
        session.asked_topics = asked_topics
        session.corrections = list(session.corrections or []) + [
            item.model_dump(mode="json") for item in result.extracted_data.corrections
        ]
        prior_uncertainty = dict(session.uncertainty or {})
        prior_conflicts = list(prior_uncertainty.get("contradictions", []))
        session.uncertainty = {
            "patient_uncertain": bool(prior_uncertainty.get("patient_uncertain"))
            or result.extracted_data.patient_uncertain,
            "contradictions": list(dict.fromkeys(prior_conflicts + result.extracted_data.contradictions)),
            "safety_flags": [item.model_dump(mode="json") for item in result.safety_flags],
            "provider_fallback_used": bool(prior_uncertainty.get("provider_fallback_used"))
            or result.degraded_mode,
        }
        session.updated_at = datetime.now(timezone.utc)
        response = OnboardingMessageOut(
            session_id=session.id,
            client_request_id=request_id,
            status=status,
            stage=stage,
            assistant_message=assistant_message,
            selected_topic=selected_topic,
            ready_for_review=ready_for_review,
            clarification_required=clarification_required,
            safety_flags=[item.model_dump(mode="json") for item in result.safety_flags],
        )
        turn = PatientOnboardingTurn(
            session_id=session.id,
            client_request_id=request_id,
            patient_message=message.strip(),
            assistant_message=assistant_message,
            selected_topic=selected_topic,
            response_json=response.model_dump(mode="json"),
        )
        db.add(session)
        db.add(turn)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            duplicate = db.query(PatientOnboardingTurn).filter_by(
                session_id=session.id,
                client_request_id=request_id,
            ).first()
            if duplicate:
                if duplicate.patient_message != message.strip():
                    raise OnboardingStateError("The client request ID was already used for different content")
                return OnboardingMessageOut.model_validate(duplicate.response_json)
            raise
        return response

    def status(self, db: Session, patient: PatientRecord, visit_id: UUID | None = None) -> OnboardingStatusOut:
        query = db.query(PatientOnboardingSession).filter(
            PatientOnboardingSession.patient_id == patient.id,
            PatientOnboardingSession.conversation_type == "initial",
        )
        if visit_id:
            self._resolve_visit(db, patient.id, visit_id)
            query = query.filter(PatientOnboardingSession.visit_id == visit_id)
        session = query.order_by(PatientOnboardingSession.updated_at.desc()).first()
        if not session:
            return OnboardingStatusOut(has_session=False)
        return OnboardingStatusOut(
            has_session=True,
            session_id=session.id,
            visit_id=session.visit_id,
            status=session.status,
            stage=session.stage,
            ready_for_review=session.status == "ready_for_review",
        )

    def get_session(
        self,
        db: Session,
        patient: PatientRecord,
        session_id: UUID | None = None,
    ) -> OnboardingSessionOut:
        query = db.query(PatientOnboardingSession).filter_by(patient_id=patient.id)
        if session_id:
            query = query.filter(PatientOnboardingSession.id == session_id)
        session = query.order_by(PatientOnboardingSession.updated_at.desc()).first()
        if not session:
            raise OnboardingNotFoundError("Onboarding session not found")
        visit = db.query(Visit).filter_by(id=session.visit_id, patient_id=patient.id).first()
        if not visit:
            raise OnboardingNotFoundError("Authorized visit not found")
        return self._session_out(db, session, patient, visit, resumed=True)

    def summary(
        self,
        db: Session,
        patient: PatientRecord,
        session_id: UUID | None = None,
    ) -> OnboardingSummaryOut:
        session_out = self.get_session(db, patient, session_id)
        return OnboardingSummaryOut(
            session_id=session_out.session_id,
            visit_id=session_out.visit_context.visit_id,
            status=session_out.status,
            ready_for_review=session_out.status == "ready_for_review",
            patient_reported_story=session_out.draft_story,
            corrections=session_out.corrections,
            uncertainty=session_out.uncertainty,
        )

    def confirm(
        self,
        db: Session,
        patient: PatientRecord,
        payload: OnboardingConfirmIn,
    ) -> OnboardingConfirmationOut:
        session = (
            db.query(PatientOnboardingSession)
            .with_for_update()
            .filter_by(id=payload.session_id, patient_id=patient.id)
            .first()
        )
        if not session:
            raise OnboardingNotFoundError("Onboarding session not found")
        visit = db.query(Visit).filter_by(id=session.visit_id, patient_id=patient.id).first()
        if not visit:
            raise OnboardingNotFoundError("Authorized visit not found")

        final_story = PatientStory.model_validate(payload.final_story).model_dump(mode="json")
        existing = db.query(PatientReportedVisitReport).filter_by(session_id=session.id).first()
        if existing:
            if existing.report_json != final_story:
                raise OnboardingStateError("This onboarding session was already confirmed with different content")
            return self._confirmation_out(patient, session, existing, already_completed=True)
        if session.status != "ready_for_review":
            raise OnboardingStateError("This onboarding session is not ready for confirmation")
        if self._as_utc(session.updated_at) != self._as_utc(payload.expected_updated_at):
            raise OnboardingStateError("The onboarding draft changed; reload it before confirming")

        original_story = PatientStory.model_validate(session.draft_story).model_dump(mode="json")
        correction_audit = self._build_correction_audit(original_story, final_story)
        report = PatientReportedVisitReport(
            session_id=session.id,
            patient_id=patient.id,
            visit_id=visit.id,
            report_type=session.conversation_type,
            sequence_number=(
                db.query(PatientReportedVisitReport)
                .filter_by(patient_id=patient.id, visit_id=visit.id)
                .count()
            ),
            parent_report_id=session.prior_report_id,
            follow_up_opportunity_id=session.follow_up_opportunity_id,
            report_json=final_story,
            correction_audit=correction_audit,
            source="patient_reported",
            clinical_verification="unverified",
        )
        session.draft_story = final_story
        session.corrections = list(session.corrections or []) + correction_audit
        session.status = "completed"
        session.stage = "completed"
        session.updated_at = datetime.now(timezone.utc)
        db.add(report)
        db.add(session)
        try:
            db.flush()
            if session.conversation_type == "initial":
                settings = get_settings()
                confirmed_at = report.confirmed_at or datetime.now(timezone.utc)
                for interval in settings.patient_followup_intervals_days:
                    existing_opportunity = db.query(PatientFollowUpOpportunity).filter_by(
                        source_report_id=report.id, interval_days=interval
                    ).first()
                    if not existing_opportunity:
                        db.add(PatientFollowUpOpportunity(
                            patient_id=patient.id,
                            visit_id=visit.id,
                            source_report_id=report.id,
                            interval_days=interval,
                            due_at=confirmed_at + timedelta(days=interval),
                        ))
            elif session.follow_up_opportunity_id:
                opportunity = db.get(PatientFollowUpOpportunity, session.follow_up_opportunity_id)
                if opportunity:
                    opportunity.status = "completed"
                    opportunity.completed_report_id = report.id
                    db.add(opportunity)
            from app.services.patient_report_indexing_service import enqueue_patient_report_indexing

            enqueue_patient_report_indexing(db, report)
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            existing = db.query(PatientReportedVisitReport).filter_by(session_id=session.id).first()
            if existing and existing.report_json == final_story:
                refreshed_session = db.get(PatientOnboardingSession, session.id)
                return self._confirmation_out(patient, refreshed_session or session, existing, already_completed=True)
            raise OnboardingStateError("This onboarding session has already been confirmed") from exc
        db.refresh(report)
        return self._confirmation_out(patient, session, report, already_completed=False)

    def confirmed_report(
        self,
        db: Session,
        patient: PatientRecord,
        session_id: UUID,
    ) -> ConfirmedPatientReportOut:
        report = (
            db.query(PatientReportedVisitReport)
            .filter_by(session_id=session_id, patient_id=patient.id)
            .first()
        )
        if not report:
            raise OnboardingNotFoundError("Confirmed patient report not found")
        return ConfirmedPatientReportOut(
            report_id=report.id,
            session_id=report.session_id,
            visit_id=report.visit_id,
            patient_reported_story=PatientStory.model_validate(report.report_json),
            correction_audit=list(report.correction_audit or []),
            confirmed_at=report.confirmed_at,
            report_type=report.report_type,
        )

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _build_correction_audit(original: dict, final: dict) -> list[dict]:
        audit: list[dict] = []
        for field in PatientStory.model_fields:
            before = original.get(field, {})
            after = final.get(field, {})
            if before != after:
                audit.append(
                    {
                        "field": field,
                        "previous": before,
                        "confirmed": after,
                        "source": "patient_reported",
                        "clinical_verification": "unverified",
                    }
                )
        return audit

    def _confirmation_out(
        self,
        patient: PatientRecord,
        session: PatientOnboardingSession,
        report: PatientReportedVisitReport,
        *,
        already_completed: bool,
    ) -> OnboardingConfirmationOut:
        first_name = self._first_name(patient.full_name)
        return OnboardingConfirmationOut(
            session_id=session.id,
            report_id=report.id,
            visit_id=report.visit_id,
            completion_message=(
                f"تمام يا {first_name}، كده خلصنا استكمال بياناتك. "
                "تقدر دلوقتي تدخل على البروفايل بتاعك."
            ),
            confirmed_at=report.confirmed_at,
            already_completed=already_completed,
            report_type=report.report_type,
        )

    @staticmethod
    def _resolve_visit(db: Session, patient_id: UUID, visit_id: UUID | None) -> Visit:
        query = db.query(Visit).filter(Visit.patient_id == patient_id)
        if visit_id:
            visit = query.filter(Visit.id == visit_id).first()
        else:
            visit = query.order_by(Visit.visit_date.desc(), Visit.created_at.desc(), Visit.id.desc()).first()
        if not visit:
            raise OnboardingNotFoundError("Authorized patient visit not found")
        return visit

    @staticmethod
    def _first_name(full_name: str) -> str:
        return full_name.strip().split()[0] if full_name.strip() else "صديقي"

    @staticmethod
    def _age(patient: PatientRecord) -> int | None:
        if not patient.date_of_birth:
            return None
        today = datetime.now(timezone.utc).date()
        dob = patient.date_of_birth.date()
        return max(0, today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)))

    @staticmethod
    def _visit_specialty(db: Session, visit: Visit) -> str | None:
        if visit.specialty:
            return visit.specialty
        profile = db.get(DoctorProfile, visit.doctor_id)
        return profile.specialty if profile else None

    def _patient_context(self, db: Session, patient: PatientRecord, visit: Visit) -> PatientContext:
        return PatientContext(
            first_name=self._first_name(patient.full_name),
            age=self._age(patient),
            specialty=self._visit_specialty(db, visit),
            chief_complaint=visit.chief_complaint,
        )

    def _session_out(
        self,
        db: Session,
        session: PatientOnboardingSession,
        patient: PatientRecord,
        visit: Visit,
        *,
        resumed: bool,
    ) -> OnboardingSessionOut:
        turns = (
            db.query(PatientOnboardingTurn)
            .filter_by(session_id=session.id)
            .order_by(PatientOnboardingTurn.created_at.asc(), PatientOnboardingTurn.id.asc())
            .all()
        )
        return OnboardingSessionOut(
            session_id=session.id,
            visit_context=OnboardingVisitContextOut(
                visit_id=visit.id,
                patient_first_name=self._first_name(patient.full_name),
                specialty=self._visit_specialty(db, visit),
                chief_complaint=visit.chief_complaint,
                visit_date=visit.visit_date,
            ),
            status=session.status,
            stage=session.stage,
            opening_message=localize_patient_facing_text(session.opening_message),
            draft_story=PatientStory.model_validate(session.draft_story),
            asked_topics=list(session.asked_topics or []),
            corrections=list(session.corrections or []),
            uncertainty=dict(session.uncertainty or {}),
            turns=[
                OnboardingTurnOut(
                    id=item.id,
                    client_request_id=item.client_request_id,
                    patient_message=item.patient_message,
                    assistant_message=item.assistant_message,
                    selected_topic=item.selected_topic,
                    created_at=item.created_at,
                )
                for item in turns
            ],
            created_at=session.created_at,
            updated_at=session.updated_at,
            resumed=resumed,
            conversation_type=session.conversation_type,
            follow_up_opportunity_id=session.follow_up_opportunity_id,
        )
