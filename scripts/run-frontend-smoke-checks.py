"""Execute repository's offline Node checks; persist exact command outcomes."""
import json
from pathlib import Path
import shutil
import subprocess

root = Path(__file__).resolve().parents[1]
results = []
commands = [[shutil.which('node'), str(path.relative_to(root))]
            for path in sorted((root / 'scripts').glob('check-*.mjs'))]
commands.append([shutil.which('node'), '--test', 'scripts/metro-cache-store.test.cjs'])
for command in commands:
    name = ' '.join(command[1:])
    try:
        result = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
        results.append({'command': name, 'status': 'PASS' if result.returncode == 0 else 'FAIL',
                        'exit_code': result.returncode, 'output': (result.stdout + result.stderr)[-3000:]})
    except subprocess.TimeoutExpired:
        results.append({'command': name, 'status': 'FAIL', 'error': '90-second test timeout'})
    print(name + '=' + results[-1]['status'], flush=True)
destination = root / 'docs/testing/artifacts/frontend-smoke.json'
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
raise SystemExit(any(item['status'] == 'FAIL' for item in results))
