from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: EmailStr
    display_name: str
    role: str
    is_active: bool


class LoginIn(BaseModel):
    identifier: str | None = Field(default=None, min_length=3, max_length=320)
    # Accepted for clients that use an email-specific login field. Phone login
    # continues to use identifier; the server still performs the same checks.
    email: EmailStr | None = None
    password: str = Field(min_length=8, max_length=200)

    @model_validator(mode="after")
    def require_identifier(self):
        if not self.identifier and not self.email:
            raise ValueError("identifier or email is required")
        return self


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ActivatePatientIn(BaseModel):
    invitation_code: str = Field(min_length=6, max_length=40)
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=160)
    phone: str = Field(min_length=6, max_length=40)
    password: str = Field(min_length=8, max_length=200)


class ActivationTokenIn(BaseModel):
    token: str = Field(min_length=32, max_length=256)


class ActivationPreviewOut(BaseModel):
    patient_name: str
    age: int | None = None
    expires_at: datetime


class ActivatePatientQrIn(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetRequestOut(BaseModel):
    message: str
    delivery_configured: bool = False


class InvitationIn(BaseModel):
    patient_id: UUID | None = None
    intended_email: EmailStr | None = None
    expires_in_days: int = Field(default=7, ge=1, le=30)


class InvitationOut(BaseModel):
    id: UUID
    invitation_code: str
    expires_at: datetime
    patient_id: UUID | None = None


class PatientCreateIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    date_of_birth: datetime | None = None


class PatientRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    full_name: str
    phone: str | None
    date_of_birth: datetime | None
    portal_user_id: UUID | None


class ReceptionPatientCreateIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    age: int | None = Field(default=None, ge=0, le=130)
    doctor_id: UUID | None = None


class ReceptionPatientPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    age: int | None = Field(default=None, ge=0, le=130)


class ActivationQrOut(BaseModel):
    token: str
    activation_url: str
    expires_at: datetime


class PrescriptionOut(BaseModel):
    id: UUID
    patient_id: UUID
    doctor_id: UUID | None
    doctor_name: str | None
    created_at: datetime
    ocr_status: str
    has_front: bool
    has_back: bool


class ReceptionPatientOut(BaseModel):
    id: UUID
    full_name: str
    phone: str | None
    age: int | None
    file_id: str
    account_status: Literal["active", "not_activated"]
    prescription_count: int


class AppointmentIn(BaseModel):
    patient_id: UUID
    starts_at: datetime
    reason: str | None = Field(default=None, max_length=255)


class AppointmentPatch(BaseModel):
    starts_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=255)
    status: str | None = None


class VisitIn(BaseModel):
    appointment_id: UUID | None = None
    recording_consent: bool | None = None


class VisitIntakeIn(BaseModel):
    patient_id: UUID | None = None
    patient_full_name: str | None = Field(default=None, min_length=2, max_length=160)
    patient_phone: str | None = Field(default=None, max_length=40)
    patient_age: int | None = Field(default=None, ge=0, le=130)
    doctor_id: UUID
    specialty: str | None = Field(default=None, max_length=160)
    chief_complaint: str = Field(min_length=2, max_length=500)
    visit_date: datetime | None = None
    intake_status: Literal["waiting", "checked_in", "in_progress", "completed", "cancelled"] = "waiting"

    @model_validator(mode="after")
    def patient_identity(self):
        if bool(self.patient_id) == bool(self.patient_full_name):
            raise ValueError("provide either patient_id or patient_full_name")
        return self


class VisitIntakePatch(BaseModel):
    doctor_id: UUID | None = None
    specialty: str | None = Field(default=None, max_length=160)
    chief_complaint: str | None = Field(default=None, min_length=2, max_length=500)
    visit_date: datetime | None = None
    intake_status: Literal["waiting", "checked_in", "in_progress", "completed", "cancelled"] | None = None


class FollowUpScheduleIn(BaseModel):
    after_days: int | None = Field(default=None, ge=1, le=365)
    scheduled_for: datetime | None = None
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def one_date_source(self):
        if (self.after_days is None) == (self.scheduled_for is None):
            raise ValueError("provide either after_days or scheduled_for")
        return self


class FollowUpSchedulePatch(BaseModel):
    scheduled_for: datetime | None = None
    note: str | None = Field(default=None, max_length=500)
    status: Literal["scheduled", "cancelled", "completed"] | None = None


class FollowUpCheckInIn(BaseModel):
    chief_complaint: str | None = Field(default=None, min_length=2, max_length=500)


