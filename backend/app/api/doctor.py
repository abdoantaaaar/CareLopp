from datetime import datetime, timedelta, timezone
from time import monotonic
import secrets
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_linked_patient, get_staff_clinic_id, require_doctor
from app.core.security import hash_invitation_code
from app.db.session import get_db
from app.models import (
    Appointment,
    AppointmentStatus,
    CarePlan,
    ClinicalNote,
    DoctorPatientLink,
    Document,
    FollowUpTask,
    MedicationInstruction,
    MedicalSummary,
    NoteSource,
    Notification,
    PatientInvitation,
    PatientRecord,
    Prescription,
    PrescriptionImage,
    User,
    UserRole,
    Visit,
    VisitStatus,
)
from app.core.config import get_settings
from app.schemas.api import AppointmentIn, AppointmentPatch, DraftIn, InvitationIn, InvitationOut, MedicalSummaryApprovalIn, MedicalSummaryOut, MedicalSummaryPayload, MedicalSummaryUpdateIn, MessageOut, PatientCreateIn, PatientRecordOut, TranscriptionOut, VisitIn
from app.services.state import build_state
from app.services.speech_to_text import (
    EmptyTranscriptionError,
    SpeechProviderAuthError,
    SpeechProviderNotConfiguredError,
    SpeechProviderRateLimitError,
    SpeechProviderTimeoutError,
    SpeechProviderUnavailableError,
    SpeechToTextService,
)
from app.services.medical_summarization import (
    MedicalSummarizationService,
    MedicalSummarizationProvider,
    SummarizationError,
    SummarizationInvalidOutputError,
    SummarizationNotConfiguredError,
    SummarizationRateLimitError,
    SummarizationTimeoutError,
)
from app.services.rag_indexing_service import enqueue_visit_indexing
from app.services.audio_validation import AudioValidationError, validate_audio

router = APIRouter(prefix="/api/v1/doctor", tags=["doctor"])

