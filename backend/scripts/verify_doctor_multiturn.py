"""Opt-in read-only doctor tools/HTTP/two-turn voice audit; prints no records."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path
from time import perf_counter, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.models import DoctorPatientLink, PatientRecord, User, UserRole
from app.services.doctor_agent_service import DoctorAgentService, DoctorAgentToolExecutor, PatientReportsArgs


def emit(**values):
    print(json.dumps(values), flush=True)


class TracedAgent(DoctorAgentService):
    async def handle_doctor_agent_request(self, *args, **kwargs):
        try:
            result = await super().handle_doctor_agent_request(*args, **kwargs)
            emit(agent_status="ok", metrics=self.metrics)
            return result
        except Exception as exc:
            # These exception messages are authored locally, not provider bodies.
            emit(agent_status="failed", category=type(exc).__name__, metrics=self.metrics)
            raise


async def tools(doctor_id, patient_id, semantic):
    failed = False
    with SessionLocal() as db:
        for name in ("list_doctor_patients", "get_doctor_visits", "get_patient_reports", "get_patient_followups", "compare_patient_progress", "search_patient_reports", "get_patient_documents"):
            executor = DoctorAgentToolExecutor(db, doctor_id, current_patient_id=patient_id)
            args = {"query": "أعراض", "search_mode": "structured"} if name == "search_patient_reports" else {}
            result = await executor.execute(name, args)
            emit(tool=name, ok=result.get("ok"), code=result.get("code"), count=len(result.get("records", result.get("patients", result.get("attachments", [])))))
            failed |= not result.get("ok", False)
        if semantic:
            result = await executor.execute("search_patient_reports", {"query": "الأعراض التي حكاها المريض", "search_mode": "semantic"})
            emit(tool="semantic_search", ok=result.get("ok"), code=result.get("code"), count=len(result.get("records", [])))
            failed |= not result.get("ok", False)
    return failed


def voice(client, headers, pause):
    from app.services.text_to_speech import ElevenLabsTextToSpeechService
    sentences = ("مين المرضى بتوعي؟", "مين آخر مريض جالي؟")
    inputs = []
    for sentence in sentences:
        audio = asyncio.run(ElevenLabsTextToSpeechService().synthesize_speech(sentence))
        inputs.append(audio)
    issued = client.post("/api/v1/doctor/assistant/voice-ticket", headers=headers)
    emit(voice_ticket_status=issued.status_code)
    if issued.status_code != 200:
        return True
    with client.websocket_connect("/api/v1/doctor/assistant/voice") as ws:
        ws.send_json({"type": "authenticate", "ticket": issued.json()["ticket"]})
        if ws.receive_json().get("type") != "session_ready":
            return True

        def receive(turn):
            size, answer, transcribed = 0, False, False
            started = perf_counter()
            while True:
                message = ws.receive()
                if message.get("bytes"):
                    size += len(message["bytes"])
                    continue
                event = json.loads(message.get("text", "{}"))
                answer |= event.get("type") == "assistant_response"
                transcribed |= event.get("type") == "transcription_complete"
                if event.get("type") == "recoverable_error":
                    emit(voice_turn=turn, ok=False, code=event.get("code"), elapsed_ms=round((perf_counter()-started)*1000))
                    return False
                if event.get("type") == "assistant_audio_end":
                    emit(voice_turn=turn, ok=answer and size > 0, transcribed=transcribed, audio_bytes=size, elapsed_ms=round((perf_counter()-started)*1000))
                    return answer and size > 0

        ws.send_json({"type": "call_start"})
        if not receive("greeting"):
            return True
        for index, audio in enumerate(inputs, 1):
            sleep(pause)
            turn_id = f"live-multiturn-{index}"
            ws.send_json({"type": "turn_start", "turn_id": turn_id, "filename": "synthetic.mp3", "content_type": audio.media_type})
            ws.send_json({"type": "audio_chunk", "turn_id": turn_id, "sequence": 0})
            ws.send_bytes(audio.audio)
            ws.send_json({"type": "turn_end", "turn_id": turn_id, "last_sequence": 0})
            if not receive(index):
                return True
        ws.send_json({"type": "call_end"})
        return ws.receive_json().get("type") != "call_ended"


def run(args):
    settings = get_settings()
    if settings.careloop_environment != "development" or settings.auto_create_tables:
        emit(blocked="Requires development with auto_create_tables=false")
        return 2
    logging.getLogger("httpx").setLevel(logging.WARNING)
    from app.main import app
    from app.api.rag import get_doctor_assistant_service
    from app.api import doctor_assistant_voice
    app.dependency_overrides[get_doctor_assistant_service] = TracedAgent
    doctor_assistant_voice.DoctorAgentService = TracedAgent
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(role=UserRole.DOCTOR, is_active=True).first()
        if not doctor:
            emit(blocked="No existing active doctor")
            return 2
        patients = (db.query(PatientRecord).join(DoctorPatientLink, DoctorPatientLink.patient_id == PatientRecord.id)
                    .filter(DoctorPatientLink.doctor_id == doctor.id, DoctorPatientLink.is_active.is_(True)).all())
        if not patients:
            emit(blocked="No existing linked patient")
            return 2
        doctor_id, patient_id = doctor.id, patients[0].id
        fallback_patient_id = None
        # Prefer actual completed follow-ups, then any existing report evidence.
        for patient in patients:
            executor = DoctorAgentToolExecutor(db, doctor_id, patient.id)
            records = executor._get_reports(PatientReportsArgs(), report_type=None).get('records', [])
            if records and fallback_patient_id is None:
                fallback_patient_id = patient.id
            if any(item.get('report_type') == 'followup' for item in records):
                patient_id = patient.id
                break
        else:
            patient_id = fallback_patient_id or patient_id
        headers = {"Authorization": "Bearer " + create_access_token(doctor_id, "doctor")}
    failed = asyncio.run(tools(doctor_id, patient_id, args.live_semantic))
    with TestClient(app) as client:
        if args.live_text:
            history = []
            for index, (question, scope) in enumerate((("مين المرضى بتوعي؟", None), ("مين آخر مريض جالي؟", None), ("كان بيعاني من إيه؟", patient_id)), 1):
                sleep(args.pause_seconds if index > 1 else 0)
                response = client.post("/api/v1/doctor/assistant/answer", headers=headers, json={"question": question, "patient_id": str(scope) if scope else None, "history": history[-8:]})
                body = response.json()
                emit(http_turn=index, status=response.status_code, abstained=body.get("abstained"), choices=len(body.get("patient_choices", [])), sources=len(body.get("sources", [])))
                failed |= response.status_code != 200
                if response.status_code != 200:
                    break
                history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": body["answer"][:1000]}])
        if args.live_voice:
            failed |= voice(client, headers, args.pause_seconds)
    emit(audit="FAILED" if failed else "PASSED")
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-text", action="store_true")
    parser.add_argument("--live-voice", action="store_true")
    parser.add_argument("--live-semantic", action="store_true")
    parser.add_argument("--pause-seconds", type=float, default=15)
    args = parser.parse_args()
    try:
        raise SystemExit(run(args))
    except Exception as exc:
        emit(audit="FAILED", category=type(exc).__name__)
        raise SystemExit(1) from None
