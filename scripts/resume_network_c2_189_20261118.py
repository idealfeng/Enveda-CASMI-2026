"""Resume only the frozen 189-query C2 run after a guarded resource stop."""

import argparse
from collections.abc import Mapping
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import time

import mount_network_production_20261117 as supervisor
import restore_network_checkpoint_20261118 as restore
import reuse_c2_ice_20261118 as old_ice
import recover_network_gl_20261118 as old_gl
import run_network_production_20261117 as production
from reuse_network_gl_checkpoint_20261118 import (
    canonical_json, GL_MANIFEST_PIN, GL_MOUNT, GL_RUNNER_PIN, ICE_WHEELS,
    SITE, verify_scorer,
)
from run_network_production_20261117 import OUT, ROOT, now, read, save, sha
from champion_stage_observer_20261115 import _clean


SOURCE = OUT / 'panel_189_class2_r1'
DEFAULT_RUN = OUT / 'panel_189_class2_r2'
DEFAULT_GL = OUT / 'panel_189_class2_gl_r1'
PANEL = ROOT / 'runs/network_followup_20261118/panel/manifest.json'
SCRIPT = Path(__file__).resolve()
GL_FILES = ('gl_in.json', 'gl_out.json', 'gl_out.json.meta.json')
SCORE_RUNTIME = {'device': 'cuda', 'rdkit': '2025.03.6', 'torch': '2.9.1+cu126'}


def checked_source(source):
    source = production.inside(source)
    if source != SOURCE:
        raise ValueError('The source must be the frozen 189-query C2 cold run')
    stop = read(source / 'supervisor_result.json')
    if stop.get('status') != 'resource_guard_abort' or stop.get('returncode') not in (-15, -9):
        raise ValueError('A verified resource-protection stop is required')
    if (source / 'verification.json').exists():
        raise ValueError('The source already has a complete shared head')
    if read(source / 'guard_stop.json').get('status') != 'resource_guard_abort':
        raise ValueError('Missing original resource guard decision')
    cfg = read(source / 'configuration.json')
    prep = read(source / 'preparation.json')
    if (cfg.get('reference_mode') != 'class2' or cfg.get('ice_batch_limit') != 12
            or len(set(cfg['active_ids'])) != 189 or not cfg.get('shared_head_stop')
            or Path(cfg['panel_manifest']).resolve() != PANEL):
        raise ValueError('Unexpected frozen C2 panel or run configuration')
    if (sha(source / 'configuration.json') != prep['configuration_sha256']
            or stop['configuration_sha256'] != prep['configuration_sha256']
            or sha(PANEL) != cfg['panel_manifest_sha256']
            or sha(cfg['inference_queries_file']) != cfg['query_test_sha256']):
        raise ValueError('Original C2 input or configuration changed')
    for name, pin in prep['source_pins'].items():
        if sha(source / 'executed_sources' / name) != pin:
            raise ValueError('Original executed source changed: ' + name)
    for path, pin in prep['panel_artifacts'].items():
        if sha(path) != pin:
            raise ValueError('Original panel artifact changed: ' + path)
    work = Path(cfg['work_root']).resolve(strict=True)
    if work != source / 'kaggle/working':
        raise ValueError('Source working path differs from its run')
    return cfg, prep, work


