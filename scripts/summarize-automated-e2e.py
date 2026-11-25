"""Summarize final artifacts without counting retries as additional tests."""
import csv
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
directory = root / 'docs/testing/artifacts'
entries = []
for index, case in enumerate(ET.parse(directory / 'backend-final.xml').iter('testcase'), 1):
    status = 'FAIL' if case.find('failure') is not None or case.find('error') is not None else 'SKIPPED' if case.find('skipped') is not None else 'PASS'
    # Conservative L2 for the legacy mixed suite; new real-route/DB cases are L3.
    level = 3 if case.attrib['classname'].endswith('test_system_e2e') else 2
    entries.append({'id': f'PY{index:03}', 'category': 'backend', 'scenario': case.attrib['classname'] + '::' + case.attrib['name'],
                    'level': level, 'status': status, 'evidence': 'backend-final.xml',
                    'notes': 'External providers mocked; fresh SQLite, not PostgreSQL. Legacy tests conservatively classified L2.' if level == 2 else 'Real application routes/services + disposable SQLite; provider boundaries mocked.'})
for item in json.loads((directory / 'frontend-smoke.json').read_text(encoding='utf-8')):
    if item['command'].startswith('--test'):
        names = re.findall(r'^# Subtest: (.+)$', item['output'], re.M)
        for index, name in enumerate(names, 1):
            entries.append({'id': f'NODE{index}', 'category': 'node-unit', 'scenario': name, 'level': 2, 'status': item['status'], 'evidence': 'frontend-smoke.json', 'notes': 'Offline cache-store unit test'})
    else:
        entries.append({'id': 'JS' + str(sum(e['category'] == 'frontend-smoke' for e in entries) + 1), 'category': 'frontend-smoke', 'scenario': item['command'], 'level': 2, 'status': item['status'], 'evidence': 'frontend-smoke.json', 'notes': 'Offline source/geometry/state/mock-transport checks; not a device test'})
browser = json.loads((directory / 'browser-e2e.json').read_text(encoding='utf-8'))
for item in browser['results']:
    entries.append({'id': item['id'], 'category': 'browser', 'scenario': item['scenario'], 'level': 4, 'status': item['status'], 'evidence': 'browser-e2e.json', 'notes': 'Real browser -> real isolated API/SQLite; fake media and provider fixtures'})
for name in ['npx tsc --noEmit', 'npx expo lint']:
    entries.append({'id': 'TS' if 'tsc' in name else 'LINT', 'category': 'frontend-static', 'scenario': name, 'level': 1, 'status': 'PASS', 'evidence': 'Executed commands, exit 0', 'notes': 'Static validation, not runtime acceptance'})
pg = json.loads((directory / 'postgres-environment.json').read_text())
entries.append({'id': 'PG01', 'category': 'postgres', 'scenario': 'Disposable PostgreSQL/pgvector environment, migrations and application vector-query group', 'level': 3, 'status': pg['status'], 'evidence': 'postgres-environment.json', 'notes': pg.get('reason', '')})
for index, provider in enumerate(['Whisper STT', 'GPT-OSS tool selection/extraction', 'ElevenLabs TTS', 'Nemotron embeddings'], 1):
    entries.append({'id': f'LIVE{index}', 'category': 'live-provider', 'scenario': provider, 'level': 5, 'status': 'SKIPPED', 'evidence': 'Task explicitly prohibits automatic live-provider calls', 'notes': 'No credit consumed; no model quality claim'})
with (directory / 'test-matrix.csv').open('w', newline='', encoding='utf-8-sig') as output:
    writer = csv.DictWriter(output, fieldnames=['id', 'category', 'scenario', 'level', 'status', 'evidence', 'notes']); writer.writeheader(); writer.writerows(entries)
summary = {'date': '2026-11-18', 'readiness': 'NOT READY', 'counts': {status: sum(e['status'] == status for e in entries) for status in ['PASS', 'FAIL', 'BLOCKED', 'SKIPPED']},
           'executed_entries': sum(e['status'] in {'PASS', 'FAIL'} for e in entries),
           'units': 'Each entry is a pytest case, Node test/check, browser scenario or static command; retries are excluded.',
           'categories': {}, 'browser_snapshot': browser['snapshot']}
for category in dict.fromkeys(e['category'] for e in entries):
    group = [e for e in entries if e['category'] == category]
    summary['categories'][category] = {status: sum(e['status'] == status for e in group) for status in ['PASS', 'FAIL', 'BLOCKED', 'SKIPPED']}
paths = ['backend/app/services/doctor_agent_service.py', 'backend/app/services/onboarding_manager.py', 'backend/app/services/patient_report_document_service.py', 'backend/app/services/patient_report_indexing_service.py', 'backend/app/services/rag_service.py', 'backend/tests/test_system_e2e.py', 'backend/tests/system_runtime.py', 'tests/e2e/careloop.mjs']
summary['source_sha256'] = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in paths}
(directory / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
print(json.dumps({key: summary[key] for key in ['counts', 'executed_entries', 'categories']}, indent=2))
