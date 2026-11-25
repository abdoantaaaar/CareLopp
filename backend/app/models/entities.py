from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator, Uuid

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EmbeddingVector(TypeDecorator[list[float]]):
    """PostgreSQL vector in production, JSON in the isolated SQLite test suite."""

    impl = JSON
    cache_ok = True

    def __init__(self, dimensions: int = 2048):
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(VECTOR(self.dimensions))
        return dialect.type_descriptor(JSON())


class UserRole(str, Enum):
    DOCTOR = "doctor"
    RECEPTIONIST = "receptionist"
    PATIENT = "patient"


class AppointmentStatus(str, Enum):
    UPCOMING = "upcoming"
    WAITING = "waiting"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class VisitStatus(str, Enum):
    IN_PROGRESS = "in_progress"
    DRAFT = "draft"
    APPROVED = "approved"


class NoteSource(str, Enum):
    MANUAL = "manual"
    AI_DRAFT = "ai_draft"


class TaskStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    SUBMITTED = "submitted"
    REVIEWED = "reviewed"


class DocumentStatus(str, Enum):
    SUBMITTED = "submitted"
    REVIEWED = "reviewed"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("ix_users_email_lower", "email"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(SAEnum(UserRole, name="user_role"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Clinic(Base):
    __tablename__ = "clinics"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ClinicStaffMembership(Base):
    __tablename__ = "clinic_staff_memberships"
    __table_args__ = (UniqueConstraint("clinic_id", "user_id", name="uq_clinic_staff_user"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DoctorProfile(Base):
    __tablename__ = "doctor_profiles"
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    specialty: Mapped[str | None] = mapped_column(String(160))


class PatientProfile(Base):
    __tablename__ = "patient_profiles"
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    phone: Mapped[str | None] = mapped_column(String(40), unique=True)
    date_of_birth: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PatientRecord(Base):
    """Clinical identity that exists independently from an application login."""

    __tablename__ = "patient_records"
    __table_args__ = (
        Index("ix_patient_records_phone", "phone"),
        Index("ix_patient_records_name", "full_name"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("clinics.id", ondelete="RESTRICT"), index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    date_of_birth: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    portal_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        unique=True,
    )
    created_by_doctor_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DoctorPatientLink(Base):
    __tablename__ = "doctor_patient_links"
    __table_args__ = (UniqueConstraint("doctor_id", "patient_id", name="uq_doctor_patient"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PatientInvitation(Base):
    __tablename__ = "patient_invitations"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"))
    invitation_code_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    intended_email: Mapped[str | None] = mapped_column(String(320))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PatientActivationToken(Base):
    __tablename__ = "patient_activation_tokens"
    __table_args__ = (Index("ix_activation_token_hash", "token_hash"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    clinic_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False)
    issued_by_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (Index("ix_appointments_doctor_start", "doctor_id", "starts_at"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[AppointmentStatus] = mapped_column(SAEnum(AppointmentStatus, name="appointment_status"), default=AppointmentStatus.UPCOMING, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))


class Visit(Base):
    __tablename__ = "visits"
    __table_args__ = (
        Index("ix_visits_clinic_doctor_date", "clinic_id", "doctor_id", "visit_date"),
        Index("ix_visits_patient_date", "patient_id", "visit_date"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("clinics.id", ondelete="RESTRICT"), index=True)
    doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    appointment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[VisitStatus] = mapped_column(SAEnum(VisitStatus, name="visit_status"), default=VisitStatus.IN_PROGRESS, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recording_consent: Mapped[bool | None] = mapped_column(Boolean)
    recording_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    specialty: Mapped[str | None] = mapped_column(String(160))
    chief_complaint: Mapped[str | None] = mapped_column(String(500))
    complaint_source: Mapped[str] = mapped_column(String(40), default="patient_reported_reception", nullable=False)
    visit_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    intake_status: Mapped[str] = mapped_column(String(30), default="waiting", nullable=False)


class PatientOnboardingSession(Base):
    __tablename__ = "patient_onboarding_sessions"
    __table_args__ = (
        Index("ix_onboarding_patient_updated", "patient_id", "updated_at"),
        Index(
            "uq_onboarding_active_patient_visit",
            "patient_id",
            "visit_id",
            unique=True,
            postgresql_where=text("status IN ('not_started', 'in_progress', 'ready_for_review')"),
            sqlite_where=text("status IN ('not_started', 'in_progress', 'ready_for_review')"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    conversation_type: Mapped[str] = mapped_column(String(30), default="initial", nullable=False)
    follow_up_opportunity_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True)
    )
    prior_report_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True)
    )
    status: Mapped[str] = mapped_column(String(30), default="not_started", nullable=False)
    stage: Mapped[str] = mapped_column(String(40), default="opening", nullable=False)
    draft_story: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    asked_topics: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    corrections: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    uncertainty: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    opening_message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class PatientOnboardingTurn(Base):
    __tablename__ = "patient_onboarding_turns"
    __table_args__ = (
        UniqueConstraint("session_id", "client_request_id", name="uq_onboarding_turn_request"),
        Index("ix_onboarding_turn_session_created", "session_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_onboarding_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_request_id: Mapped[str] = mapped_column(String(100), nullable=False)
    patient_message: Mapped[str] = mapped_column(Text, nullable=False)
    assistant_message: Mapped[str] = mapped_column(Text, nullable=False)
    selected_topic: Mapped[str | None] = mapped_column(String(80))
    response_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PatientReportedVisitReport(Base):
    __tablename__ = "patient_reported_visit_reports"
    __table_args__ = (
        Index("ix_patient_reported_report_patient_confirmed", "patient_id", "confirmed_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_onboarding_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    patient_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False
    )
    visit_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False
    )
    report_type: Mapped[str] = mapped_column(String(30), default="initial", nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parent_report_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True)
    )
    follow_up_opportunity_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True)
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    report_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    correction_audit: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    source: Mapped[str] = mapped_column(String(40), default="patient_reported", nullable=False)
    clinical_verification: Mapped[str] = mapped_column(String(40), default="unverified", nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PatientFollowUpOpportunity(Base):
    """Patient-initiated AI follow-up window; it is not a clinical appointment."""

    __tablename__ = "patient_follow_up_opportunities"
    __table_args__ = (
        UniqueConstraint("source_report_id", "interval_days", name="uq_patient_followup_report_interval"),
        Index("ix_patient_followup_patient_due", "patient_id", "due_at", "status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False
    )
    visit_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False
    )
    source_report_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_reported_visit_reports.id", ondelete="CASCADE"), nullable=False
    )
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="scheduled", nullable=False)
    postponed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active_session_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True)
    )
    completed_report_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DemoClockState(Base):
    __tablename__ = "demo_clock_states"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    offset_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class MedicalSummary(Base):
    __tablename__ = "medical_summaries"
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), primary_key=True)
    doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    transcript: Mapped[str] = mapped_column(Text, nullable=False)
    summary_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(255))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    approved_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClinicalNote(Base):
    __tablename__ = "clinical_notes"
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), primary_key=True)
    symptoms: Mapped[str] = mapped_column(Text, default="", nullable=False)
    previous_medications: Mapped[str] = mapped_column(Text, default="", nullable=False)
    physician_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    follow_up_instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    follow_up_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[NoteSource] = mapped_column(SAEnum(NoteSource, name="note_source"), default=NoteSource.MANUAL, nullable=False)
    approved_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CarePlan(Base):
    __tablename__ = "care_plans"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), unique=True, nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    approved_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_interval_text: Mapped[str | None] = mapped_column(String(255))
    follow_up_instructions: Mapped[str | None] = mapped_column(Text)
    follow_up_status: Mapped[str] = mapped_column(String(30), default="recommended", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class MedicationInstruction(Base):
    __tablename__ = "medication_instructions"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    care_plan_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("care_plans.id", ondelete="CASCADE"), nullable=False)
    medication_name: Mapped[str] = mapped_column(String(160), nullable=False)
    strength_text: Mapped[str | None] = mapped_column(String(255))
    dosage_text: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    dose_unit: Mapped[str | None] = mapped_column(String(80))
    quantity_text: Mapped[str | None] = mapped_column(String(255))
    frequency_text: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    duration_text: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    administration_instructions: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    additional_instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_text: Mapped[str | None] = mapped_column(Text)
    confirmed_by_doctor: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    approved_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class FollowUpTask(Base):
    __tablename__ = "follow_up_tasks"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    care_plan_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("care_plans.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="follow_up_action", nullable=False)
    task_type: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[TaskStatus] = mapped_column(SAEnum(TaskStatus, name="task_status"), default=TaskStatus.PENDING, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    owner_patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    uploader_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    visit_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="SET NULL"))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(SAEnum(DocumentStatus, name="document_status"), default=DocumentStatus.SUBMITTED, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Prescription(Base):
    __tablename__ = "prescriptions"
    __table_args__ = (Index("ix_prescriptions_patient_created", "patient_id", "created_at"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("clinics.id", ondelete="RESTRICT"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    visit_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="SET NULL"), index=True)
    doctor_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_by_receptionist_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    ocr_status: Mapped[str] = mapped_column(String(30), default="not_started", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FollowUpSchedule(Base):
    """Operational follow-up scheduling, separate from arrival/check-in state."""

    __tablename__ = "follow_up_schedules"
    __table_args__ = (
        UniqueConstraint("visit_id", name="uq_follow_up_schedule_visit"),
        Index("ix_follow_up_clinic_due", "clinic_id", "scheduled_for"),
        Index("ix_follow_up_doctor_due", "doctor_id", "scheduled_for"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    clinic_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("clinics.id", ondelete="RESTRICT"), nullable=False)
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="scheduled", nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    checked_in_visit_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="SET NULL"), unique=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class PrescriptionImage(Base):
    __tablename__ = "prescription_images"
    __table_args__ = (UniqueConstraint("prescription_id", "side", name="uq_prescription_image_side"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    prescription_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False)
    side: Mapped[str] = mapped_column(String(10), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    crop_metadata: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    recipient_user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    related_entity_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AudioRecording(Base):
    __tablename__ = "audio_recordings"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    owner_doctor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    consent_confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    actor_user_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class VisitEmbedding(Base):
    __tablename__ = "visit_embeddings"
    __table_args__ = (
        UniqueConstraint("visit_id", "embedding_model", name="uq_visit_embedding_model"),
        Index("ix_visit_embeddings_patient_model_active", "patient_id", "embedding_model", "is_active"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingVector(2048), nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class RagIndexingJob(Base):
    __tablename__ = "rag_indexing_jobs"
    __table_args__ = (
        UniqueConstraint(
            "visit_id",
            "embedding_model",
            "source_version",
            "content_sha256",
            name="uq_rag_job_source",
        ),
        Index("ix_rag_jobs_status_available", "status", "available_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(255))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class PatientReportEmbedding(Base):
    __tablename__ = "patient_report_embeddings"
    __table_args__ = (
        UniqueConstraint("report_id", "embedding_model", name="uq_patient_report_embedding_model"),
        Index("ix_patient_report_embeddings_patient_active", "patient_id", "embedding_model", "is_active"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    report_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_reported_visit_reports.id", ondelete="CASCADE"), nullable=False
    )
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingVector(2048), nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class PatientReportIndexingJob(Base):
    __tablename__ = "patient_report_indexing_jobs"
    __table_args__ = (
        UniqueConstraint(
            "report_id", "embedding_model", "source_version", "content_sha256", name="uq_patient_report_rag_job_source"
        ),
        Index("ix_patient_report_rag_jobs_status_available", "status", "available_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    report_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_reported_visit_reports.id", ondelete="CASCADE"), nullable=False
    )
    visit_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("visits.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patient_records.id", ondelete="CASCADE"), nullable=False
    )
    embedding_model: Mapped[str] = mapped_column(String(255), nullable=False)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(255))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
