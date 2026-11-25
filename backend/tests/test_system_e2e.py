"""Application integration on disposable SQLite; external provider boundaries mocked.

This suite does not establish PostgreSQL/pgvector or real model accuracy.
Run through scripts/run-isolated-backend-tests.py, never from the live backend cwd.
"""
from __future__ import annotations

import asyncio
import json
import struct
import zlib
from pathlib import Path
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.models import Notification, PatientFollowUpOpportunity, PatientReportEmbedding, PatientReportIndexingJob, PatientReportedVisitReport
from app.services.patient_report_indexing_service import process_next_patient_report_job, enqueue_patient_report_indexing
from app.services.rag_service import RagRetrievalService
from app.services.patient_report_document_service import build_patient_report_document
from tests.system_runtime import FOLLOWUP, INITIAL, PASSWORD, SALMA_STORY, SystemRuntime, audio_fixture, seed_staff


def png_fixture():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b'\x00\xff\xff\xff')) + chunk(b'IEND', b'')


def evidence(name, payload):
    destination = Path(__file__).resolve().parents[2] / 'docs/testing/artifacts' / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2), encoding='utf-8')


def checked(response, status=200):
    assert response.status_code == status, f"Unexpected HTTP {response.status_code} at {response.request.url.path}"
    return response.json()


def login(client, email):
    return {'Authorization': 'Bearer ' + checked(client.post('/api/v1/auth/login', json={'identifier': email, 'password': PASSWORD}))['access_token']}


def enroll(client, doctor_id, name, email, phone):
    reception = login(client, 'reception@example.com')
    patient = checked(client.post('/api/v1/reception/patients', headers=reception,
                                 json={'full_name': name, 'age': 30, 'phone': phone, 'doctor_id': doctor_id}), 201)
    patient_id = patient['id']
    visit = checked(client.post('/api/v1/workflow/visits', headers=reception, json={
        'patient_id': patient_id, 'doctor_id': doctor_id, 'chief_complaint': 'ألم في البطن' if 'Karim' in name else 'صداع ودوخة',
    }), 201)
    prescription = checked(client.post('/api/v1/reception/prescriptions', headers=reception,
        data={'patient_id': patient_id, 'doctor_id': doctor_id, 'visit_id': visit['id']},
        files={'front_image': ('synthetic.png', png_fixture(), 'image/png')}), 201)
    token = prescription['activation']['token']
    checked(client.post('/api/v1/auth/activation/validate', json={'token': token}))
    checked(client.post('/api/v1/auth/activate-qr', json={'token': token, 'email': email, 'password': PASSWORD}), 201)
    return {'patient_id': patient_id, 'visit_id': visit['id'], 'headers': login(client, email), 'prescription': prescription}


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    settings = get_settings()
    for name, value in {'upload_dir': str(tmp_path), 'rag_enabled': True, 'rag_answer_enabled': True,
                        'groq_api_key': 'injected-fixture-only', 'careloop_environment': 'test'}.items():
        monkeypatch.setattr(settings, name, value)
    doctor_id, _ = seed_staff()
    with SystemRuntime().installed() as current:
        with TestClient(app) as client:
            yield current, client, doctor_id


def receive_audio_turn(ws):
    types = []
    binary = bytearray()
    answer = None
    while True:
        event = ws.receive()
        assert event['type'] != 'websocket.close', 'Unexpected voice socket close'
        if event.get('bytes') is not None:
            binary.extend(event['bytes']); continue
        data = json.loads(event['text'])
        types.append(data['type'])
        assert data['type'] != 'recoverable_error', f"Voice error code={data.get('code')}"
        if data['type'] == 'assistant_response': answer = data
        if data['type'] == 'assistant_audio_end':
            assert binary[:4] == b'RIFF'
            return answer, types


def send_audio(ws, turn_id):
    ws.send_json({'type': 'turn_start', 'turn_id': turn_id, 'filename': 'fixture.wav', 'content_type': 'audio/wav', 'consent_confirmed': True})
    assert ws.receive_json()['type'] == 'turn_accepted'
    # Two real binary chunks exercise sequence and assembly, not only helpers.
    data = audio_fixture()
    chunks = [data[:60], data[60:]]
    for sequence, chunk in enumerate(chunks):
        ws.send_json({'type': 'audio_chunk', 'turn_id': turn_id, 'sequence': sequence})
        ws.send_bytes(chunk)
    ws.send_json({'type': 'turn_end', 'turn_id': turn_id, 'last_sequence': 1})
    return receive_audio_turn(ws)


