"""Local subprocess observations; original commands, results and exceptions pass through."""
from pathlib import Path
from datetime import datetime, timezone
import contextlib
import json
import os
import subprocess
import time


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, default=str) + '\n', encoding='utf-8')
    tmp.replace(path)


def process_identity(pid):
    info = dict(pid=pid)
    proc = Path('/proc') / str(pid)
    try:
        info['stat'] = (proc / 'stat').read_text()
        info['cmdline'] = (proc / 'cmdline').read_bytes().decode(errors='replace').split('\0')[:-1]
        info['status'] = {line.split(':', 1)[0]: line.split(':', 1)[1].strip()
                          for line in (proc / 'status').read_text().splitlines()
                          if line.startswith(('Name:', 'Pid:', 'PPid:', 'NSpid:', 'VmRSS:', 'VmHWM:', 'VmSwap:'))}
    except (OSError, ProcessLookupError):
        info['proc_disappeared'] = True
    return info


def _output(path, value):
    if value is None:
        Path(path).write_bytes(b'')
    elif isinstance(value, bytes):
        Path(path).write_bytes(value)
    else:
        Path(path).write_text(str(value), encoding='utf-8', errors='replace')


@contextlib.contextmanager
def capture_subprocesses(work, role):
    """Observe this process only. SIGKILL evidence also needs an external supervisor."""
    root = Path(work) / 'process_capture' / (str(os.getpid()) + '_' + role)
    root.mkdir(parents=True, exist_ok=False)
    original_run, original_popen = subprocess.run, subprocess.Popen
    state = dict(sequence=0, last_spawn=None)

    class ObservedPopen(original_popen):
        def __init__(self, *args, **kwargs):
            state['sequence'] += 1
            self.capture_dir = root / f"popen_{state['sequence']:04d}"
            self.capture_dir.mkdir()
            self.capture_record = dict(status='starting', started_at_utc=now(),
                                       command=args[0] if args else kwargs.get('args'),
                                       cwd=str(kwargs.get('cwd', Path.cwd())))
            save(self.capture_dir / 'process.json', self.capture_record)
            try:
                super().__init__(*args, **kwargs)
            except BaseException as error:
                self.capture_record.update(status='spawn_failed', exception=type(error).__name__,
                                           message=str(error), finished_at_utc=now())
                save(self.capture_dir / 'process.json', self.capture_record)
                raise
            self.capture_record.update(status='running', identity=process_identity(self.pid))
            state['last_spawn'] = str(self.capture_dir)
            save(self.capture_dir / 'process.json', self.capture_record)

        def wait(self, *args, **kwargs):
            result = super().wait(*args, **kwargs)
            if hasattr(self, 'capture_record'):
                self.capture_record.update(status='finished', returncode=result, finished_at_utc=now())
                save(self.capture_dir / 'process.json', self.capture_record)
            return result

    def run(*args, **kwargs):
        state['sequence'] += 1
        out = root / f"run_{state['sequence']:04d}"
        out.mkdir()
        record = dict(status='running', started_at_utc=now(),
                      command=args[0] if args else kwargs.get('args'), timeout=kwargs.get('timeout'))
        save(out / 'result.json', record)
        started = time.monotonic()
        try:
            result = original_run(*args, **kwargs)
        except BaseException as error:
            _output(out / 'stdout.log', getattr(error, 'stdout', None) or getattr(error, 'output', None))
            _output(out / 'stderr.log', getattr(error, 'stderr', None))
            record.update(status='exception', exception=type(error).__name__, message=str(error),
                          partial_output=isinstance(error, subprocess.TimeoutExpired),
                          returncode=getattr(error, 'returncode', None),
                          last_spawn=state['last_spawn'], elapsed_seconds=time.monotonic() - started,
                          finished_at_utc=now())
            save(out / 'result.json', record)
            raise
        _output(out / 'stdout.log', result.stdout)
        _output(out / 'stderr.log', result.stderr)
        record.update(status='finished', returncode=result.returncode,
                      last_spawn=state['last_spawn'], finished_at_utc=now(),
                      elapsed_seconds=time.monotonic() - started)
        save(out / 'result.json', record)
        return result

    subprocess.run, subprocess.Popen = run, ObservedPopen
    try:
        yield root
    finally:
        subprocess.run, subprocess.Popen = original_run, original_popen
