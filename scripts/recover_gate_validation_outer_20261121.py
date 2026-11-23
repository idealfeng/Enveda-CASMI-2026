"""Resume the frozen production outer cells from the verified 82-query inner export."""

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import champion_stage_observer_20261115 as observer
import run_network_production_20261117 as production
from build_generation_variant_20261112_r3 import original_runner
from mount_network_production_20261117 import bind_view

REPORT = ROOT / 'reports/network_gate_validation_20261121'
PANEL = ROOT / 'runs/network_gate_validation_20261121/panel/manifest.json'
SOURCE = production.OUT / 'gate_validation_c2_r1'
SCRIPT = Path(__file__).resolve()
INNER_PIN = 'd1e757c2b71b46e6e8a5777f14302a4737d0fdbcd56d8365093c039b93c5fd88'
INNER_EXPORTS = ('submission.csv', 'submission_baseline0465.csv', 'execution_receipt.json',
                 'frozen_run_info.json', 'frozen_candidate_evidence.parquet', 'effective_query_spectra.parquet',
                 'e004_candidate_inputs.json', 'rank2_overlay.json', 'v43_execution_receipt.json',
                 'submission_pipeline.log', 'champion_e1_mask_install.json', 'champion_e2_mask_install.json',
                 'champion_pubchem_mask_install.json', 'validation_e1_reference_audit.json',
                 'validation_e2_reference_audit.json', 'champion_inner_adaptations.json')
read, save, sha, now = production.read, production.save, production.sha, production.now


def coverage(file):
    with file.open(encoding='utf-8', newline='') as handle:
        return [row['molecule_id'] for row in csv.DictReader(handle)]


def validated_inner():
    import pyarrow.parquet as pq

    cfg, prep = production.validate(SOURCE)
    work = Path(cfg['work_root'])
    completed = read(work / 'execution_receipt.json')
    receipt = read(work / 'v43_execution_receipt.json')
    info = read(work / 'frozen_run_info.json')
    rank2 = read(work / 'rank2_overlay.json')
    failed = read(SOURCE / 'failure.json')
    supervisor = read(SOURCE / 'supervisor_result.json')
    observed = work / 'champion_stage_observer/inner/verification.json'
    inner_audit = read(observed)
    log = (work / 'submission_pipeline.log').read_text(encoding='utf-8')
    ids = cfg['active_ids']
    count = len(ids)
    inner_hash = sha(work / 'submission.csv')
    if (cfg['reference_mode'] != 'class2' or not cfg['shared_head_stop'] or count != 82
            or completed['source_sha256'] != INNER_PIN or not completed['source_bytes_unchanged']
            or completed['changed_model_weights'] or not completed['is_full_run']
            or completed['reference_mode'] != 'class2' or completed['processed_molecules'] != count
            or any(receipt[k] != count for k in ('output_rows', 'processed_molecules'))
            or any(receipt[k] != 0 for k in ('placeholder_rows', 'main_errors'))
            or not info['is_full_run'] or info['output_molecules'] != count
            or rank2['status'] != 'ok' or rank2['rows'] != count
            or inner_hash != rank2['submission_sha256'] or inner_hash != sha(work / 'submission_baseline0465.csv')
            or inner_hash != inner_audit['final_csv_sha256'] or inner_audit['frozen_sha256'] != INNER_PIN
            or not inner_audit['checks']['no_truth_read']
            or not inner_audit['checks']['original_return_objects_preserved']
            or not inner_audit['checks']['configuration_unchanged']
            or coverage(work / 'submission.csv') != ids
            or supervisor['status'] != 'failed' or supervisor['returncode'] != 1
            or [row['cell'] for row in failed['marks']][-1] != 13
            or 'EXPORTED FROZEN FINAL25 2050 candidate rows' not in log
            or 'print(json.dumps(result, ensure_ascii=False, default=str)' not in log
            or not log.rstrip().endswith('TypeError: keys must be str, int, float, bool or None, not tuple')):
        raise ValueError('The finished inner export and its isolated console error did not validate')
    for name in ('frozen_candidate_evidence.parquet', 'effective_query_spectra.parquet'):
        rows = pq.read_table(work / name, columns=['molecule_id']).column(0).to_pylist()
        expected = {'frozen_candidate_evidence.parquet': 2050, 'effective_query_spectra.parquet': 343}[name]
        if set(rows) != set(ids) or len(rows) != expected:
            raise ValueError('Incomplete inner export ' + name)
    candidate_path = work / 'frozen_candidate_evidence.parquet'
    candidates = pq.read_table(candidate_path, columns=['molecule_id', 'smiles', 'baseline_rank', 'processed'])
    by_id = {}
    for row in candidates.to_pylist():
        if not row['processed']:
            raise ValueError('Unprocessed inner candidate')
        by_id.setdefault(row['molecule_id'], []).append((row['baseline_rank'], row['smiles']))
    with (work / 'submission_baseline0465.csv').open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            ordered = [smiles for _, smiles in sorted(by_id[row['molecule_id']])]
            if ordered != row['smiles'].split(';'):
                raise ValueError('Inner candidate evidence differs from original candidate order')
    ice = read(work / 'ice_work/ice_out.json.meta.json')
    if ice['status'] != 'ok' or ice['n_mols_covered'] != ice['n_mols_scored'] or ice['n_pred_fail']:
        raise ValueError('Unverified inner ICE scores')
    pins = {name: sha(work / name) for name in INNER_EXPORTS}
    evidence = dict(source_run=str(SOURCE.relative_to(ROOT)), source_pins=prep['source_pins'],
                    source_configuration_sha256=prep['configuration_sha256'], exports=pins,
                    failure_sha256=sha(SOURCE / 'failure.json'),
                    supervisor_result_sha256=sha(SOURCE / 'supervisor_result.json'),
                    inner_observer_sha256=sha(observed),
                    ice_meta_sha256=sha(work / 'ice_work/ice_out.json.meta.json'),
                    query_test_sha256=cfg['query_test_sha256'],
                    original_inner_source_sha256=INNER_PIN,
                    original_inner_seconds=completed['seconds'])
    return cfg, work, evidence


