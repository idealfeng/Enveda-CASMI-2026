"""Fresh pinned production diagnostics and SHA-bound network tail experiments.

Preparation and replay are separate. This never uploads or submits to Kaggle.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
BASE = ROOT / 'submission/optimization_20261109/mass_guarded_extlib'
NETWORK = ROOT / 'submission/public_network_20261117/champion_network'
OUT = ROOT / 'runs/network_followup_20261117'
PIN = '2bb94c91b176f95dfdff52f08781443ffee004c20d06aeb30efb14d0c0112fc7'
NETWORK_PIN = 'e8f5e733961da9d0030b0961712e67ff8953470f3ef52414431eb6432e79206a'
CANARY = 'cross_VXVNYCRICCVPTD'
MODULES = ['run_network_production_20261117.py', 'network_process_capture_20261117.py',
           'network_e2_pool_mmap_20261118.py',
           'run_champion_diagnostics_20261115.py', 'replay_champion_inner_20261115.py',
           'champion_stage_observer_20261115.py', 'champion_reference_masks_20261115.py']
FIELDS = ['molecule_id', 'spectrum_id', 'ms2_mzs', 'ms2_normalized_intensities',
          'base_peak_intensity', 'adduct', 'ionization_mode', 'instrument_type',
          'precursor_mz', 'collision_energy_orig', 'collision_energy_ev', 'collision_energy_orig_units']


def now(): return datetime.now(timezone.utc).isoformat()
def read(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    tmp.replace(path)


def inside(path):
    path = Path(path).resolve()
    if not path.is_relative_to(OUT) or path == OUT:
        raise ValueError('Run must be a child of runs/network_followup_20261117')
    return path


def cell_source(cell):
    return ''.join(cell['source']) if isinstance(cell['source'], list) else cell['source']


def manifest_file(panel, manifest, field, default):
    path = Path(manifest.get(field, default))
    path = path if path.is_absolute() else panel / path
    return path.resolve(strict=True)


def prepare(args):
    import pandas as pd
    import pyarrow.parquet as pq
    if os.name != 'posix':
        raise RuntimeError('Prepare this D-backed Linux production view under WSL')
    run = inside(args.run_root)
    if run.exists(): raise FileExistsError('Preserve previous attempt: ' + str(run))
    if sha(BASE / 'notebook.ipynb') != PIN or sha(NETWORK / 'notebook.ipynb') != NETWORK_PIN:
        raise ValueError('Frozen production source differs')
    old_book, new_book = read(BASE / 'notebook.ipynb'), read(NETWORK / 'notebook.ipynb')
    if old_book['cells'][:32] != new_book['cells'][:32]:
        raise ValueError('Network baseline shared first32cells no longer identical')
    manifest_path = (ROOT / 'runs/validation_pilot_v2_20261104/manifest.json'
                     if args.canary_old48 else Path(args.panel_manifest)).resolve(strict=True)
    panel, manifest = manifest_path.parent, read(manifest_path)
    for name, pin in manifest.get('artifact_sha256', {}).items():
        if sha(panel / name) != pin: raise ValueError('Panel artifact changed: ' + name)
    queries_path = manifest_file(panel, manifest, 'queries_file', 'queries.parquet')
    exclusion_rows = manifest_file(panel, manifest, 'query_duplicate_exclusion_rows_file',
                                   'query_duplicate_exclusion_rows.parquet') if args.arm == 'class1' else manifest_file(
                                       panel, manifest, 'reference_exclusion_rows_file', 'class2_exclusion_rows.parquet')
    exclusion_keys = manifest_file(panel, manifest, 'reference_exclusion_keys_file', 'class2_exclusion_keys.json')
    truth = manifest_file(panel, manifest, 'truth_file', 'truth.csv')
    queries = pd.read_parquet(queries_path)
    if 'source_row' not in queries: raise ValueError('Mask control queries require source_row')
    selected = queries.loc[queries.molecule_id.eq(CANARY)] if args.canary_old48 else queries
    if selected.empty: raise ValueError('Selected cohort is empty')
    ids = selected.molecule_id.astype(str).drop_duplicates().tolist()
    source_keys = read(exclusion_keys)['blocked_official_identities']
    if not source_keys: raise ValueError('Explicit cohort identity exclusions are required')
    run.mkdir(parents=True)
    view = run / 'kaggle'; inp = view / 'input'; work = view / 'working'
    inp.mkdir(parents=True); work.mkdir()
    for item in read(BASE / 'kernel-metadata.json')['dataset_sources']:
        owner, slug, version = item.split('/')
        asset = ROOT / 'assets/kaggle' / owner / slug / ('v' + version)
        if not asset.is_dir(): raise FileNotFoundError(asset)
        for folder, dirs, files in os.walk(asset, followlinks=False):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            target = inp / slug / Path(folder).relative_to(asset); target.mkdir(parents=True, exist_ok=True)
            for name in files:
                if not name.endswith('.pyc'): os.link((Path(folder) / name).resolve(), target / name)
    comp = inp / 'enveda-CASMI26-molecule-id-mass-spectra'; comp.mkdir()
    selected[FIELDS].to_parquet(comp / 'test.parquet', index=False)
    pd.DataFrame(dict(molecule_id=ids, smiles=['C'] * len(ids))).to_csv(comp / 'sample_submission.csv', index=False)
    train = ROOT / 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'
    (comp / 'train.parquet').symlink_to(train)
    config = dict(schema_version=1, pipeline='champion0488_shared_for0492', reference_mode=args.arm,
                  work_root=str(work), run_root=str(run), queries_file=str(queries_path),
                  inference_queries_file=str(comp / 'test.parquet'), truth_control_file=str(truth),
                  active_ids=ids, processed_molecules=len(ids), base_train_rows=pq.ParquetFile(train).metadata.num_rows,
                  shared_spec_cache=str(ROOT / 'runs/shared_spec_cache'), e2_workers=1,
                  exclusion_rows_file=str(exclusion_rows), exclusion_keys_file=str(exclusion_keys),
                  blocked_official_identities=source_keys, original_notebook_sha256=PIN,
                  network_notebook_sha256=NETWORK_PIN, panel_manifest=str(manifest_path),
                  panel_manifest_sha256=sha(manifest_path), query_test_sha256=sha(comp / 'test.parquet'),
                  query_columns=FIELDS, canary_only=args.canary_old48, labels_in_inference_test=False,
                  shared_head_stop=args.shared_head_stop, legacy_pretrained_exposure=True,
                  pool_mmap=bool(args.pool_mmap),
                  changed_model_weights=False, produre_experiments_rerun=False, new_public_score=None,
                  cohort_policy='All frozen panel identities excluded from every measured reference in C2; C1 removes frozen panel query content duplicates. Canary retains the full original48 mask.',
                  original_budget_retained=True, new_training=False)
    if args.resume_from:
        config['resume_from'] = str(inside(args.resume_from))
    if args.recover_ice:
        config['recover_ice'] = True
    if args.ice_batch_limit:
        config['ice_batch_limit'] = args.ice_batch_limit
    if args.c2_gl_checkpoint:
        config['c2_gl_checkpoint'] = str(inside(args.c2_gl_checkpoint))
    save(run / 'configuration.json', config)
    site = run / 'resource_site'; site.mkdir()
    (site / 'sitecustomize.py').write_text(
        'import os,sys\nos.cpu_count=lambda:4\nsys.path[:0]=' + repr([
            str(ROOT / '.cache/rdkit-official-linux-2026033'), str(ROOT), str(ROOT / 'scripts')]) + '\n', encoding='utf-8')
    modules = list(MODULES)
    if args.resume_from:
        from restore_network_checkpoint_20261118 import seal
        seal(args.resume_from, run)
        modules.append('restore_network_checkpoint_20261118.py')
    if args.recover_ice:
        modules.extend(['recover_network_ice_20261118.py', 'reuse_network_gl_checkpoint_20261118.py'])
    if args.c2_gl_checkpoint:
        modules.extend(['reuse_c2_ice_20261118.py', 'recover_network_gl_20261118.py',
                        'reuse_network_gl_checkpoint_20261118.py'])
    pins = {name: sha(ROOT / 'scripts' / name) for name in modules}
    save(run / 'preparation.json', dict(status='prepared_not_executed', created_at_utc=now(),
         configuration_sha256=sha(run / 'configuration.json'), source_pins=pins,
         resource_helper_sha256=sha(ROOT / 'validation/e2_resources.py'),
         panel_artifacts={str(p): sha(p) for p in (manifest_path, queries_path, exclusion_rows, exclusion_keys, truth)},
         original_notebook_sha256=PIN, network_notebook_sha256=NETWORK_PIN,
         query_ids=ids, spectra=len(selected), labels_in_inference_test=False, no_cached_scores=not bool(args.resume_from),
         resume_checkpoint_sha256=sha(run / 'resume_checkpoint.json') if args.resume_from else None,
         stage_scope='shared_head_0_to31' if args.shared_head_stop else 'complete0488_0_to32',
         resource_adaptations=['cpu_count=4', 'all E2 workers=1', 'existing allocator release and verified mmap cache'],
         view=str(view), pretrained_exposure=True))
    return dict(status='prepared_not_executed', run_root=str(run), queries=len(ids), spectra=len(selected))


def validate(run):
    run = inside(run); prep = read(run / 'preparation.json'); cfg = read(run / 'configuration.json')
    if sha(run / 'configuration.json') != prep['configuration_sha256']: raise ValueError('Frozen config changed')
    if sha(BASE / 'notebook.ipynb') != PIN or sha(NETWORK / 'notebook.ipynb') != NETWORK_PIN:
        raise ValueError('Frozen notebook changed')
    for name, pin in prep['source_pins'].items():
        if sha(ROOT / 'scripts' / name) != pin: raise ValueError('Prepared script changed: ' + name)
    for name, pin in prep['panel_artifacts'].items():
        if sha(name) != pin: raise ValueError('Panel source changed: ' + name)
    if sha(ROOT / 'validation/e2_resources.py') != prep['resource_helper_sha256']:
        raise ValueError('Resource helper changed')
    if sha(cfg['inference_queries_file']) != cfg['query_test_sha256']: raise ValueError('Query input changed')
    if cfg.get('resume_from') and sha(run / 'resume_checkpoint.json') != prep['resume_checkpoint_sha256']:
        raise ValueError('Resume checkpoint changed')
    return cfg, prep


def with_ab_filter(text, config):
    needle = '_external_spec.loader.exec_module(_external_overlay)'
    if text.count(needle) != 1: raise ValueError('AB installation marker changed')
    return text.replace(needle, needle + '\n    from champion_reference_masks_20261115 import install_ab_observer_filter\n    install_ab_observer_filter(' + repr(str(config)) + ',_external_overlay)', 1)


def inner(args):
    from network_process_capture_20261117 import capture_subprocesses
    source = ROOT / 'scripts/replay_champion_inner_20261115.py'
    sys.argv = [str(source), str(args.inner_source), args.expected_sha, str(args.inner_root)]
    config = read(os.environ['CASMI_CHAMPION_DIAGNOSTIC_CONFIG'])
    if config.get('resume_from'):
        from restore_network_checkpoint_20261118 import run_inner
        config_path = Path(os.environ['CASMI_CHAMPION_DIAGNOSTIC_CONFIG'])
        with capture_subprocesses(args.inner_root, 'inner'):
            return run_inner(args.inner_source, args.expected_sha, args.inner_root, config_path)
    if config.get('pool_mmap'):
        import replay_champion_inner_20261115 as legacy
        original_patch = legacy.patch_engine2_observer
        def install_bounded_pool(path, root, config_path):
            original_patch(path, root, config_path)
            path = Path(path)
            text = path.read_text(encoding='utf-8')
            marker = '    from validation.e2_resources import install as _champion_e2_resources'
            if text.count(marker) != 1:
                raise ValueError('E2 resource installation marker changed')
            hook = ('    from network_e2_pool_mmap_20261118 import install as _network_pool_mmap\n'
                    '    _network_pool_mmap(E, ' + repr(str(config_path)) + ', block_rows=4096)\n')
            text = text.replace(marker, hook + marker, 1)
            compile(text, str(path), 'exec')
            path.write_text(text, encoding='utf-8')
        legacy.patch_engine2_observer = install_bounded_pool
    with capture_subprocesses(args.inner_root, 'inner'):
        if not config.get('ice_batch_limit'):
            return runpy.run_path(str(source), run_name='__main__')
        import subprocess
        original_run = subprocess.run

        def run_with_ice_batch_limit(command, *args, **kwargs):
            if (isinstance(command, (list, tuple)) and len(command) >= 2
                    and Path(str(command[1])).name == 'ice_runner.py'):
                if '--bs' in command or '--chunk-jobs' in command:
                    raise ValueError('Original ICE already specifies batching options')
                command = [*command, '--bs', str(config['ice_batch_limit']), '--chunk-jobs', '1000']
                print(f"ICE max batch {config['ice_batch_limit']}, checkpoint jobs 1000", flush=True)
            return original_run(command, *args, **kwargs)

        subprocess.run = run_with_ice_batch_limit
        try:
            return runpy.run_path(str(source), run_name='__main__')
        finally:
            subprocess.run = original_run


def replay(run):
    from network_process_capture_20261117 import capture_subprocesses, process_identity
    from build_generation_variant_20261112_r3 import original_runner
    from champion_stage_observer_20261115 import after_outer_cell, finish
    from champion_reference_masks_20261115 import assert_installation_complete
    cfg, prep = validate(run); work = Path(cfg['work_root'])
    if not Path('/kaggle').is_mount() or not os.path.samefile('/kaggle/working', work):
        raise ValueError('Intended D-backed view must be bound to /kaggle')
    if (work / 'submission.csv').exists(): raise FileExistsError('Fresh replay required')
    os.environ['KAGGLE_IS_COMPETITION_RERUN'] = '1'; os.environ['MPLBACKEND'] = 'Agg'
    os.environ['CASMI_CHAMPION_DIAGNOSTIC_CONFIG'] = str(run / 'configuration.json')
    sources = run / 'executed_sources'; sources.mkdir(exist_ok=False)
    for name in prep['source_pins']: shutil.copy2(ROOT / 'scripts' / name, sources / name)
    book = read(BASE / 'notebook.ipynb')
    runner_pin = hashlib.sha256(original_runner(book).encode()).hexdigest()
    scope = {'__name__': '__main__'}; marks = []; started = time.monotonic()
    save(run / 'launch_bindings.json', dict(started_at_utc=now(), process=process_identity(os.getpid()),
         source_pins=prep['source_pins'], configuration_sha256=prep['configuration_sha256'], new_public_score=None))
    try:
        with capture_subprocesses(work, 'outer'):
            for i, cell in enumerate(book['cells']):
                if cell['cell_type'] != 'code': continue
                if cfg['shared_head_stop'] and i > 31: break
                text = cell_source(cell)
                if i == 32: text = with_ab_filter(text, run / 'configuration.json')
                print('NETWORK PRODUCTION OUTER', i, 'START', flush=True); tick = time.monotonic()
                exec(compile(text, f'network_production_outer_cell_{i}', 'exec'), scope)
                if i == 12:
                    original_run_stage = scope['run_stage']
                    def run_stage(command, log, name, quiet=None):
                        if len(command) > 1 and Path(command[1]).name == 'runner.py':
                            if sha(command[1]) != runner_pin: raise ValueError('Original inner runner changed')
                            command = [command[0], str(Path(__file__).resolve()), '--inner-source', command[2],
                                       '--expected-sha', command[3], '--inner-root', command[4]]
                        return original_run_stage(command, log, name, quiet=quiet)
                    scope['run_stage'] = run_stage
                after_outer_cell(scope, i, work)
                marks.append(dict(cell=i, seconds=time.monotonic() - tick))
                save(run / 'progress.json', dict(status='running', last_complete_outer_cell=i,
                     marks=marks, seconds=time.monotonic() - started))
                print('NETWORK PRODUCTION OUTER', i, 'DONE', flush=True)
        required = ['batch_variant_audit.json', 'guarded_tail_audit.json']
        if not cfg['shared_head_stop']: required.append('external_overlay_audit.json')
        audits = {name: read(work / name) for name in required}
        if not all(a['status'] == 'passed' and a['mode'] == 'hidden_full' and all(a['checks'].values()) for a in audits.values()):
            raise ValueError('Original production audit failed')
        if sha(work / 'submission.csv') != audits[required[-1]]['csv_sha256']:
            raise ValueError('Final CSV not bound to last completed original stage')
        stages = {name: scope.get(name) for name in ('PIPELINE_DONE', 'NEURAL_OK', 'OUTSIDERS_OK', 'CONSENSUS_OK')}
        if not all(stages.get(n) is True for n in ('PIPELINE_DONE', 'NEURAL_OK', 'CONSENSUS_OK')):
            raise ValueError('Required production stage silently degraded')
        isolation = None if cfg['shared_head_stop'] else assert_installation_complete(run / 'configuration.json')
        finish(scope, work, 'outer')
        head = work / 'shared_head.csv'
        source_head = work / 'submission_external_control.csv' if not cfg['shared_head_stop'] else work / 'submission.csv'
        if sha(source_head) != audits['guarded_tail_audit.json']['csv_sha256']:
            raise ValueError('Shared head source not bound')
        shutil.copy2(source_head, head)
        payload = {name: sha(work / name) for name in ['shared_head.csv', 'batch_variant_audit.json',
                   'guarded_tail_audit.json', 'frozen_candidate_evidence.parquet']}
        validate(run)
        result = dict(status='completed_shared_head' if cfg['shared_head_stop'] else 'completed_original0488_full_csv',
             original_notebook_sha256=PIN, network_notebook_sha256=NETWORK_PIN,
             completed_at_utc=now(), seconds=time.monotonic() - started,
             source_pins=prep['source_pins'], configuration_sha256=prep['configuration_sha256'],
             query_sha256=cfg['query_test_sha256'], shared_artifacts=payload,
             original_audits=audits, stage_flags=stages, original_stage_summary=scope.get('STAGES'),
             isolation_installation=isolation, marks=marks, output_sha256=sha(work / 'submission.csv'),
             shared_head_csv_sha256=sha(head), canary_only=cfg['canary_only'],
             full_parent_initialization_executed=True, new_public_score=None,
             production_spans_checkpoint_and_continuation=bool(cfg.get('resume_from')),
             checkpoint_replay=(read(run / 'ice_input_replay.json') if cfg.get('resume_from') else None),
             ice_recovery_sha256=sha(run / 'ice_recovery_progress.json') if cfg.get('recover_ice') else None,
             c2_score_reuse_sha256=({name: sha(run / name) for name in
                   ('c2_ice_reuse.json', 'gl_input_replay.json')} if cfg.get('c2_gl_checkpoint') else None),
             pretrained_exposure=True, efficacy_measured=False,
             note='Completion still requires separate reference/coverage and official-identity evaluation audits.')
        save(run / 'verification.json', result)
        return result
    except BaseException as error:
        save(run / 'failure.json', dict(status='failed_preserved', exception=type(error).__name__,
             message=str(error), traceback=traceback.format_exc(), marks=marks,
             seconds=time.monotonic() - started, new_public_score=None))
        raise


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prepare', action='store_true'); p.add_argument('--arm', choices=['class1', 'class2'], default='class2')
    p.add_argument('--canary-old48', action='store_true'); p.add_argument('--panel-manifest', type=Path)
    p.add_argument('--run-root', type=Path); p.add_argument('--shared-head-stop', action='store_true')
    p.add_argument('--pool-mmap', action='store_true', help='NEW revisions only: bounded original-kernel pool FP storage')
    p.add_argument('--resume-from', type=Path, help='Restore a verified pre-ICE checkpoint in a fresh prepared run')
    p.add_argument('--recover-ice', action='store_true', help='Complete C1 ICE from its verified committed chunks')
    p.add_argument('--ice-batch-limit', type=int, choices=[12], help='Reduce the original ICE prediction batch on a fresh panel run')
    p.add_argument('--c2-gl-checkpoint', type=Path, help='Reuse complete C2 ICE and independently completed GL with matched inputs')
    p.add_argument('--inner-source', type=Path); p.add_argument('--expected-sha'); p.add_argument('--inner-root', type=Path)
    return p


def main():
    args = parser().parse_args()
    if args.inner_source:
        if not args.expected_sha or not args.inner_root: raise ValueError('Inner source binding required')
        return inner(args)
    if not args.run_root:
        args.run_root = OUT / (('canary_' + args.arm + '_r3') if args.canary_old48 else ('panel_' + args.arm + '_r1'))
    args.run_root = inside(args.run_root)
    if args.prepare:
        if not args.canary_old48 and args.panel_manifest is None: raise ValueError('Explicit panel manifest required')
        if args.recover_ice and (not args.resume_from or args.arm != 'class1' or args.ice_batch_limit):
            raise ValueError('ICE checkpoint recovery is only for the resumed C1 arm')
        if args.c2_gl_checkpoint and (not args.resume_from or args.arm != 'class2' or args.ice_batch_limit != 12):
            raise ValueError('C2 output reuse requires the resumed class2 arm and the original ICE batch setting')
        return prepare(args)
    return replay(args.run_root)


if __name__ == '__main__':
    result = main()
    if result is not None: print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
