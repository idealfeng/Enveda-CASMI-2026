"""Recover the fresh C2 gate-validation run from a verified ICE checkpoint."""

import argparse
import json
from pathlib import Path
import re

import resume_network_c2_189_20261118 as recovery
import run_network_production_20261117 as production
from champion_stage_observer_20261115 import _clean

ROOT = production.ROOT
OUT = production.OUT
PANEL = ROOT / 'runs/network_gate_validation_20261121/panel/manifest.json'
COLD = OUT / 'gate_validation_c2_r1'
RESUMED = OUT / 'gate_validation_c2_r2'
GL = OUT / 'gate_validation_gl_r1'
SCRIPT = Path(__file__).resolve()
PRIOR_WRAPPER_SHA = '6b929e5afbf0e599c645196dee9b59fd32e58add23f31f39734c5ca066a9bcc5'


def checked_source(path):
    source = production.inside(path)
    if source != COLD:
        raise ValueError('Unexpected validation source run')
    stop = production.read(source / 'supervisor_result.json')
    guard = production.read(source / 'guard_stop.json')
    if (stop['status'] != 'resource_guard_abort' or stop['returncode'] not in (-9, -15)
            or guard['status'] != 'resource_guard_abort' or (source / 'verification.json').exists()):
        raise ValueError('Requires the actual stopped run, with no materialized shared head')
    config, prep = production.validate(source)
    panel = production.read(PANEL)
    if (config['reference_mode'] != 'class2' or config.get('ice_batch_limit') != 12
            or not config['shared_head_stop'] or Path(config['panel_manifest']).resolve() != PANEL
            or config['active_ids'] != panel['active_ids']
            or stop['configuration_sha256'] != prep['configuration_sha256']):
        raise ValueError('Original validation configuration changed')
    for name, pin in prep['source_pins'].items():
        if production.sha(source / 'executed_sources' / name) != pin:
            raise ValueError('Original executed source changed: ' + name)
    work = Path(config['work_root']).resolve(strict=True)
    if work != source / 'kaggle/working':
        raise ValueError('Original work directory changed')
    return config, prep, work


def check_candidate_state(config, work):
    evidence = recovery.restore.EVIDENCE
    before = production.read(work / evidence[11])
    after = production.read(work / evidence[10])
    ids = set(config['active_ids'])
    if (before['lists'] != after['lists'] or before['flags'] != {'IS_RERUN': True}
            or set(before['processed_ids']) != ids or len(before['processed_ids']) != len(ids)):
        raise ValueError('Pre-ICE observer snapshots disagree')
    for filename, key, channel in (('eng_lists.json', 'ENG', 'engine2'),
                                   ('pc_lists.json', 'PC', 'pubchem')):
        data = production.read(work / filename)
        if (production.read(work / f'{channel}_process.json')['returncode'] != 0
                or set(data) != ids or _clean(data) != before['lists'][key]):
            raise ValueError('Candidate channel changed: ' + channel)
    base = before['lists']['BASE']
    tail = before['lists']['BASE_TAIL_CANDIDATES']
    if set(base) != ids or set(tail) != ids:
        raise ValueError('E1 candidate channels do not cover the full panel')
    for mid, entry in base.items():
        if (len(entry) != 5 or type(entry[2]) not in (float, int)
                or not all(isinstance(s, str) for s in entry[0] + entry[1] + entry[4])
                or not all(type(s) in (float, int) for s in entry[3])
                or len({len(entry[i]) for i in (0, 1, 3, 4)}) != 1 or entry[0] != tail[mid]):
            raise ValueError('Saved E1 candidate state is inconsistent: ' + mid)
    log = (work / 'submission_pipeline.log').read_text(encoding='utf-8')
    pattern = rf'{len(ids)}/{len(ids)} molecules[^\n]*\nerrors 0 \| popularity re-ranked lists \d+\nPIPELINE CELL 39 DONE'
    if not re.search(pattern, log):
        raise ValueError('Missing full E1 completion')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    for name in ('standalone-gl', 'prepare', 'launch', 'worker', 'replay'):
        operation.add_argument('--' + name, action='store_true')
    operation.add_argument('--inner-source', type=Path)
    parser.add_argument('--expected-sha')
    parser.add_argument('--inner-root', type=Path)
    parser.add_argument('--run-root', type=Path, default=RESUMED)
    args = parser.parse_args()
    if production.sha(Path(recovery.__file__)) != PRIOR_WRAPPER_SHA:
        raise ValueError('Previously verified recovery implementation changed')
    recovery.SOURCE = COLD
    recovery.PANEL = PANEL
    recovery.SCRIPT = SCRIPT
    recovery.checked_source = checked_source
    recovery.check_candidate_state = check_candidate_state
    if args.inner_source:
        if not args.expected_sha or not args.inner_root:
            raise ValueError('Missing frozen original inner runner fingerprint')
        recovery.old_ice.install_c2_ice = recovery.install_ice
        recovery.old_gl.install_c2_gl = recovery.install_gl
        return production.inner(args)
    if production.inside(args.run_root) != RESUMED:
        raise ValueError('Recovery only targets the frozen validation run')
    if args.standalone_gl:
        return recovery.standalone_gl(COLD, GL)
    if args.prepare:
        production.MODULES = [*production.MODULES, Path(recovery.__file__).name]
        return recovery.prepare(COLD, GL, RESUMED)
    if args.launch:
        return recovery.launch(RESUMED)
    if args.worker:
        return recovery.worker(RESUMED)
    return recovery.replay(RESUMED)


if __name__ == '__main__':
    result = main()
    if result is not None:
        print(json.dumps(result), flush=True)