def restore(work, cold_work, evidence):
    if (work / 'submission.csv').exists() or (work / 'work').exists():
        raise FileExistsError('Recovery destination must have no previous candidate export')
    for name, pin in evidence['exports'].items():
        shutil.copy2(cold_work / name, work / name)
        if sha(work / name) != pin:
            raise ValueError('Candidate export changed ' + name)


def resume_outer():
    cfg, cold_work, evidence = validated_inner()
    fresh, prep = production.validate(TARGET)
    differing_keys = {key for key, value in cfg.items() if fresh.get(key) != value}
    if differing_keys != {'work_root', 'run_root', 'inference_queries_file'}:
        raise ValueError('Recovery did not reproduce the C2 configuration')
    if prep['source_pins'] != evidence['source_pins']:
        raise ValueError('Outer sources differ from the original attempt')
    hook = observer.after_outer_cell
    restored = False
    checkpoint = TARGET / 'inner_export_recovery.json'

    def after_outer_cell(scope, index, work):
        if index == 12:
            original_stage = scope['run_stage']

            def run_stage(command, log, name, quiet=None):
                nonlocal restored
                if name != 'Public 0.465 pipeline':
                    return original_stage(command, log, name, quiet=quiet)
                runner_pin = sha256(original_runner(read(production.BASE / 'notebook.ipynb')).encode()).hexdigest()
                if (restored or Path(command[1]).name != 'runner.py' or sha(command[1]) != runner_pin
                        or command[3] != INNER_PIN or sha(command[2]) != INNER_PIN
                        or not os.path.samefile(command[4], work)
                        or list(scope['SAMPLE_IDS']) != fresh['active_ids']):
                    raise ValueError('Frozen inner command or input changed')
                restore(work, cold_work, evidence)
                seconds = evidence['original_inner_seconds']
                scope['NB_T0'] -= seconds
                scope['STAGE_MARKS'][name] = []
                scope['STAGES'].append((name, seconds, 'ok'))
                evidence.update(status='verified_inner_artifacts_reused', branch_wrapper_sha256=sha(SCRIPT),
                                inner_console_returncode=1, executed_inner_again=False,
                                stage_timestamps_available_in_original_log=False)
                save(checkpoint, evidence)
                restored = True
                print('Verified and restored finished C2 inner candidate exports', flush=True)
                return seconds

            scope['run_stage'] = run_stage
        hook(scope, index, work)

    observer.after_outer_cell = after_outer_cell
    try:
        proof = production.replay(TARGET)
    finally:
        observer.after_outer_cell = hook
    if not restored or proof['status'] != 'completed_shared_head':
        raise ValueError('Verified inner restore and production outer head are both required')
    proof.update(production_spans_checkpoint_and_continuation=True, checkpoint_replay=evidence,
                 inner_export_recovery_sha256=sha(checkpoint))
    save(TARGET / 'verification.json', proof)


