"""Compare the pinned .498 FR timing on a common P5 survivor multiset."""

import argparse
from collections import Counter
import csv
import hashlib
from importlib.metadata import version
import math
from pathlib import Path
import tempfile

from run_offline_p5_tail_20261123 import BASELINE, BOOK_PIN, PANEL_PIN, ROOT, load, save, sha


FR_ASSETS = ROOT / 'assets/kaggle/taeyangg4/casmi26-fr3to25-clean/v1'
DEFINITION_END = '# ---- run (everything above is definitions) ----'


def definitions(cell):
    if cell.count(DEFINITION_END) != 1:
        raise ValueError('Frozen layer definitions no longer have the same boundary')
    scope = {}
    exec(compile(cell.split(DEFINITION_END)[0], '<frozen .498 layer>', 'exec'), scope)
    return scope


def reconcile(original, baseline, inserted):
    """Restore the old order of the retained original candidates, leaving P5 slots fixed."""
    slots = dict(inserted)
    final = baseline.split(';')
    survivor_counts = Counter(smi for rank, smi in enumerate(final, start=1) if rank not in slots)
    ordered = []
    for smi in original.split(';'):
        if survivor_counts[smi] > 0:
            ordered.append(smi)
            survivor_counts[smi] -= 1
    if +survivor_counts:
        raise ValueError('P5 survivor was missing from the original FR input')
    survivors = iter(ordered)
    result = [slots[rank] if rank in slots else next(survivors) for rank in range(1, len(final) + 1)]
    if result[:2] != final[:2] or Counter(result) != Counter(final):
        raise ValueError('Failed to preserve the baseline FR top two or P5 candidate multiset')
    return ';'.join(result)


def verify_rank(before, after):
    for mid, raw in before.items():
        a, b = raw.split(';'), after[mid].split(';')
        if a[:2] != b[:2] or Counter(a) != Counter(b) or len(b) > 25:
            raise ValueError(f'{mid} candidate multiset or protected FR prefix differs')


def table(path, rows):
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def contrast(ids, raw, early, tape, p5, ident):
    baseline, baseline_audit = p5['_p5_select'](ids, early, tape, ident)
    native_input, native_audit = p5['_p5_select'](ids, raw, tape, ident)
    fixed_input = {}
    diagnostics = {}
    for mid in ids:
        rows = tape['molecules_data'][mid]['base']
        p5_candidates = [(smi, bool(is_new)) for smi, _, _, is_new in rows]
        expected, inserted = p5['_p5_tail'](early[mid], p5_candidates, ident)
        if expected != baseline[mid]:
            raise ValueError(f'{mid} per-query P5 tape differs from the frozen merge')
        fixed_input[mid] = reconcile(raw[mid], expected, inserted)
        winner_set = Counter(expected.split(';'))
        native_set = Counter(native_input[mid].split(';'))
        if (fixed_input[mid] == native_input[mid]) != (winner_set == native_set):
            raise ValueError(f'{mid} fixed input must equal native P5 whenever the multiset is unchanged')
        added = list((native_set - winner_set).elements())
        dropped = list((winner_set - native_set).elements())
        diagnostics[mid] = {'molecule_id': mid, 'engine1_new_rows': sum(row[3] for row in rows),
                            'p5_inserted': len(inserted), 'p5_inserted_smiles': ';'.join(smi for _, smi in inserted),
                            'p5_inserted_pre_fr_ranks': ';'.join(str(rank) for rank, _ in inserted),
                            'native_membership_changed': bool(added or dropped),
                            'native_only_smiles': ';'.join(added), 'baseline_only_smiles': ';'.join(dropped)}
    verify_rank(baseline, fixed_input)
    return baseline, fixed_input, native_input, diagnostics, baseline_audit, native_audit


def prepared_queries(args, fr):
    import pandas as pd

    if sha(args.spectra) != PANEL_PIN:
        raise ValueError('Use the fixed nonlocked C2 inference parquet')
    if args.pre_fr_receipt:
        upstream = load(args.pre_fr_receipt)
        if (upstream['status'] != 'passed' or upstream['notebook_sha256'] != BOOK_PIN or
                upstream['stage_csv_sha256']['27'] != sha(args.pre_fr)):
            raise ValueError('Pre-FR input differs from its .498 replay receipt')
    ids, raw = fr['_f3_read'](args.pre_fr)
    query = pd.read_parquet(args.spectra, columns=['molecule_id', 'ms2_mzs', 'ms2_normalized_intensities',
                                                 'adduct', 'ionization_mode', 'precursor_mz'])
    spectra = fr['_f3_spectra'](query)
    if set(spectra) != set(ids) or len(ids) != 189:
        raise ValueError('Query spectra do not match the input CSV')
    return ids, raw, spectra


