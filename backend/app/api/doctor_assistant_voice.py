from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_linked_patient, require_doctor
from app.core.config import get_settings
from app.core.security import (
    create_doctor_voice_session_ticket,
    decode_doctor_voice_session_ticket,
)
from app.models import User, UserRole
from app.schemas.onboarding import VoiceSessionTicketOut
from app.schemas.rag import DoctorAssistantIn, RagConversationTurn
from app.services.audio_validation import AudioValidationError, validate_audio
from app.services.doctor_agent_service import DoctorAgentService, normalize_doctor_voice_transcript
from app.services.rag_answer_provider import RagAnswerProviderError, RagAnswerRateLimitError, RagAnswerTimeoutError
from app.services.speech_to_text import SpeechToTextError, SpeechToTextService
from app.services.text_to_speech import (
    ElevenLabsTextToSpeechService, TextToSpeechError, TextToSpeechAuthenticationError,
    TextToSpeechCreditsError, TextToSpeechInputError, TextToSpeechNotConfiguredError,
    TextToSpeechRateLimitError, TextToSpeechTimeoutError, TextToSpeechVoiceError,
)
from app.services.careloop_persona import prepare_patient_tts_text
from app.services.voice_session_tickets import VoiceTicketReplayError, voice_ticket_registry


router = APIRouter(tags=["doctor-assistant-voice"])
DOCTOR_VOICE_GREETING = "إزيك يا دكتور، تحب أساعدك في إيه النهارده؟"
logger = logging.getLogger(__name__)


async def _report_speech_error(websocket: WebSocket, turn_id: str, error: TextToSpeechError):
    # Fixed codes only: never send or log raw provider responses, text, or keys.
    code = next((code for error_type, code in (
        (TextToSpeechCreditsError, "voice_credits_exhausted"),
        (TextToSpeechAuthenticationError, "voice_authentication_failed"),
        (TextToSpeechNotConfiguredError, "voice_not_configured"),
        (TextToSpeechVoiceError, "voice_selection_unavailable"),
        (TextToSpeechRateLimitError, "voice_busy"),
        (TextToSpeechTimeoutError, "voice_timeout"),
        (TextToSpeechInputError, "voice_input_rejected"),
    ) if isinstance(error, error_type)), "voice_unavailable")
    logger.warning("doctor_voice tts_failed code=%s error_type=%s", code, type(error).__name__)
    await websocket.send_json({"type": "recoverable_error", "code": code, "turn_id": turn_id})


@dataclass
class _IncomingTurn:
    turn_id: str
    filename: str
    content_type: str
    started_at: float
    chunks: list[bytes] = field(default_factory=list)
    next_sequence: int = 0
    total_bytes: int = 0
    pending_sequence: int | None = None


