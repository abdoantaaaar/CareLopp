from datetime import datetime, timedelta, timezone
from collections import defaultdict, deque
from threading import Lock
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import create_access_token, hash_invitation_code, hash_password, verify_invitation_code, verify_password
from app.db.session import get_db
from app.models import ClinicStaffMembership, DoctorPatientLink, PatientActivationToken, PatientInvitation, PatientProfile, PatientRecord, User, UserRole
from app.schemas.api import ActivationPreviewOut, ActivationTokenIn, ActivatePatientIn, ActivatePatientQrIn, LoginIn, PasswordResetRequestIn, PasswordResetRequestOut, TokenOut, UserOut
from app.services.activation_tokens import activation_token_hash

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
_activation_attempts: dict[str, deque[float]] = defaultdict(deque)
_activation_lock = Lock()


def _check_activation_rate(request: Request) -> None:
    import time

    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _activation_lock:
        attempts = _activation_attempts[key]
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 20:
            raise HTTPException(status_code=429, detail="Too many activation attempts. Try again later")
        attempts.append(now)


def _activation_record(db: Session, raw_token: str, *, lock: bool = False) -> PatientActivationToken | None:
    query = db.query(PatientActivationToken)
    if lock:
        query = query.with_for_update()
    return query.filter_by(token_hash=activation_token_hash(raw_token)).first()


def _valid_activation(record: PatientActivationToken | None, now: datetime) -> bool:
    if not record or record.consumed_at is not None or record.revoked_at is not None:
        return False
    expires_at = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    return expires_at > now


def _age(record: PatientRecord) -> int | None:
    if not record.date_of_birth:
        return None
    today = datetime.now(timezone.utc).date()
    dob = record.date_of_birth.date()
    return max(0, today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day)))


def _normalize(value: str) -> str:
    return "".join(value.strip().lower().split())


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)):
    identifier = _normalize(payload.identifier or str(payload.email))
    user = db.query(User).filter(User.email == identifier).first()
    if not user:
        profiles = db.query(PatientProfile).filter(PatientProfile.phone == identifier).all()
        user = db.get(User, profiles[0].user_id) if profiles else None
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    return TokenOut(access_token=create_access_token(user.id, user.role.value), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)


@router.post("/activation/validate", response_model=ActivationPreviewOut)
def validate_activation(payload: ActivationTokenIn, request: Request, db: Session = Depends(get_db)):
    _check_activation_rate(request)
    now = datetime.now(timezone.utc)
    activation = _activation_record(db, payload.token)
    if not _valid_activation(activation, now):
        raise HTTPException(status_code=400, detail="Activation code is invalid, expired, revoked, or already used")
    patient = db.get(PatientRecord, activation.patient_id)
    if not patient or patient.portal_user_id:
        raise HTTPException(status_code=400, detail="Activation code is invalid, expired, revoked, or already used")
    return ActivationPreviewOut(patient_name=patient.full_name, age=_age(patient), expires_at=activation.expires_at)


