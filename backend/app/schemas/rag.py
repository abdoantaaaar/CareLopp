from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RagSearchIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=10)


class RagSearchResult(BaseModel):
    visit_id: UUID
    report_id: UUID | None = None
    content: str
    similarity: float
    source: Literal["approved_medical_visit", "confirmed_patient_report", "visit_metadata"]
    clinical_verification: Literal["approved", "unverified"] = "approved"
    source_version: int
    visit_date: datetime | None = None


class RagSearchOut(BaseModel):
    question: str
    results: list[RagSearchResult]
    retrieval_only: bool = True
    notice: str = "هذه سجلات طبية مسترجعة وليست نصيحة أو إجابة مولدة بالذكاء الاصطناعي."


class RagConversationTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class RagAnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=2, max_length=1000)
    history: list[RagConversationTurn] = Field(default_factory=list, max_length=8)


class DoctorAssistantIn(RagAnswerIn):
    """Doctor homepage request; patient scope is optional and never trusted."""

    patient_id: UUID | None = None


class DoctorPatientChoice(BaseModel):
    patient_id: UUID
    name: str
    phone: str | None = None


class AssistantDocumentReference(BaseModel):
    document_id: UUID
    patient_id: UUID
    filename: str
    mime_type: str
    uploaded_at: datetime
    prescription_id: UUID | None = None
    side: str | None = None
    notice: str = "الملف محمي ولم يتم تحليل محتواه أو استخراج نص منه."


class AssistantUIAction(BaseModel):
    """Server-authorized UI intent; never contains a storage URL or path."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["open_document"]
    document_id: UUID
    presentation: Literal["modal"] = "modal"


class DoctorFollowUpProposal(BaseModel):
    """A proposed reminder; the doctor must confirm before it is persisted."""

    model_config = ConfigDict(extra="forbid")

    patient_id: UUID
    patient_name: str = Field(min_length=1, max_length=160)
    source_report_id: UUID
    due_at: datetime
    delay_minutes: int = Field(ge=1, le=365 * 24 * 60)


class DoctorFollowUpScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_report_id: UUID
    delay_minutes: int = Field(ge=1, le=365 * 24 * 60)


class DoctorFollowUpScheduleOut(BaseModel):
    opportunity_id: UUID
    patient_name: str
    due_at: datetime
    delay_minutes: int
    message: str


class RagModelAnswer(BaseModel):
    """Strict provider output before authorized sources are attached."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=4000)
    source_visit_ids: list[UUID] = Field(max_length=10)
    abstained: bool


class RagAnswerOut(BaseModel):
    question: str
    answer: str
    source_visit_ids: list[UUID]
    sources: list[RagSearchResult]
    abstained: bool
    generated_by_model: bool
    model: str | None = None
    patient_id: UUID | None = None
    patient_choices: list[DoctorPatientChoice] = Field(default_factory=list)
    attachments: list[AssistantDocumentReference] = Field(default_factory=list)
    ui_actions: list[AssistantUIAction] = Field(default_factory=list)
    proposed_followup: DoctorFollowUpProposal | None = None
    notice: str = "الإجابة مبنية فقط على الزيارات المعتمدة المشار إليها، ولا تُعد تشخيصًا أو وصفة علاج جديدة."


class RagVoiceAnswerOut(BaseModel):
    transcript: str
    answer: RagAnswerOut
    audio_base64: str
    audio_media_type: str
