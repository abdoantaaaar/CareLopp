import os

import pytest

# Tests must never connect to a developer's Neon database or depend on network access.
os.environ["DATABASE_URL"] = "sqlite:///./careloop-tests.db"
os.environ["DIRECT_DATABASE_URL"] = "sqlite:///./careloop-tests.db"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-not-for-deployment"
os.environ["MEDICAL_SUMMARIZATION_ENABLED"] = "false"
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["CARELOOP_ENVIRONMENT"] = "test"
os.environ["RAG_ENABLED"] = "false"
os.environ["RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA"] = "false"
os.environ["RAG_ANSWER_ENABLED"] = "false"
os.environ["SYNTHETIC_STAGING_DATABASE"] = "true"

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models import Clinic, ClinicStaffMembership, DoctorProfile, User, UserRole


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def clean_database_for_shared_tests():
    """Keep every test module isolated from Neon and from other modules."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        doctor = User(email="doctor@example.com", display_name="Dr Test", password_hash=hash_password("Doctor123!"), role=UserRole.DOCTOR)
        db.add(doctor)
        db.flush()
        clinic = Clinic(name="Test Clinic")
        db.add(clinic)
        db.flush()
        db.add(ClinicStaffMembership(clinic_id=clinic.id, user_id=doctor.id))
        db.add(DoctorProfile(user_id=doctor.id, specialty="Internal medicine"))
        db.commit()
    yield
    Base.metadata.drop_all(bind=engine)
