#!/usr/bin/env python
"""Run all project verification scripts."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / 'venv' / 'Scripts' / 'python.exe'
if not PYTHON.exists():
    PYTHON = Path(sys.executable)

SCRIPTS = [
    'scripts/audit_app.py',
    'scripts/audit_admin.py',
    'scripts/audit_progress_sessions.py',
]

failed = []
for script in SCRIPTS:
    print(f'\n>>> Running {script}')
    result = subprocess.run([str(PYTHON), str(ROOT / script)], cwd=ROOT)
    if result.returncode != 0:
        failed.append(script)

print('\n=== VERIFY PROJECT ===')
if failed:
    print('FAILED:', ', '.join(failed))
    sys.exit(1)
print('All verification scripts passed.')
sys.exit(0)