@router.post("/activate-qr", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def activate_patient_qr(payload: ActivatePatientQrIn, request: Request, db: Session = Depends(get_db)):
    _check_activation_rate(request)
    now = datetime.now(timezone.utc)
    activation = _activation_record(db, payload.token)
    if not _valid_activation(activation, now):
        raise HTTPException(status_code=400, detail="Activation code is invalid, expired, revoked, or already used")
    try:
        claimed = db.query(PatientActivationToken).filter(
            PatientActivationToken.id == activation.id,
            PatientActivationToken.consumed_at.is_(None),
            PatientActivationToken.revoked_at.is_(None),
            PatientActivationToken.expires_at > now,
        ).update({PatientActivationToken.consumed_at: now}, synchronize_session=False)
    except OperationalError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Activation is already being processed") from exc
    if claimed != 1:
        db.rollback()
        raise HTTPException(status_code=400, detail="Activation code is invalid, expired, revoked, or already used")
    patient_record = db.query(PatientRecord).with_for_update().filter_by(id=activation.patient_id).first()
    if not patient_record or patient_record.portal_user_id:
        raise HTTPException(status_code=409, detail="Patient account is already activated")
    email = str(payload.email).strip().lower()
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    patient = User(email=email, display_name=patient_record.full_name, password_hash=hash_password(payload.password), role=UserRole.PATIENT)
    db.add(patient)
    db.flush()
    db.add(PatientProfile(user_id=patient.id, phone=patient_record.phone, date_of_birth=patient_record.date_of_birth))
    patient_record.portal_user_id = patient.id
    db.add(patient_record)
    db.commit()
    db.refresh(patient)
    return TokenOut(access_token=create_access_token(patient.id, patient.role.value), user=UserOut.model_validate(patient))


@router.post("/forgot-password", response_model=PasswordResetRequestOut)
def forgot_password(_payload: PasswordResetRequestIn):
    # A deliberately generic response prevents account enumeration. Email
    # delivery is not configured in this repository yet.
    return PasswordResetRequestOut(
        message="If the account exists, recovery instructions will be sent when email delivery is configured.",
        delivery_configured=False,
    )


@router.post("/activate-patient", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def activate_patient(payload: ActivatePatientIn, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    invitations = db.query(PatientInvitation).with_for_update().filter(PatientInvitation.claimed_at.is_(None), PatientInvitation.expires_at > now).all()
    invitation = next((item for item in invitations if verify_invitation_code(payload.invitation_code, item.invitation_code_hash)), None)
    if not invitation:
        raise HTTPException(status_code=400, detail="Invitation is invalid, expired, or already used")
    email = str(payload.email).lower()
    if invitation.intended_email and invitation.intended_email.lower() != email:
        raise HTTPException(status_code=400, detail="Invitation was issued for a different email address")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    phone = payload.phone.strip()
    if db.query(PatientProfile).filter(PatientProfile.phone == phone).first():
        raise HTTPException(status_code=409, detail="Phone is already registered")

    record = None
    if invitation.patient_id:
        record = db.query(PatientRecord).with_for_update().filter_by(id=invitation.patient_id).first()
        if not record:
            raise HTTPException(status_code=400, detail="Invitation patient record is unavailable")
        if record.portal_user_id:
            raise HTTPException(status_code=409, detail="Patient record already has an activated account")
        if record.phone and _normalize(record.phone) != _normalize(phone):
            raise HTTPException(status_code=400, detail="Phone does not match the invited patient record")

    patient = User(
        email=email,
        display_name=record.full_name if record else payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        role=UserRole.PATIENT,
    )
    db.add(patient)
    db.flush()
    db.add(PatientProfile(user_id=patient.id, phone=phone, date_of_birth=record.date_of_birth if record else None))
    if record is None:
        # Backward compatibility for a pre-redesign invitation. New doctor
        # flows always invite an existing medical record.
        record = PatientRecord(
            id=patient.id,
            clinic_id=db.query(ClinicStaffMembership.clinic_id).filter_by(user_id=invitation.doctor_id, is_active=True).scalar(),
            full_name=payload.display_name.strip(),
            phone=phone,
            portal_user_id=patient.id,
            created_by_doctor_id=invitation.doctor_id,
        )
        db.add(record)
        db.flush()
        invitation.patient_id = record.id
    else:
        record.portal_user_id = patient.id
        if not record.phone:
            record.phone = phone
        db.add(record)
    link = db.query(DoctorPatientLink).filter_by(doctor_id=invitation.doctor_id, patient_id=record.id).first()
    if not link:
        db.add(DoctorPatientLink(doctor_id=invitation.doctor_id, patient_id=record.id))
    invitation.claimed_at = now
    db.commit()
    db.refresh(patient)
    return TokenOut(access_token=create_access_token(patient.id, patient.role.value), user=UserOut.model_validate(patient))
