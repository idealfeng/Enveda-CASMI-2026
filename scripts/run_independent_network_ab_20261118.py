"""Capture a single frozen guarded AB pass after a completed C2 production head."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / '.cache/rdkit-official-linux-2026033'), str(ROOT), str(ROOT / 'scripts')]

import numpy as np
import pandas as pd

import champion_reference_masks_20261115 as mask
from replay_network_tails_20261117 import execute
from run_network_production_20261117 import BASE, cell_source, read, save, sha, validate, with_ab_filter
from validation.metric import assert_official_rdkit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', type=Path, required=True)
    args = parser.parse_args()
    run = args.run_root.resolve()
    config, preparation = validate(run)
    proof_path = run / 'verification.json'
    proof = read(proof_path)
    assert_official_rdkit()
    if (len(config['active_ids']) != 189 or config['reference_mode'] != 'class2'
            or proof['status'] != 'completed_shared_head'
            or proof['full_parent_initialization_executed'] is not True
            or proof['configuration_sha256'] != preparation['configuration_sha256']
            or proof['query_sha256'] != config['query_test_sha256']):
        raise ValueError('A complete C2 shared head on the frozen 189-query panel is required')
    for name in ('PIPELINE_DONE', 'NEURAL_OK', 'CONSENSUS_OK'):
        if proof['stage_flags'][name] is not True:
            raise ValueError('Shared head stage failed: ' + name)
    work = Path(config['work_root'])
    for name, digest in proof['shared_artifacts'].items():
        if sha(work / name) != digest:
            raise ValueError('Shared artifact changed: ' + name)
    if proof['shared_head_csv_sha256'] != sha(work / 'shared_head.csv'):
        raise ValueError('Shared head SHA differs')
    for filename in ('champion_e1_mask_install.json', 'champion_e2_mask_install.json',
                     'champion_pubchem_mask_install.json', 'validation_e1_reference_audit.json',
                     'validation_e2_reference_audit.json'):
        mask_proof = read(work / filename)
        if mask_proof['status'] not in ('installed', 'passed', 'installed_no_static_filter'):
            raise ValueError('Missing reference isolation proof: ' + filename)
    out = run / 'AB_once'
    out.mkdir()
    code = out / 'p2s_code'
    code.mkdir()
    config_path = out / 'configuration.json'
    save(config_path, dict(config, work_root=str(out), run_root=str(out), diagnostic_tail_arm='A',
                           shared_source_run_root=str(run)))
    for filename in ('batch_variant_audit.json', 'guarded_tail_audit.json', 'frozen_candidate_evidence.parquet'):
        shutil.copy2(work / filename, out / filename)
    shutil.copy2(work / 'shared_head.csv', out / 'submission.csv')
    source = cell_source(read(BASE / 'notebook.ipynb')['cells'][32])
    scope = dict(ROOT=out, INPUT=work.parent / 'input', COMP=Path(config['inference_queries_file']).parent,
                 CODE=code, IS_RERUN=True, RUN_PIPELINE=True, PIPELINE_DONE=True,
                 SAMPLE_IDS=config['active_ids'], BATCH_VARIANT_AUDIT=read(out / 'batch_variant_audit.json'),
                 GUARDED_TAIL_AUDIT=read(out / 'guarded_tail_audit.json'), Path=Path,
                 json=json, hashlib=hashlib, shutil=shutil, pd=pd, np=np, Counter=Counter)
    keys = read(config['exclusion_keys_file'])
    if len(keys['blocked_official_identities']) != 189:
        raise ValueError('C2 identity exclusion mask does not cover the frozen panel')
    compositions = frozenset(tuple(tuple(atom) for atom in value)
                             for value in keys['blocked_heavy_compositions'])
    if not compositions:
        raise ValueError('Missing mask-only heavy atom composition index')
    # Equal to the original prefilter, using preparation's mask metadata only.
    original_prefilter = mask._blocked_compositions
    mask._blocked_compositions = lambda path: compositions
    try:
        step = execute(with_ab_filter(source, config_path), 'cell32_AB', scope, out)
    finally:
        mask._blocked_compositions = original_prefilter
    audit = read(out / 'external_overlay_audit.json')
    run_mask = read(out / 'champion_AB_reference_mask.json')
    if (audit['status'] != 'passed' or audit['mode'] != 'hidden_full'
            or not all(audit['checks'].values()) or run_mask['reference_mode'] != 'class2'
            or run_mask['status'] != 'runtime_reference_filter_observed'):
        raise ValueError('Original guarded AB or C2 reference-mask audit failed')
    files = ('submission.csv', 'submission_external_control.csv', 'submission_external_proposed.csv',
             'external_overlay_runtime.json', 'external_overlay_audit.json', 'champion_AB_reference_mask.json',
             'champion_AB_mask_install.json', 'frozen_candidate_evidence.parquet', 'configuration.json',
             'cell32_AB.py')
    save(out / 'verification.json', dict(status='completed_frozen_AB', step=step,
         parent_verification_sha256=sha(proof_path), script_sha256=sha(__file__),
         bindings={name: sha(out / name) for name in files}, query_sha256=config['query_test_sha256'],
         head_sha256=proof['shared_head_csv_sha256'], mask_only_composition_index=True))


if __name__ == '__main__':
    main()
