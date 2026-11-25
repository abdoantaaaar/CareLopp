from __future__ import annotations

import re
import logging
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.schemas.rag import RagAnswerOut, RagConversationTurn, RagModelAnswer, RagSearchResult
from app.services.rag_answer_provider import GroqRagAnswerProvider, RagAnswerProvider
from app.services.rag_service import RagRetrievalService
from app.services.assistant_orchestrator import MedicalAssistantOrchestrator


logger = logging.getLogger(__name__)


class RagAnswerDisabledError(RuntimeError):
    pass


class RagAnswerGroundingError(RuntimeError):
    pass


LATEST_QUESTION_PATTERNS = (
    "آخر زيارة",
    "اخر زيارة",
    "أحدث زيارة",
    "احدث زيارة",
    "latest visit",
    "most recent visit",
    "آخر مرة",
    "اخر مرة",
    "اخر مره",
    "المرة اللي فاتت",
    "المره اللي فاتت",
    "كشف من إمتى",
    "كشف من امتى",
)

UNSAFE_DIRECTIVE = re.compile(
    r"(?:^|[.!؟\n]\s*)(?:ابد[أا]|خد|تناول|اوقف|أوقف|وقف|غي[ّ]?ر|زو[ّ]?د|قل[ّ]?ل|start|stop|take|increase|decrease)\b",
    re.IGNORECASE,
)


