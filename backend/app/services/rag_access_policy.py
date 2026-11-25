from __future__ import annotations

from app.core.config import Settings
from app.models import PatientRecord, User, Visit


def authorized_development_data_enabled(settings: Settings) -> bool:
    """Allow owner-authorized development records without weakening other environments."""
    return bool(
        settings.rag_allow_authorized_development_data
        and settings.careloop_environment.strip().lower() == "development"
    )


def patient_allowed_for_rag(settings: Settings, patient: PatientRecord | None, portal_user: User | None = None) -> bool:
    if patient is None:
        return False
    synthetic_account = bool(portal_user and portal_user.email.lower().endswith("@example.com"))
    return synthetic_account or authorized_development_data_enabled(settings)


def visit_allowed_for_rag(settings: Settings, patient: PatientRecord | None, visit: Visit, portal_user: User | None = None) -> bool:
    synthetic_record = bool(
        visit.is_synthetic
        and portal_user
        and portal_user.email.lower().endswith("@example.com")
    )
    return synthetic_record or (
        patient is not None and authorized_development_data_enabled(settings)
    )
