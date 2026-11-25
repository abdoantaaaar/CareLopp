"""Synthetic provider boundaries shared by isolated API and browser acceptance.

No provider SDK/network is used here. All domain services and routes stay real.
Never import this module from the product application.
"""
from __future__ import annotations

import io
import json
import math
import struct
import wave
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.api import doctor_assistant_voice, patient_longitudinal, patient_onboarding, rag
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models import Clinic, ClinicStaffMembership, DoctorProfile, User, UserRole
from app.schemas.patient_story import DoctorReportedInformation, PatientReportedFact, PatientStory, StoryExtractionResult
from app.services.doctor_agent_service import DoctorAgentService, DoctorAgentToolExecutor
from app.services.onboarding_manager import PatientOnboardingConversationManager, PatientOnboardingOpeningGenerator
from app.services.patient_story_service import PatientFollowUpGenerator, PatientStoryExtractionService, PatientStoryProcessingService
from app.services.rag_service import RagRetrievalService
from app.services.speech_to_text import TranscriptionResult
from app.services.text_to_speech import SynthesizedSpeech

PASSWORD = "SyntheticOnly123!"
INITIAL = [
    "أنا بقالي تلات أيام بطني بتوجعني والوجع بيزيد بعد الأكل.",
    "الوجع حوالي ستة من عشرة ومعنديش أمراض مزمنة.",
    "مش باخد أدوية ومفيش حساسية أدوية معروفة.",
    "الدكتور طلب مني صورة دم كاملة ولسه ما عملتش التحليل وقال لي أتابع بعد يومين.",
]
FOLLOWUP = [
    "الحمد لله وجع البطن خف وبقى تلاتة من عشرة ولسه ساعات بيوجعني بعد الأكل.",
    "مفيش أعراض جديدة ولسه ما عملتش تحليل صورة الدم.",
    "مفيش صعوبة في التعليمات ولسه المتابعة ومفيش حاجة تانية.",
]
SALMA_STORY = "عندي صداع ودوخة من يومين والأعراض زي ما هي. معنديش أمراض مزمنة ومش باخد أدوية ومفيش حساسية أدوية ومش عايزة أحكي تعليمات الدكتور."


def audio_fixture(seconds=0.25, frequency=440):
    """Original generated PCM tone, not recorded human speech or an STT accuracy fixture."""
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
        wav.writeframes(b"".join(struct.pack("<h", int(7000 * math.sin(2 * math.pi * frequency * n / 16000)))
                                 for n in range(int(16000 * seconds))))
    return output.getvalue()


def fact(value, quote, status="reported"):
    return PatientReportedFact(status=status, mentioned=True, values=[value] if value else [], evidence=[quote])


class StoryProvider:
    """Scripted JSON only; real extraction validation, merge and question policy run."""
    def __init__(self):
        self.calls = 0
        self.contexts = []

    async def generate_text(self, prompt, *, response_schema=None, **kwargs):
        self.calls += 1
        data = json.loads(prompt.split("\n", 1)[1])
        schema = (response_schema or {}).get("name", "")
        if "opening" in schema:
            return json.dumps({"message": "إزيك، احكيلي براحتك اللي حصل معاك."}, ensure_ascii=False)
        if "followup" in schema:
            return json.dumps({"selected_topic": data["selected_topic"], "question": "تمام، طب قولي المعلومة دي لو فاكرها؟"}, ensure_ascii=False)
        self.contexts.append(data)
        text = data["latest_transcript"]
        story = PatientStory()
        if text == INITIAL[0]:
            story.chief_complaint = fact("ألم في البطن", "بطني بتوجعني")
            story.symptoms = fact("ألم في البطن", "بطني بتوجعني")
            story.symptom_duration = fact("3 أيام", "تلات أيام")
            story.symptom_progress = fact("يزيد بعد الأكل", "بيزيد بعد الأكل")
        elif text == INITIAL[1]:
            story.symptoms = fact("ألم في البطن بشدة 6/10", "الوجع حوالي ستة من عشرة")
            story.chronic_conditions = fact(None, "معنديش أمراض مزمنة", "denied")
        elif text == INITIAL[2]:
            story.current_medications = fact(None, "مش باخد أدوية", "denied")
            story.medication_allergies = fact(None, "مفيش حساسية أدوية معروفة", "denied")
        elif text == INITIAL[3]:
            story.doctor_reported = DoctorReportedInformation(
                status="reported", tests_mentioned=["CBC"], follow_up_instructions=["متابعة بعد يومين"], evidence=[text])
            story.test_completion = fact("CBC لم يتم", "لسه ما عملتش التحليل")
        elif text == FOLLOWUP[0]:
            story.symptoms = fact("ألم في البطن بشدة 3/10", "وجع البطن خف وبقى تلاتة من عشرة")
            story.symptom_progress = fact("تحسن، وأحيانًا يزيد بعد الأكل", "خف وبقى تلاتة من عشرة ولسه ساعات بيوجعني بعد الأكل")
        elif text == FOLLOWUP[1]:
            story.new_symptoms = fact(None, "مفيش أعراض جديدة", "denied")
            story.test_completion = fact("CBC لم يتم", "لسه ما عملتش تحليل صورة الدم")
        elif text == FOLLOWUP[2]:
            story.instruction_difficulties = fact(None, "مفيش صعوبة في التعليمات", "denied")
            story.follow_up_attendance = fact("المتابعة لم تتم بعد", "لسه المتابعة")
            story.additional_concerns = fact(None, "مفيش حاجة تانية", "denied")
        elif "صداع" in text:
            story.symptoms = fact("صداع ودوخة", text)
            story.symptom_duration = fact("يومين", "يومين")
            story.symptom_progress = fact("مستقر", "الأعراض زي ما هي")
            story.chronic_conditions = fact(None, "معنديش أمراض مزمنة", "denied")
            story.current_medications = fact(None, "مش باخد أدوية", "denied")
            story.medication_allergies = fact(None, "مفيش حساسية أدوية", "denied")
            story.doctor_reported = DoctorReportedInformation(status="declined", evidence=["مش عايزة أحكي تعليمات الدكتور"])
        return StoryExtractionResult(extracted_story=story).model_dump_json()