def patient_voice(client, identity, session, count):
    ticket = checked(client.post('/api/v1/patient/onboarding/voice-ticket', headers=identity['headers'], json={'session_id': session['session_id']}))['ticket']
    with client.websocket_connect('/api/v1/patient/onboarding/voice') as ws:
        ws.send_json({'type': 'authenticate', 'ticket': ticket})
        assert ws.receive_json()['type'] == 'session_ready'
        ws.send_json({'type': 'call_start'}); receive_audio_turn(ws)
        for index in range(count):
            answer, types = send_audio(ws, f'system-turn-{session["session_id"]}-{index}')
            assert types[:3] == ['transcribing', 'transcription_complete', 'processing']
        assert answer['ready_for_review'] is True
        assert ws.receive_json()['type'] == 'ready_for_review'
        ws.send_json({'type': 'call_end'})
        assert ws.receive_json()['type'] == 'call_ended'


def confirm(client, identity, session):
    current = checked(client.get('/api/v1/patient/onboarding/session', params={'session_id': session['session_id']}, headers=identity['headers']))
    payload = {'session_id': current['session_id'], 'expected_updated_at': current['updated_at'], 'final_story': current['draft_story']}
    result = checked(client.post('/api/v1/patient/onboarding/confirm', headers=identity['headers'], json=payload))
    assert checked(client.post('/api/v1/patient/onboarding/confirm', headers=identity['headers'], json=payload))['already_completed']
    return result


