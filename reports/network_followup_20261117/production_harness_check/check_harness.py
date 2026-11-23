"""Synthetic subprocess bookkeeping checks; no production/model execution."""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scripts.network_process_capture_20261117 import capture_subprocesses

out = Path(__file__).resolve().parent
with capture_subprocesses(out, 'wrapper_check') as captured:
    ok = subprocess.run([sys.executable, '-B', '-c', "import sys; print('STDOUT_PROBE'); print('STDERR_PROBE',file=sys.stderr)"], capture_output=True, text=True)
    assert ok.returncode == 0 and ok.stdout.strip() == 'STDOUT_PROBE' and ok.stderr.strip() == 'STDERR_PROBE'
    bad = subprocess.run([sys.executable, '-B', '-c', 'raise SystemExit(7)'], capture_output=True, text=True)
    assert bad.returncode == 7
    try:
        subprocess.run([sys.executable, '-B', '-c', "import time; print('PARTIAL_BEFORE_TIMEOUT',flush=True); time.sleep(20)"], capture_output=True, text=True, timeout=1)
        raise AssertionError('Expected timeout')
    except subprocess.TimeoutExpired as error:
        assert 'PARTIAL_BEFORE_TIMEOUT' in (error.stdout.decode() if isinstance(error.stdout, bytes) else error.stdout)
rows = [json.loads(p.read_text()) for p in captured.rglob('result.json')]
assert sorted(r.get('returncode') for r in rows if r['status'] == 'finished') == [0, 7]
assert sum(r.get('exception') == 'TimeoutExpired' and r['partial_output'] is True for r in rows) == 1
(out / 'verification.json').write_text(json.dumps(dict(status='passed', scope='small synthetic subprocess harness only', stdout_stderr_preserved=True, nonzero_returncode_preserved=True, timeout_exception_and_partial_output_preserved=True, model_or_production_executed=False), indent=2) + '\n')
print('PASS: command/result preservation, nonzero returncode, TimeoutExpired and partial stdout')