@router.get("/patients/{patient_id}/prescriptions")
def patient_prescriptions(patient_id: UUID, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    get_linked_patient(db, user.id, patient_id)
    items = db.query(Prescription).filter_by(patient_id=patient_id).order_by(Prescription.created_at.desc()).all()
    image_rows = db.query(PrescriptionImage).filter(PrescriptionImage.prescription_id.in_([item.id for item in items])).all() if items else []
    sides = {(item.prescription_id, item.side) for item in image_rows}
    return [{"id": str(item.id), "patientId": str(item.patient_id), "visitId": str(item.visit_id) if item.visit_id else None, "doctorId": str(item.doctor_id) if item.doctor_id else None, "createdAt": item.created_at.isoformat(), "ocrStatus": item.ocr_status, "hasFront": (item.id, "front") in sides, "hasBack": (item.id, "back") in sides} for item in items]


def get_speech_to_text_service() -> SpeechToTextService:
    return SpeechToTextService()


def get_medical_summarization_service() -> MedicalSummarizationService:
    return MedicalSummarizationService()


def _is_synthetic_patient(db: Session, patient: PatientRecord) -> bool:
    # Historical metadata for visits created with reserved demo accounts.
    account = db.get(User, patient.portal_user_id) if patient.portal_user_id else None
    return bool(account and account.email.lower().endswith("@example.com"))


def _summary_payload(record: MedicalSummary) -> MedicalSummaryPayload:
    return MedicalSummaryPayload.model_validate(record.summary_json)


def _summary_error_message(error: Exception) -> str:
    if isinstance(error, SummarizationNotConfiguredError):
        return "Medical summarization is not configured"
    if isinstance(error, SummarizationTimeoutError):
        return "Medical summarization timed out"
    if isinstance(error, SummarizationRateLimitError):
        return "Medical summarization rate limit reached"
    if isinstance(error, SummarizationInvalidOutputError):
        return "Medical summarization returned invalid structured data"
    return "Medical summarization provider is unavailable"


async def _generate_summary(
    db: Session,
    visit: Visit,
    transcript: str,
    service: MedicalSummarizationProvider,
    force_retry: bool = False,
) -> tuple[str, MedicalSummaryPayload | None, str | None]:
    settings = get_settings()
    current = db.get(MedicalSummary, visit.id)
    if current and current.status == "approved":
        return "approved", _summary_payload(current), None
    if current and current.status == "draft":
        return "ready", _summary_payload(current), None
    if current and current.status == "processing" and not force_retry:
        return "processing", None, None
    if not settings.medical_summarization_enabled:
        return "disabled", None, None
    record = current or MedicalSummary(
        visit_id=visit.id,
        doctor_id=visit.doctor_id,
        patient_id=visit.patient_id,
        transcript=transcript,
        summary_json={},
        model=settings.openrouter_model,
    )
    record.transcript = transcript
    record.status = "processing"
    record.error_message = None
    db.add(record)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        return "failed", None, "Could not save the summary. Keep the transcript shown here and retry transcription"

    try:
        payload = await service.summarize(transcript)
        record.summary_json = payload.model_dump()
        record.status = "draft"
        record.model = settings.openrouter_model
        record.error_message = None
        db.add(record)
        try:
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            return "failed", None, "Could not save the summary. Keep the transcript shown here and retry transcription"
        return "ready", payload, None
    except SummarizationError as error:
        record.status = "failed"
        record.model = settings.openrouter_model
        record.error_message = _summary_error_message(error)
        db.add(record)
        try:
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            return "failed", None, "Could not save the failure state. Keep the transcript shown here and retry transcription"
        return "failed", None, record.error_message


@router.get("/dashboard")
def dashboard(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    return build_state(db, user)


@router.get("/patients")
def patients(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    return build_state(db, user)["patients"]


@router.post("/patients", response_model=PatientRecordOut, status_code=status.HTTP_201_CREATED)
def create_patient(payload: PatientCreateIn, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    clinic_id = get_staff_clinic_id(db, user.id)
    full_name = " ".join(payload.full_name.strip().split())
    phone = "".join(payload.phone.split()) if payload.phone else None
    linked_ids = db.query(DoctorPatientLink.patient_id).filter_by(doctor_id=user.id, is_active=True)
    duplicate = None
    if phone:
        duplicate = db.query(PatientRecord).filter(PatientRecord.id.in_(linked_ids), PatientRecord.phone == phone).first()
    if not duplicate:
        duplicate = (
            db.query(PatientRecord)
            .filter(
                PatientRecord.id.in_(linked_ids),
                PatientRecord.full_name.ilike(full_name),
                PatientRecord.date_of_birth == payload.date_of_birth,
            )
            .first()
        )
    if duplicate:
        raise HTTPException(status_code=409, detail="A matching patient record already exists")
    patient = PatientRecord(
        clinic_id=clinic_id,
        full_name=full_name,
        phone=phone,
        date_of_birth=payload.date_of_birth,
        created_by_doctor_id=user.id,
    )
    db.add(patient)
    db.flush()
    db.add(DoctorPatientLink(doctor_id=user.id, patient_id=patient.id))
    db.commit()
    db.refresh(patient)
    return patient


@router.get("/patients/{patient_id}")
def patient_detail(patient_id: UUID, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    get_linked_patient(db, user.id, patient_id)
    state = build_state(db, user)
    patient = next((item for item in state["patients"] if item["id"] == str(patient_id)), None)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    patient["visits"] = [item for item in state["visits"] if item["patientId"] == str(patient_id)]
    patient["tasks"] = [item for item in state["tasks"] if item["patientId"] == str(patient_id)]
    patient["documents"] = [item for item in state["documents"] if item["patientId"] == str(patient_id)]
    return patient


@router.post("/patient-invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def create_invitation(payload: InvitationIn, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    patient = None
    if payload.patient_id:
        patient = get_linked_patient(db, user.id, payload.patient_id)
        if patient.portal_user_id:
            raise HTTPException(status_code=409, detail="Patient already has an activated account")
    code = f"CARE-{secrets.randbelow(900000) + 100000}"
    invitation = PatientInvitation(
        doctor_id=user.id,
        patient_id=patient.id if patient else None,
        invitation_code_hash=hash_invitation_code(code),
        intended_email=str(payload.intended_email).lower() if payload.intended_email else None,
        expires_at=datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return InvitationOut(id=invitation.id, invitation_code=code, expires_at=invitation.expires_at, patient_id=invitation.patient_id)


@router.post("/appointments", status_code=status.HTTP_201_CREATED)
def create_appointment(payload: AppointmentIn, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    get_linked_patient(db, user.id, payload.patient_id)
    appointment = Appointment(doctor_id=user.id, patient_id=payload.patient_id, starts_at=payload.starts_at, reason=payload.reason)
    db.add(appointment)
    db.commit()
    return {"id": str(appointment.id)}


@router.get("/appointments")
def list_appointments(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    return build_state(db, user)["appointments"]


@router.post("/visits/{visit_id}/transcribe", response_model=TranscriptionOut)
async def transcribe_visit(
    visit_id: UUID,
    file: UploadFile = File(...),
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
    service: SpeechToTextService = Depends(get_speech_to_text_service),
    summarization_service: MedicalSummarizationProvider = Depends(get_medical_summarization_service),
):
    visit = db.query(Visit).filter_by(id=visit_id, doctor_id=user.id).first()
    if not visit:
        raise HTTPException(status_code=404, detail="Visit not found")
    get_linked_patient(db, user.id, visit.patient_id)
    if visit.recording_consent is not True or visit.recording_consent_at is None:
        raise HTTPException(status_code=409, detail="Explicit recording consent is required before transcription")

    settings = get_settings()
    data = await file.read(settings.stt_max_upload_bytes + 1)
    if len(data) > settings.stt_max_upload_bytes:
        raise HTTPException(status_code=413, detail="Audio file is too large")
    try:
        _extension, content_type = validate_audio(data, file.filename, file.content_type)
    except AudioValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    started = monotonic()
    try:
        result = await run_in_threadpool(
            service.transcribe,
            filename=file.filename or f"recording.{_extension}",
            content_type=content_type,
            data=data,
        )
    except SpeechProviderNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Speech transcription is not configured") from exc
    except SpeechProviderTimeoutError as exc:
        raise HTTPException(status_code=504, detail="Speech transcription timed out") from exc
    except SpeechProviderRateLimitError as exc:
        raise HTTPException(status_code=429, detail="Speech transcription rate limit reached") from exc
    except SpeechProviderAuthError as exc:
        raise HTTPException(status_code=502, detail="Speech transcription provider authentication failed") from exc
    except EmptyTranscriptionError as exc:
        raise HTTPException(status_code=422, detail="The speech provider returned no transcript") from exc
    except SpeechProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Speech transcription provider is unavailable") from exc

    summary_status, summary, summary_error = await _generate_summary(db, visit, result.text, summarization_service)
    summary_record = db.get(MedicalSummary, visit.id) if summary_status in {"ready", "approved"} else None
    return TranscriptionOut(
        visit_id=visit_id,
        transcript=result.text,
        language=result.language,
        model=result.model,
        processing_time_seconds=round(monotonic() - started, 3),
        summary_status=summary_status,
        summary=summary,
        summary_error=summary_error,
        summary_updated_at=summary_record.updated_at if summary_record else None,
    )


def _summary_response(record: MedicalSummary) -> MedicalSummaryOut:
    return MedicalSummaryOut(
        visit_id=record.visit_id,
        status=record.status,
        transcript=record.transcript,
        summary=_summary_payload(record) if record.status in {"draft", "approved"} else None,
        model=record.model,
        error_message=record.error_message,
        generated_at=record.generated_at,
        updated_at=record.updated_at,
        approved_at=record.approved_at,
    )


def _parse_optional_datetime(value: str | None, field_name: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid {field_name} date") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _apply_ai_summary_to_visit(
    db: Session,
    visit: Visit,
    payload: MedicalSummaryPayload,
    approved_by: UUID,
    approved_at: datetime,
) -> None:
    note = db.get(ClinicalNote, visit.id) or ClinicalNote(visit_id=visit.id)
    positive = "، ".join(payload.symptoms_positive)
    negative = "، ".join(payload.symptoms_negative)
    duration = payload.symptoms_duration or ""
    note.symptoms = "\n".join(item for item in (f"إيجابي: {positive}" if positive else "", f"سلبي: {negative}" if negative else "", f"المدة: {duration}" if duration else "") if item)
    note.previous_medications = "\n".join(
        " — ".join(
            part
            for part in (
                item.name,
                f"الجرعة: {item.dose}" if item.dose else "",
                f"الكمية: {item.quantity}" if item.quantity else "",
                f"التكرار: {item.frequency}" if item.frequency else "",
                f"التوقيت: {item.time_taken}" if item.time_taken else "",
            )
            if part
        )
        for item in payload.patient_medications
    )
    note.physician_notes = payload.summary_ar
    note.follow_up_instructions = "\n".join(
        part
        for part in (
            *payload.doctor_instructions,
            *(f"فحص أو قياس مطلوب: {item}" for item in payload.requested_tests),
            f"المتابعة: {payload.follow_up_plan.instructions}" if payload.follow_up_plan and payload.follow_up_plan.instructions else (f"المتابعة: {payload.follow_up}" if payload.follow_up else ""),
        )
        if part
    )
    note.source = NoteSource.AI_DRAFT
    db.add(note)
    plan = db.query(CarePlan).filter_by(visit_id=visit.id).first() or CarePlan(visit_id=visit.id, patient_id=visit.patient_id, doctor_id=visit.doctor_id)
    plan.status = "draft"
    if payload.follow_up_plan:
        plan.follow_up_interval_text = payload.follow_up_plan.interval_text
        plan.follow_up_instructions = payload.follow_up_plan.instructions
        plan.follow_up_date = _parse_optional_datetime(payload.follow_up_plan.follow_up_date, "follow-up")
        plan.follow_up_status = "recommended"
    db.add(plan)
    db.flush()
    for item in db.query(MedicationInstruction).filter_by(care_plan_id=plan.id).all():
        db.delete(item)
    for item in db.query(FollowUpTask).filter_by(care_plan_id=plan.id).all():
        db.delete(item)
    db.flush()
    for item in payload.doctor_prescribed_medications:
        db.add(MedicationInstruction(
            care_plan_id=plan.id,
            medication_name=item.name,
            strength_text=item.strength,
            dosage_text=item.dose or "",
            dose_unit=item.dose_unit,
            quantity_text=item.quantity,
            frequency_text=item.frequency or "",
            duration_text=item.duration or "",
            administration_instructions=item.administration_instructions,
            start_date=_parse_optional_datetime(item.start_date, "medication start"),
            end_date=_parse_optional_datetime(item.end_date, "medication end"),
            additional_instructions=item.administration_instructions or "",
            source_text=item.source_text,
            confirmed_by_doctor=True,
            status="approved",
            approved_by=approved_by,
            approved_at=approved_at,
        ))
    for item in payload.medical_tasks:
        db.add(FollowUpTask(
            care_plan_id=plan.id,
            patient_id=visit.patient_id,
            title=item.title,
            category=item.category,
            task_type=item.category,
            description=item.description or item.title,
            due_at=_parse_optional_datetime(item.due_date, "task due"),
        ))


@router.get("/visits/{visit_id}/summary", response_model=MedicalSummaryOut)
def get_summary(visit_id: UUID, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    visit = db.query(Visit).filter_by(id=visit_id, doctor_id=user.id).first()
    if not visit:
        raise HTTPException(status_code=404, detail="Visit not found")
    record = db.get(MedicalSummary, visit_id)
    if not record:
        raise HTTPException(status_code=404, detail="Medical summary is not available")
    return _summary_response(record)


@router.put("/visits/{visit_id}/summary", response_model=MedicalSummaryOut)
def update_summary(visit_id: UUID, payload: MedicalSummaryUpdateIn, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    visit = db.query(Visit).filter_by(id=visit_id, doctor_id=user.id).with_for_update().first()
    if not visit:
        raise HTTPException(status_code=404, detail="Visit not found")
    record = db.query(MedicalSummary).filter_by(visit_id=visit_id).with_for_update().first()
    if not record:
        raise HTTPException(status_code=404, detail="Medical summary is not available")
    if record.status == "approved":
        raise HTTPException(status_code=409, detail="Approved summary cannot be edited")
    if record.updated_at != payload.expected_updated_at:
        raise HTTPException(status_code=409, detail="Summary changed. Reload it before saving")
    record.summary_json = payload.summary.model_dump()
    record.status = "draft"
    record.error_message = None
    record.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(record)
    return _summary_response(record)


@router.post("/visits/{visit_id}/summary/retry", response_model=MedicalSummaryOut)
async def retry_summary(
    visit_id: UUID,
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
    service: MedicalSummarizationProvider = Depends(get_medical_summarization_service),
):
    visit = db.query(Visit).filter_by(id=visit_id, doctor_id=user.id).first()
    if not visit:
        raise HTTPException(status_code=404, detail="Visit not found")
    record = db.get(MedicalSummary, visit_id)
    if not record or not record.transcript:
        raise HTTPException(status_code=404, detail="No transcript is available for retry")
    if record.status == "approved":
        raise HTTPException(status_code=409, detail="Approved summary cannot be regenerated")
    await _generate_summary(db, visit, record.transcript, service, force_retry=True)
    db.refresh(record)
    return _summary_response(record)


@router.patch("/appointments/{appointment_id}")
def update_appointment(appointment_id: UUID, payload: AppointmentPatch, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    appointment = db.query(Appointment).filter_by(id=appointment_id, doctor_id=user.id).first()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if payload.starts_at is not None:
        appointment.starts_at = payload.starts_at
    if payload.reason is not None:
        appointment.reason = payload.reason
    if payload.status is not None:
        try:
            appointment.status = AppointmentStatus(payload.status)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid appointment status") from exc
    db.commit()
    return {"ok": True}


@router.post("/patients/{patient_id}/visits", status_code=status.HTTP_201_CREATED)
def create_visit(patient_id: UUID, payload: VisitIn, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    patient = get_linked_patient(db, user.id, patient_id)
    visit = Visit(
        clinic_id=get_staff_clinic_id(db, user.id),
        doctor_id=user.id,
        patient_id=patient_id,
        appointment_id=payload.appointment_id,
        is_synthetic=_is_synthetic_patient(db, patient),
        status=VisitStatus.IN_PROGRESS,
        recording_consent=payload.recording_consent,
        recording_consent_at=datetime.now(timezone.utc) if payload.recording_consent is not None else None,
        visit_date=datetime.now(timezone.utc),
        intake_status="in_progress",
        complaint_source="patient_reported_doctor",
    )
    db.add(visit)
    db.commit()
    return {"id": str(visit.id)}


@router.get("/patients/{patient_id}/visits")
def list_visits(patient_id: UUID, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    get_linked_patient(db, user.id, patient_id)
    return [item for item in build_state(db, user)["visits"] if item["patientId"] == str(patient_id)]


@router.put("/visits/{visit_id}/draft")
def save_draft(visit_id: UUID, payload: DraftIn, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    visit = db.query(Visit).filter_by(id=visit_id, doctor_id=user.id).first()
    if not visit or visit.status == VisitStatus.APPROVED:
        raise HTTPException(status_code=404, detail="Editable visit not found")
    note = db.get(ClinicalNote, visit.id) or ClinicalNote(visit_id=visit.id)
    note.symptoms = payload.symptoms
    note.previous_medications = payload.previous_medications
    note.physician_notes = payload.physician_notes
    note.follow_up_instructions = payload.follow_up_instructions
    note.follow_up_date = payload.follow_up_date
    db.add(note)
    plan = db.query(CarePlan).filter_by(visit_id=visit.id).first()
    if plan is None:
        plan = CarePlan(visit_id=visit.id, patient_id=visit.patient_id, doctor_id=user.id, version=1)
    else:
        plan.version += 1
    plan.follow_up_date = payload.follow_up_date
    plan.follow_up_instructions = payload.follow_up_instructions or None
    plan.status = "draft"
    db.add(plan)
    for item in db.query(MedicationInstruction).filter_by(care_plan_id=plan.id).all():
        db.delete(item)
    db.flush()
    for item in payload.medications:
        db.add(MedicationInstruction(care_plan_id=plan.id, confirmed_by_doctor=True, **item.model_dump()))
    for item in db.query(FollowUpTask).filter_by(care_plan_id=plan.id).all():
        db.delete(item)
    db.flush()
    for description in payload.tasks:
        if description.strip():
            db.add(FollowUpTask(care_plan_id=plan.id, patient_id=visit.patient_id, title=description.strip(), category="follow_up_action", task_type="follow_up_action", description=description.strip()))
    visit.status = VisitStatus.DRAFT
    db.commit()
    return MessageOut(message="Draft saved")


@router.post("/visits/{visit_id}/approve")
def approve_visit(visit_id: UUID, payload: MedicalSummaryApprovalIn | None = Body(default=None), user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    visit = db.query(Visit).filter_by(id=visit_id, doctor_id=user.id).with_for_update().first()
    if not visit:
        raise HTTPException(status_code=404, detail="Visit not found")
    if visit.status == VisitStatus.APPROVED:
        raise HTTPException(status_code=409, detail="Visit already approved")
    ai_summary = db.query(MedicalSummary).filter_by(visit_id=visit.id).with_for_update().first()
    now = datetime.now(timezone.utc)
    if ai_summary and ai_summary.status == "draft":
        if not payload or payload.expected_updated_at != ai_summary.updated_at:
            raise HTTPException(status_code=409, detail="Summary changed. Reload it before approval")
        summary_payload = _summary_payload(ai_summary)
        has_uncertainty = bool(summary_payload.uncertain_information or summary_payload.uncertainty_details)
        if has_uncertainty and not payload.acknowledge_uncertainty:
            raise HTTPException(
                status_code=409,
                detail="Unresolved transcription or extraction warnings require explicit doctor acknowledgement",
            )
        unconfirmed_prescriptions = [item for item in summary_payload.doctor_prescribed_medications if not item.confirmed_by_doctor]
        unconfirmed_tasks = [item for item in summary_payload.medical_tasks if not item.confirmed_by_doctor]
        unconfirmed_follow_up = summary_payload.follow_up_plan is not None and not summary_payload.follow_up_plan.confirmed_by_doctor
        if unconfirmed_prescriptions or unconfirmed_tasks or unconfirmed_follow_up:
            raise HTTPException(
                status_code=409,
                detail="أكد الوصفات والمهام والمتابعة أو احذف العناصر غير المطلوبة قبل الاعتماد.",
            )
        _apply_ai_summary_to_visit(db, visit, summary_payload, user.id, now)
    note = db.get(ClinicalNote, visit.id)
    plan = db.query(CarePlan).filter_by(visit_id=visit.id).first()
    if not note or not plan:
        raise HTTPException(status_code=400, detail="Save a physician-authored draft before approval")
    visit.status = VisitStatus.APPROVED
    visit.approved_at = now
    visit.completed_at = now
    note.approved_by = user.id
    note.approved_at = now
    plan.status = "approved"
    plan.approved_by = user.id
    plan.approved_at = now
    for medication in db.query(MedicationInstruction).filter_by(care_plan_id=plan.id).all():
        medication.status = "approved"
        medication.confirmed_by_doctor = True
        medication.approved_by = user.id
        medication.approved_at = now
        db.add(medication)
    if ai_summary and ai_summary.status == "draft":
        ai_summary.status = "approved"
        ai_summary.approved_by = user.id
        ai_summary.approved_at = now
        ai_summary.error_message = None
        db.add(ai_summary)
    patient = db.get(PatientRecord, visit.patient_id)
    if patient and patient.portal_user_id:
        db.add(Notification(recipient_user_id=patient.portal_user_id, type="plan", title="خطة متابعة جديدة", body="اعتمد الطبيب خطة متابعة جديدة.", related_entity_id=visit.id))
    enqueue_visit_indexing(db, visit)
    db.commit()
    return MessageOut(message="Visit approved and published")


@router.get("/documents")
def documents(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    patient_ids = [item.patient_id for item in db.query(DoctorPatientLink).filter_by(doctor_id=user.id, is_active=True).all()]
    return [{"id": str(item.id), "patientId": str(item.owner_patient_id), "title": item.filename, "createdAt": item.uploaded_at.isoformat(), "status": item.status.value} for item in db.query(Document).filter(Document.owner_patient_id.in_(patient_ids)).all()] if patient_ids else []


@router.get("/documents/{document_id}/download")
def download_document(document_id: UUID, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    document = db.get(Document, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    get_linked_patient(db, user.id, document.owner_patient_id)
    target = get_settings().ensure_upload_dir() / document.storage_key
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Document file is unavailable")
    return FileResponse(target, media_type=document.mime_type, filename=document.filename)
