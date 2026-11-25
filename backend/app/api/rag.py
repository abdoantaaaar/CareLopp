import base64
from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_linked_patient, get_patient_record_for_user, require_doctor, require_patient
from app.db.session import get_db
from app.models import (
    Notification,
    PatientFollowUpOpportunity,
    PatientOnboardingSession,
    PatientReportedVisitReport,
    User,
    UserRole,
    Visit,
)
from app.schemas.rag import (
    DoctorAssistantIn,
    DoctorFollowUpScheduleIn,
    DoctorFollowUpScheduleOut,
    RagAnswerIn,
    RagAnswerOut,
    RagSearchIn,
    RagSearchOut,
    RagVoiceAnswerOut,
)
from app.core.config import get_settings
from app.services.audio_validation import AudioValidationError, validate_audio
from app.services.speech_to_text import SpeechToTextService, SpeechToTextError
from app.services.text_to_speech import ElevenLabsTextToSpeechService, TextToSpeechError
from app.services.embedding_service import (
    EmbeddingInvalidResponseError,
    EmbeddingNotConfiguredError,
    EmbeddingProviderError,
    EmbeddingRateLimitError,
    EmbeddingTimeoutError,
)
from app.services.rag_service import RagDisabledError, RagPrivacyError, RagRetrievalService
from app.services.rag_answer_provider import (
    RagAnswerInvalidResponseError,
    RagAnswerNotConfiguredError,
    RagAnswerProviderError,
    RagAnswerRateLimitError,
    RagAnswerTimeoutError,
)
from app.services.rag_answer_service import (
    RagAnswerDisabledError,
    RagAnswerGroundingError,
    RagAnswerService,
)
from app.services.doctor_agent_service import DoctorAgentService


router = APIRouter(tags=["rag-retrieval"])


def get_rag_service() -> RagRetrievalService:
    return RagRetrievalService()


def get_rag_answer_service() -> RagAnswerService:
    return RagAnswerService()


def get_doctor_assistant_service() -> DoctorAgentService:
    return DoctorAgentService()


def get_assistant_stt_service() -> SpeechToTextService:
    return SpeechToTextService()


def get_assistant_tts_service() -> ElevenLabsTextToSpeechService:
    return ElevenLabsTextToSpeechService()


async def _search(db: Session, patient_id: UUID, payload: RagSearchIn, service: RagRetrievalService) -> RagSearchOut:
    try:
        results = await service.search_patient_history(db, patient_id, payload.question, payload.top_k)
        return RagSearchOut(question=payload.question, results=results)
    except RagDisabledError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except RagPrivacyError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except EmbeddingNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="RAG embedding provider is not configured") from exc
    except EmbeddingRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="RAG provider is busy") from exc
    except EmbeddingTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="RAG provider timed out") from exc
    except (EmbeddingProviderError, EmbeddingInvalidResponseError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="RAG provider failed") from exc


async def _answer(
    db: Session,
    patient_id: UUID,
    payload: RagAnswerIn,
    service: RagAnswerService,
    audience: Literal["patient", "doctor"],
) -> RagAnswerOut:
    try:
        return await service.answer_patient_question(
            db,
            patient_id,
            payload.question,
            audience,
            payload.history,
        )
    except (RagAnswerDisabledError, RagAnswerNotConfiguredError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except RagPrivacyError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RagAnswerRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="RAG answer provider is busy") from exc
    except RagAnswerTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="RAG answer provider timed out") from exc
    except (RagAnswerProviderError, RagAnswerInvalidResponseError, RagAnswerGroundingError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Grounded answer generation failed") from exc
    except RagDisabledError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except EmbeddingNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="RAG embedding provider is not configured") from exc
    except EmbeddingRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="RAG embedding provider is busy") from exc
    except EmbeddingTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="RAG embedding provider timed out") from exc
    except (EmbeddingProviderError, EmbeddingInvalidResponseError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="RAG embedding provider failed") from exc


@router.post("/api/v1/patient/assistant/search", response_model=RagSearchOut)
async def patient_search(
    payload: RagSearchIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    service: RagRetrievalService = Depends(get_rag_service),
):
    patient = get_patient_record_for_user(db, user.id)
    return await _search(db, patient.id, payload, service)


