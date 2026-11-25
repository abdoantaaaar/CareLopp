"""Opt-in development latency/recognition checks; no clinical-record writes."""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import DoctorPatientLink, PatientReportedVisitReport, User, UserRole
from app.schemas.rag import DoctorAssistantIn
from app.services.doctor_agent_service import DoctorAgentService
from app.services.speech_to_text import SpeechToTextService
from app.services.text_to_speech import ElevenLabsTextToSpeechService


def normalize(text):
    text = re.sub('[أإآ]', 'ا', text).replace('ى', 'ي')
    return re.sub(r'[^\w\s]', '', text).strip()


def distance(left, right):
    row = list(range(len(right) + 1))
    for i, item in enumerate(left, 1):
        next_row = [i]
        for j, other in enumerate(right, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (item != other)))
        row = next_row
    return row[-1]


async def run(speech: bool, case: str = 'all'):
    if get_settings().careloop_environment != 'development':
        raise RuntimeError('Development environment required')
    if speech:
        sentence = 'بقالي تلات أيام بطني بتوجعني والوجع بيزيد بعد الأكل'
        started = perf_counter()
        audio = await ElevenLabsTextToSpeechService().synthesize_speech(sentence)
        synthesis_ms = round((perf_counter() - started) * 1000)
        started = perf_counter()
        transcript = await SpeechToTextService().transcribe_audio(filename='synthetic.mp3', content_type=audio.media_type, data=audio.audio)
        reference, actual = normalize(sentence), normalize(transcript)
        print(json.dumps({'synthetic_speech': True, 'tts_ms': synthesis_ms, 'stt_ms': round((perf_counter() - started) * 1000), 'cer': round(distance(reference, actual) / max(1, len(reference)), 3), 'wer': round(distance(reference.split(), actual.split()) / len(reference.split()), 3)}), flush=True)
    with SessionLocal() as db:
        doctor = db.query(User).filter_by(role=UserRole.DOCTOR, is_active=True).first()
        link = (db.query(DoctorPatientLink).join(PatientReportedVisitReport, PatientReportedVisitReport.patient_id == DoctorPatientLink.patient_id)
                .filter(DoctorPatientLink.doctor_id == doctor.id, DoctorPatientLink.is_active.is_(True)).first())
        service = DoctorAgentService()
        for label, payload in [('latest_patient', DoctorAssistantIn(question='مين آخر مريض جالي؟')),
                               ('selected_patient_symptoms', DoctorAssistantIn(question='كان بيعاني من إيه؟', patient_id=link.patient_id if link else None))]:
            if case not in ('all', label):
                continue
            try:
                result = await service.handle_doctor_agent_request(db, doctor.id, payload)
                print(json.dumps({'case': label, 'ok': True, 'abstained': result.abstained, 'sources': len(result.sources), 'choices': len(result.patient_choices), 'metrics': service.metrics}), flush=True)
            except Exception as exc:
                print(json.dumps({'case': label, 'ok': False, 'category': type(exc).__name__, 'metrics': service.metrics}), flush=True)
                return 1
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Permit exactly two bounded real agent requests')
    parser.add_argument('--synthetic-speech', action='store_true', help='Also permit one synthetic ElevenLabs and one Whisper request')
    parser.add_argument('--case', choices=['all', 'latest_patient', 'selected_patient_symptoms'], default='all')
    args = parser.parse_args()
    if not args.live:
        parser.error('--live is required; this script consumes provider usage')
    try:
        raise SystemExit(asyncio.run(run(args.synthetic_speech, args.case)))
    except Exception as exc:
        print('BENCHMARK_BLOCKED category=' + type(exc).__name__)
        raise SystemExit(1) from None
