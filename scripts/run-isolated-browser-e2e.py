"""Own and clean up only disposable E2E processes/files; never use backend/.env."""
from __future__ import annotations
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / 'docs' / 'testing' / 'artifacts'

def available(port):
    with socket.socket() as probe: probe.bind(('127.0.0.1', port))

def wait_http(url, process, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None: raise RuntimeError('Isolated service exited; inspect sanitized service artifact')
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200: return
        except Exception: time.sleep(0.3)
    raise RuntimeError('Isolated service did not become ready')

def stop(process):
    if process and process.poll() is None:
        if os.name == 'nt': subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else: process.terminate()
        process.wait(timeout=20)

def main():
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for port in (8821, 8084): available(port)
    cache = Path(os.environ['LOCALAPPDATA']) / 'npm-cache' / '_npx'
    candidates = list(cache.glob('*/node_modules/playwright/index.mjs'))
    if not candidates: raise SystemExit('BLOCKED: Playwright runtime is unavailable')
    parent = ROOT / '.expo' / 'orb-visual-test'
    parent.mkdir(parents=True, exist_ok=True)
    assert parent.resolve().is_relative_to(ROOT.resolve()), 'Disposable parent must stay in workspace'
    processes = []
    with tempfile.TemporaryDirectory(prefix='system-', dir=parent) as directory:
        run_dir = Path(directory).resolve()
        assert run_dir.parent == parent.resolve()
        token = uuid.uuid4().hex
        (run_dir / 'disposable.json').write_text(json.dumps({'run_token': token, 'workspace': str(run_dir)}))
        env = {**os.environ, 'CARELOOP_E2E_RUN_DIR': str(run_dir), 'CARELOOP_E2E_RUN_TOKEN': token,
               'PLAYWRIGHT_MODULE_PATH': str(candidates[0]), 'EXPO_PUBLIC_API_URL': 'http://127.0.0.1:8821',
               'EXPO_METRO_CACHE_OUTPUT_DIR': str(run_dir / 'metro-cache'),
               'EXPO_NO_DOTENV': '1', 'BROWSER': 'none', 'CI': '1', 'CONDA_DEFAULT_ENV': 'careloop-ai'}
        with (ARTIFACTS / 'isolated-api.log').open('w', encoding='utf-8') as api_log, (ARTIFACTS / 'isolated-expo.log').open('w', encoding='utf-8') as expo_log:
            try:
                backend = subprocess.Popen([sys.executable, str(ROOT / 'scripts' / 'isolated-system-server.py')], cwd=run_dir, env=env, stdin=subprocess.DEVNULL, stdout=api_log, stderr=subprocess.STDOUT)
                processes.append(backend); wait_http('http://127.0.0.1:8821/health', backend)
                expo = subprocess.Popen([shutil.which('node'), str(ROOT / 'node_modules/expo/bin/cli'), 'start', '--clear', '--localhost', '--port', '8084'], cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=expo_log, stderr=subprocess.STDOUT)
                processes.append(expo); wait_http('http://127.0.0.1:8084/status', expo)
                result = subprocess.run([shutil.which('node'), str(ROOT / 'tests/e2e/careloop.mjs')], cwd=ROOT, env=env)
                return result.returncode
            finally:
                for process in reversed(processes): stop(process)

if __name__ == '__main__': raise SystemExit(main())