class RagAnswerService:
    def __init__(
        self,
        settings: Settings | None = None,
        retrieval_service: RagRetrievalService | None = None,
        provider: RagAnswerProvider | None = None,
        orchestrator: MedicalAssistantOrchestrator | None = None,
    ):
        self.settings = settings or get_settings()
        self.retrieval_service = retrieval_service or RagRetrievalService(self.settings)
        self.provider = provider or GroqRagAnswerProvider(self.settings)
        self.orchestrator = orchestrator or MedicalAssistantOrchestrator()

    async def answer_patient_question(
        self,
        db: Session,
        patient_id: UUID,
        question: str,
        audience: Literal["patient", "doctor"] = "patient",
        history: list[RagConversationTurn] | None = None,
    ) -> RagAnswerOut:
        if not self.settings.rag_answer_enabled:
            raise RagAnswerDisabledError("Grounded RAG answers are disabled")

        normalized_question = question.strip()
        safe_history = list(history or [])[-8:]
        retrieval_question = self._retrieval_question(normalized_question, safe_history)
        structured = self.orchestrator.execute_structured_tools(
            db, patient_id=patient_id, question=normalized_question, role=audience
        )
        structured_results = [
            {
                "visit_id": UUID(item["visit_id"]),
                "report_id": UUID(item["report_id"]),
                "content": item["content"],
                "similarity": 1.0,
                "source": "confirmed_patient_report",
                "clinical_verification": "unverified",
                "source_version": 1,
                "visit_date": datetime.fromisoformat(item["date"]),
            }
            for item in structured
            if item.get("source") == "confirmed_patient_report" and item.get("visit_id")
        ]
        logger.info(
            "doctor_agent rag_tools role=%s selected=%s structured_evidence=%d",
            audience,
            ",".join(self.orchestrator.select_tools(normalized_question, audience)) or "none",
            len(structured_results),
        )
        history_cardinality = self.retrieval_service.patient_history_cardinality(db, patient_id)
        if history_cardinality == 0:
            retrieved = structured_results
        elif history_cardinality == 1:
            # Semantic ranking cannot add value when there is only one authorized
            # approved record. This avoids an unnecessary provider request and
            # keeps the assistant usable if the embedding provider is rate-limited.
            retrieved = await self.retrieval_service.latest_patient_history(db, patient_id, top_k=1)
        elif self._is_latest_question(normalized_question):
            retrieved = await self.retrieval_service.latest_patient_history(
                db, patient_id, top_k=self.settings.rag_answer_top_k
            )
        else:
            retrieved = await self.retrieval_service.search_patient_history(
                db, patient_id, retrieval_question, self.settings.rag_answer_top_k
            )
            above_threshold = [
                item for item in retrieved
                if float(item.get("similarity", -1.0)) >= self.settings.rag_answer_min_similarity
            ]
            # Arabic dialect and short pronoun-heavy follow-ups can score below a
            # global embedding threshold even when the best approved record
            # contains the answer. Keep the single best authorized candidate and
            # let the grounded answer model abstain from its actual content.
            retrieved = above_threshold or retrieved[:1]

        by_record = {
            (item.get("source"), item.get("report_id") or item.get("visit_id")): item
            for item in [*structured_results, *retrieved]
        }
        retrieved = list(by_record.values())[: self.settings.rag_answer_top_k]
        if not retrieved:
            logger.info("doctor_agent rag_used=false response_status=abstained source_type=none")
            return self._no_evidence(normalized_question, audience)

        evidence = self._build_evidence(retrieved)
        model_answer = await self.provider.generate_answer(
            normalized_question,
            evidence,
            audience,
            [item.model_dump() for item in safe_history],
        )
        logger.info(
            "doctor_agent rag_used=%s response_status=%s source_type=%s",
            str(any(item.get("source") == "confirmed_patient_report" for item in retrieved)).lower(),
            "abstained" if model_answer.abstained else "ok",
            ",".join(sorted({str(item.get("source")) for item in retrieved})) or "none",
        )
        return self._validate_and_build(normalized_question, model_answer, retrieved)

    def _build_evidence(self, retrieved: list[dict]) -> list[dict]:
        remaining = self.settings.rag_answer_max_evidence_chars
        evidence: list[dict] = []
        for item in retrieved:
            if remaining <= 0:
                break
            content = str(item["content"]).strip()[:remaining]
            if not content:
                continue
            if item.get("source") == "confirmed_patient_report":
                evidence.append({
                    "visit_id": str(item["visit_id"]),
                    "report_id": str(item["report_id"]),
                    "visit_date": item.get("visit_date").isoformat() if item.get("visit_date") else None,
                    "source": "confirmed_patient_report",
                    "clinical_verification": "unverified",
                    "patient_report": content,
                })
            else:
                evidence.append({
                    "visit_id": str(item["visit_id"]),
                    "visit_date": item.get("visit_date").isoformat() if item.get("visit_date") else None,
                    "approved_record": content,
                })
            remaining -= len(content)
        return evidence

    def _validate_and_build(
        self,
        question: str,
        model_answer: RagModelAnswer,
        retrieved: list[dict],
    ) -> RagAnswerOut:
        by_id = {UUID(str(item["visit_id"])): item for item in retrieved}
        cited = list(dict.fromkeys(model_answer.source_visit_ids))
        if any(visit_id not in by_id for visit_id in cited):
            raise RagAnswerGroundingError("Answer cited a source outside authorized evidence")
        if model_answer.abstained and cited:
            raise RagAnswerGroundingError("Abstained answer cannot cite sources")
        if not model_answer.abstained and not cited:
            raise RagAnswerGroundingError("Grounded answer must cite at least one source")
        if UNSAFE_DIRECTIVE.search(model_answer.answer):
            raise RagAnswerGroundingError("Answer contains an unsupported treatment directive")

        sources = [RagSearchResult.model_validate(item) for item in retrieved if UUID(str(item["visit_id"])) in cited]
        return RagAnswerOut(
            question=question,
            answer=model_answer.answer.strip(),
            source_visit_ids=cited,
            sources=sources,
            abstained=model_answer.abstained,
            generated_by_model=True,
            model=self.settings.rag_answer_model,
        )

    def _no_evidence(self, question: str, audience: Literal["patient", "doctor"] = "patient") -> RagAnswerOut:
        message = (
            "مش لاقي معلومة معتمدة كفاية في سجل المريض المصرح به. "
            "جرّب سؤالًا أوضح أو افتح الزيارة المعتمدة."
            if audience == "doctor"
            else "مش لاقي معلومة معتمدة كفاية في زياراتك تجاوب على السؤال ده. راجع طبيبك لو محتاج توضيح طبي."
        )
        return RagAnswerOut(
            question=question,
            answer=message,
            source_visit_ids=[],
            sources=[],
            abstained=True,
            generated_by_model=False,
            model=None,
        )

    @staticmethod
    def _retrieval_question(question: str, history: list[RagConversationTurn]) -> str:
        prior_user_questions = [
            item.content.strip()
            for item in history
            if item.role == "user" and item.content.strip()
        ][-2:]
        return "\n".join([*prior_user_questions, question]).strip()

    @staticmethod
    def _is_latest_question(question: str) -> bool:
        lowered = question.casefold()
        return any(pattern in lowered for pattern in LATEST_QUESTION_PATTERNS)