def scores_complete(directory, filenames, *, ice=False):
    """Validate complete scores with native missing-candidate semantics."""
    items, scores, meta = (read(directory / name) for name in filenames)
    ids = [item['mid'] for item in items]
    if not ids or len(ids) != len(set(ids)) or set(scores) != set(ids):
        raise ValueError('Score query coverage differs from input')
    supported = scored = finite = candidates = 0
    rejected = set()
    for item in items:
        row = scores[item['mid']]
        if not isinstance(row, Mapping) or set(row) != set(item['cands']) or len(row) != len(item['cands']):
            raise ValueError('Score candidate keys differ for ' + item['mid'])
        candidates += len(row)
        count = 0
        for candidate, value in row.items():
            if value is None:
                if item['spectra']:
                    rejected.add(candidate)
            elif type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('Unexpected score value for ' + item['mid'])
            else:
                count += 1
        if item['spectra']:
            supported += 1
        elif not ice or count:
            raise ValueError('Unexpected score eligibility for ' + item['mid'])
        scored += bool(count)
        finite += count
    expected = dict(SCORE_RUNTIME, status='ok', n_mols=len(ids),
                    n_mols_covered=supported, n_mols_scored=scored,
                    n_cands=candidates, n_scored=finite, n_bad_smiles=len(rejected),
                    n_pred_fail=0)
    if not ice:
        expected['n_feat_fail'] = 0
    if not finite or supported != scored or any(meta.get(k) != v for k, v in expected.items()):
        raise ValueError('Native score completion metadata differs from candidate coverage')
    errors = meta.get('errors', [])
    if (len(errors) != min(len(rejected), 5)
            or not all(msg.startswith('smiles rejected (') for msg in errors)
            or len(set(errors)) != len(errors)
            or not all(any(msg.endswith(': ' + candidate[:100]) for candidate in rejected)
                       for msg in errors)):
        raise ValueError('Missing supported candidate scores have unexplained errors')
    return items, scores, meta


def seal_ice(work):
    old_ice.verify_package(work.parent / 'input' / old_ice.PACKAGE)
    scores_complete(work, old_ice.FILES, ice=True)
    capture = old_ice.completed_capture(work).relative_to(work).as_posix()
    return {name: sha(work / name) for name in (*old_ice.FILES, capture)}


def gl_context(work):
    items, _, _ = scores_complete(work, old_ice.FILES, ice=True)
    derived = [dict(item, spectra=[s for s in item['spectra'] if s.get('adduct') == '[M+H]+'])
               for item in items]
    derived = [item for item in derived if item['spectra']]
    source_input = work / 'gl_work/gl_in.json'
    if source_input.is_file() and canonical_json(read(source_input)) != canonical_json(derived):
        raise ValueError('Cold-run GLACIER input differs from the frozen ICE-derived input')
    package = work.parent / 'input' / GL_MOUNT.removeprefix('/kaggle/input/')
    wheels = work.parent / 'input' / ICE_WHEELS.removeprefix('/kaggle/input/')
    site = work / 'ice_site'
    names = sorted({p.name for pattern in ('*.whl.ice', '*.whl') for p in wheels.glob(pattern)})
    if not names or (site / '.ice_site_ok').read_text(encoding='utf-8') != '\n'.join(names):
        raise ValueError('The completed cold ICE wheel site is missing or mismatched')
    verify_scorer(package)
    return derived, source_input, package, wheels, site