class FixtureSpeech:
    def __init__(self, utterances):
        self.utterances = list(utterances)
        self.calls = []

    def transcribe(self, **kwargs):
        self.calls.append({"bytes": len(kwargs["data"]), "content_type": kwargs["content_type"]})
        if not self.utterances:
            raise RuntimeError("No scripted synthetic transcript remains")
        return TranscriptionResult(text=self.utterances.pop(0), language="ar", model="fixture-whisper-boundary")


class FixtureTts:
    settings = SimpleNamespace(elevenlabs_output_format="fixture_wav")
    def __init__(self):
        self.audio = audio_fixture(0.12, 660)
        self.calls = 0

    @staticmethod
    def _media_type(_format): return "audio/wav"

    async def synthesize_speech(self, text, voice_id=None, *, cacheable=False):
        self.calls += 1
        return SynthesizedSpeech(audio=self.audio, media_type="audio/wav", output_format="fixture_wav", model="fixture", voice_id="fixture")

    async def stream_speech(self, text, voice_id=None):
        self.calls += 1
        yield self.audio


class FixtureEmbeddings:
    """Controlled orthogonal vectors, never a claim of Nemotron quality."""
    async def generate_document_embedding(self, text):
        return ([0.0, 1.0] if "صداع" in text else [1.0, 0.0]) + [0.0] * 2046

    async def generate_query_embedding(self, text):
        return ([1.0, 0.0] if "بطن" in text else [0.0, 1.0]) + [0.0] * 2046


def completion(*, name=None, arguments=None, content=None):
    calls = [SimpleNamespace(id="fixture-tool", function=SimpleNamespace(name=name, arguments=json.dumps(arguments or {}, ensure_ascii=False)))] if name else None
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=calls))])


class AgentCompletions:
    def __init__(self, runtime): self.runtime = runtime

    async def create(self, **kwargs):
        self.runtime.model_calls += 1
        assert kwargs.get("tools"), "The real agent must send tool definitions"
        messages = kwargs["messages"]
        envelope = json.loads(next(m["content"] for m in messages if m["role"] == "user").split("\n", 1)[1])
        question = envelope["question"]
        results = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
        if not results:
            args = {}
            if "وبعدين" in question or "مين المرضى" in question: name = "list_doctor_patients"
            elif "زيارات" in question: name = "get_doctor_visits"; args = {"patient_name": "كريم"}
            elif "ابحث" in question or "اشتكى" in question:
                name = "search_patient_reports"; args = {"query": "ألم في البطن", "search_mode": "structured"}
            elif "قارن" in question or "اتحسن" in question: name = "compare_patient_progress"
            elif "متابعة بعد" in question: name = "propose_patient_followup"; args = {"delay_minutes": 1}
            elif "المتابعات المؤكدة" in question: name = "get_patient_followups"
            elif "مستندات" in question or "روشتة" in question: name = "get_patient_documents"
            else: name = "get_patient_reports"
            return completion(name=name, arguments=args)
        if "وبعدين" in question and len(results) == 1:
            patients = results[0].get("patients", [])
            patient = next(p for p in patients if "Karim" in p["name"])
            return completion(name="compare_patient_progress", arguments={"patient_id": patient["patient_id"]})
        records = [record for result in results for record in result.get("records", [])]
        visits = list(dict.fromkeys(r["visit_id"] for r in records if r.get("visit_id")))
        pain = []
        for record in records:
            content = record.get("content", "")
            for severity in ("6/10", "3/10"):
                if severity in content and severity not in pain: pain.append(severity)
        answer = "حسب المعلومات اللي أكدها المريض، " + ("الألم " + " ثم ".join(pain) + "، وتحليل CBC لم يتم." if pain else "دي البيانات المسجلة للمريض.")
        if results[0].get("patients") and not records:
            answer = "المرضى: " + "، ".join(p["name"] for p in results[0]["patients"])
        return completion(content=json.dumps({"answer": answer, "source_visit_ids": visits, "abstained": not bool(visits or results[0].get("patients"))}, ensure_ascii=False))


