import asyncio
import json
import logging
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.responses import Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_patient_record_for_user, require_patient
from app.db.session import get_db
from app.core.config import get_settings
from app.core.security import create_voice_session_ticket, decode_voice_session_ticket
from app.models import PatientOnboardingSession, PatientOnboardingTurn, PatientRecord, User, UserRole
from app.schemas.onboarding import (
    ConfirmedPatientReportOut,
    OnboardingConfirmIn,
    OnboardingConfirmationOut,
    OnboardingMessageIn,
    OnboardingMessageOut,
    OnboardingSessionOut,
    OnboardingStartIn,
    OnboardingStatusOut,
    OnboardingSummaryOut,
    OnboardingSpeechIn,
    OnboardingTranscriptionOut,
    VoiceSessionTicketIn,
    VoiceSessionTicketOut,
)
from app.services.onboarding_manager import (
    OnboardingNotFoundError,
    OnboardingProcessingError,
    OnboardingStateError,
    PatientOnboardingConversationManager,
)
from app.services.audio_validation import AudioValidationError, validate_audio
from app.services.careloop_persona import prepare_patient_tts_text
from app.services.speech_to_text import (
    EmptyTranscriptionError,
    SpeechProviderAuthError,
    SpeechProviderNotConfiguredError,
    SpeechProviderRateLimitError,
    SpeechProviderTimeoutError,
    SpeechProviderUnavailableError,
    SpeechToTextService,
)
from app.services.text_to_speech import (
    ElevenLabsTextToSpeechService,
    TextToSpeechAuthenticationError,
    TextToSpeechCreditsError,
    TextToSpeechInputError,
    TextToSpeechNotConfiguredError,
    TextToSpeechProviderError,
    TextToSpeechRateLimitError,
    TextToSpeechTimeoutError,
    TextToSpeechVoiceError,
)
from app.services.voice_session_tickets import VoiceTicketReplayError, voice_ticket_registry

router = APIRouter(prefix="/api/v1/patient/onboarding", tags=["patient-onboarding"])
_tts_cache: "OrderedDict[str, tuple[float, bytes, str]]" = OrderedDict()
_tts_requests: dict[str, deque[float]] = defaultdict(deque)
_TTS_CACHE_TTL_SECONDS = 120.0
_TTS_CACHE_LIMIT = 32
logger = logging.getLogger(__name__)


@dataclass
class _IncomingVoiceTurn:
    turn_id: str
    filename: str
    content_type: str
    started_at: float
    chunks: list[bytes] = field(default_factory=list)
    next_sequence: int = 0
    total_bytes: int = 0
    pending_sequence: int | None = None


@lru_cache
def get_onboarding_manager() -> PatientOnboardingConversationManager:
    return PatientOnboardingConversationManager()


def get_onboarding_speech_service() -> SpeechToTextService:
    return SpeechToTextService()


def get_onboarding_tts_service() -> ElevenLabsTextToSpeechService:
    return ElevenLabsTextToSpeechService()