def worker(attempt):
    state = dict(status='running', stage='prepare_outer_recovery', started_at_utc=now(),
                 code_sha256=sha(SCRIPT), source_run=SOURCE.relative_to(ROOT).as_posix(),
                 current_run=TARGET.relative_to(ROOT).as_posix())
    save(STATE, state)
    started = monotonic()
    try:
        env = 'source scripts/linux_env.sh && exec .venv-linux/bin/python -u '
        unprivileged = ['runuser', '-u', 'storm', '--', 'bash', '-lc']
        prepare = env + ('scripts/run_network_production_20261117.py --prepare --arm class2 --shared-head-stop '
                         f'--pool-mmap --ice-batch-limit 12 --panel-manifest {PANEL} --run-root {TARGET}')
        subprocess.run([*unprivileged, prepare], check=True, cwd=ROOT)
        bind_view(TARGET)
        state.update(stage='running_frozen_outer', updated_at_utc=now())
        save(STATE, state)
        tail = f'source scripts/linux_env.sh && export PYTHONPATH={TARGET / "resource_site"} && '
        tail += f'exec .venv-linux/bin/python -u {SCRIPT} --resume-outer --attempt {attempt}'
        with (TARGET / 'full_run.log').open('x', encoding='utf-8') as log:
            subprocess.run([*unprivileged, tail], check=True, cwd=ROOT, stdout=log,
                           stderr=subprocess.STDOUT, timeout=1800)
        state.update(status='shared_head_complete', stage='ready_for_tail',
                     shared_head_verification_sha256=sha(TARGET / 'verification.json'))
    except BaseException as error:
        state.update(status='failed_preserved', error=str(error), traceback=traceback.format_exc())
        raise
    finally:
        save(STATE, dict(state, updated_at_utc=now(), seconds=monotonic() - started))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--resume-outer', action='store_true')
    mode.add_argument('--worker', action='store_true')
    parser.add_argument('--attempt', type=int, default=2)
    args = parser.parse_args()
    if args.attempt <= 1:
        raise ValueError('Preserve the earlier test of the recovery adapter')
    TARGET = production.OUT / f'gate_validation_c2_outer_r{args.attempt}'
    STATE = REPORT / f'execution_after_inner_exit_r{args.attempt}.json'
    if args.resume_outer:
        resume_outer()
    elif args.worker:
        worker(args.attempt)
    else:
        if os.name != 'posix' or os.geteuid() != 0:
            raise RuntimeError('The existing WSL mount supervisor requires Linux root')
        with (REPORT / f'outer_recovery_launch_r{args.attempt}.log').open('x', encoding='utf-8') as log:
            process = subprocess.Popen([sys.executable, str(SCRIPT), '--worker', '--attempt', str(args.attempt)],
                                       cwd=ROOT, stdout=log,
                                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        print(json.dumps({'outer_recovery_pid': process.pid}), flush=True)
