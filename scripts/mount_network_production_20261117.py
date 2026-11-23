"""Supervise one task-owned Linux replay, retaining process and resource evidence."""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT)]
from network_process_capture_20261117 import process_identity, save, now
from run_network_production_20261117 import inside, validate, OUT, sha


def process_table():
    rows = {}
    for directory in Path('/proc').iterdir():
        if not directory.name.isdigit(): continue
        try:
            fields = (directory / 'stat').read_text().rsplit(')', 1)[1].split()
            pid = int(directory.name)
            rows[pid] = dict(pid=pid, ppid=int(fields[1]), group=int(fields[2]),
                             session=int(fields[3]), start_ticks=fields[19])
        except (OSError, ValueError, IndexError):
            continue
    return rows


def subtree(pid):
    table = process_table(); found = {pid}; changed = True
    while changed:
        added = {p for p, r in table.items() if r['ppid'] in found} - found
        found |= added; changed = bool(added)
    return [dict(table[p], identity=process_identity(p)) for p in sorted(found) if p in table]


def memory():
    wanted = {'MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'}
    return {k: int(v.split()[0]) for line in Path('/proc/meminfo').read_text().splitlines()
            for k, v in [line.split(':', 1)] if k in wanted}


def stop_owned_tree(pid, reason, run):
    initial = subtree(pid)
    save(run / 'guard_stop.json', dict(status=reason, at_utc=now(), target_root_pid=pid,
         owned_processes=initial, claim='Only this replay descendant tree is signalled; this is not an OOM claim.'))
    tracked = {row['pid']: row['start_ticks'] for row in initial}
    for sig in (signal.SIGTERM, signal.SIGKILL):
        current = process_table()
        for child, start in sorted(tracked.items(), reverse=True):
            if child in current and current[child]['start_ticks'] == start:
                try: os.kill(child, sig)
                except ProcessLookupError: pass
        if sig == signal.SIGTERM: time.sleep(3)


def bind_view(run):
    view = (run / 'kaggle').resolve(strict=True)
    if not view.is_relative_to(OUT): raise ValueError('Unexpected bind target')
    found = subprocess.run(['findmnt', '-n', '-o', 'SOURCE', '/kaggle'], capture_output=True, text=True)
    if found.returncode == 0:
        old = found.stdout.strip()
        prefixes = ['D:\\[/Paper/casmi/runs/generation_production_20261113',
                    'D:\\[/Paper/casmi/runs/champion_error_decomposition_20261115/',
                    'D:\\[/Paper/casmi/runs/network_followup_20261117/']
        if not any(old.startswith(p) for p in prefixes) or not old.endswith('/kaggle]'):
            raise ValueError('Refuse unowned mount: ' + old)
        if os.path.samefile('/kaggle', view): return old
        # Refuse a live replay instead of changing its bind mount underneath it.
        for directory in Path('/proc').iterdir():
            if not directory.name.isdigit() or int(directory.name) == os.getpid(): continue
            try:
                command = (directory / 'cmdline').read_bytes().decode(errors='replace')
            except OSError: continue
            if ('run_champion_diagnostics_20261115.py' in command or
                'run_network_production_20261117.py' in command or
                'mount_network_production_20261117.py' in command and '--worker' in command):
                raise RuntimeError('Another production replay may be live; preserve existing mount')
        subprocess.check_call(['umount', '/kaggle'])
    elif not Path('/kaggle').is_dir() or list(Path('/kaggle').iterdir()):
        raise ValueError('Refuse nonempty unowned /kaggle')
    subprocess.check_call(['mount', '--bind', str(view), '/kaggle'])
    if not os.path.samefile('/kaggle/working', run / 'kaggle/working'):
        raise ValueError('Actual bind differs')
    return old if found.returncode == 0 else None


