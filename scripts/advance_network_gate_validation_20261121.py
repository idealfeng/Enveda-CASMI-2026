"""Run the frozen new panel locally through the shared head and evaluation."""

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from time import monotonic, sleep
import traceback

from resume_network_gate_validation_20261121 import COLD, PANEL, RESUMED, ROOT
from run_network_production_20261117 import now, read, save, sha

REPORT = ROOT / 'reports/network_gate_validation_20261121'
STATE = REPORT / 'execution.json'
RECOVERY = 'scripts/resume_network_gate_validation_20261121.py'
PYTHON = ROOT / '.venv-linux/bin/python'
SCRIPT = Path(__file__).resolve()


def step(state, name, args, as_root=False):
    env_path = ROOT / '.cache/rdkit-official-linux-2026033'
    command = 'source scripts/linux_env.sh && export PYTHONPATH='
    command += shlex.quote(f'{env_path}:{ROOT}')
    command += ' && exec ' + shlex.join([str(PYTHON), '-u', *map(str, args)])
    argv = (['bash', '-lc', command] if as_root
            else ['runuser', '-u', 'storm', '--', 'bash', '-lc', command])
    log_path = REPORT / (name + '.log')
    state.update(stage=name, updated_at_utc=now(), command=argv, stage_log=log_path.name)
    save(STATE, state)
    with log_path.open('x', encoding='utf-8') as log:
        status = subprocess.run(argv, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
    if status.returncode:
        raise RuntimeError(f'{name} stopped with exit {status.returncode}')


def await_head(run, state):
    receipt = run / 'supervisor_result.json'
    state.update(stage='waiting_for_shared_head', updated_at_utc=now(), current_run=str(run.relative_to(ROOT)),
                 supervisor=str(receipt.relative_to(ROOT)))
    save(STATE, state)
    limit = monotonic() + 14580
    while monotonic() < limit:
        if receipt.is_file():
            status = read(receipt)['status']
            if status not in ('running', 'supervisor_started'):
                return status
        sleep(10)
    raise TimeoutError('No terminal shared-head supervisor receipt was written')


def worker():
    state = dict(status='running', started_at_utc=now(), code_sha256=sha(SCRIPT), panel_sha256=sha(PANEL))
    save(STATE, state)
    try:
        step(state, 'prepare_cold_run', ['scripts/run_network_production_20261117.py',
             '--prepare', '--arm', 'class2', '--pool-mmap', '--shared-head-stop', '--ice-batch-limit', '12',
             '--panel-manifest', PANEL, '--run-root', COLD])
        step(state, 'launch_cold_run', ['scripts/mount_network_production_20261117.py', '--run-root', COLD,
             '--timeout-seconds', '14400', '--sample-seconds', '5'], as_root=True)
        run = COLD
        result = await_head(run, state)
        if result == 'resource_guard_abort':
            step(state, 'standalone_glacier', [RECOVERY, '--standalone-gl'])
            step(state, 'prepare_recovery', [RECOVERY, '--prepare'])
            step(state, 'launch_recovery', [RECOVERY, '--launch'], as_root=True)
            run = RESUMED
            result = await_head(run, state)
        if result != 'completed' or read(run / 'verification.json')['status'] != 'completed_shared_head':
            raise RuntimeError(f'{run.name} ended with {result}')
        state.update(status='shared_head_complete', stage='ready_for_tail', updated_at_utc=now(),
                     shared_head_verification_sha256=sha(run / 'verification.json'))
        save(STATE, state)
    except BaseException as error:
        state.update(status='failed_preserved', error=str(error), exception=type(error).__name__,
                     traceback=traceback.format_exc(), updated_at_utc=now())
        save(STATE, state)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true')
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0:
        raise RuntimeError('Run via the existing local WSL root supervisor')
    if args.worker:
        return worker()
    if not PANEL.is_file():
        raise FileNotFoundError(PANEL)
    with (REPORT / 'continuation_launch.log').open('x', encoding='utf-8') as log:
        child = subprocess.Popen([sys.executable, str(SCRIPT), '--worker'], cwd=ROOT, stdout=log,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    print(json.dumps(dict(continuation_pid=child.pid, manifest_sha256=sha(PANEL))), flush=True)


if __name__ == '__main__':
    main()
