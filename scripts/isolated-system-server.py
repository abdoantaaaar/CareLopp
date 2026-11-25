"""Test-only entry point: fresh marked workspace, real API/worker, fake providers."""
import ipaddress
import json
import os
from pathlib import Path
import socket
import sys
from datetime import timedelta
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
run_dir = Path(os.environ['CARELOOP_E2E_RUN_DIR']).resolve()
expected_parent = (root / '.expo' / 'orb-visual-test').resolve()
assert expected_parent.is_relative_to(root.resolve())
assert run_dir.parent == expected_parent and run_dir.name.startswith('system-')
marker = json.loads((run_dir / 'disposable.json').read_text())
assert marker['run_token'] == os.environ['CARELOOP_E2E_RUN_TOKEN']
assert marker['workspace'] == str(run_dir)
database = run_dir / 'system.sqlite'
assert not database.exists(), 'Refuse to reuse any database'
os.chdir(run_dir)
assert not Path('.env').exists(), 'Test workspace must not contain application settings'
os.environ.update({
    'DATABASE_URL': 'sqlite:///' + database.as_posix(), 'DIRECT_DATABASE_URL': 'sqlite:///' + database.as_posix(),
    'JWT_SECRET_KEY': marker['run_token'], 'CARELOOP_ENVIRONMENT': 'test', 'AUTO_CREATE_TABLES': 'false',
    'GROQ_API_KEY': '', 'OPENROUTER_API_KEY': '', 'ELEVENLABS_API_KEY': '', 'ELEVENLABS_VOICE_ID': '',
    'RAG_ENABLED': 'true', 'RAG_ANSWER_ENABLED': 'true', 'RAG_ALLOW_AUTHORIZED_DEVELOPMENT_DATA': 'false',
    'ALLOWED_ORIGINS': '["http://127.0.0.1:8084"]', 'ALLOWED_ORIGIN_REGEX': r'^http://127\.0\.0\.1:8084$',
    'UPLOAD_DIR': str(run_dir / 'uploads'),
})
connect = socket.socket.connect
def local_only(sock, address):
    if sock.family in (socket.AF_INET, socket.AF_INET6):
        try: allowed = ipaddress.ip_address(address[0]).is_loopback
        except ValueError: allowed = address[0] == 'localhost'
        if not allowed: raise RuntimeError('External provider/network blocked by isolated E2E')
    return connect(sock, address)
socket.socket.connect = local_only
sys.path.insert(0, str(root / 'backend'))

from fastapi import Header, HTTPException
from app.main import app
from app.db.base import Base
from app.db.session import engine, SessionLocal
from app.models import PatientRecord, PatientReportedVisitReport, PatientReportEmbedding, PatientReportIndexingJob, Prescription
from app.services import patient_report_indexing_service, rag_indexing_service
from app.cli import dev_server
from tests.system_runtime import SystemRuntime, seed_staff, audio_fixture, INITIAL, FOLLOWUP
from tests.test_system_e2e import png_fixture
import io
import wave

# Only this verified fresh SQLite file can be written. Neon URLs are never read.
assert engine.url.drivername == 'sqlite' and Path(engine.url.database).resolve() == database
Base.metadata.create_all(engine)
seed_staff()
runtime = SystemRuntime()
with wave.open(io.BytesIO(audio_fixture(1.5)), 'rb') as source:
    frames = source.readframes(source.getnframes()) + b'\0' * (16000 * 2 * 5)
with wave.open(str(run_dir / 'microphone.wav'), 'wb') as target:
    target.setnchannels(1); target.setsampwidth(2); target.setframerate(16000); target.writeframes(frames)
(run_dir / 'prescription.png').write_bytes(png_fixture())
(run_dir / 'transcripts.json').write_text(json.dumps({'initial': INITIAL, 'followup': FOLLOWUP}, ensure_ascii=False), encoding='utf-8')

def authorize_control(token):
    if token != marker['run_token']: raise HTTPException(403, 'Test control denied')

@app.post('/__e2e__/advance')
def advance_clock(payload: dict, x_e2e_control: str = Header(default='')):
    authorize_control(x_e2e_control)
    runtime.clock_offset += timedelta(minutes=int(payload.get('minutes', 2)))
    runtime.patient_speech.utterances = list(FOLLOWUP)
    return {'advanced': True}

@app.get('/__e2e__/snapshot')
def snapshot(x_e2e_control: str = Header(default='')):
    authorize_control(x_e2e_control)
    with SessionLocal() as db:
        return {
            'database': 'fresh_disposable_sqlite', 'external_providers': 'mocked',
            'patients': db.query(PatientRecord).count(), 'reports': db.query(PatientReportedVisitReport).count(),
            'prescriptions': db.query(Prescription).count(), 'embeddings': db.query(PatientReportEmbedding).count(),
            'job_statuses': [j.status for j in db.query(PatientReportIndexingJob)],
            'vector_dimensions': [len(e.embedding) for e in db.query(PatientReportEmbedding)],
            'tools_executed': runtime.tools, 'model_calls': runtime.model_calls,
            'stt_fixture_calls': len(runtime.patient_speech.calls), 'doctor_stt_fixture_calls': len(runtime.doctor_speech.calls),
            'tts_fixture_calls': runtime.tts.calls,
        }

sys.argv = ['isolated-system-server', '--host', '127.0.0.1', '--port', '8821', '--poll-seconds', '0.25', '--no-retry-failed']
with runtime.installed(), patch.object(patient_report_indexing_service, 'OpenRouterEmbeddingService', lambda *_: runtime.embeddings), patch.object(rag_indexing_service, 'OpenRouterEmbeddingService', lambda *_: runtime.embeddings):
    try: dev_server.main()
    finally: engine.dispose()
