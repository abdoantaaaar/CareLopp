from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_staff_clinic_id
from app.db.session import get_db
from app.models import DoctorPatientLink, PatientRecord, Prescription, PrescriptionImage, User, UserRole
from app.services.prescription_storage import prescription_image_path

router = APIRouter(prefix="/api/v1/prescriptions", tags=["prescriptions"])


def _authorize(db: Session, user: User, prescription: Prescription) -> None:
    if user.role == UserRole.PATIENT:
        patient = db.query(PatientRecord).filter_by(id=prescription.patient_id, portal_user_id=user.id).first()
        if not patient:
            raise HTTPException(status_code=404, detail="Prescription not found")
        return
    if user.role == UserRole.DOCTOR:
        link = db.query(DoctorPatientLink).filter_by(doctor_id=user.id, patient_id=prescription.patient_id, is_active=True).first()
        if not link:
            raise HTTPException(status_code=404, detail="Prescription not found")
        return
    if user.role == UserRole.RECEPTIONIST:
        if get_staff_clinic_id(db, user.id) != prescription.clinic_id:
            raise HTTPException(status_code=404, detail="Prescription not found")
        return
    raise HTTPException(status_code=403, detail="Insufficient permissions")


@router.get("/{prescription_id}/images/{side}")
def view_prescription_image(
    prescription_id: UUID,
    side: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if side not in {"front", "back"}:
        raise HTTPException(status_code=404, detail="Prescription image not found")
    prescription = db.get(Prescription, prescription_id)
    if not prescription:
        raise HTTPException(status_code=404, detail="Prescription not found")
    _authorize(db, user, prescription)
    image = db.query(PrescriptionImage).filter_by(prescription_id=prescription.id, side=side).first()
    if not image:
        raise HTTPException(status_code=404, detail="Prescription image not found")
    target = prescription_image_path(image.storage_key)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Prescription image unavailable")
    return FileResponse(target, media_type=image.mime_type, headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})
