from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_patient_record_for_user, require_patient
from app.core.config import get_settings
from app.db.session import get_db
from app.models import CarePlan, Document, FollowUpTask, DoctorPatientLink, Notification, Prescription, PrescriptionImage, TaskStatus, User
from app.schemas.api import MessageOut, TaskPatch
from app.services.state import build_state

router = APIRouter(prefix="/api/v1/patient", tags=["patient"])


@router.get("/dashboard")
def dashboard(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    return build_state(db, user)


@router.get("/profile")
def profile(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    age = None
    if patient.date_of_birth:
        today = datetime.now(timezone.utc).date()
        dob = patient.date_of_birth.date()
        age = max(0, today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)))
    return {"id": str(patient.id), "name": patient.full_name, "age": age, "email": user.email, "phone": patient.phone}


@router.get("/prescriptions")
def prescriptions(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    items = db.query(Prescription).filter_by(patient_id=patient.id).order_by(Prescription.created_at.desc()).all()
    image_rows = db.query(PrescriptionImage).filter(PrescriptionImage.prescription_id.in_([item.id for item in items])).all() if items else []
    sides = {(item.prescription_id, item.side) for item in image_rows}
    return [{"id": str(item.id), "patientId": str(item.patient_id), "visitId": str(item.visit_id) if item.visit_id else None, "doctorId": str(item.doctor_id) if item.doctor_id else None, "createdAt": item.created_at.isoformat(), "ocrStatus": item.ocr_status, "hasFront": (item.id, "front") in sides, "hasBack": (item.id, "back") in sides} for item in items]


@router.get("/care-plans")
def care_plans(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    return [item for item in build_state(db, user)["visits"] if item["approved"]]


@router.get("/visits")
def visits(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    return build_state(db, user)["visits"]


@router.get("/tasks")
def tasks(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    return build_state(db, user)["tasks"]


@router.patch("/tasks/{task_id}")
def update_task(task_id: UUID, payload: TaskPatch, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    task = (
        db.query(FollowUpTask)
        .join(CarePlan, CarePlan.id == FollowUpTask.care_plan_id)
        .filter(FollowUpTask.id == task_id, FollowUpTask.patient_id == patient.id, CarePlan.status == "approved")
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status not in (TaskStatus.PENDING, TaskStatus.SUBMITTED):
        raise HTTPException(status_code=409, detail="Task cannot be changed")
    task.status = TaskStatus(payload.status)
    task.completed_at = datetime.now(timezone.utc)
    plan = db.get(CarePlan, task.care_plan_id)
    if plan:
        db.add(Notification(recipient_user_id=plan.doctor_id, type="task", title="تم تحديث مهمة مريض", body=task.description, related_entity_id=task.id))
    db.commit()
    return MessageOut(message="Task updated")


@router.post("/documents", status_code=status.HTTP_201_CREATED)
def upload_document(file: UploadFile = File(...), title: str = "", user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    settings = get_settings()
    allowed = {"image/jpeg", "image/png", "application/pdf"}
    if file.content_type not in allowed:
        raise HTTPException(status_code=415, detail="Only PDF, JPEG, and PNG files are supported")
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File is too large")
    safe_name = Path(file.filename or "document").name
    storage_key = f"{uuid4()}-{safe_name}"
    target = settings.ensure_upload_dir() / storage_key
    target.write_bytes(data)
    document = Document(owner_patient_id=patient.id, uploader_user_id=user.id, filename=title.strip() or safe_name, mime_type=file.content_type, storage_key=storage_key)
    db.add(document)
    db.flush()
    link = db.query(DoctorPatientLink).filter_by(patient_id=patient.id, is_active=True).first()
    if link:
        db.add(Notification(recipient_user_id=link.doctor_id, type="document", title="مستند جديد من مريض", body=document.filename, related_entity_id=document.id))
    db.commit()
    return {"id": str(document.id), "title": document.filename}


@router.get("/documents")
def documents(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    return build_state(db, user)["documents"]


@router.get("/documents/{document_id}/download")
def download_document(document_id: UUID, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    patient = get_patient_record_for_user(db, user.id)
    document = db.query(Document).filter_by(id=document_id, owner_patient_id=patient.id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    target = get_settings().ensure_upload_dir() / document.storage_key
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Document file is unavailable")
    return FileResponse(target, media_type=document.mime_type, filename=document.filename)
