from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ai_services, auth, clinic_workflow, doctor, doctor_assistant_voice, health, notifications, patient, patient_longitudinal, patient_onboarding, prescriptions, rag, reception, sync
from app.core.config import get_settings


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.auto_create_tables:
        from app.db.base import Base
        from app.db.session import engine
        import app.models  # noqa: F401

        Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="CareLoop API", version="2.0.0", description="Role-based clinic intake, secure prescription images, QR patient activation, and preserved approved-record assistant APIs.", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().allowed_origins,
    allow_origin_regex=get_settings().allowed_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(doctor.router)
app.include_router(patient.router)
app.include_router(patient_onboarding.router)
app.include_router(patient_longitudinal.router)
app.include_router(reception.router)
app.include_router(clinic_workflow.router)
app.include_router(ai_services.router)
app.include_router(prescriptions.router)
app.include_router(rag.router)
app.include_router(doctor_assistant_voice.router)
app.include_router(notifications.router)
app.include_router(sync.router)
