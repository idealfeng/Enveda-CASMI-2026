"""Restore the frozen candidate state and validated scoring checkpoints."""

import json
import re
import shutil
from pathlib import Path

import champion_stage_observer_20261115 as observer
from run_network_production_20261117 import OUT, ROOT, read, save, sha

EVIDENCE = (
    'eng_lists.json', 'pc_lists.json', 'engine2_process.json', 'pubchem_process.json',
    'champion_e1_mask_install.json', 'champion_e2_mask_install.json',
    'champion_pubchem_mask_install.json', 'validation_e1_reference_audit.json',
    'validation_e2_reference_audit.json', 'validation_e2_resource_policy.json',
    'champion_stage_observer/inner/cell_039_after.json',
    'champion_stage_observer/inner/cell_041_before.json', 'submission_pipeline.log',
    'p2s_code/frozen_0465.ipynb', 'ice_work/ice_in.json',
)
RUNTIME_EVIDENCE = EVIDENCE[:10]


def same_setup(parent, config):
    new = {k: v for k, v in config.items() if k not in {'resume_from', 'recover_ice', 'c2_gl_checkpoint'}}
    for field in ('work_root', 'run_root', 'inference_queries_file'):
        new[field] = parent[field]
    if new != parent:
        raise ValueError('Checkpoint and resumed runs require identical recipe and panel configuration')


def seal(parent, run):
    parent = Path(parent).resolve(strict=True)
    resumed = read(run / 'configuration.json')
    if parent == OUT / 'panel_class1_r1':
        interrupted = read(parent / 'interruption_readback.json')
        if interrupted['status'] != 'interrupted_by_host_restart_not_running' or resumed.get('c2_gl_checkpoint'):
            raise ValueError('Checkpoint is not bound to the interrupted C1 run')
    elif parent == OUT / 'panel_class2_r1' and resumed.get('c2_gl_checkpoint'):
        stopped = read(parent / 'supervisor_result.json')
        if (stopped.get('status'), stopped.get('returncode')) != ('resource_guard_abort', -15) or (parent / 'verification.json').exists():
            raise ValueError('Checkpoint is not bound to the C2 memory-protection stop')
    else:
        raise ValueError('Unsupported checkpoint source')
    prep = read(parent / 'preparation.json')
    cfg = read(parent / 'configuration.json')
    same_setup(cfg, resumed)
    if sha(parent / 'configuration.json') != prep['configuration_sha256']:
        raise ValueError('Parent configuration changed')
    if sha(cfg['inference_queries_file']) != cfg['query_test_sha256']:
        raise ValueError('Parent test rows changed')
    for name, pin in prep['source_pins'].items():
        if sha(parent / 'executed_sources' / name) != pin:
            raise ValueError('Parent executed source differs: ' + name)
    for path, pin in prep['panel_artifacts'].items():
        if sha(path) != pin:
            raise ValueError('Parent panel artifact differs: ' + path)
    w = Path(cfg['work_root'])
    before = read(w / EVIDENCE[11])
    after = read(w / EVIDENCE[10])
    ids = set(cfg['active_ids'])
    if (before['lists'] != after['lists'] or before['flags'] != {'IS_RERUN': True}
            or set(before['processed_ids']) != ids or len(ids) != 200):
        raise ValueError('Pre-ICE observer snapshots disagree')
    for name, key, process in [('eng_lists.json', 'ENG', 'engine2'), ('pc_lists.json', 'PC', 'pubchem')]:
        data = read(w / name)
        if (read(w / f'{process}_process.json')['returncode'] != 0 or set(data) != ids
                or observer._clean(data) != before['lists'][key]):
            raise ValueError('Original completed candidate channel differs: ' + process)
    for mid, entry in before['lists']['BASE'].items():
        if (len(entry) != 5 or not isinstance(entry[2], (float, int))
                or not all(isinstance(s, str) for s in entry[0] + entry[1] + entry[4])
                or not all(isinstance(s, (float, int)) for s in entry[3])
                or len({len(entry[i]) for i in (0, 1, 3, 4)}) != 1
                or entry[0] != before['lists']['BASE_TAIL_CANDIDATES'][mid]):
            raise ValueError('Unexpected saved E1 candidate state: ' + mid)
    log = (w / 'submission_pipeline.log').read_text(encoding='utf-8')
    if not re.search(r'200/200 molecules.*\nerrors 0 \| popularity re-ranked lists \d+\nPIPELINE CELL 39 DONE', log):
        raise ValueError('Missing successful E1 loop completion')
    receipt = {'source_run': str(parent), 'checkpoint_cell': 39,
               'source_preparation_sha256': sha(parent / 'preparation.json'),
               'source_configuration_sha256': prep['configuration_sha256'],
               'query_test_sha256': cfg['query_test_sha256'],
               'files': {name: sha(w / name) for name in EVIDENCE},
               'ice_scoring': 'rerun original ICE and GL from regenerated input',
               'reused_candidate_stages': ['E2', 'PubChem', 'E1']}
    if resumed.get('recover_ice'):
        from recover_network_ice_20261118 import CHECKPOINT, seal_ice
        from reuse_network_gl_checkpoint_20261118 import seal_gl_n1
        receipt['ice_checkpoint'] = seal_ice(run, receipt['files']['ice_work/ice_in.json'])
        receipt['gl_n1_checkpoint'] = seal_gl_n1(OUT / CHECKPOINT / 'kaggle/working')
        receipt['ice_scoring'] = 'recover committed ICE queries and score the remaining queries in smaller GPU batches'
    if resumed.get('c2_gl_checkpoint'):
        from recover_network_gl_20261118 import seal_c2_gl
        from reuse_c2_ice_20261118 import seal_c2_ice
        if cfg['reference_mode'] != 'class2':
            raise ValueError('C2 scoring reuse requires the frozen class2 mask')
        receipt['c2_ice_checkpoint'] = seal_c2_ice(w)
        receipt['c2_gl_checkpoint'] = seal_c2_gl(w, resumed['c2_gl_checkpoint'])
        receipt['ice_scoring'] = 'reuse complete C2 ICE from the interrupted run after matching the regenerated input'
        receipt['gl_scoring'] = 'reuse complete C2 GL from the independent original-driver run after matching the regenerated input'
    save(run / 'resume_checkpoint.json', receipt)
    return receipt