def _owned_session(db: Session, patient_id: UUID, session_id: UUID) -> PatientOnboardingSession:
    session = db.query(PatientOnboardingSession).filter_by(id=session_id, patient_id=patient_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Onboarding session not found")
    return session


def _enforce_tts_rate_limit(patient_id: UUID) -> None:
    now = monotonic()
    bucket = _tts_requests[str(patient_id)]
    while bucket and bucket[0] < now - 60:
        bucket.popleft()
    if len(bucket) >= 10:
        raise HTTPException(status_code=429, detail="Voice generation is temporarily busy")
    bucket.append(now)


def _cached_audio(key: str) -> tuple[bytes, str] | None:
    now = monotonic()
    cached = _tts_cache.get(key)
    if not cached:
        return None
    expires_at, audio, media_type = cached
    if expires_at <= now:
        _tts_cache.pop(key, None)
        return None
    _tts_cache.move_to_end(key)
    return audio, media_type


def _save_cached_audio(key: str, audio: bytes, media_type: str) -> None:
    _tts_cache[key] = (monotonic() + _TTS_CACHE_TTL_SECONDS, audio, media_type)
    _tts_cache.move_to_end(key)
    while len(_tts_cache) > _TTS_CACHE_LIMIT:
        _tts_cache.popitem(last=False)


def _raise_api_error(exc: Exception) -> None:
    if isinstance(exc, OnboardingNotFoundError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, OnboardingStateError):
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(exc, OnboardingProcessingError):
        status_by_code = {
            "provider_rate_limit": 429,
            "provider_timeout": 504,
            "invalid_structured_output": 502,
            "invalid_story_state": 500,
        }
        raise HTTPException(status_code=status_by_code.get(exc.code, 503), detail=str(exc)) from exc
    raise exc


@router.get("/status", response_model=OnboardingStatusOut)
def onboarding_status(
    visit_id: UUID | None = Query(default=None),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        return manager.status(db, patient, visit_id)
    except Exception as exc:
        _raise_api_error(exc)


@router.post("/start", response_model=OnboardingSessionOut, status_code=status.HTTP_201_CREATED)
async def start_onboarding(
    payload: OnboardingStartIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        return await manager.start_or_resume(db, patient, payload.visit_id)
    except Exception as exc:
        _raise_api_error(exc)


@router.post("/message", response_model=OnboardingMessageOut)
async def process_onboarding_message(
    payload: OnboardingMessageIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        return await manager.process_message(
            db,
            patient,
            session_id=payload.session_id,
            message=payload.message,
            client_request_id=payload.client_request_id,
        )
    except Exception as exc:
        _raise_api_error(exc)


@router.get("/session", response_model=OnboardingSessionOut)
def get_onboarding_session(
    session_id: UUID | None = Query(default=None),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        return manager.get_session(db, patient, session_id)
    except Exception as exc:
        _raise_api_error(exc)


@router.get("/summary", response_model=OnboardingSummaryOut)
def get_onboarding_summary(
    session_id: UUID | None = Query(default=None),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        return manager.summary(db, patient, session_id)
    except Exception as exc:
        _raise_api_error(exc)


@router.post("/confirm", response_model=OnboardingConfirmationOut)
def confirm_onboarding(
    payload: OnboardingConfirmIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        return manager.confirm(db, patient, payload)
    except Exception as exc:
        _raise_api_error(exc)


@router.get("/report", response_model=ConfirmedPatientReportOut)
def get_confirmed_onboarding_report(
    session_id: UUID = Query(...),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
):
    patient = get_patient_record_for_user(db, user.id)
    try:
        return manager.confirmed_report(db, patient, session_id)
    except Exception as exc:
        _raise_api_error(exc)


@router.post("/voice-ticket", response_model=VoiceSessionTicketOut)
def issue_voice_session_ticket(
    payload: VoiceSessionTicketIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    patient = get_patient_record_for_user(db, user.id)
    session = _owned_session(db, patient.id, payload.session_id)
    if session.status not in {"in_progress", "ready_for_review"}:
        raise HTTPException(status_code=409, detail="This onboarding session cannot start a voice call")
    ticket, expires_at = create_voice_session_ticket(user.id, patient.id, session.id, session.visit_id)
    return VoiceSessionTicketOut(
        ticket=ticket,
        expires_at=expires_at,
        websocket_path="/api/v1/patient/onboarding/voice",
    )


async def _stream_voice_response(
    websocket: WebSocket,
    *,
    turn_id: str,
    text: str,
    service: ElevenLabsTextToSpeechService,
) -> None:
    first_chunk_at: float | None = None
    started_at = monotonic()
    sequence = 0
    await websocket.send_json({
        "type": "assistant_audio_start",
        "turn_id": turn_id,
        "content_type": service._media_type(service.settings.elevenlabs_output_format),
        "output_format": service.settings.elevenlabs_output_format,
    })
    async for chunk in service.stream_speech(prepare_patient_tts_text(text)):
        if first_chunk_at is None:
            first_chunk_at = monotonic()
        await websocket.send_json({
            "type": "assistant_audio_chunk",
            "turn_id": turn_id,
            "sequence": sequence,
            "size": len(chunk),
        })
        await websocket.send_bytes(chunk)
        sequence += 1
    await websocket.send_json({
        "type": "assistant_audio_end",
        "turn_id": turn_id,
        "chunks": sequence,
        "tts_first_chunk_ms": round(((first_chunk_at or monotonic()) - started_at) * 1000),
        "tts_total_ms": round((monotonic() - started_at) * 1000),
    })


def _voice_error_code(exc: Exception) -> str:
    if isinstance(exc, SpeechProviderTimeoutError):
        return "transcription_timeout"
    if isinstance(exc, SpeechProviderRateLimitError):
        return "transcription_busy"
    if isinstance(exc, (SpeechProviderNotConfiguredError, SpeechProviderAuthError, SpeechProviderUnavailableError)):
        return "transcription_unavailable"
    if isinstance(exc, EmptyTranscriptionError):
        return "no_speech_recognized"
    if isinstance(exc, AudioValidationError):
        return "invalid_audio"
    if isinstance(exc, OnboardingProcessingError):
        return exc.code
    if isinstance(exc, (TextToSpeechCreditsError, TextToSpeechRateLimitError)):
        return "voice_capacity_unavailable"
    if isinstance(exc, TextToSpeechTimeoutError):
        return "voice_timeout"
    if isinstance(exc, (TextToSpeechNotConfiguredError, TextToSpeechAuthenticationError, TextToSpeechVoiceError, TextToSpeechProviderError)):
        return "voice_unavailable"
    return "turn_failed"


@router.websocket("/voice")
async def patient_onboarding_voice(
    websocket: WebSocket,
    db: Session = Depends(get_db),
    manager: PatientOnboardingConversationManager = Depends(get_onboarding_manager),
    speech_service: SpeechToTextService = Depends(get_onboarding_speech_service),
    tts_service: ElevenLabsTextToSpeechService = Depends(get_onboarding_tts_service),
):
    """Persistent, authenticated voice-turn transport for the Expo client.

    Expo Audio supplies complete encoded recording segments rather than raw PCM
    callbacks. The protocol accepts bounded binary chunks for one VAD-completed
    segment, then invokes the existing complete-turn Whisper service.
    """
    await websocket.accept()
    try:
        auth_payload = await asyncio.wait_for(websocket.receive_json(), timeout=5.0)
    except Exception:
        await websocket.close(code=4401, reason="Voice authentication was not received")
        return
    if auth_payload.get("type") != "authenticate" or not isinstance(auth_payload.get("ticket"), str):
        await websocket.close(code=4401, reason="Invalid or expired voice ticket")
        return
    claims = decode_voice_session_ticket(auth_payload["ticket"])
    if not claims:
        await websocket.close(code=4401, reason="Invalid or expired voice ticket")
        return
    user = db.get(User, UUID(claims["user_id"]))
    patient = db.get(PatientRecord, UUID(claims["patient_id"]))
    session = db.get(PatientOnboardingSession, UUID(claims["session_id"]))
    if (
        not user
        or not user.is_active
        or user.role != UserRole.PATIENT
        or not patient
        or patient.portal_user_id != user.id
        or not session
        or session.patient_id != patient.id
        or str(session.visit_id) != claims["visit_id"]
        or session.status not in {"in_progress", "ready_for_review"}
    ):
        await websocket.close(code=4403, reason="Voice session is not authorized")
        return
    try:
        voice_ticket_registry.consume(claims["jti"])
    except VoiceTicketReplayError:
        await websocket.close(code=4401, reason="Voice ticket was already used")
        return

    await websocket.send_json({
        "type": "session_ready",
        "session_id": str(session.id),
        "visit_id": str(session.visit_id),
        "status": session.status,
    })
    incoming: _IncomingVoiceTurn | None = None
    settings = get_settings()
    try:
        while True:
            event = await websocket.receive()
            if event["type"] == "websocket.disconnect":
                break
            if event.get("bytes") is not None:
                chunk = event["bytes"]
                if incoming is None or incoming.pending_sequence is None:
                    await websocket.send_json({"type": "recoverable_error", "code": "unexpected_audio_chunk"})
                    continue
                if not chunk:
                    await websocket.send_json({"type": "recoverable_error", "code": "empty_audio_chunk", "turn_id": incoming.turn_id})
                    incoming.pending_sequence = None
                    continue
                if incoming.total_bytes + len(chunk) > settings.stt_max_upload_bytes:
                    await websocket.send_json({"type": "recoverable_error", "code": "audio_too_large", "turn_id": incoming.turn_id})
                    incoming = None
                    continue
                incoming.chunks.append(bytes(chunk))
                incoming.total_bytes += len(chunk)
                incoming.next_sequence += 1
                incoming.pending_sequence = None
                continue

            raw_text = event.get("text")
            if not raw_text:
                continue
            try:
                payload = json.loads(raw_text)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "recoverable_error", "code": "invalid_control_message"})
                continue
            message_type = payload.get("type")
            if message_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if message_type == "call_end":
                await websocket.send_json({"type": "call_ended"})
                await websocket.close(code=1000)
                return
            if message_type == "call_start":
                if session.status == "ready_for_review":
                    await websocket.send_json({"type": "ready_for_review", "session_id": str(session.id)})
                    continue
                await websocket.send_json({
                    "type": "assistant_response",
                    "turn_id": "opening",
                    "assistant_message": session.opening_message,
                    "ready_for_review": False,
                })
                try:
                    await _stream_voice_response(
                        websocket,
                        turn_id="opening",
                        text=session.opening_message,
                        service=tts_service,
                    )
                except Exception as exc:
                    logger.warning(
                        "Voice opening TTS failed code=%s error_type=%s",
                        _voice_error_code(exc),
                        type(exc).__name__,
                    )
                    await websocket.send_json({"type": "recoverable_error", "code": _voice_error_code(exc), "turn_id": "opening"})
                continue
            if message_type == "turn_start":
                turn_id = str(payload.get("turn_id") or "")
                if incoming is not None or len(turn_id) < 8 or len(turn_id) > 100:
                    await websocket.send_json({"type": "recoverable_error", "code": "invalid_turn_start", "turn_id": turn_id})
                    continue
                if not payload.get("consent_confirmed"):
                    await websocket.send_json({"type": "recoverable_error", "code": "recording_consent_required", "turn_id": turn_id})
                    continue
                if db.query(PatientOnboardingTurn).filter_by(
                    session_id=session.id,
                    client_request_id=f"voice-{turn_id}"[:100],
                ).first():
                    await websocket.send_json({"type": "recoverable_error", "code": "duplicate_turn", "turn_id": turn_id})
                    continue
                incoming = _IncomingVoiceTurn(
                    turn_id=turn_id,
                    filename=str(payload.get("filename") or "patient-story.m4a")[:200],
                    content_type=str(payload.get("content_type") or "audio/mp4")[:100],
                    started_at=monotonic(),
                )
                await websocket.send_json({"type": "turn_accepted", "turn_id": turn_id})
                continue
            if message_type == "audio_chunk":
                sequence = payload.get("sequence")
                if (
                    incoming is None
                    or payload.get("turn_id") != incoming.turn_id
                    or sequence != incoming.next_sequence
                    or incoming.pending_sequence is not None
                    or incoming.next_sequence >= settings.voice_websocket_max_chunks
                ):
                    await websocket.send_json({"type": "recoverable_error", "code": "stale_or_duplicate_chunk", "turn_id": payload.get("turn_id")})
                    continue
                incoming.pending_sequence = int(sequence)
                continue
            if message_type != "turn_end":
                await websocket.send_json({"type": "recoverable_error", "code": "unknown_control_message"})
                continue
            if (
                incoming is None
                or payload.get("turn_id") != incoming.turn_id
                or incoming.pending_sequence is not None
                or payload.get("last_sequence") != incoming.next_sequence - 1
                or not incoming.chunks
            ):
                await websocket.send_json({"type": "recoverable_error", "code": "incomplete_turn", "turn_id": payload.get("turn_id")})
                incoming = None
                continue

            completed = incoming
            incoming = None
            turn_started = completed.started_at
            try:
                await websocket.send_json({"type": "transcribing", "turn_id": completed.turn_id})
                data = b"".join(completed.chunks)
                extension, content_type = validate_audio(data, completed.filename, completed.content_type)
                transcription_started = monotonic()
                transcription = await run_in_threadpool(
                    speech_service.transcribe,
                    filename=completed.filename or f"onboarding.{extension}",
                    content_type=content_type,
                    data=data,
                )
                transcription_ms = round((monotonic() - transcription_started) * 1000)
                await websocket.send_json({
                    "type": "transcription_complete",
                    "turn_id": completed.turn_id,
                    "transcription_ms": transcription_ms,
                })
                await websocket.send_json({"type": "processing", "turn_id": completed.turn_id})
                conversation_started = monotonic()
                response = await manager.process_message(
                    db,
                    patient,
                    session_id=session.id,
                    message=transcription.text,
                    client_request_id=f"voice-{completed.turn_id}"[:100],
                )
                conversation_ms = round((monotonic() - conversation_started) * 1000)
                await websocket.send_json({
                    "type": "assistant_response",
                    "turn_id": completed.turn_id,
                    "assistant_message": response.assistant_message,
                    "status": response.status,
                    "stage": response.stage,
                    "selected_topic": response.selected_topic,
                    "ready_for_review": response.ready_for_review,
                    "safety_flags": response.safety_flags,
                    "transcription_ms": transcription_ms,
                    "conversation_ms": conversation_ms,
                    "audio_transport_ms": round((transcription_started - turn_started) * 1000),
                })
                try:
                    await _stream_voice_response(
                        websocket,
                        turn_id=completed.turn_id,
                        text=response.assistant_message,
                        service=tts_service,
                    )
                except Exception as exc:
                    logger.warning(
                        "Voice turn TTS failed code=%s error_type=%s turn_id=%s",
                        _voice_error_code(exc),
                        type(exc).__name__,
                        completed.turn_id,
                    )
                    await websocket.send_json({"type": "recoverable_error", "code": _voice_error_code(exc), "turn_id": completed.turn_id})
                if response.ready_for_review:
                    await websocket.send_json({"type": "ready_for_review", "session_id": str(session.id)})
            except Exception as exc:
                db.rollback()
                logger.warning(
                    "Voice turn processing failed code=%s error_type=%s turn_id=%s",
                    _voice_error_code(exc),
                    type(exc).__name__,
                    completed.turn_id,
                )
                await websocket.send_json({
                    "type": "recoverable_error",
                    "code": _voice_error_code(exc),
                    "turn_id": completed.turn_id,
                })
    except WebSocketDisconnect:
        return


@router.post("/transcribe", response_model=OnboardingTranscriptionOut)
async def transcribe_onboarding_audio(
    session_id: UUID = Form(...),
    consent_confirmed: bool = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    service: SpeechToTextService = Depends(get_onboarding_speech_service),
):
    patient = get_patient_record_for_user(db, user.id)
    session = _owned_session(db, patient.id, session_id)
    if session.status != "in_progress":
        raise HTTPException(status_code=409, detail="This onboarding session is not accepting recordings")
    if not consent_confirmed:
        raise HTTPException(status_code=409, detail="Recording consent is required")
    settings = get_settings()
    data = await file.read(settings.stt_max_upload_bytes + 1)
    if len(data) > settings.stt_max_upload_bytes:
        raise HTTPException(status_code=413, detail="Audio file is too large")
    try:
        extension, content_type = validate_audio(data, file.filename, file.content_type)
        result = await run_in_threadpool(
            service.transcribe,
            filename=file.filename or f"onboarding.{extension}",
            content_type=content_type,
            data=data,
        )
    except AudioValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except SpeechProviderNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Speech transcription is not configured") from exc
    except SpeechProviderTimeoutError as exc:
        raise HTTPException(status_code=504, detail="Speech transcription timed out") from exc
    except SpeechProviderRateLimitError as exc:
        raise HTTPException(status_code=429, detail="Speech transcription is temporarily busy") from exc
    except SpeechProviderAuthError as exc:
        raise HTTPException(status_code=502, detail="Speech transcription configuration was rejected") from exc
    except EmptyTranscriptionError as exc:
        raise HTTPException(status_code=422, detail="No speech was recognized") from exc
    except SpeechProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Speech transcription is unavailable") from exc
    return OnboardingTranscriptionOut(transcript=result.text, model=result.model)


@router.post("/speech")
async def onboarding_speech(
    payload: OnboardingSpeechIn,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    service: ElevenLabsTextToSpeechService = Depends(get_onboarding_tts_service),
):
    patient = get_patient_record_for_user(db, user.id)
    session = _owned_session(db, patient.id, payload.session_id)
    if payload.client_request_id:
        turn = db.query(PatientOnboardingTurn).filter_by(
            session_id=session.id,
            client_request_id=payload.client_request_id,
        ).first()
        if not turn:
            raise HTTPException(status_code=404, detail="Onboarding response not found")
        text = turn.assistant_message
        source_key = payload.client_request_id
    else:
        text = session.opening_message
        source_key = "opening"
    text = prepare_patient_tts_text(text)
    cache_key = f"{patient.id}:{session.id}:{source_key}"
    cached = _cached_audio(cache_key)
    if cached:
        audio, media_type = cached
        return Response(content=audio, media_type=media_type, headers={"Cache-Control": "no-store, private", "X-CareLoop-Voice-Cache": "hit"})
    _enforce_tts_rate_limit(patient.id)
    try:
        result = await service.synthesize_speech(text, cacheable=False)
    except TextToSpeechNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Voice generation is not configured") from exc
    except TextToSpeechInputError as exc:
        raise HTTPException(status_code=422, detail="Assistant response cannot be spoken") from exc
    except TextToSpeechTimeoutError as exc:
        raise HTTPException(status_code=504, detail="Voice generation timed out") from exc
    except TextToSpeechCreditsError as exc:
        raise HTTPException(status_code=402, detail="Voice generation credits are unavailable") from exc
    except TextToSpeechRateLimitError as exc:
        raise HTTPException(status_code=429, detail="Voice generation is temporarily busy") from exc
    except (TextToSpeechAuthenticationError, TextToSpeechVoiceError) as exc:
        raise HTTPException(status_code=502, detail="Voice generation configuration was rejected") from exc
    except TextToSpeechProviderError as exc:
        raise HTTPException(status_code=502, detail="Voice generation is unavailable") from exc
    _save_cached_audio(cache_key, result.audio, result.media_type)
    return Response(
        content=result.audio,
        media_type=result.media_type,
        headers={"Cache-Control": "no-store, private", "Content-Disposition": "inline; filename=careloop-onboarding.mp3", "X-CareLoop-Voice-Cache": "miss"},
    )


@router.get("/speech")
async def onboarding_speech_stream(
    session_id: UUID = Query(...),
    client_request_id: str | None = Query(default=None, min_length=8, max_length=100),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
    service: ElevenLabsTextToSpeechService = Depends(get_onboarding_tts_service),
):
    """Authenticated stream URL for Expo AudioSource with bearer headers."""
    return await onboarding_speech(
        OnboardingSpeechIn(session_id=session_id, client_request_id=client_request_id),
        user,
        db,
        service,
    )