class MedicationIn(BaseModel):
    medication_name: str = Field(min_length=1, max_length=160)
    strength_text: str | None = Field(default=None, max_length=255)
    dosage_text: str = Field(default="", max_length=255)
    dose_unit: str | None = Field(default=None, max_length=80)
    quantity_text: str | None = Field(default=None, max_length=255)
    frequency_text: str = Field(default="", max_length=255)
    duration_text: str = Field(default="", max_length=255)
    administration_instructions: str | None = None
    additional_instructions: str = ""


class DraftIn(BaseModel):
    symptoms: str = ""
    previous_medications: str = ""
    physician_notes: str = ""
    follow_up_instructions: str = ""
    follow_up_date: datetime | None = None
    medications: list[MedicationIn] = []
    tasks: list[str] = []


class TaskPatch(BaseModel):
    status: str = Field(pattern="^(completed|submitted)$")


class StateOut(BaseModel):
    active_role: str
    active_account_id: UUID
    active_patient_id: UUID | None
    user: UserOut
    patients: list[dict]
    appointments: list[dict]
    visits: list[dict]
    tasks: list[dict]
    documents: list[dict]
    prescriptions: list[dict]
    notifications: list[dict]


class MessageOut(BaseModel):
    message: str


class TranscriptionOut(BaseModel):
    visit_id: UUID
    status: str = "completed"
    transcript: str
    language: str = "ar"
    model: str
    processing_time_seconds: float
    summary_status: str = "not_requested"
    summary: "MedicalSummaryPayload | None" = None
    summary_error: str | None = None
    summary_updated_at: datetime | None = None


class MedicationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=160)
    strength: str | None = Field(default=None, max_length=255)
    dose: str | None = Field(default=None, max_length=255)
    dose_unit: str | None = Field(default=None, max_length=80)
    quantity: str | None = Field(default=None, max_length=255)
    frequency: str | None = Field(default=None, max_length=255)
    duration: str | None = Field(default=None, max_length=255)
    administration_instructions: str | None = Field(default=None, max_length=1000)
    start_date: str | None = Field(default=None, max_length=40)
    end_date: str | None = Field(default=None, max_length=40)
    time_taken: str | None = Field(default=None, max_length=255)
    source_text: str | None = Field(default=None, max_length=1000)
    provenance: Literal["patient_reported", "doctor_prescribed"] | None = None
    # The model can only propose a candidate; only a doctor update can set this.
    confirmed_by_doctor: bool = False


class UncertaintyDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    category: Literal["transcription", "duration", "medication", "follow_up", "consistency", "other"]
    message: str = Field(min_length=1, max_length=500)
    source_text: str = Field(min_length=1, max_length=1000)


class MedicalTaskCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    category: Literal["laboratory_test", "medical_investigation", "follow_up_action", "general_instruction"]
    due_date: str | None = Field(default=None, max_length=40)
    source_text: str | None = Field(default=None, max_length=1000)
    confirmed_by_doctor: bool = False


class FollowUpPlanCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    interval_text: str | None = Field(default=None, max_length=255)
    instructions: str | None = Field(default=None, max_length=1000)
    follow_up_date: str | None = Field(default=None, max_length=40)
    confirmed_by_doctor: bool = False


class MedicalSummaryPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    symptoms_positive: list[str]
    symptoms_negative: list[str]
    symptoms_duration: str | None = Field(max_length=255)
    medical_history: list[str]
    patient_medications: list[MedicationSummary]
    doctor_prescribed_medications: list[MedicationSummary]
    requested_tests: list[str]
    doctor_instructions: list[str]
    follow_up: str | None = Field(max_length=1000)
    uncertain_information: list[str]
    # Older stored drafts remain valid and receive an empty detail list.
    uncertainty_details: list[UncertaintyDetail] = Field(default_factory=list)
    medical_tasks: list[MedicalTaskCandidate] = Field(default_factory=list)
    follow_up_plan: FollowUpPlanCandidate | None = None
    summary_ar: str = Field(min_length=1, max_length=5000)


class MedicalSummaryUpdateIn(BaseModel):
    summary: MedicalSummaryPayload
    expected_updated_at: datetime


class MedicalSummaryApprovalIn(BaseModel):
    expected_updated_at: datetime | None = None
    acknowledge_uncertainty: bool = False


class MedicalSummaryOut(BaseModel):
    visit_id: UUID
    status: str
    transcript: str | None = None
    summary: MedicalSummaryPayload | None = None
    model: str | None = None
    error_message: str | None = None
    generated_at: datetime | None = None
    updated_at: datetime | None = None
    approved_at: datetime | None = None


TranscriptionOut.model_rebuild()
