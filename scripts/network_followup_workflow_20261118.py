"""Sequential local workflow: complete canary, then frozen C1/C2 ABC diagnostics.

One production index at a time. No training, cloud writes, submission or retries.
All commands and progress are retained so the assistant need not busy-poll WSL.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/network_followup_20261117/workflow'
RUNS = ROOT / 'runs/network_followup_20261117'
PYTHON = ROOT / '.venv-linux/bin/python'

def now(): return datetime.now(timezone.utc).isoformat()
def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def save(path, value):
    path = Path(path)
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(value, indent=2, default=str) + '\n', encoding='utf-8')
    temporary.replace(path)

def execute(arguments, label, user='storm'):
    command = 'source ' + shlex.quote(str(ROOT / 'scripts/linux_env.sh'))
    command += ' && exec ' + shlex.join([str(PYTHON), '-u', *map(str, arguments)])
    argv = ['runuser', '-u', user, '--', 'bash', '-lc', command] if user else ['bash', '-lc', command]
    receipt = dict(status='running', command=argv, started_at_utc=now(), new_submission_performed=False)
    save(OUT / (label + '.json'), receipt)
    with (OUT / (label + '.stdout.log')).open('x') as stdout, (OUT / (label + '.stderr.log')).open('x') as stderr:
        result = subprocess.run(argv, cwd=ROOT, stdout=stdout, stderr=stderr)
    receipt.update(status='completed' if result.returncode == 0 else 'failed',
                   returncode=result.returncode, finished_at_utc=now())
    save(OUT / (label + '.json'), receipt)
    if result.returncode:
        raise RuntimeError('Workflow step failed: ' + label)

def await_production(run, state, budget=15000):
    started = time.monotonic()
    while time.monotonic() - started < budget:
        path = run / 'supervisor_result.json'
        if path.is_file():
            result = read(path)
            if result['status'] == 'completed':
                if result.get('returncode') != 0 or not (run / 'verification.json').is_file():
                    raise RuntimeError('Completion lacks real production evidence')
                return result
            if result['status'] not in ('running', 'supervisor_started'):
                raise RuntimeError('Production stopped: ' + result['status'])
            pid = result['supervisor']['pid']
            command_path = Path('/proc') / str(pid) / 'cmdline'
            if not command_path.is_file() or str(run).encode() not in command_path.read_bytes():
                raise RuntimeError('Supervisor disappeared; preserve incomplete run without retry')
        state.update(status='waiting_for_production', active_run=str(run), updated_at_utc=now())
        progress = run / 'progress.json'
        if progress.is_file():
            state['last_complete_outer_cell'] = read(progress).get('last_complete_outer_cell')
        save(OUT / 'status.json', state)
        time.sleep(15)
    raise RuntimeError('Workflow wait limit reached; inspect bounded production supervisor')

def tails_and_observations(run, label, evaluate):
    execute(['scripts/replay_network_tails_20261117.py', '--run-root', run], label + '_ABC')
    execute(['scripts/observe_network_tails_20261118.py', '--run-root', run], label + '_contributions')
    cfg = read(run / 'configuration.json')
    execute(['scripts/network_followup_audit_20261117.py', '--test', cfg['inference_queries_file'],
             '--out', run / 'graph'], label + '_graph')
    if evaluate:
        execute(['scripts/evaluate_network_followup_20261117.py', '--run-root', run,
                 '--graph-root', run / 'graph', '--out', ROOT / 'reports/network_followup_20261117' / (label + '_evaluation')], label + '_evaluation')

def worker(resume=False, recover_ice=False, resume_c2=False):
    state = dict(status='running', started_at_utc=now(), process_id=os.getpid(),
                 no_cloud_or_submission=True, no_training=True, automatic_retry=False)
    save(OUT / 'status.json', state)
    try:
        if resume_c2:
            c1 = RUNS / 'panel_class1_r3'
            if (read(c1 / 'supervisor_result.json')['returncode'] != 0
                    or read(c1 / 'tails/verification.json')['status'] != 'completed_ABC_tail_replay'):
                raise RuntimeError('Completed C1 receipts required')
            state['completed_runs'] = [c1.name]
            source = RUNS / 'panel_class2_r1'
            gl = RUNS / 'panel_class2_gl_r1'
            run = RUNS / 'panel_class2_r2'
            state.update(status='scoring_glacier_independently', active_run=str(gl), updated_at_utc=now())
            save(OUT / 'status.json', state)
            execute(['scripts/recover_network_gl_20261118.py', '--source-run', source, '--out', gl],
                    'panel_class2_glacier')
            state.update(status='preparing', active_run=str(run), updated_at_utc=now())
            save(OUT / 'status.json', state)
            execute(['scripts/run_network_production_20261117.py', '--prepare', '--arm', 'class2',
                     '--pool-mmap', '--shared-head-stop', '--panel-manifest', RUNS / 'panel/manifest.json',
                     '--run-root', run, '--resume-from', source, '--ice-batch-limit', '12',
                     '--c2-gl-checkpoint', gl], 'panel_class2_prepare')
            execute(['scripts/mount_network_production_20261117.py', '--run-root', run,
                     '--timeout-seconds', '14400', '--sample-seconds', '5'], 'panel_class2_launch', user=None)
            await_production(run, state)
            tails_and_observations(run, 'panel_class2', evaluate=True)
            state['completed_runs'].append(run.name)
            state.update(status='completed_local_diagnostics', finished_at_utc=now(),
                         public_gain_claimed=False, formal_submissions_performed=False)
            save(OUT / 'status.json', state)
            return
        canary = RUNS / 'canary_class2_r4'
        if resume:
            if (read(canary / 'supervisor_result.json')['returncode'] != 0
                    or read(canary / 'tails/verification.json')['status'] != 'completed_ABC_tail_replay'):
                raise RuntimeError('Completed r4 canary receipts required')
        else:
            await_production(canary, state)
            tails_and_observations(canary, 'canary_r4', evaluate=False)
        state['completed_runs'] = ['canary_class2_r4']
        for arm in ('class1', 'class2'):
            revision = ('_r3' if recover_ice else '_r2') if resume and arm == 'class1' else '_r1'
            run = RUNS / ('panel_' + arm + revision)
            label = 'panel_' + arm
            state.update(status='preparing', active_run=str(run), updated_at_utc=now())
            save(OUT / 'status.json', state)
            prepare = ['scripts/run_network_production_20261117.py', '--prepare', '--arm', arm,
                     '--pool-mmap', '--shared-head-stop', '--panel-manifest', RUNS / 'panel/manifest.json',
                     '--run-root', run]
            if resume and arm == 'class1':
                prepare += ['--resume-from', RUNS / 'panel_class1_r1']
            if recover_ice:
                prepare += ['--recover-ice'] if arm == 'class1' else ['--ice-batch-limit', '12']
            execute(prepare, label + '_prepare')
            execute(['scripts/mount_network_production_20261117.py', '--run-root', run,
                     '--timeout-seconds', '14400', '--sample-seconds', '5'], label + '_launch', user=None)
            await_production(run, state)
            tails_and_observations(run, label, evaluate=True)
            state['completed_runs'].append(run.name)
        state.update(status='completed_local_diagnostics', finished_at_utc=now(),
                     public_gain_claimed=False, formal_submissions_performed=False)
        save(OUT / 'status.json', state)
    except BaseException as error:
        state.update(status='stopped_preserved_no_retry', exception=type(error).__name__,
                     message=str(error), traceback=traceback.format_exc(), finished_at_utc=now(),
                     formal_submissions_performed=False)
        save(OUT / 'status.json', state)
        raise

def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--resume', action='store_true')
    mode.add_argument('--recover-ice', action='store_true')
    mode.add_argument('--resume-c2', action='store_true')
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0:
        raise RuntimeError('This supervisor must run as Linux root for owned bind changes')
    if args.recover_ice:
        args.resume = True
        OUT = OUT.with_name('workflow_ice_recovery')
    elif args.resume:
        OUT = OUT.with_name('workflow_resume')
    elif args.resume_c2:
        OUT = OUT.with_name('workflow_c2_resume')
    if args.worker:
        return worker(args.resume, args.recover_ice, args.resume_c2)
    OUT.mkdir(parents=True, exist_ok=False)
    with (OUT / 'supervisor.stdout.log').open('x') as stdout, (OUT / 'supervisor.stderr.log').open('x') as stderr:
        arguments = [str(PYTHON), str(Path(__file__).resolve()), '--worker']
        if args.recover_ice:
            arguments.append('--recover-ice')
        elif args.resume:
            arguments.append('--resume')
        elif args.resume_c2:
            arguments.append('--resume-c2')
        process = subprocess.Popen(arguments,
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, start_new_session=True)
    save(OUT / 'launch.json', dict(status='launched', pid=process.pid, started_at_utc=now(),
                                  automatic_retry=False, formal_submissions_performed=False))
    print(json.dumps(dict(status='workflow_launched', pid=process.pid, report=str(OUT / 'status.json'))))

if __name__ == '__main__': main()
