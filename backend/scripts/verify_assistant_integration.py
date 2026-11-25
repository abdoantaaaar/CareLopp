"""Read-only checks of existing authorized development accounts and agent APIs.

No accounts, reports, visits or clinical data are created or edited. Output is
limited to status/counts. --live explicitly permits up to four Groq requests
(each agent request may use several bounded tool rounds).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.models import DoctorPatientLink, PatientRecord, User, UserRole
from app.services.doctor_agent_service import DoctorAgentToolExecutor


async def verify_live_voice(client: httpx.AsyncClient, token: str, base_url: str) -> bool:
    """One synthetic audio input, real Whisper/agent/ElevenLabs, no record writes."""
    import websockets
    from app.services.text_to_speech import ElevenLabsTextToSpeechService, TextToSpeechError
    try:
        audio = await ElevenLabsTextToSpeechService().synthesize_speech("مين المرضى المرتبطين بحسابي؟")
    except TextToSpeechError as exc:
        print("LIVE_VOICE_INPUT_BLOCKED category=" + type(exc).__name__)
        return False
    issued = await client.post("/api/v1/doctor/assistant/voice-ticket", headers={"Authorization": f"Bearer {token}"})
    if issued.status_code != 200:
        print("LIVE_VOICE_TICKET_STATUS=" + str(issued.status_code))
        return False
    ticket = issued.json()
    url = base_url.replace("http://", "ws://").replace("https://", "wss://") + ticket["websocket_path"]
    async with websockets.connect(url, open_timeout=10) as ws:
        await ws.send(json.dumps({"type": "authenticate", "ticket": ticket["ticket"]}))
        ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
        if ready.get("type") != "session_ready": return False
        turn_id = "live-synthetic-doctor-voice"
        await ws.send(json.dumps({"type": "turn_start", "turn_id": turn_id, "filename": "synthetic.mp3", "content_type": "audio/mpeg"}))
        await ws.send(json.dumps({"type": "audio_chunk", "turn_id": turn_id, "sequence": 0}))
        await ws.send(audio.audio)
        await ws.send(json.dumps({"type": "turn_end", "turn_id": turn_id, "last_sequence": 0}))
        answer_received, transcribed, audio_size = False, False, 0
        async with asyncio.timeout(100):
            while True:
                packet = await ws.recv()
                if isinstance(packet, bytes):
                    audio_size += len(packet)
                    continue
                event = json.loads(packet)
                transcribed = transcribed or event.get("type") == "transcription_complete"
                answer_received = answer_received or event.get("type") == "assistant_response"
                if event.get("type") == "recoverable_error":
                    print("LIVE_VOICE_ERROR=" + str(event.get("code")))
                    return False
                if event.get("type") == "assistant_audio_end":
                    break
        print(json.dumps({"live_doctor_voice": True, "transcribed": transcribed, "answer_received": answer_received, "audio_bytes": audio_size}))
        return transcribed and answer_received and audio_size > 0


async def run(base_url: str, live: bool, live_voice: bool = False) -> int:
    settings = get_settings()
    if settings.careloop_environment != "development":
        print("BLOCKED: development environment required")
        return 2
    failures = []
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(role=UserRole.DOCTOR, is_active=True).first()
        if not doctor:
            print("BLOCKED: existing active doctor required")
            return 2
        patients = db.query(PatientRecord).join(DoctorPatientLink, DoctorPatientLink.patient_id == PatientRecord.id).filter(DoctorPatientLink.doctor_id == doctor.id, DoctorPatientLink.is_active.is_(True)).all()
        if not patients:
            print("BLOCKED: doctor has no linked patients")
            return 2
        executor = DoctorAgentToolExecutor(db, doctor.id)
        selected = None
        fallback_patient = None
        for patient in patients:
            result = await executor.execute("get_patient_reports", {"patient_id": str(patient.id)})
            if result.get("records"):
                fallback_patient = fallback_patient or patient
                if any(item.get("report_type") == "followup" for item in result["records"]):
                    selected = patient
                    break
        selected = selected or fallback_patient or patients[0]
        executor.current_patient_id = selected.id
        for name in ("list_doctor_patients", "get_doctor_visits", "get_patient_reports", "get_patient_followups", "compare_patient_progress", "search_patient_reports", "get_patient_documents"):
            args = {"query": "أعراض", "search_mode": "structured"} if name == "search_patient_reports" else {}
            result = await executor.execute(name, args)
            ok = bool(result.get("ok"))
            if not ok: failures.append(name)
            print(json.dumps({"tool": name, "ok": ok, "records": len(result.get("records", result.get("patients", result.get("attachments", []))))}))
        token = create_access_token(doctor.id, "doctor")
        patient_user = db.get(User, selected.portal_user_id) if selected.portal_user_id else None
        patient_token = create_access_token(patient_user.id, "patient") if patient_user and patient_user.is_active else None
        patient_id = str(selected.id)
    async with httpx.AsyncClient(base_url=base_url, timeout=100) as client:
        for path in ("/health", "/health/database"):
            response = await client.get(path)
            print(json.dumps({"endpoint": path, "status": response.status_code}))
            if response.status_code != 200: failures.append(path)
        if live:
            history = []
            for index, (question, scope) in enumerate((("مين المرضى بتوعي؟", None), ("المريض ده قال إيه في آخر تقرير مؤكد؟", patient_id), ("طب إيه الأعراض اللي حكاها؟", patient_id))):
                response = await client.post("/api/v1/doctor/assistant/answer", headers={"Authorization": f"Bearer {token}"}, json={"question": question, "patient_id": scope, "history": history})
                body = response.json()
                print(json.dumps({"live_doctor_turn": index + 1, "status": response.status_code, "answer_present": bool(body.get("answer")), "sources": len(body.get("sources", [])), "choices": len(body.get("patient_choices", [])), "abstained": body.get("abstained")}))
                if response.status_code != 200:
                    failures.append(f"doctor_turn_{index + 1}")
                    break
                history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": body["answer"]}])
            if patient_token:
                response = await client.post("/api/v1/patient/assistant/answer", headers={"Authorization": f"Bearer {patient_token}"}, json={"question": "أنا قلت إيه في آخر متابعة؟", "history": []})
                body = response.json()
                print(json.dumps({"live_patient_answer": True, "status": response.status_code, "answer_present": bool(body.get("answer")), "sources": len(body.get("sources", [])), "abstained": body.get("abstained")}))
                if response.status_code != 200: failures.append("patient_answer")
            else:
                print("LIVE_PATIENT_ANSWER=NOT_TESTED: selected patient has no active portal account")
        if live_voice and not await verify_live_voice(client, token, base_url):
            failures.append("live_doctor_voice")
    print("ASSISTANT_INTEGRATION=" + ("PASSED" if not failures else "FAILED"))
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--live", action="store_true", help="Explicitly call Groq using existing authorized development records")
    parser.add_argument("--live-voice", action="store_true", help="One synthetic input TTS + real doctor voice pipeline; consumes provider usage")
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(run(args.base_url, args.live, args.live_voice)))
    except Exception as exc:
        print("CHECK_FAILED category=" + type(exc).__name__)
        raise SystemExit(1) from None