class SystemRuntime:
    def __init__(self):
        self.story_provider = StoryProvider()
        self.model_calls = 0
        self.tools = []
        self.patient_speech = FixtureSpeech(INITIAL + FOLLOWUP)
        self.doctor_speech = FixtureSpeech(["كريم كان بيشتكي من إيه؟", "افتح روشتة كريم", "طب هو اتحسن؟"])
        self.tts = FixtureTts()
        self.embeddings = FixtureEmbeddings()
        self.clock_offset = timedelta()

    def agent(self):
        client = SimpleNamespace(chat=SimpleNamespace(completions=AgentCompletions(self)))
        return DoctorAgentService(client=client)

    @contextmanager
    def installed(self):
        extraction = PatientStoryExtractionService(self.story_provider)
        generator = PatientFollowUpGenerator(self.story_provider)
        story = PatientStoryProcessingService(extraction_service=extraction, followup_generator=generator)
        manager = PatientOnboardingConversationManager(story_service=story, opening_generator=PatientOnboardingOpeningGenerator(self.story_provider))
        previous = dict(app.dependency_overrides)
        app.dependency_overrides.update({
            patient_onboarding.get_onboarding_manager: lambda: manager,
            patient_longitudinal._manager: lambda: manager,
            patient_onboarding.get_onboarding_speech_service: lambda: self.patient_speech,
            patient_onboarding.get_onboarding_tts_service: lambda: self.tts,
            rag.get_doctor_assistant_service: self.agent,
            rag.get_rag_service: lambda: RagRetrievalService(embedding_provider=self.embeddings),
        })
        original_execute = DoctorAgentToolExecutor.execute
        async def traced(executor, name, arguments):
            self.tools.append(name)
            return await original_execute(executor, name, arguments)
        from app.services import patient_longitudinal_service
        with ExitStack() as stack:
            stack.enter_context(patch.object(DoctorAgentToolExecutor, "execute", traced))
            stack.enter_context(patch.object(doctor_assistant_voice, "SpeechToTextService", lambda: self.doctor_speech))
            stack.enter_context(patch.object(doctor_assistant_voice, "ElevenLabsTextToSpeechService", lambda: self.tts))
            stack.enter_context(patch.object(doctor_assistant_voice, "DoctorAgentService", self.agent))
            stack.enter_context(patch.object(patient_longitudinal_service, "_now", lambda: datetime.now(timezone.utc) + self.clock_offset))
            try: yield self
            finally:
                app.dependency_overrides.clear(); app.dependency_overrides.update(previous)


def seed_staff():
    with SessionLocal() as db:
        clinic = db.query(Clinic).first() or Clinic(name="Disposable Synthetic Clinic")
        db.add(clinic); db.flush()
        users = []
        for email, name, role in [("doctor@example.com", "Dr. Omar Test", UserRole.DOCTOR), ("reception@example.com", "Receptionist Test", UserRole.RECEPTIONIST)]:
            user = db.query(User).filter_by(email=email).first()
            if not user:
                user = User(email=email, display_name=name, role=role, password_hash=hash_password(PASSWORD))
                db.add(user); db.flush()
            else:
                user.display_name = name; user.password_hash = hash_password(PASSWORD)
            if not db.query(ClinicStaffMembership).filter_by(clinic_id=clinic.id, user_id=user.id).first():
                db.add(ClinicStaffMembership(clinic_id=clinic.id, user_id=user.id))
            if role == UserRole.DOCTOR and not db.get(DoctorProfile, user.id): db.add(DoctorProfile(user_id=user.id, specialty="باطنة"))
            users.append(str(user.id))
        db.commit()
        return users