def worker(args):
    run = inside(args.run_root)
    record = dict(status='supervisor_started', started_at_utc=now(),
                  supervisor=process_identity(os.getpid()), supervisor_source_sha256=sha(__file__),
                  timeout_seconds=args.timeout_seconds, sample_seconds=args.sample_seconds,
                  resource_abort_rule='3 consecutive samples MemAvailable<256MiB and SwapFree<128MiB',
                  new_submission_performed=False)
    path = run / 'supervisor_result.json'; save(path, record)
    child = None
    try:
        cfg, prep = validate(run)
        record['previous_mount_source'] = bind_view(run)
        command = 'source ' + shlex.quote(str(ROOT / 'scripts/linux_env.sh'))
        command += ' && export PYTHONPATH=' + shlex.quote(str(run / 'resource_site'))
        command += ' && exec .venv-linux/bin/python -u scripts/run_network_production_20261117.py --run-root '
        command += shlex.quote(str(run))
        argv = ['runuser', '-u', 'storm', '--', 'bash', '-lc', command]
        record.update(status='running', command=argv, configuration_sha256=prep['configuration_sha256'])
        with (run / 'full_run.log').open('x', encoding='utf-8') as stdout, (run / 'full_run.stderr.log').open('x', encoding='utf-8') as stderr:
            child = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL,
                                     stdout=stdout, stderr=stderr, start_new_session=True)
            record['child'] = process_identity(child.pid); save(path, record)
            start = time.monotonic(); low = 0; reason = None
            with (run / 'resource_samples.jsonl').open('x', encoding='utf-8') as samples:
                while child.poll() is None:
                    mem = memory(); descendants = subtree(child.pid)
                    sample = dict(at_utc=now(), elapsed_seconds=time.monotonic() - start,
                                  memory_kib=mem, processes=descendants,
                                  rss_rows_include_shared_pages=True)
                    samples.write(json.dumps(sample) + '\n'); samples.flush()
                    low = low + 1 if mem['MemAvailable'] < 256 * 1024 and mem['SwapFree'] < 128 * 1024 else 0
                    if low >= 3: reason = 'resource_guard_abort'
                    elif time.monotonic() - start > args.timeout_seconds: reason = 'wall_time_guard_abort'
                    if reason:
                        stop_owned_tree(child.pid, reason, run)
                        break
                    time.sleep(args.sample_seconds)
            rc = child.wait()
        verified = (run / 'verification.json').is_file()
        record.update(status=reason or ('completed' if rc == 0 and verified else 'failed'),
                      returncode=rc, finished_at_utc=now(), elapsed_seconds=time.monotonic() - start,
                      production_verification_present=verified,
                      stdout=str(run / 'full_run.log'), stderr=str(run / 'full_run.stderr.log'),
                      oom_claim=False, score_claim=False)
        save(path, record)
        return rc if rc else (0 if record['status'] == 'completed' else 1)
    except BaseException as error:
        if child is not None and child.poll() is None:
            stop_owned_tree(child.pid, 'supervisor_exception_abort', run)
            record['returncode'] = child.wait()
        record.update(status='supervisor_failed', exception=type(error).__name__, message=str(error),
                      traceback=traceback.format_exc(), finished_at_utc=now(), oom_claim=False)
        save(path, record)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-root', type=Path)
    p.add_argument('--arm', choices=['class1', 'class2'], default='class2')
    p.add_argument('--canary-old48', action='store_true')
    p.add_argument('--timeout-seconds', type=float, default=14400)
    p.add_argument('--sample-seconds', type=float, default=5)
    p.add_argument('--worker', action='store_true')
    args = p.parse_args()
    if os.name != 'posix' or os.geteuid() != 0: raise RuntimeError('Linux root supervisor required for verified mount')
    if not 1 <= args.sample_seconds <= 10 or not 60 <= args.timeout_seconds <= 43200:
        raise ValueError('Explicit bounded sampling and wall time required')
    args.run_root = inside(args.run_root or OUT / (('canary_' + args.arm + '_r3') if args.canary_old48 else ('panel_' + args.arm + '_r1')))
    if args.worker: return worker(args)
    cfg, prep = validate(args.run_root)
    launch = args.run_root / 'supervisor_launch.json'
    with launch.open('x', encoding='utf-8') as stream:
        json.dump(dict(status='launch_claimed_no_automatic_retry', requested_at_utc=now(),
                       configuration_sha256=prep['configuration_sha256']), stream, indent=2)
    argv = [sys.executable, str(Path(__file__).resolve()), '--worker', '--run-root', str(args.run_root),
            '--timeout-seconds', str(args.timeout_seconds), '--sample-seconds', str(args.sample_seconds)]
    try:
        with (args.run_root / 'supervisor_stdout.log').open('x') as stdout, (args.run_root / 'supervisor_stderr.log').open('x') as stderr:
            proc = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL,
                                    stdout=stdout, stderr=stderr, start_new_session=True)
        result = dict(status='supervisor_launched', command=argv, identity=process_identity(proc.pid),
                      started_at_utc=now(), run_root=str(args.run_root), detached_session=True,
                      configuration_sha256=prep['configuration_sha256'], new_submission_performed=False)
        save(launch, result); print(json.dumps(result), flush=True)
        return 0
    except BaseException as error:
        save(launch, dict(status='launch_outcome_requires_readback_no_retry', exception=type(error).__name__, message=str(error)))
        raise


if __name__ == '__main__':
    raise SystemExit(main())