def test_system_voice_to_reports_agent_followup_worker_cycle(runtime):
    state, client, doctor_id = runtime
    karim = enroll(client, doctor_id, 'كريم Karim Test', 'karim@example.com', '01000000101')
    salma = enroll(client, doctor_id, 'سلمى Salma Test', 'salma@example.com', '01000000102')
    doctor = login(client, 'doctor@example.com')
    assert len(checked(client.get('/api/v1/patient/prescriptions', headers=karim['headers']))) == 1
    session = checked(client.post('/api/v1/patient/onboarding/start', headers=karim['headers'], json={}), 201)
    patient_voice(client, karim, session, len(INITIAL))
    initial = confirm(client, karim, session)
    salma_session = checked(client.post('/api/v1/patient/onboarding/start', headers=salma['headers'], json={}), 201)
    assert checked(client.post('/api/v1/patient/onboarding/message', headers=salma['headers'], json={
        'session_id': salma_session['session_id'], 'client_request_id': 'salma-initial-story', 'message': SALMA_STORY,
    }))['ready_for_review']
    salma_report = confirm(client, salma, salma_session)
    with SessionLocal() as db:
        before = json.dumps(db.get(PatientReportedVisitReport, UUID(initial['report_id'])).report_json, sort_keys=True)
        opportunity_count = db.query(PatientFollowUpOpportunity).count()
        notice_count = db.query(Notification).count()
        assert db.query(PatientReportIndexingJob).count() == 2
    proposed = checked(client.post('/api/v1/doctor/assistant/answer', headers=doctor,
        json={'question': 'اعملي متابعة بعد دقيقة', 'patient_id': karim['patient_id']}))['proposed_followup']
    assert proposed and proposed['source_report_id'] == initial['report_id']
    with SessionLocal() as db:
        assert db.query(PatientFollowUpOpportunity).count() == opportunity_count
        assert db.query(Notification).count() == notice_count
    scheduled = checked(client.post('/api/v1/doctor/assistant/followups', headers=doctor,
        json={'source_report_id': initial['report_id'], 'delay_minutes': 1}), 201)
    checked(client.post('/api/v1/doctor/assistant/followups', headers=doctor,
        json={'source_report_id': initial['report_id'], 'delay_minutes': 1}), 201)
    opportunities = checked(client.get('/api/v1/patient/followups', headers=karim['headers']))
    pending = next(item for item in opportunities if item['id'] == scheduled['opportunity_id'])
    assert not pending['available']
    # Inject only the application clock; timestamps and original records are untouched.
    state.clock_offset = timedelta(minutes=2)
    opportunities = checked(client.get('/api/v1/patient/followups', headers=karim['headers']))
    assert next(item for item in opportunities if item['id'] == pending['id'])['available']
    follow = checked(client.post(f'/api/v1/patient/followups/{pending["id"]}/start', headers=karim['headers']))['session']
    assert follow['conversation_type'] == 'followup'
    patient_voice(client, karim, follow, len(FOLLOWUP))
    second = confirm(client, karim, follow)
    assert second['report_type'] == 'followup' and second['report_id'] != initial['report_id']
    with SessionLocal() as db:
        reports = db.query(PatientReportedVisitReport).filter_by(patient_id=UUID(karim['patient_id'])).all()
        assert len(reports) == 2
        assert {str(r.patient_id) for r in reports} == {karim['patient_id']}
        assert json.dumps(db.get(PatientReportedVisitReport, UUID(initial['report_id'])).report_json, sort_keys=True) == before
        assert db.query(Notification).filter_by(type='follow_up_scheduled').count() == 1
        assert all(r.source == 'patient_reported' and r.clinical_verification == 'unverified' for r in reports)
    assert len(checked(client.get('/api/v1/patient/timeline', headers=karim['headers']))) == 2
    assert len(checked(client.get('/api/v1/patient/reports', headers=salma['headers']))) == 1
    # Domain tools selected by scripted model, executed by the actual agent.
    scenarios = [
        ('مين المرضى اللي عندي؟', None), ('اعرض زيارات كريم', karim['patient_id']),
        ('كريم كان بيشتكي من إيه؟', karim['patient_id']),
        ('ابحث مين اشتكى من وجع بطن بعد الأكل', None),
        ('اعرض المتابعات المؤكدة', karim['patient_id']), ('قارن حالة كريم', karim['patient_id']),
        ('اعرض مستندات كريم', karim['patient_id']), ('اعرض المرضى وبعدين قارن حالة كريم', None),
    ]
    for question, patient_id in scenarios:
        answer = checked(client.post('/api/v1/doctor/assistant/answer', headers=doctor, json={'question': question, 'patient_id': patient_id}))
        assert not answer['abstained'], f'Unexpected abstention for scenario {scenarios.index((question, patient_id))}'
        assert all(str(s['visit_id']) != salma['visit_id'] for s in answer['sources']), f'Unexpected second-patient source in scenario {scenarios.index((question, patient_id))}'
        if 'قارن' in question: assert '6/10' in answer['answer'] and '3/10' in answer['answer']
    assert set(state.tools) >= {'list_doctor_patients', 'get_doctor_visits', 'get_patient_reports', 'search_patient_reports', 'get_patient_followups', 'compare_patient_progress', 'get_patient_documents', 'propose_patient_followup'}
    # Same real agent over Doctor Voice, including an attachment and another turn.
    issued = checked(client.post('/api/v1/doctor/assistant/voice-ticket', headers=doctor, params={'patient_id': karim['patient_id']}))
    with client.websocket_connect('/api/v1/doctor/assistant/voice') as ws:
        ws.send_json({'type': 'authenticate', 'ticket': issued['ticket']})
        assert ws.receive_json()['type'] == 'session_ready'
        ws.send_json({'type': 'call_start'}); receive_audio_turn(ws)
        for index in range(3):
            answer, _ = send_audio(ws, f'doctor-turn-{index}')
            assert answer['patient_id'] == karim['patient_id']
            if index == 1: assert answer['attachments'] and answer['ui_actions'][0]['type'] == 'open_document'
            if index == 2: assert '3/10' in answer['assistant_message']
        ws.send_json({'type': 'call_end'}); assert ws.receive_json()['type'] == 'call_ended'
    assert len(state.patient_speech.calls) == len(INITIAL) + len(FOLLOWUP)
    assert all(call['content_type'] == 'audio/wav' and call['bytes'] > 44 for call in state.patient_speech.calls)
    assert any(c['conversation_type'] == 'followup' and c['prior_confirmed_story'] for c in state.story_provider.contexts)


def typed_initial(client, identity, messages):
    session = checked(client.post('/api/v1/patient/onboarding/start', headers=identity['headers'], json={}), 201)
    for index, message in enumerate(messages):
        result = checked(client.post('/api/v1/patient/onboarding/message', headers=identity['headers'], json={
            'session_id': session['session_id'], 'message': message, 'client_request_id': f'typed-turn-{index}',
        }))
    assert result['ready_for_review']
    return confirm(client, identity, session)


