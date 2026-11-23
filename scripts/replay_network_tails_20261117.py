"""Replay A/B/C tails from one completed SHA-bound, reference-isolated head output.

This does not rebuild engines or read evaluation truth. Reference masks may use
the separately declared identity control metadata exactly as in the shared run.
"""
from pathlib import Path
from collections import Counter
from contextlib import redirect_stdout, redirect_stderr
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / '.cache/rdkit-official-linux-2026033'), str(ROOT), str(ROOT / 'scripts')]
from run_network_production_20261117 import BASE, NETWORK, inside, validate, read, save, sha, cell_source, with_ab_filter, now


def execute(text, name, scope, out):
    source = out / (name + '.py')
    source.write_text(text, encoding='utf-8')
    started = time.monotonic()
    with (out / (name + '.stdout.log')).open('x', encoding='utf-8') as stdout, (out / (name + '.stderr.log')).open('x', encoding='utf-8') as stderr:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exec(compile(text, str(source), 'exec'), scope)
    return dict(name=name, source_sha256=sha(source), elapsed_seconds=time.monotonic() - started)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-root', required=True, type=Path)
    args = p.parse_args(); run = inside(args.run_root)
    cfg, prep = validate(run)
    shared_path = run / 'verification.json'; shared = read(shared_path)
    if shared.get('status') not in ('completed_shared_head', 'completed_original0488_full_csv'):
        raise ValueError('A completed genuine production head is required')
    if shared.get('full_parent_initialization_executed') is not True:
        raise ValueError('Tail-only input cannot stand in for production initialization')
    if shared.get('configuration_sha256') != prep['configuration_sha256'] or shared.get('query_sha256') != cfg['query_test_sha256']:
        raise ValueError('Shared source/query/configuration binding differs')
    work = Path(cfg['work_root'])
    for name, pin in shared['shared_artifacts'].items():
        if sha(work / name) != pin: raise ValueError('Shared stage artifact changed: ' + name)
    required_masks = ['champion_e1_mask_install.json', 'champion_e2_mask_install.json',
                      'champion_pubchem_mask_install.json', 'validation_e1_reference_audit.json',
                      'validation_e2_reference_audit.json']
    for name in required_masks:
        if not (work / name).is_file(): raise FileNotFoundError('Incomplete shared mask evidence: ' + name)
    original_head = read(work / 'guarded_tail_audit.json')
    if sha(work / 'shared_head.csv') != original_head['csv_sha256']:
        raise ValueError('Shared head CSV does not bind original head audit')
    import pandas as pd
    import numpy as np
    import rdkit
    if rdkit.__version__ != '2026.03.3': raise RuntimeError('Official RDKit2026.03.3 required')
    old_book, net_book = read(BASE / 'notebook.ipynb'), read(NETWORK / 'notebook.ipynb')
    tails = run / 'tails'; tails.mkdir(exist_ok=False)
    started = time.monotonic()
    report = dict(status='running', started_at_utc=now(),
                  shared_run_verification_sha256=sha(shared_path),
                  shared_head_csv_sha256=sha(work / 'shared_head.csv'),
                  query_sha256=cfg['query_test_sha256'], configuration_sha256=prep['configuration_sha256'],
                  source_pins={str(Path(__file__).relative_to(ROOT)): sha(__file__),
                               'original_notebook': sha(BASE / 'notebook.ipynb'),
                               'network_notebook': sha(NETWORK / 'notebook.ipynb'),
                               **{name: pin for name, pin in prep['source_pins'].items()}},
                  shared_isolation_evidence={name: sha(work / name) for name in required_masks},
                  reference_mode=cfg['reference_mode'], arms={},
                  full_parent_initialization_executed_in_shared_run=True, tail_only_replay=True,
                  labels_used_for_candidate_ranking=False, efficacy_measured=False,
                  pretrained_exposure=True, new_public_score=None)
    save(tails / 'progress.json', report)
    try:
        for label in ('A', 'B', 'C'):
            out = tails / label; out.mkdir(); code = out / 'p2s_code'; code.mkdir()
            arm_cfg = dict(cfg, work_root=str(out), run_root=str(out),
                           shared_source_run_root=str(run), diagnostic_tail_arm=label)
            config_path = out / 'configuration.json'; save(config_path, arm_cfg)
            for name in ['batch_variant_audit.json', 'guarded_tail_audit.json', 'frozen_candidate_evidence.parquet']:
                shutil.copy2(work / name, out / name)
            shutil.copy2(work / 'shared_head.csv', out / 'submission.csv')
            head_file_pin = sha(out / 'guarded_tail_audit.json')
            mass = read(out / 'batch_variant_audit.json'); head = read(out / 'guarded_tail_audit.json')
            scope = dict(ROOT=out, INPUT=work.parent / 'input',
                         COMP=Path(cfg['inference_queries_file']).parent, CODE=code,
                         IS_RERUN=True, RUN_PIPELINE=True, PIPELINE_DONE=True,
                         SAMPLE_IDS=cfg['active_ids'], BATCH_VARIANT_AUDIT=mass,
                         GUARDED_TAIL_AUDIT=head, Path=Path, json=json, hashlib=hashlib,
                         shutil=shutil, pd=pd, np=np, Counter=Counter)
            steps = []
            if label == 'B':
                steps.append(execute(cell_source(net_book['cells'][32]), 'cell32_network', scope, out))
                steps.append(execute(with_ab_filter(cell_source(net_book['cells'][33]), config_path), 'cell33_AB', scope, out))
                steps.append(execute(cell_source(net_book['cells'][34]), 'cell34_chain_observer', scope, out))
            else:
                steps.append(execute(with_ab_filter(cell_source(old_book['cells'][32]), config_path), 'cell32_AB', scope, out))
                if label == 'C':
                    diagnostic_recipe = dict(
                        schema_version=1, arm='C', branch='diagnostic_network_after_AB',
                        method='Fixed original network applied after the unchanged guarded AB',
                        parent_pipeline='shared head -> original guarded AB',
                        parent_csv_sha256=scope['EXTERNAL_OVERLAY_AUDIT']['csv_sha256'],
                        shared_head_csv_sha256=report['shared_head_csv_sha256'],
                        query_sha256=cfg['query_test_sha256'],
                        shared_configuration_sha256=prep['configuration_sha256'],
                        reference_mode=cfg['reference_mode'],
                        network=dict(LAM=.35, TAU=.6, matched_peaks_min=6, neighbor_top_k=5,
                                     edge_power=4, protected_prefix=0, extra_library_or_AB_protection=False),
                        network_function_normalized_utf8_sha256='33153de76fccebe4ed2325bea7649573219e4cfb964483cd5c335ac7dc7e93b8',
                        network_module_sha256='0028315c39325dc4362e3fa075bee8a2395dd0e1f3487d796ba8c89550620202',
                        source_notebook_sha256=sha(NETWORK / 'notebook.ipynb'),
                        source_adaptations=['parent audit binding', 'diagnostic branch and recipe audit metadata'],
                        ranking_mathematics_unchanged=True, new_weights=False, new_training=False,
                        official_public_recipe_reproduction_claim=False)
                    save(out / 'diagnostic_recipe.json', diagnostic_recipe)
                    text = cell_source(net_book['cells'][32])
                    original = "GUARDED_TAIL_AUDIT, 'champion_network', '4b1729fe7282cc195243f6bb64401463942ba82b9e4c3c144661cb6883f59156'"
                    replacement = "EXTERNAL_OVERLAY_AUDIT, 'diagnostic_network_after_AB', '" + sha(out / 'diagnostic_recipe.json') + "'"
                    if text.count(original) != 1: raise ValueError('Post-AB network audit rebind site changed')
                    # Parent/diagnostic metadata change; original ranking mathematics remain exact.
                    text = text.replace(original, replacement, 1)
                    steps.append(execute(text, 'cell32_network_after_AB', scope, out))
            audits = {'AB': read(out / 'external_overlay_audit.json')}
            if label != 'A': audits['network'] = read(out / 'network_audit.json')
            if label == 'B': audits['chain'] = read(out / 'champion_network_audit.json')
            if not all(a.get('status') == 'passed' and a.get('mode') == 'hidden_full' and
                       all(v is True for v in a['checks'].values()) for a in audits.values()):
                raise ValueError('Actual tail audit failed in ' + label)
            if sha(out / 'guarded_tail_audit.json') != head_file_pin:
                raise ValueError('Historical head receipt was overwritten')
            last = audits['network'] if label == 'C' else audits['AB']
            if sha(out / 'submission.csv') != last['csv_sha256']:
                raise ValueError('Final CSV unbound in ' + label)
            before = pd.read_csv(work / 'shared_head.csv', dtype=str, keep_default_na=False)
            after = pd.read_csv(out / 'submission.csv', dtype=str, keep_default_na=False)
            if after.columns.tolist() != ['molecule_id', 'smiles'] or after.molecule_id.tolist() != before.molecule_id.tolist():
                raise ValueError('Query IDs/schema changed in ' + label)
            if not all(scope['_external_overlay'].valid(v) for v in after.smiles):
                raise ValueError('Official candidate output is invalid in ' + label)
            if label == 'B' and (audits['network']['control_sha256'] != head['csv_sha256'] or
                                 audits['AB']['control_sha256'] != audits['network']['csv_sha256']):
                raise ValueError('head→network→AB chain differs')
            if label == 'C' and (audits['AB']['control_sha256'] != head['csv_sha256'] or
                                 audits['network']['control_sha256'] != audits['AB']['csv_sha256']):
                raise ValueError('head→AB→network chain differs')
            mask = read(out / 'champion_AB_reference_mask.json')
            if mask['reference_mode'] != cfg['reference_mode']:
                raise ValueError('AB mask condition changed')
            row = dict(status='completed', csv=label + '/submission.csv', sha256=sha(out / 'submission.csv'),
                       steps=steps, arm_configuration_sha256=sha(config_path),
                       audits={name: dict(status=a['status'], csv_sha256=a.get('csv_sha256')) for name, a in audits.items()},
                       audit_file_sha256={p.name: sha(p) for p in out.glob('*audit.json')},
                       AB_mask_sha256=sha(out / 'champion_AB_reference_mask.json'),
                       tail_only_replay=True, full_parent_initialization_executed_in_shared_run=True,
                       input_head_sha256=sha(work / 'shared_head.csv'), query_sha256=cfg['query_test_sha256'])
            if label == 'C':
                row['diagnostic_recipe_sha256'] = sha(out / 'diagnostic_recipe.json')
            report['arms'][label] = row
            save(out / 'verification.json', row); save(tails / 'progress.json', report)
            print(json.dumps(dict(arm=label, status='completed', output_sha256=row['sha256'])), flush=True)
        validate(run)
        if sha(shared_path) != report['shared_run_verification_sha256']:
            raise ValueError('Shared production receipt changed during replay')
        report.update(status='completed_ABC_tail_replay', completed_at_utc=now(),
                      elapsed_seconds=time.monotonic() - started)
        save(tails / 'verification.json', report)
        return report
    except BaseException as error:
        report.update(status='failed_preserved', exception=type(error).__name__, message=str(error),
                      traceback=traceback.format_exc(), elapsed_seconds=time.monotonic() - started)
        save(tails / 'failure.json', report)
        raise


if __name__ == '__main__':
    print(json.dumps(main(), default=str), flush=True)
