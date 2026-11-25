from collections.abc import Generator
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import ClinicStaffMembership, PatientRecord, User, UserRole
from app.core.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    decoded = decode_access_token(credentials.credentials)
    if not decoded:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user_id, _ = decoded
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account unavailable")
    return user


def require_role(role: UserRole):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role != role:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user

    return dependency


def require_doctor(user: User = Depends(require_role(UserRole.DOCTOR))) -> User:
    return user


def require_patient(user: User = Depends(require_role(UserRole.PATIENT))) -> User:
    return user


def require_receptionist(user: User = Depends(require_role(UserRole.RECEPTIONIST))) -> User:
    return user


def get_staff_clinic_id(db: Session, user_id: UUID) -> UUID:
    membership = db.query(ClinicStaffMembership).filter_by(user_id=user_id, is_active=True).first()
    if not membership:
        raise HTTPException(status_code=403, detail="Active clinic membership required")
    return membership.clinic_id


def get_linked_patient(db: Session, doctor_id: UUID, patient_id: UUID) -> PatientRecord:
    from app.models import DoctorPatientLink

    link = db.query(DoctorPatientLink).filter_by(doctor_id=doctor_id, patient_id=patient_id, is_active=True).first()
    patient = db.get(PatientRecord, patient_id)
    if not link or not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


def get_patient_record_for_user(db: Session, user_id: UUID) -> PatientRecord:
    patient = db.query(PatientRecord).filter_by(portal_user_id=user_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient medical record not found")
    return patient