@router.post("/api/v1/doctor/assistant/voice-ticket", response_model=VoiceSessionTicketOut)
def issue_doctor_voice_ticket(
    patient_id: UUID | None = None,
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    if patient_id is not None:
        get_linked_patient(db, user.id, patient_id)
    ticket, expires_at = create_doctor_voice_session_ticket(user.id, patient_id)
    return VoiceSessionTicketOut(
        ticket=ticket,
        expires_at=expires_at,
        websocket_path="/api/v1/doctor/assistant/voice",
    )


async def _stream_tts(websocket: WebSocket, turn_id: str, text: str, service: ElevenLabsTextToSpeechService):
    sequence = 0
    started = monotonic()
    await websocket.send_json({
        "type": "assistant_audio_start",
        "turn_id": turn_id,
        "content_type": service._media_type(service.settings.elevenlabs_output_format),
        "output_format": service.settings.elevenlabs_output_format,
    })
    async for chunk in service.stream_speech(prepare_patient_tts_text(text)):
        await websocket.send_json({"type": "assistant_audio_chunk", "turn_id": turn_id, "sequence": sequence, "size": len(chunk)})
        await websocket.send_bytes(chunk)
        sequence += 1
    await websocket.send_json({"type": "assistant_audio_end", "turn_id": turn_id, "chunks": sequence})
    logger.info("doctor_voice tts_ms=%d chunks=%d", round((monotonic() - started) * 1000), sequence)


@router.websocket("/api/v1/doctor/assistant/voice")
async def doctor_assistant_voice(websocket: WebSocket, db: Session = Depends(get_db)):
    await websocket.accept()
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=5)
        claims = decode_doctor_voice_session_ticket(str(auth.get("ticket", ""))) if auth.get("type") == "authenticate" else None
        if not claims:
            await websocket.close(code=4401, reason="Invalid or expired voice ticket")
            return
        user = db.get(User, UUID(str(claims["user_id"])))
        patient_id = UUID(str(claims["patient_id"])) if claims.get("patient_id") else None
        if not user or not user.is_active or user.role != UserRole.DOCTOR:
            await websocket.close(code=4403, reason="Doctor voice session is not authorized")
            return
        if patient_id is not None:
            get_linked_patient(db, user.id, patient_id)
        try:
            voice_ticket_registry.consume(str(claims["jti"]))
        except VoiceTicketReplayError:
            await websocket.close(code=4401, reason="Voice ticket was already used")
            return
    except Exception:
        await websocket.close(code=4401, reason="Voice authentication was not received")
        return

    await websocket.send_json({"type": "session_ready", "patient_id": str(patient_id) if patient_id else None})
    settings = get_settings()
    speech = SpeechToTextService()
    tts = ElevenLabsTextToSpeechService()
    assistant = DoctorAgentService()
    history: list[RagConversationTurn] = []
    incoming: _IncomingTurn | None = None
    greeting_sent = False
    last_reply: str | None = None
    try:
        while True:
            event = await websocket.receive()
            if event["type"] == "websocket.disconnect":
                return
            if event.get("bytes") is not None:
                if incoming is None or incoming.pending_sequence is None:
                    await websocket.send_json({"type": "recoverable_error", "code": "unexpected_audio_chunk"})
                    continue
                chunk = event["bytes"]
                if incoming.total_bytes + len(chunk) > settings.stt_max_upload_bytes:
                    await websocket.send_json({"type": "recoverable_error", "code": "audio_too_large", "turn_id": incoming.turn_id})
                    incoming = None
                    continue
                incoming.chunks.append(bytes(chunk))
                incoming.total_bytes += len(chunk)
                incoming.next_sequence += 1
                incoming.pending_sequence = None
                continue
            raw = event.get("text")
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "recoverable_error", "code": "invalid_control_message"})
                continue
            kind = payload.get("type")
            if kind == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if kind == "select_patient":
                try:
                    selected = UUID(str(payload["patient_id"])) if payload.get("patient_id") else None
                    if selected:
                        get_linked_patient(db, user.id, selected)
                    patient_id = selected
                    history.clear()
                    last_reply = None
                    await websocket.send_json({"type": "patient_selected", "patient_id": str(selected) if selected else None})
                except (ValueError, HTTPException):
                    await websocket.send_json({"type": "recoverable_error", "code": "unauthorized_patient"})
                continue
            if kind == "replay_response":
                if last_reply is not None and incoming is None:
                    try:
                        await _stream_tts(websocket, "replay", last_reply, tts)
                    except TextToSpeechError as exc:
                        await _report_speech_error(websocket, "replay", exc)
                continue
            if kind == "call_end":
                await websocket.send_json({"type": "call_ended"})
                await websocket.close(code=1000)
                return
            if kind == "call_start":
                if greeting_sent:
                    continue
                greeting_sent = True
                greeting = DOCTOR_VOICE_GREETING
                last_reply = greeting
                await websocket.send_json({"type": "assistant_response", "turn_id": "opening", "assistant_message": greeting, "patient_id": str(patient_id) if patient_id else None})
                try:
                    await _stream_tts(websocket, "opening", greeting, tts)
                except TextToSpeechError as exc:
                    await _report_speech_error(websocket, "opening", exc)
                continue
            if kind == "turn_start":
                turn_id = str(payload.get("turn_id") or "")
                if incoming is not None or len(turn_id) < 8:
                    await websocket.send_json({"type": "recoverable_error", "code": "invalid_turn_start", "turn_id": turn_id})
                    continue
                incoming = _IncomingTurn(
                    turn_id=turn_id,
                    filename=str(payload.get("filename") or "doctor-question.m4a")[:200],
                    content_type=str(payload.get("content_type") or "audio/mp4")[:100],
                    started_at=monotonic(),
                )
                await websocket.send_json({"type": "turn_accepted", "turn_id": turn_id})
                continue
            if kind == "audio_chunk":
                sequence = payload.get("sequence")
                if incoming is None or payload.get("turn_id") != incoming.turn_id or sequence != incoming.next_sequence or incoming.pending_sequence is not None:
                    await websocket.send_json({"type": "recoverable_error", "code": "stale_or_duplicate_chunk", "turn_id": payload.get("turn_id")})
                    continue
                incoming.pending_sequence = int(sequence)
                continue
            if kind != "turn_end":
                await websocket.send_json({"type": "recoverable_error", "code": "unknown_control_message"})
                continue
            if incoming is None or payload.get("turn_id") != incoming.turn_id or incoming.pending_sequence is not None or payload.get("last_sequence") != incoming.next_sequence - 1 or not incoming.chunks:
                await websocket.send_json({"type": "recoverable_error", "code": "incomplete_turn", "turn_id": payload.get("turn_id")})
                incoming = None
                continue
            completed = incoming
            incoming = None
            try:
                data = b"".join(completed.chunks)
                extension, content_type = validate_audio(data, completed.filename, completed.content_type)
                await websocket.send_json({"type": "transcribing", "turn_id": completed.turn_id})
                stt_started = monotonic()
                transcription = await asyncio.to_thread(speech.transcribe, filename=completed.filename or f"doctor.{extension}", content_type=content_type, data=data)
                normalized_question = normalize_doctor_voice_transcript(transcription.text)
                stt_ms = round((monotonic() - stt_started) * 1000)
                await websocket.send_json({"type": "transcription_complete", "turn_id": completed.turn_id})
                await websocket.send_json({"type": "processing", "turn_id": completed.turn_id})
                response = await assistant.handle_doctor_agent_request(
                    db,
                    user.id,
                    DoctorAssistantIn(question=normalized_question, patient_id=patient_id, history=history[-8:]),
                )
                patient_id = response.patient_id or patient_id
                last_reply = response.answer
                logger.info("doctor_voice stt_ms=%d agent_metrics=%s", stt_ms, getattr(assistant, "metrics", {}))
                history.extend([RagConversationTurn(role="user", content=normalized_question[:1000]), RagConversationTurn(role="assistant", content=response.answer[:1000])])
                logger.info(
                    "doctor_agent modality=voice role=doctor response_status=%s source_type=%s",
                    "abstained" if response.abstained else "ok",
                    ",".join(sorted({source.source for source in response.sources})) or "none",
                )
                await websocket.send_json({"type": "assistant_response", "turn_id": completed.turn_id, "assistant_message": response.answer, "patient_id": str(patient_id) if patient_id else None, "patient_choices": [item.model_dump(mode="json") for item in response.patient_choices], "source_visit_ids": [str(item) for item in response.source_visit_ids], "attachments": [item.model_dump(mode="json") for item in response.attachments], "ui_actions": [item.model_dump(mode="json") for item in response.ui_actions], "proposed_followup": response.proposed_followup.model_dump(mode="json") if response.proposed_followup else None})
                try:
                    await _stream_tts(websocket, completed.turn_id, response.answer, tts)
                except TextToSpeechError as exc:
                    await _report_speech_error(websocket, completed.turn_id, exc)
            except (AudioValidationError, SpeechToTextError) as exc:
                await websocket.send_json({"type": "recoverable_error", "code": "transcription_unavailable", "turn_id": completed.turn_id})
            except (RagAnswerRateLimitError, RagAnswerTimeoutError, RagAnswerProviderError) as exc:
                db.rollback()
                code = "assistant_busy" if isinstance(exc, RagAnswerRateLimitError) else "assistant_timeout" if isinstance(exc, RagAnswerTimeoutError) else "assistant_unavailable"
                logger.warning("doctor_voice turn_failed code=%s error_type=%s", code, type(exc).__name__)
                await websocket.send_json({"type": "recoverable_error", "code": code, "turn_id": completed.turn_id})
            except Exception as exc:
                db.rollback()
                logger.warning("doctor_voice turn_failed error_type=%s", type(exc).__name__)
                await websocket.send_json({"type": "recoverable_error", "code": "turn_failed", "turn_id": completed.turn_id})
    except WebSocketDisconnect:
        return

