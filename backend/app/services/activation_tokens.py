from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from urllib.parse import quote
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import PatientActivationToken


def activation_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_activation_token(db: Session, *, patient_id: UUID, clinic_id: UUID, issued_by_user_id: UUID) -> tuple[PatientActivationToken, str]:
    now = datetime.now(timezone.utc)
    db.query(PatientActivationToken).filter(
        PatientActivationToken.patient_id == patient_id,
        PatientActivationToken.consumed_at.is_(None),
        PatientActivationToken.revoked_at.is_(None),
    ).update({PatientActivationToken.revoked_at: now}, synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    settings = get_settings()
    record = PatientActivationToken(
        patient_id=patient_id,
        clinic_id=clinic_id,
        issued_by_user_id=issued_by_user_id,
        token_hash=activation_token_hash(raw),
        expires_at=now + timedelta(minutes=settings.activation_token_expire_minutes),
    )
    db.add(record)
    return record, raw


def activation_url(raw_token: str) -> str:
    separator = "&" if "?" in get_settings().activation_deep_link_base else "?"
    return f"{get_settings().activation_deep_link_base}{separator}token={quote(raw_token)}"