def run_inner(source, expected, root, config_path):
    import os
    import sys
    import time
    from IPython.display import display

    run = config_path.parent
    receipt = read(run / 'resume_checkpoint.json')
    parent = Path(receipt['source_run'])
    cfg = read(config_path)
    old_config = read(parent / 'configuration.json')
    same_setup(old_config, cfg)
    old = Path(old_config['work_root'])
    if (sha(parent / 'preparation.json') != receipt['source_preparation_sha256']
            or sha(parent / 'configuration.json') != receipt['source_configuration_sha256']
            or sha(source) != expected or sha(source) != receipt['files']['p2s_code/frozen_0465.ipynb']
            or sha(cfg['inference_queries_file']) != receipt['query_test_sha256']):
        raise ValueError('Checkpoint source or inputs changed')
    for name, pin in receipt['files'].items():
        if sha(old / name) != pin:
            raise ValueError('Saved checkpoint file changed: ' + name)
    for name in RUNTIME_EVIDENCE:
        shutil.copyfile(old / name, root / name)
    snapshot = read(old / EVIDENCE[11])
    old_ice_input = read(old / 'ice_work/ice_in.json')
    os.chdir(root)
    sys.path.insert(0, str(source.parent.resolve()))
    scope = {'__name__': '__main__', 'display': display}
    started = time.monotonic()
    for i, cell in enumerate(read(source)['cells']):
        if cell['cell_type'] != 'code':
            continue
        text = ''.join(cell['source'])
        print('RESUMED PIPELINE CELL', i, 'START', flush=True)
        observer.before_cell(scope, i, root)
        if i == 32:
            scope['ENG'] = read(root / 'eng_lists.json')
        elif i == 34:
            scope['PC'] = read(root / 'pc_lists.json')
        elif i == 36:
            sys.path.insert(0, scope['V4CODE'])
        elif i == 37:
            import torch
            from casmi import chem
            scope.update(torch=torch, chem=chem, dev='cuda' if torch.cuda.is_available() else 'cpu',
                         V=None, E=None, bank=None)
        elif i == 39:
            preamble, marker, _ = text.partition('BASE, n_err = {}, 0')
            if not marker:
                raise ValueError('Frozen E1 preamble marker changed')
            exec(compile(preamble, 'resumed_e1_query_preamble', 'exec'), scope)
            ordered_ids = [str(mid) for mid, _ in scope['mols']]
            if ordered_ids != snapshot['processed_ids']:
                raise ValueError('Frozen E1 query order changed')
            scope.update(BASE={mid: tuple(snapshot['lists']['BASE'][mid]) for mid in ordered_ids},
                         BASE_TAIL_CANDIDATES=snapshot['lists']['BASE_TAIL_CANDIDATES'], n_err=0)
        else:
            if i == 41:
                marker = '    _claw_preseed_site(ICE_PKG,'
                if text.count(marker) != 1:
                    raise ValueError('ICE entry marker changed')

                def assert_ice_input(items):
                    if items != old_ice_input:
                        raise ValueError('Regenerated ICE spectra, candidates, or order differ from the original')
                    save(run / 'ice_input_replay.json', {'status': 'matched_original',
                         'original_sha256': receipt['files']['ice_work/ice_in.json'], 'queries': len(items),
                         'candidates': sum(len(item['cands']) for item in items)})

                scope['_assert_checkpoint_ice_input'] = assert_ice_input
                text = text.replace(marker, '    _assert_checkpoint_ice_input(items)\n' + marker, 1)
                if cfg.get('recover_ice'):
                    from recover_network_ice_20261118 import CHECKPOINT, install_recovery
                    from reuse_network_gl_checkpoint_20261118 import install_gl_n1
                    text = install_recovery(text, scope, run, receipt['ice_checkpoint'])
                    text = install_gl_n1(text, scope, OUT / CHECKPOINT / 'kaggle/working', receipt['gl_n1_checkpoint'])
                if cfg.get('c2_gl_checkpoint'):
                    from recover_network_gl_20261118 import install_c2_gl
                    from reuse_c2_ice_20261118 import install_c2_ice
                    text = install_c2_ice(text, scope, run, old, receipt['c2_ice_checkpoint'])
                    text = install_c2_gl(text, scope, run, old, cfg['c2_gl_checkpoint'], receipt['c2_gl_checkpoint'])
            exec(compile(text, f'resumed_inner_cell_{i}', 'exec'), scope)
            if i == 41 and not (run / 'ice_input_replay.json').is_file():
                raise RuntimeError('Resumed ICE did not reach the saved input check')
            if i == 41 and cfg.get('c2_gl_checkpoint'):
                for name, status in (('c2_ice_reuse.json', 'reused_complete_c2_ice'),
                                     ('gl_input_replay.json', 'matched_original')):
                    if read(run / name)['status'] != status:
                        raise RuntimeError('C2 replay did not complete: ' + name)
        if i == 37:
            observer._snapshot(scope, i, root, 'inner', 'after')
        else:
            observer.after_cell(scope, i, root)
        print('RESUMED PIPELINE CELL', i, 'DONE', flush=True)
    if 'candidate_promotion_evidence' not in scope:
        raise ValueError('Missing frozen candidate promotion fix')
    from export_evidence import export
    export(scope, root)
    save(root / 'execution_receipt.json', dict(source_sha256=expected, mode='checkpoint_resume',
         is_full_run=bool(scope['IS_RERUN']), processed_molecules=int(scope['te'].molecule_id.nunique()),
         seconds=time.monotonic()-started, new_model_weights=False,
         restored_checkpoint_sha256=sha(run / 'resume_checkpoint.json'),
         ice_input_replay_sha256=sha(run / 'ice_input_replay.json')))