def require_idle(resumed_run=None):
    """Reject concurrent model runs before the managed GLACIER launch."""
    for directory in Path('/proc').iterdir():
        if not directory.name.isdigit() or int(directory.name) == os.getpid():
            continue
        try:
            args = (directory / 'cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        if len(args) < 2:
            continue
        if any(Path(os.fsdecode(value)).name in {
            'run_network_production_20261117.py', 'ice_runner.py', 'gl_runner.py',
            'glb_driver.py', 'run_champion_diagnostics_20261115.py',
        } for value in args[1:4]):
            raise RuntimeError('Another expensive production or model process is active')
        if resumed_run is not None and b'--replay' in args and os.fsencode(resumed_run) in args:
            raise RuntimeError('A recovery replay is already active')


def managed_process(command, directory, log_name, budget):
    """Use the existing task-local guard and retain actual process evidence."""
    started, low, stopped = time.monotonic(), 0, None
    with (directory / log_name).open('x', encoding='utf-8') as log:
        child = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            with (directory / 'resource_samples.jsonl').open('x', encoding='utf-8') as samples:
                while child.poll() is None:
                    mem = supervisor.memory()
                    sample = dict(at_utc=now(), elapsed_seconds=time.monotonic() - started,
                                  memory_kib=mem, processes=supervisor.subtree(child.pid))
                    samples.write(json.dumps(sample) + '\n')
                    samples.flush()
                    low = low + 1 if mem['MemAvailable'] < 256 * 1024 and mem['SwapFree'] < 128 * 1024 else 0
                    if low >= 3 or time.monotonic() - started > budget:
                        stopped = 'resource_guard_abort' if low >= 3 else 'wall_time_guard_abort'
                        supervisor.stop_owned_tree(child.pid, stopped, directory)
                        break
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
        except BaseException:
            if child.poll() is None:
                supervisor.stop_owned_tree(child.pid, 'supervisor_exception_abort', directory)
            child.wait()
            raise
    return child.wait(), stopped


def standalone_command(package, wheels, site, directory):
    return [sys.executable, str(package / 'gl_runner.py'), str(package),
            str(directory / GL_FILES[0]), str(directory / GL_FILES[1]),
            '--device', 'cuda', '--budget', '4000.0', '--site', str(site),
            '--wheels', str(wheels), '--any-rdkit']


def standalone_gl(source, directory):
    require_idle()
    cfg, _, work = checked_source(source)
    check_candidate_state(cfg, work)
    ice_pins = seal_ice(work)
    items, source_input, package, wheels, site = gl_context(work)
    directory = production.inside(directory)
    directory.mkdir(parents=True, exist_ok=False)
    input_path = directory / GL_FILES[0]
    if source_input.is_file():
        shutil.copyfile(source_input, input_path)
    else:
        input_path.write_text(json.dumps(items), encoding='utf-8')
    command = standalone_command(package, wheels, site, directory)
    receipt = dict(status='running', started_at_utc=now(), command=command,
                   source_run=str(source), ice_pins=ice_pins, input_sha256=sha(input_path),
                   wheel_ready_sha256=sha(site / '.ice_site_ok'),
                   gl_manifest_sha256=GL_MANIFEST_PIN, gl_runner_sha256=GL_RUNNER_PIN)
    result = directory / 'receipt.json'
    save(result, receipt)
    try:
        rc, reason = managed_process(command, directory, 'run.log', 4300)
        receipt['returncode'] = rc
        if rc != 0 or reason is not None:
            raise RuntimeError(f'Standalone GLACIER stopped with returncode {rc}, reason {reason}')
        _, _, meta = scores_complete(directory, GL_FILES)
        if sha(site / '.ice_site_ok') != receipt['wheel_ready_sha256']:
            raise ValueError('The original wheel site marker changed')
        receipt.update(status='ok', finished_at_utc=now(), finite_scores=meta['n_scored'],
                       files={name: sha(directory / name) for name in GL_FILES})
    except BaseException as error:
        receipt.update(status='failed_preserved', finished_at_utc=now(), message=str(error))
        save(result, receipt)
        raise
    save(result, receipt)
    return receipt


def seal_gl(work, directory, ice_pins):
    items, cold_input, package, wheels, site = gl_context(work)
    directory = production.inside(directory)
    result = directory / 'receipt.json'
    receipt = read(result)
    pins = {name: sha(directory / name) for name in GL_FILES}
    expected_command = standalone_command(package, wheels, site, directory)
    if (receipt.get('status') != 'ok' or receipt.get('returncode') != 0
            or receipt.get('source_run') != str(SOURCE) or receipt.get('ice_pins') != ice_pins
            or receipt['command'][1:] != expected_command[1:] or receipt['files'] != pins
            or receipt['input_sha256'] != pins[GL_FILES[0]]
            or receipt['wheel_ready_sha256'] != sha(site / '.ice_site_ok')
            or receipt.get('gl_manifest_sha256') != GL_MANIFEST_PIN
            or receipt.get('gl_runner_sha256') != GL_RUNNER_PIN
            or (cold_input.is_file() and sha(cold_input) != pins[GL_FILES[0]])):
        raise ValueError('Standalone GLACIER output no longer binds to the same original job')
    scored_input, _, _ = scores_complete(directory, GL_FILES)
    if canonical_json(scored_input) != canonical_json(items):
        raise ValueError('Standalone GLACIER scored a different input')
    return dict(files=pins, receipt_sha256=sha(result))


def check_candidate_state(cfg, work):
    before = read(work / restore.EVIDENCE[11])
    after = read(work / restore.EVIDENCE[10])
    ids = set(cfg['active_ids'])
    if (before['lists'] != after['lists'] or before['flags'] != {'IS_RERUN': True}
            or set(before['processed_ids']) != ids or len(before['processed_ids']) != len(ids)):
        raise ValueError('Pre-ICE observer snapshots disagree')
    for filename, key, channel in [('eng_lists.json', 'ENG', 'engine2'), ('pc_lists.json', 'PC', 'pubchem')]:
        data = read(work / filename)
        if (read(work / f'{channel}_process.json')['returncode'] != 0 or set(data) != ids
                or _clean(data) != before['lists'][key]):
            raise ValueError('Original completed candidate channel changed: ' + channel)
    base = before['lists']['BASE']
    if set(base) != ids or set(before['lists']['BASE_TAIL_CANDIDATES']) != ids:
        raise ValueError('E1 candidate channels do not cover the full C2 panel')
    for mid, entry in base.items():
        if (len(entry) != 5 or type(entry[2]) not in (float, int)
                or not all(isinstance(s, str) for s in entry[0] + entry[1] + entry[4])
                or not all(type(s) in (float, int) for s in entry[3])
                or len({len(entry[i]) for i in (0, 1, 3, 4)}) != 1
                or entry[0] != before['lists']['BASE_TAIL_CANDIDATES'][mid]):
            raise ValueError('Unexpected saved E1 candidate state: ' + mid)
    log = (work / 'submission_pipeline.log').read_text(encoding='utf-8')
    if not re.search(r'189/189 molecules[^\n]*\nerrors 0 \| popularity re-ranked lists \d+\nPIPELINE CELL 39 DONE', log):
        raise ValueError('Missing successful E1 loop completion')


def seal(parent, run):
    cfg, prep, work = checked_source(parent)
    resumed = read(run / 'configuration.json')
    restore.same_setup(cfg, resumed)
    check_candidate_state(cfg, work)
    ice_pins = seal_ice(work)
    gl_pins = seal_gl(work, resumed['c2_gl_checkpoint'], ice_pins)
    receipt = dict(source_run=str(parent), checkpoint_cell=39,
                   source_preparation_sha256=sha(parent / 'preparation.json'),
                   source_configuration_sha256=prep['configuration_sha256'],
                   query_test_sha256=cfg['query_test_sha256'],
                   files={name: sha(work / name) for name in restore.EVIDENCE},
                   reused_candidate_stages=['E2', 'PubChem', 'E1'],
                   c2_ice_checkpoint=ice_pins, c2_gl_checkpoint=gl_pins,
                   native_glacier_executed_standalone=True, new_inference_claimed_for_reused_stages=False)
    save(run / 'resume_checkpoint.json', receipt)
    return receipt


def install_ice(cell, scope, run, source_work, pins):
    work = Path(source_work).resolve(strict=True)
    if seal_ice(work) != pins:
        raise ValueError('Sealed ICE scores or process evidence changed')
    marker = 'ICE_SCORES = ice_fuse.run_ice('
    if cell.count(marker) != 1:
        raise ValueError('Frozen ICE call changed')

    def reuse(package, items, *, workdir, device, budget_s, site, extra_args):
        options = (str(package), str(workdir), device, budget_s, str(site), list(extra_args))
        if options != (old_ice.MOUNT, old_ice.WORK, 'cuda', 5400, SITE, ['--any-rdkit']):
            raise ValueError('New ICE call settings differ from the frozen run')
        package = Path(package)
        old_ice.verify_package(package)
        if Path(scope['ice_fuse'].__file__).resolve() != (package / 'fuse.py').resolve():
            raise ValueError('Unexpected imported ICE fusion module')
        old, result, meta = scores_complete(work, old_ice.FILES, ice=True)
        if canonical_json(items) != canonical_json(old):
            raise ValueError('New ICE input differs in spectra, candidates or ordering')
        copy_scores(work, Path(workdir).parent, old_ice.FILES, pins)
        save(Path(run) / 'c2_ice_reuse.json', dict(status='reused_complete_c2_ice',
             source_work=str(work), source_files_sha256=pins, identical_regenerated_input=True,
             finite_scores=meta['n_scored']))
        return result

    scope['_reuse_c2_ice_189'] = reuse
    return cell.replace(marker, 'ICE_SCORES = _reuse_c2_ice_189(', 1)


def copy_scores(source, destination, filenames, pins):
    for name in filenames:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() or sha(source / name) != pins[name]:
            raise ValueError('Unexpected changed or populated score artifact: ' + name)
        shutil.copyfile(source / name, target)
        if sha(target) != pins[name]:
            raise ValueError('Copied score differs: ' + name)


def install_gl(cell, scope, run, source_work, complete_dir, pins):
    work = Path(source_work).resolve(strict=True)
    directory = Path(complete_dir).resolve(strict=True)
    if seal_gl(work, directory, seal_ice(work)) != pins:
        raise ValueError('Sealed standalone GLACIER scores changed')
    marker = 'GL_SCORES = gl_fuse.run_gl(GL_PKG, gl_items,'
    if cell.count(marker) != 1:
        raise ValueError('Frozen GLACIER call changed')

    def reuse(package, items, *, workdir, device, budget_s, site, wheels, extra_args):
        options = (str(package), str(workdir), device, budget_s, str(site), str(wheels), list(extra_args))
        if options != (GL_MOUNT, '/kaggle/working/gl_work', 'cuda', 4000, SITE, ICE_WHEELS, ['--any-rdkit']):
            raise ValueError('New GLACIER call settings differ from the frozen run')
        package = Path(package)
        verify_scorer(package)
        if Path(scope['gl_fuse'].__file__).resolve() != (package / 'gl_fuse.py').resolve():
            raise ValueError('Unexpected imported GLACIER fusion module')
        old, result, meta = scores_complete(directory, GL_FILES)
        if canonical_json(items) != canonical_json(old):
            raise ValueError('New GLACIER input differs in spectra, candidates or ordering')
        copy_scores(directory, Path(workdir), GL_FILES, pins['files'])
        save(Path(run) / 'gl_input_replay.json', dict(status='matched_original',
             input_sha256=pins['files'][GL_FILES[0]], finite_scores=meta['n_scored'], files=pins['files']))
        return result

    def assert_n1_completed():
        if not scope.get('N1_HEALTH', '').startswith('N1 OK:'):
            raise RuntimeError('N1 execution failed during shared-head recovery')
        inputs = scope.get('_n1_run') or []
        if inputs:
            driver = scope.get('N1_DRV', {})
            ids = [str(item['mid']) for item in inputs]
            if (driver.get('status') != 'ok' or sorted(driver.get('done', [])) != sorted(ids)
                    or driver.get('n_mols_done') != len(ids)
                    or driver.get('n_pred_fail') != 0 or driver.get('n_feat_fail') != 0):
                raise RuntimeError('Incomplete original N1 driver result during recovery')

    scope.update(_reuse_c2_gl_189=reuse, _assert_c2_189_n1=assert_n1_completed)
    return cell.replace(marker, 'GL_SCORES = _reuse_c2_gl_189(GL_PKG, gl_items,', 1) + '\n_assert_c2_189_n1()\n'


def prepare(source, gl_directory, run):
    args = production.parser().parse_args([
        '--prepare', '--arm', 'class2', '--pool-mmap', '--shared-head-stop',
        '--ice-batch-limit', '12', '--panel-manifest', str(PANEL),
        '--resume-from', str(source), '--c2-gl-checkpoint', str(gl_directory),
        '--run-root', str(run),
    ])
    old_seal, old_modules = restore.seal, production.MODULES
    restore.seal = seal
    production.MODULES = [*old_modules, SCRIPT.name]
    try:
        return production.prepare(args)
    finally:
        restore.seal, production.MODULES = old_seal, old_modules


def replay(run):
    cfg, prep = production.validate(run)
    if (cfg.get('resume_from') != str(SOURCE) or prep['source_pins'].get(SCRIPT.name) != sha(SCRIPT)):
        raise ValueError('Recovery scope or wrapper fingerprint differs')
    old_path = production.__file__
    production.__file__ = str(SCRIPT)
    try:
        return production.replay(run)
    finally:
        production.__file__ = old_path


def worker(run):
    _, prep = production.validate(run)
    command = 'source ' + shlex.quote(str(ROOT / 'scripts/linux_env.sh'))
    command += ' && export PYTHONPATH=' + shlex.quote(str(run / 'resource_site'))
    command += ' && exec ' + shlex.join([
        str(ROOT / '.venv-linux/bin/python'), '-u', str(SCRIPT), '--replay', '--run-root', str(run),
    ])
    result = run / 'supervisor_result.json'
    argv = ['runuser', '-u', 'storm', '--', 'bash', '-lc', command]
    record = dict(status='supervisor_started', started_at_utc=now(),
                  supervisor=supervisor.process_identity(os.getpid()), command=argv,
                  configuration_sha256=prep['configuration_sha256'])
    save(result, record)
    try:
        require_idle(run)
        record['previous_mount_source'] = supervisor.bind_view(run)
        record['status'] = 'running'
        save(result, record)
        rc, reason = managed_process(argv, run, 'full_run.log', 14400)
        completed = rc == 0 and (run / 'verification.json').is_file()
        record.update(status=reason or ('completed' if completed else 'failed'),
                      returncode=rc, finished_at_utc=now(),
                      production_verification_present=completed)
    except BaseException as error:
        record.update(status='supervisor_failed', finished_at_utc=now(), message=str(error))
        save(result, record)
        raise
    save(result, record)
    if not completed:
        raise RuntimeError('Recovery stopped: ' + record['status'])
    return record


def launch(run):
    if os.geteuid() != 0:
        raise ValueError('Launch the production bind with the root supervisor')
    production.validate(run)
    with (run / 'supervisor_launch.json').open('x', encoding='utf-8') as stream:
        json.dump(dict(status='claim_no_retry', started_at_utc=now()), stream)
    with (run / 'supervisor_launch.log').open('x', encoding='utf-8') as log:
        process = subprocess.Popen([sys.executable, str(SCRIPT), '--worker', '--run-root', str(run)],
                                   cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, start_new_session=True)
    result = dict(status='supervisor_launched', pid=process.pid, run=str(run))
    save(run / 'supervisor_launch.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    for name in ('standalone-gl', 'prepare', 'launch', 'worker', 'replay'):
        action.add_argument('--' + name, action='store_true')
    action.add_argument('--inner-source', type=Path)
    parser.add_argument('--expected-sha')
    parser.add_argument('--inner-root', type=Path)
    parser.add_argument('--source-run', type=Path, default=SOURCE)
    parser.add_argument('--gl-out', type=Path, default=DEFAULT_GL)
    parser.add_argument('--run-root', type=Path, default=DEFAULT_RUN)
    args = parser.parse_args()
    if args.inner_source:
        if not args.expected_sha or not args.inner_root:
            raise ValueError('Recovery inner source requires the frozen hash and working path')
        old_ice.install_c2_ice = install_ice
        old_gl.install_c2_gl = install_gl
        return production.inner(args)
    source, directory, run = map(production.inside, (args.source_run, args.gl_out, args.run_root))
    if args.standalone_gl:
        return standalone_gl(source, directory)
    if args.prepare:
        return prepare(source, directory, run)
    if args.launch:
        return launch(run)
    if args.worker:
        return worker(run)
    return replay(run)


if __name__ == '__main__':
    result = main()
    if result is not None:
        print(json.dumps(result), flush=True)
