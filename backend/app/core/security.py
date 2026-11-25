from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID, uuid4

from jose import JWTError, jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return password_hash.verify(password, hashed)
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: UUID, role: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
        "jti": str(uuid4()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> tuple[UUID, str] | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        return UUID(str(payload["sub"])), str(payload["role"])
    except (JWTError, KeyError, ValueError, TypeError):
        return None


def create_voice_session_ticket(
    user_id: UUID,
    patient_id: UUID,
    session_id: UUID,
    visit_id: UUID,
) -> tuple[str, datetime]:
    """Create a short-lived ticket so a WebSocket URL never contains an access JWT."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.voice_ticket_expire_seconds)
    payload = {
        "sub": str(user_id),
        "patient_id": str(patient_id),
        "session_id": str(session_id),
        "visit_id": str(visit_id),
        "type": "patient_onboarding_voice",
        "iat": now,
        "exp": expires_at,
        "jti": str(uuid4()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm), expires_at


def decode_voice_session_ticket(token: str) -> dict[str, str] | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        if payload.get("type") != "patient_onboarding_voice":
            return None
        return {
            "user_id": str(UUID(str(payload["sub"]))),
            "patient_id": str(UUID(str(payload["patient_id"]))),
            "session_id": str(UUID(str(payload["session_id"]))),
            "visit_id": str(UUID(str(payload["visit_id"]))),
            "jti": str(UUID(str(payload["jti"]))),
        }
    except (JWTError, KeyError, ValueError, TypeError):
        return None


def create_doctor_voice_session_ticket(user_id: UUID, patient_id: UUID | None = None) -> tuple[str, datetime]:
    """Issue a short-lived ticket for the read-only doctor assistant socket."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.voice_ticket_expire_seconds)
    payload = {
        "sub": str(user_id),
        "patient_id": str(patient_id) if patient_id else None,
        "type": "doctor_assistant_voice",
        "iat": now,
        "exp": expires_at,
        "jti": str(uuid4()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm), expires_at


def decode_doctor_voice_session_ticket(token: str) -> dict[str, str | None] | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        if payload.get("type") != "doctor_assistant_voice":
            return None
        patient_id = payload.get("patient_id")
        return {
            "user_id": str(UUID(str(payload["sub"]))),
            "patient_id": str(UUID(str(patient_id))) if patient_id else None,
            "jti": str(UUID(str(payload["jti"]))),
        }
    except (JWTError, KeyError, ValueError, TypeError):
        return None


def hash_invitation_code(code: str) -> str:
    return sha256(code.strip().upper().encode("utf-8")).hexdigest()


def verify_invitation_code(code: str, hashed: str) -> bool:
    return compare_digest(hash_invitation_code(code), hashed)
