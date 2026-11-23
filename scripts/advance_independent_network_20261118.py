"""Advance the already launched C2 189 run through recovery, AB and evaluation."""

import argparse
from pathlib import Path
import os
import shlex
import subprocess
import sys
from time import monotonic, sleep
import traceback

from run_network_production_20261117 import ROOT, OUT, now, read, save, sha

PRIMARY = OUT / 'panel_189_class2_r1'
RECOVERED = OUT / 'panel_189_class2_r2'
REPORT = ROOT / 'reports/network_followup_20261118'
STATE = REPORT / 'execution.json'
RECOVERY = 'scripts/resume_network_c2_189_20261118.py'
PYTHON = ROOT / '.venv-linux/bin/python'
WORKER = Path(__file__).resolve()


def run_stage(state, name, args, *, as_root=False):
    command = 'source scripts/linux_env.sh && export PYTHONPATH='
    command += shlex.quote(str(ROOT / '.cache/rdkit-official-linux-2026033') + ':' + str(ROOT))
    command += ' && exec ' + shlex.join([str(PYTHON), '-u', *map(str, args)])
    argv = (['bash', '-lc', command] if as_root
            else ['runuser', '-u', 'storm', '--', 'bash', '-lc', command])
    path = REPORT / f'{name}.log'
    state.update(stage=name, updated_at_utc=now(), command=argv, stage_log=path.name)
    save(STATE, state)
    with path.open('x', encoding='utf-8') as log:
        completed = subprocess.run(argv, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
    if completed.returncode:
        raise RuntimeError(f'{name} stopped with return code {completed.returncode}; see {path.name}')


def await_shared_head(run, state, name):
    state.update(stage=name, updated_at_utc=now(), current_run=str(run.relative_to(ROOT)),
                 supervisor=str((run / 'supervisor_result.json').relative_to(ROOT)))
    save(STATE, state)
    deadline = monotonic() + 14580
    while monotonic() < deadline:
        path = run / 'supervisor_result.json'
        if path.is_file():
            status = read(path)['status']
            if status not in ('running', 'supervisor_started'):
                return status
        sleep(10)
    raise TimeoutError('No terminal shared-head supervisor receipt was written')


def worker():
    state = dict(status='running', started_at_utc=now(), code_sha256=sha(WORKER))
    save(STATE, state)
    try:
        run = PRIMARY
        result = await_shared_head(run, state, 'waiting_for_shared_head')
        if result == 'resource_guard_abort':
            run_stage(state, 'standalone_glacier', [RECOVERY, '--standalone-gl'])
            run_stage(state, 'prepare_recovered_head', [RECOVERY, '--prepare'])
            run_stage(state, 'launch_recovered_head', [RECOVERY, '--launch'], as_root=True)
            run = RECOVERED
            result = await_shared_head(run, state, 'waiting_for_recovered_head')
        if result != 'completed' or read(run / 'verification.json')['status'] != 'completed_shared_head':
            raise RuntimeError(f'{run.name} ended with {result}')
        run_stage(state, 'run_ab_once', ['scripts/run_independent_network_ab_20261118.py', '--run-root', run])
        evaluation = REPORT / 'evaluation'
        run_stage(state, 'score_abc_and_placebos', ['scripts/evaluate_independent_network_20261118.py',
                                                   '--run-root', run, '--out', evaluation])
        if read(evaluation / 'result.json')['status'] != 'completed_independent_c2_evaluation':
            raise RuntimeError('No completed evaluation receipt')
        state.update(status='evaluation_complete', stage='done', updated_at_utc=now(),
                     result_sha256=sha(evaluation / 'result.json'), current_run=str(run.relative_to(ROOT)))
        save(STATE, state)
    except BaseException as error:
        state.update(status='failed_preserved', exception=type(error).__name__, error=str(error),
                     traceback=traceback.format_exc(), updated_at_utc=now())
        save(STATE, state)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RuntimeError('Existing local supervisor privilege is required for potential run-view recovery')
    if args.worker:
        return worker()
    with (REPORT / 'continuation_launch.log').open('x', encoding='utf-8') as log:
        process = subprocess.Popen([sys.executable, str(WORKER), '--worker'], cwd=ROOT,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
    print(f'Continuation worker PID {process.pid}', flush=True)


if __name__ == '__main__':
    main()