def test_system_automatic_indexing_preserves_unchanged_report_job(runtime):
    """Automatic pre-commit enqueue must survive SQLite's loss of tzinfo."""
    state, client, doctor_id = runtime
    karim = enroll(client, doctor_id, 'كريم Karim Test', 'karim@example.com', '01000000101')
    report = typed_initial(client, karim, INITIAL)
    assert asyncio.run(process_next_patient_report_job(state.embeddings))
    with SessionLocal() as db:
        job = db.query(PatientReportIndexingJob).filter_by(report_id=UUID(report['report_id'])).one()
        current_document = build_patient_report_document(db, job.report_id)
        vectors = db.query(PatientReportEmbedding).filter_by(report_id=job.report_id).all()
        evidence('app01/automatic-indexing.json', {
            'database': 'disposable_sqlite', 'report_id': str(job.report_id), 'status': job.status,
            'source_version_changed': job.source_version != current_document.source_version,
            'document_hash_changed_after_commit': job.content_sha256 != current_document.content_sha256,
            'reloaded_report_timestamp_has_timezone': db.get(PatientReportedVisitReport, job.report_id).confirmed_at.tzinfo is not None,
            'vector_count': len(vectors), 'vector_dimensions': [len(v.embedding) for v in vectors],
            'external_embedding_provider': 'fixture',
        })
        assert job.status == 'ready', f'Unchanged confirmed report indexing status={job.status}; reason={job.error_message}'
        assert job.source_version == current_document.source_version
        assert job.content_sha256 == current_document.content_sha256
        assert len(vectors) == 1 and len(vectors[0].embedding) == 2048
        assert str(vectors[0].patient_id) == karim['patient_id']
        assert str(vectors[0].visit_id) == karim['visit_id']
        assert vectors[0].content == current_document.content
        payload = json.loads(vectors[0].content)
        original = db.get(PatientReportedVisitReport, job.report_id)
        assert payload['story'] == original.report_json
        assert payload['source'] == original.source == 'patient_reported'
        assert payload['clinical_verification'] == original.clinical_verification == 'unverified'


def test_system_committed_reports_index_and_retrieve_sqlite_fixture_vectors(runtime):
    """Explicit enqueue-after-commit test, NOT proof of automatic confirmation indexing or pgvector."""
    state, client, doctor_id = runtime
    karim = enroll(client, doctor_id, 'كريم Karim Test', 'karim@example.com', '01000000101')
    salma = enroll(client, doctor_id, 'سلمى Salma Test', 'salma@example.com', '01000000102')
    first = typed_initial(client, karim, INITIAL)
    other = typed_initial(client, salma, [SALMA_STORY])
    # Process automatic jobs before checking that explicit enqueue is idempotent.
    while asyncio.run(process_next_patient_report_job(state.embeddings)): pass
    with SessionLocal() as db:
        for item in db.query(PatientReportedVisitReport): enqueue_patient_report_indexing(db, item)
        db.commit()
    while asyncio.run(process_next_patient_report_job(state.embeddings)): pass
    with SessionLocal() as db:
        vectors = db.query(PatientReportEmbedding).all()
        assert len(vectors) == 2 and all(len(e.embedding) == 2048 for e in vectors)
        result = asyncio.run(RagRetrievalService(embedding_provider=state.embeddings).search_patient_history(db, UUID(karim['patient_id']), 'ألم البطن', 4))
        assert [str(r['report_id']) for r in result] == [first['report_id']]
        assert result[0]['similarity'] == 1.0 and result[0]['clinical_verification'] == 'unverified'
        result = asyncio.run(RagRetrievalService(embedding_provider=state.embeddings).search_patient_history(db, UUID(salma['patient_id']), 'ألم البطن', 4))
        assert [str(r['report_id']) for r in result] == [other['report_id']]
        assert result[0]['similarity'] == 0.0
        evidence('app01/rag-sqlite-evidence.json', {
            'database': 'disposable_sqlite', 'retrieval_mode': 'python_cosine_fallback_not_pgvector',
            'candidate_vectors': len(vectors), 'vector_dimensions': [len(e.embedding) for e in vectors],
            'query_matches': [{'report_id': first['report_id'], 'similarity': 1.0}, {'report_id': other['report_id'], 'similarity': 0.0}],
            'patient_isolation': True, 'automatic_enqueue_verified': False, 'external_embedding_provider': 'fixture',
        })