def check_score_counters(counters):
    if any(counters.get(k) for k in ('check_failed', 'skipped_budget', 'molecule_errors')):
        raise RuntimeError(f'FR incomplete. Audit counters are {counters}')


def run(args, fr, p5, sources, ident, ff, nets, info):
    ids, raw, spectra = prepared_queries(args, fr)
    source_pins = {'baseline_notebook_sha256': BOOK_PIN, 'scope': args.input_scope,
                   'pre_fr_input_sha256': sha(args.pre_fr), 'queries_sha256': sha(args.spectra),
                   'pre_fr_receipt_sha256': sha(args.pre_fr_receipt) if args.pre_fr_receipt else None,
                   'fr_code_sha256': hashlib.sha256(sources[35].encode()).hexdigest(),
                   'model_assets': {**fr['_F3_PIN'], **dict(fr['_F3_MODELS'])},
                   'runtime': {name: version(name) for name in ('torch', 'numpy', 'pandas', 'pyarrow', 'rdkit', 'numba')},
                   'seed': 0, 'torch_threads': 4, 'device': 'cpu'}
    w = fr['_F3_W']
    if args.early_cache:
        early_path = args.early_cache / 'early_fr_before_p5.csv'
        early_receipt = load(args.early_cache / 'early_fr_receipt.json')
        if (early_receipt['status'] != 'passed' or early_receipt['inputs'] != source_pins or
                early_receipt['result_sha256'] != sha(early_path)):
            raise ValueError('Early FR checkpoint does not bind the selected inputs')
        checkpoint_ids, early = fr['_f3_read'](early_path)
        if checkpoint_ids != ids:
            raise ValueError('Early checkpoint IDs no longer match the selected inputs')
        early_audit = early_receipt['fr_early']
    else:
        early, early_audit = fr['_f3_rerank'](ids, raw, spectra, ff, nets, w)
    verify_rank(raw, early)
    check_score_counters(early_audit)
    if args.early_only:
        early_path = args.out / 'early_fr_before_p5.csv'
        fr['_f3_write'](early_path, ids, early)
        save(args.out / 'early_fr_receipt.json', {'status': 'passed', 'inputs': source_pins,
                                                   'fr_early': early_audit, 'result_sha256': sha(early_path)})
        return

    verification = load(args.tape.parent / 'verification.json')
    if sha(args.tape) != verification['tape_sha256'] or verification['status'] != 'passed':
        raise ValueError('The native C2 P5 tape has not passed reference isolation and cohort checks')
    tape = load(args.tape)
    if set(ids) != set(tape['molecules_data']):
        raise ValueError('Pre-FR rows and P5 tape must bind the same 189 queries')
    baseline, fixed_input, native_input, diagnostics, baseline_audit, native_audit = contrast(
        ids, raw, early, tape, p5, ident)
    changed_inputs = [mid for mid in ids if fixed_input[mid] != raw[mid]]
    fixed_scores = {}
    fixed_updates, fixed_audit = fr['_f3_rerank'](changed_inputs, fixed_input, spectra, ff, nets, w,
                                                   score_store=fixed_scores)
    # An unchanged input has the exact same candidate batch and query spectrum.
    fixed = {**early, **fixed_updates}
    divergence = [mid for mid in ids if fixed_input[mid] != native_input[mid]]
    native, native_fr_audit = fr['_f3_rerank'](divergence, native_input, spectra, ff, nets, w)
    native_full = {**fixed, **native}
    verify_rank(baseline, fixed)
    verify_rank(native_input, native_full)
    for counters in (fixed_audit, native_fr_audit):
        check_score_counters(counters)
    outputs = {'baseline_fr_p5.csv': baseline, 'fr_after_p5_fixed.csv': fixed,
               'fr_after_p5_native.csv': native_full, 'before_fr_after_p5_fixed.csv': fixed_input,
               'before_fr_after_p5_native.csv': native_input, 'early_fr_before_p5.csv': early}
    for name, values in outputs.items():
        fr['_f3_write'](args.out / name, ids, values)
    receipt_rows = []
    candidate_rows = []
    for mid in ids:
        detail = diagnostics[mid]
        logits = fixed_scores.get(mid)
        score_by_smi = dict(zip(fixed_input[mid].split(';'), logits[0])) if logits else {}
        candidates = detail['p5_inserted_smiles'].split(';') if detail['p5_inserted'] else []
        detail['p5_inserted_fr_scored'] = sum(math.isfinite(score_by_smi.get(smi, math.nan)) for smi in candidates)
        for smi in candidates:
            candidate_rows.append({'molecule_id': mid, 'smiles': smi, 'baseline_rank': baseline[mid].split(';').index(smi) + 1,
                                   'fr_after_p5_fixed_rank': fixed[mid].split(';').index(smi) + 1,
                                   'fr_after_p5_fixed_logit': score_by_smi.get(smi, '')})
        receipt_rows.append(detail)
    table(args.out / 'per_query_p5.csv', receipt_rows)
    if candidate_rows:
        table(args.out / 'p5_new_candidate_movement.csv', candidate_rows)
    save(args.out / 'fr_receipt.json', {
        'status': 'passed', 'fr_w': w, 'locked_fr_ranks': 2,
        **source_pins, 'p5_tape_sha256': sha(args.tape),
        'p5_verification_sha256': sha(args.tape.parent / 'verification.json'),
        'p5_code_sha256': hashlib.sha256(sources[37].encode()).hexdigest(),
        'workflow_sha256': sha(Path(__file__)),
        'model': info['models'], 'training_provenance_sha256': sha(FR_ASSETS / 'train_provenance.json'),
        'fr_early': early_audit, 'fr_late_fixed_additional': fixed_audit,
        'fr_late_fixed_reused_identical_input': len(ids) - len(changed_inputs),
        'fr_late_native_additional': native_fr_audit,
        'p5_merge_baseline': baseline_audit, 'p5_merge_before_fr': native_audit,
        'different_native_candidates': sum(d['native_membership_changed'] for d in receipt_rows),
        'fr_late_native_rescored_rows': len(divergence),
        'p5_added_candidates_fr_scored': sum(x['p5_inserted_fr_scored'] for x in receipt_rows),
        'outputs_sha256': {path.name: sha(path) for path in sorted(args.out.glob('*.csv'))},
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--early-only', action='store_true')
    parser.add_argument('--early-cache', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--pre-fr', type=Path)
    parser.add_argument('--pre-fr-receipt', type=Path)
    parser.add_argument('--spectra', type=Path)
    parser.add_argument('--tape', type=Path)
    parser.add_argument('--input-scope')
    args = parser.parse_args()
    if not args.out.resolve().is_relative_to(ROOT / 'reports/npx_fr_20261123'):
        raise ValueError('Use an output location inside this experiment')
    if not args.self_test and (any(x is None for x in (args.pre_fr, args.spectra, args.input_scope)) or
                               (not args.early_only and args.tape is None)):
        parser.error('Both replay modes require --pre-fr, --spectra, and --input-scope. Full replay also requires --tape.')

    import torch
    torch.set_num_threads(4)
    torch.manual_seed(0)
    book = BASELINE / 'notebook.ipynb'
    if sha(book) != BOOK_PIN:
        raise ValueError('Official .498 notebook source differs')
    cells = load(book)['cells']
    source = {i: ''.join(cells[i]['source']) for i in (35, 37)}
    fr, p5 = (definitions(source[i]) for i in (35, 37))
    chem, taut, _ = p5['_p5_rdkit']()

    def ident(smi):
        return p5['_p5_identity'](smi, chem, taut)

    args.out.mkdir(parents=True)
    try:
        with tempfile.TemporaryDirectory(dir=args.out, prefix='fr_private_') as temporary:
            original_tmp = tempfile.tempdir
            tempfile.tempdir = temporary
            try:
                ff, nets, info = fr['_f3_load'](FR_ASSETS)
                fr['_f3_selftest'](ff, nets)
                p5['_p5_selftest'](ident)
                if args.self_test:
                    assert reconcile('CCO;CCN;C;CC;CCC', 'CCO;CCN;Cl;CC;C', [(3, 'Cl')]) == 'CCO;CCN;Cl;C;CC'
                    lists = ['C' * size for size in range(1, 26)]
                    original = {'canary': ';'.join(lists)}
                    early = {'canary': ';'.join(lists[:-2] + lists[-2:][::-1])}
                    tape = {'molecules_data': {'canary': {'base': [['c1ccccc1', 'new', 1, 1]]}}}
                    baseline, fixed, native, rows, *_ = contrast(['canary'], original, early, tape, p5, ident)
                    assert rows['canary']['native_membership_changed'] and rows['canary']['p5_inserted'] == 1
                    assert fixed['canary'] == baseline['canary'] != native['canary']
                    save(args.out / 'self_test.json', {'status': 'passed', 'full_rank_replay': False,
                                                      'synthetic_truncation_case': 'passed', 'models': info['models']})
                else:
                    run(args, fr, p5, source, ident, ff, nets, info)
            finally:
                tempfile.tempdir = original_tmp
    except Exception as exc:
        save(args.out / 'failure.json', {'status': 'failed', 'type': type(exc).__name__, 'error': str(exc)})
        raise


if __name__ == '__main__':
    main()