@router.post("/api/v1/doctor/patients/{patient_id}/assistant/search", response_model=RagSearchOut)
async def doctor_search(
    patient_id: UUID,
    payload: RagSearchIn,
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
    service: RagRetrievalService = Depends(get_rag_service),
):
    get_linked_patient(db, user.id, patient_id)
    return await _search(db, patient_id, payload, service)


@router.post("/api/v1/patient/assistant/answer", response_model=RagAnswerOut)
async def patient_answer(
    payload: RagAnswerIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    service: RagAnswerService = Depends(get_rag_answer_service),
):
    patient = get_patient_record_for_user(db, user.id)
    return await _answer(db, patient.id, payload, service, "patient")


@router.post("/api/v1/doctor/patients/{patient_id}/assistant/answer", response_model=RagAnswerOut)
async def doctor_answer(
    patient_id: UUID,
    payload: RagAnswerIn,
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
    service: RagAnswerService = Depends(get_rag_answer_service),
):
    get_linked_patient(db, user.id, patient_id)
    return await _answer(db, patient_id, payload, service, "doctor")


@router.post("/api/v1/doctor/assistant/answer", response_model=RagAnswerOut)
async def doctor_home_answer(
    payload: DoctorAssistantIn,
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
    service: DoctorAgentService = Depends(get_doctor_assistant_service),
):
    """Answer a homepage question after server-side linked-patient resolution."""
    try:
        # Do not pass ``service.answer`` as getattr's default here.  Python
        # evaluates function arguments before calling getattr, so the old
        # expression raised AttributeError for the native DoctorAgentService
        # even though it already exposes handle_doctor_agent_request().
        handler = getattr(service, "handle_doctor_agent_request", None)
        if handler is None:
            # Backwards-compatible fallback for older injected test/services.
            handler = getattr(service, "answer")
        return await handler(db, user.id, payload)
    except (RagAnswerDisabledError, RagAnswerNotConfiguredError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except RagPrivacyError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RagAnswerRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="RAG answer provider is busy") from exc
    except RagAnswerTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="RAG answer provider timed out") from exc
    except (RagAnswerProviderError, RagAnswerInvalidResponseError, RagAnswerGroundingError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Grounded answer generation failed") from exc


@router.post(
    "/api/v1/doctor/assistant/followups",
    response_model=DoctorFollowUpScheduleOut,
    status_code=status.HTTP_201_CREATED,
)
def confirm_doctor_followup(
    payload: DoctorFollowUpScheduleIn,
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    """Persist the doctor's explicitly confirmed voice-follow-up proposal."""
    report = (
        db.query(PatientReportedVisitReport)
        .join(PatientOnboardingSession, PatientOnboardingSession.id == PatientReportedVisitReport.session_id)
        .join(Visit, Visit.id == PatientReportedVisitReport.visit_id)
        .filter(
            PatientReportedVisitReport.id == payload.source_report_id,
            PatientOnboardingSession.status == "completed",
            Visit.doctor_id == user.id,
        )
        .with_for_update()
        .first()
    )
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Confirmed patient report not found")
    patient = get_linked_patient(db, user.id, report.patient_id)
    portal_user = db.get(User, patient.portal_user_id) if patient.portal_user_id else None
    if not portal_user or not portal_user.is_active or portal_user.role != UserRole.PATIENT:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Patient must have an active account to receive a follow-up")

    now = datetime.now(timezone.utc)
    due_at = now + timedelta(minutes=payload.delay_minutes)
    interval_days = max(1, ceil(payload.delay_minutes / (24 * 60)))
    opportunity = (
        db.query(PatientFollowUpOpportunity)
        .filter_by(source_report_id=report.id, interval_days=interval_days)
        .with_for_update()
        .first()
    )
    if opportunity and opportunity.status not in {"scheduled", "postponed"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This follow-up has already started or is closed")
    if opportunity is None:
        opportunity = PatientFollowUpOpportunity(
            patient_id=patient.id,
            visit_id=report.visit_id,
            source_report_id=report.id,
            interval_days=interval_days,
            due_at=due_at,
            status="scheduled",
        )
        db.add(opportunity)
        db.flush()
    else:
        opportunity.due_at = due_at
        opportunity.postponed_until = None
        opportunity.status = "scheduled"

    cairo_due = due_at.astimezone(ZoneInfo("Africa/Cairo"))
    notification_body = f"حدد دكتورك متابعة صوتية يوم {cairo_due.strftime('%d/%m')} الساعة {cairo_due.strftime('%H:%M')} عبر CareLoop."
    scheduled_notice = db.query(Notification).filter_by(
        recipient_user_id=portal_user.id,
        type="follow_up_scheduled",
        related_entity_id=opportunity.id,
    ).first()
    if scheduled_notice:
        scheduled_notice.title = "تم تحديد متابعة جديدة"
        scheduled_notice.body = notification_body
        scheduled_notice.read_at = None
    else:
        db.add(Notification(
            recipient_user_id=portal_user.id,
            type="follow_up_scheduled",
            title="تم تحديد متابعة جديدة",
            body=notification_body,
            related_entity_id=opportunity.id,
        ))
    db.commit()
    db.refresh(opportunity)
    return DoctorFollowUpScheduleOut(
        opportunity_id=opportunity.id,
        patient_name=patient.full_name,
        due_at=opportunity.due_at,
        delay_minutes=payload.delay_minutes,
        message="تم تحديد المتابعة وإرسال إشعار داخل التطبيق للمريض.",
    )


async def _voice_answer(
    *,
    db: Session,
    patient_id: UUID,
    audience: Literal["patient", "doctor"],
    consent_confirmed: bool,
    file: UploadFile,
    answer_service: RagAnswerService,
    stt_service: SpeechToTextService,
    tts_service: ElevenLabsTextToSpeechService,
) -> RagVoiceAnswerOut:
    if not consent_confirmed:
        raise HTTPException(status_code=409, detail="Recording consent is required")
    settings = get_settings()
    data = await file.read(settings.stt_max_upload_bytes + 1)
    if len(data) > settings.stt_max_upload_bytes:
        raise HTTPException(status_code=413, detail="Audio file is too large")
    try:
        extension, content_type = validate_audio(data, file.filename, file.content_type)
        transcription = await run_in_threadpool(
            stt_service.transcribe,
            filename=file.filename or f"assistant.{extension}",
            content_type=content_type,
            data=data,
        )
        answer = await answer_service.answer_patient_question(db, patient_id, transcription.text, audience, [])
        speech = await tts_service.synthesize_speech(answer.answer, cacheable=False)
    except AudioValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except SpeechToTextError as exc:
        raise HTTPException(status_code=503, detail="Speech transcription is temporarily unavailable") from exc
    except TextToSpeechError as exc:
        raise HTTPException(status_code=503, detail="Assistant speech is temporarily unavailable") from exc
    return RagVoiceAnswerOut(
        transcript=transcription.text,
        answer=answer,
        audio_base64=base64.b64encode(speech.audio).decode("ascii"),
        audio_media_type=speech.media_type,
    )


@router.post("/api/v1/patient/assistant/voice", response_model=RagVoiceAnswerOut)
async def patient_voice_answer(
    consent_confirmed: bool = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    answer_service: RagAnswerService = Depends(get_rag_answer_service),
    stt_service: SpeechToTextService = Depends(get_assistant_stt_service),
    tts_service: ElevenLabsTextToSpeechService = Depends(get_assistant_tts_service),
):
    patient = get_patient_record_for_user(db, user.id)
    return await _voice_answer(
        db=db, patient_id=patient.id, audience="patient", consent_confirmed=consent_confirmed,
        file=file, answer_service=answer_service, stt_service=stt_service, tts_service=tts_service,
    )


@router.post("/api/v1/doctor/patients/{patient_id}/assistant/voice", response_model=RagVoiceAnswerOut)
async def doctor_voice_answer(
    patient_id: UUID,
    consent_confirmed: bool = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
    answer_service: RagAnswerService = Depends(get_rag_answer_service),
    stt_service: SpeechToTextService = Depends(get_assistant_stt_service),
    tts_service: ElevenLabsTextToSpeechService = Depends(get_assistant_tts_service),
):
    get_linked_patient(db, user.id, patient_id)
    return await _voice_answer(
        db=db, patient_id=patient_id, audience="doctor", consent_confirmed=consent_confirmed,
        file=file, answer_service=answer_service, stt_service=stt_service, tts_service=tts_service,
    )
