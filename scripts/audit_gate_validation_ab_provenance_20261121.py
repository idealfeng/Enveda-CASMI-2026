"""Identify frozen C1 AB winners without changing their rankings or decisions."""

from __future__ import annotations

import argparse
import ast
from contextlib import redirect_stdout
import importlib.util
import math
from pathlib import Path
import shutil
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import champion_reference_masks_20261115 as masks
from scripts.evaluate_independent_network_20261118 import local_path, seal
from scripts.evaluate_network_followup_20261117 import check_equal, csv_rows, inside, read, save, sha
from validation.metric import assert_official_rdkit

REPORT = ROOT / 'reports/network_gate_validation_20261121'
REPLAY = ROOT / 'runs/network_gate_validation_20261121/ab_provenance_replay'
AB_RECIPE = ROOT / 'submission/optimization_20261109/mass_guarded_extlib/recipe.json'
AB_HELPER = 'external_library_overlay_20261109.py'
AB_FUNCTION = 'alex_v12_external_function.py'
RUNTIME = 'external_overlay_runtime.json'
MASK = 'champion_AB_reference_mask.json'
AUDIT = 'external_overlay_audit.json'
CONTROL = 'submission_external_control.csv'
PROPOSED = 'submission_external_proposed.csv'
METADATA = {'A': 'ext_meta.parquet', 'B': 'spectra.parquet'}
MATCH_FIELDS = {'molecule_id', 'cosine', 'matched_peaks', 'smiles', 'above_threshold'}


def provenance_observer(original):
    """Extend the original observer's callbacks at their existing sites."""
    class Observe(original):
        def __init__(self):
            super().__init__()
            self.massbank_loop = 0
            self.winner_init = 0
            self.winner_updates = 0

        def visit_Expr(self, node):
            observed = super().visit_Expr(node)
            if not isinstance(observed, list):
                return observed
            callback = observed[-1].value
            check_equal(ast.unparse(callback.func), '_observe_reference', 'reference callback')
            label = callback.args[0].value
            row = {'A': 'idx', 'B': 'mb_df.index[_provenance_b_position]'}[label]
            callback.args.append(ast.parse(row, mode='eval').body)
            return observed

        def visit_For(self, node):
            node = self.generic_visit(node)
            if ast.unparse(node.iter) == 'mb_df.itertuples(index=False)':
                check_equal(ast.unparse(node.target), 'row', 'MassBank reference loop target')
                self.massbank_loop += 1
                node.target = ast.parse('_provenance_b_position, row = None').body[0].targets[0]
                node.iter = ast.Call(func=ast.Name(id='enumerate', ctx=ast.Load()),
                                     args=[node.iter], keywords=[])
            return node

        def visit_Assign(self, node):
            node = self.generic_visit(node)
            if len(node.targets) != 1 or ast.unparse(node.targets[0]) != 'best_match':
                return node
            value = ast.unparse(node.value)
            if value == '(0.0, 0, None)':
                self.winner_init += 1
                source = '_provenance_winner = None'
            elif value == '(cos, n_matched, ref[5])':
                self.winner_updates += 1
                source = '_provenance_winner = ref'
            else:
                raise ValueError('Original best-match assignment changed')
            return [node, ast.copy_location(ast.parse(source).body[0], node)]

        def visit_If(self, node):
            observed = super().visit_If(node)
            if isinstance(observed, list):
                callback = observed[0].value
                check_equal(ast.unparse(callback.func), '_observe_match', 'match callback')
                callback.args.append(ast.Name(id='_provenance_winner', ctx=ast.Load()))
            return observed

        def visit_FunctionDef(self, node):
            node = self.generic_visit(node)
            if node.name == '_apex_extlib_overlay':
                check_equal((self.massbank_loop, self.winner_init, self.winner_updates), (1, 1, 1),
                            'original winner/provenance AST site coverage')
            return node

    return Observe


def instrument(helper, config):
    helper.Observe = provenance_observer(helper.Observe)
    masks.install_ab_observer_filter(config, helper)
    installed = helper.load_observed
    origins, winners = {}, {}

    def load_observed(source_path, source_sha, reference, match):
        def observed_reference(label, ref, index):
            reference(label, ref)
            origins[id(ref)] = (label, int(index))

        def observed_match(mid, cosine, peaks, smiles, ref):
            match(mid, cosine, peaks, smiles)
            if ref is not None:
                winners[mid] = origins[id(ref)]

        return installed(source_path, source_sha, observed_reference, observed_match)

    helper.load_observed = load_observed
    return winners


def compare_matches(actual, expected):
    check_equal(len(actual), len(expected), 'all observed C1 match rows')
    for after, before in zip(actual, expected):
        check_equal(set(after), MATCH_FIELDS, 'replayed match schema')
        check_equal(set(before), MATCH_FIELDS, 'frozen match schema')
        for field in sorted(MATCH_FIELDS):
            left, right = after[field], before[field]
            check_equal(type(left), type(right), 'match field type ' + field)
            if field == 'cosine' and left is not None:
                left, right = float(left).hex(), float(right).hex()
            check_equal(left, right, f"{before['molecule_id']} match field {field}")


def load_winner_metadata(positive_ids, winners, baseline):
    import pyarrow.parquet as pq

    columns = {
        'A': ('normalized_smiles', 'instrument_type', 'adduct', 'ionization_mode', 'precursor_mz'),
        'B': ('smiles', 'spectrum_id', 'source', 'source_institution', 'authors', 'publication',
              'instrument_type', 'collision_energy', 'retention_time_min', 'is_casmi_subset'),
    }
    matches = {row['molecule_id']: row for row in baseline['actual_matches']}
    tables = {}
    rows = []
    for mid in positive_ids:
        library, physical_row = winners[mid]
        asset = baseline['libraries'][METADATA[library]]
        if library not in tables:
            tables[library] = pq.read_table(local_path(asset['path']), columns=list(columns[library]))
        values, = tables[library].slice(physical_row, 1).to_pylist()
        for key, value in values.items():
            if isinstance(value, float) and not math.isfinite(value):
                values[key] = None
        match = matches[mid]
        check_equal(match['above_threshold'], True, 'scored hit passed frozen AB')
        smiles_column = 'normalized_smiles' if library == 'A' else 'smiles'
        check_equal(values[smiles_column], match['smiles'], 'original winning physical row')
        if library == 'B':
            check_equal(values['is_casmi_subset'], False, 'MassBank CASMI subset excluded')
            if not all(values[name] for name in ('spectrum_id', 'source', 'source_institution')):
                raise ValueError('MassBank disclosure fields missing for ' + mid)
        rows.append(dict(**match, library=library, reference_asset=asset['ref'],
                         reference_version=asset['version'], reference_metadata_sha256=asset['sha256'],
                         physical_row_zero_based=physical_row, reference_metadata=values,
                         source_attribution='MassBank accession and reporting institution' if library == 'B'
                         else 'Frozen external file row, with no original source accession',
                         independent_acquisition='unverified'))
    return rows


def run(evaluation, run_root, out, replay):
    if out.exists():
        raise FileExistsError('Preserve the previous provenance receipt')
    started = monotonic()
    pins = {}
    seal(pins, Path(__file__))
    result = read(seal(pins, evaluation / 'result.json'))
    check_equal(result['status'], 'completed_new_component_gate_validation', 'completed fresh evaluation')
    seal_file = evaluation / 'prediction_bindings_before_labels.json'
    prediction_seal = read(seal(pins, seal_file, result['prediction_seal_sha256']))
    check_equal(prediction_seal['status'], 'predictions_sealed', 'prelabel prediction seal')
    check_equal(prediction_seal['shared_head_reference_mode'], 'class2', 'C2 shared head')

    def frozen(path):
        path = inside(path)
        return seal(pins, path, prediction_seal['bindings'][path.relative_to(ROOT).as_posix()])

    proof = read(frozen(run_root / 'verification.json'))
    check_equal(proof['status'], 'completed_shared_head', 'completed production head')
    config = read(frozen(run_root / 'configuration.json'))
    check_equal(config['reference_mode'], 'class2', 'run root C2 configuration')
    cases = csv_rows(seal(pins, evaluation / 'class1/per_query.csv'))
    ids = [row['molecule_id'] for row in cases]
    check_equal(ids, config['active_ids'], 'full scoring membership and order')
    positive_ids = [row['molecule_id'] for row in cases if row['ab_match_correct'] == 'True']
    check_equal(positive_ids, result['same_id_AB_correct_hits_enabled'], 'frozen C1 correct-hit list')
    receipt = dict(status='skipped_no_correct_C1_hits', replay_performed=False, queries=len(ids),
                   correct_C1_hits=len(positive_ids), seed=prediction_seal['cohort_seed'], input_sha256=pins,
                   acquisition_caveat='Source metadata and different processed-spectral signatures do '
                   'not establish acquisition or sample independence. The Enveda parquet has no '
                   'original acquisition or sample accession, and A has no original source accession.')
    if not positive_ids:
        receipt['elapsed_seconds'] = monotonic() - started
        save(out, receipt)
        return receipt

    assert_official_rdkit()
    baseline_dir = evaluation / 'class1/ab_a'
    baseline = read(frozen(baseline_dir / RUNTIME))
    baseline_mask = read(frozen(baseline_dir / MASK))
    baseline_audit = read(frozen(baseline_dir / AUDIT))
    check_equal(baseline['status'], 'applied', 'frozen AB actual matching')
    check_equal(baseline_audit['status'], 'passed', 'frozen AB validation')
    check_equal(baseline_mask['reference_mode'], 'class1', 'frozen external C1 mask')
    baseline_cfg = read(frozen(baseline_dir / 'configuration.json'))
    query = frozen(local_path(baseline_cfg['inference_queries_file']))
    check_equal(query, local_path(config['inference_queries_file']), 'same new panel spectra')
    check_equal(baseline_cfg['reference_mode'], 'class1', 'frozen C1 reference mode')
    work = local_path(config['work_root'])
    if not work.is_relative_to(run_root):
        raise ValueError('Shared-head work must stay inside the supplied run root')
    base_audit = read(frozen(work / 'guarded_tail_audit.json'))
    source_helper = frozen(baseline_dir / AB_HELPER)
    source_function = frozen(baseline_dir / AB_FUNCTION)
    frozen(Path(masks.__file__))
    recipe = read(frozen(AB_RECIPE))
    check_equal(sha(source_function), recipe['original_function_sha256'], 'original AB function')
    check_equal(sha(source_helper), recipe['helper_sha256'], 'original AB observer')
    for asset in baseline['libraries'].values():
        path = local_path(asset['path'])
        check_equal(prediction_seal['bindings'][path.relative_to(ROOT).as_posix()], asset['sha256'],
                    'frozen AB asset')
    expected_csvs = {name: sha(frozen(baseline_dir / name)) for name in (CONTROL, PROPOSED, 'submission.csv')}
    head = frozen(work / 'shared_head.csv')
    check_equal(sha(head), expected_csvs[CONTROL], 'same control lists as frozen C1')

    replay.mkdir(parents=True, exist_ok=False)
    cfg = replay / 'configuration.json'
    save(cfg, dict(baseline_cfg, work_root=str(replay), queries_file=str(query), inference_queries_file=str(query)))
    shutil.copyfile(head, replay / 'submission.csv')
    evidence = 'frozen_candidate_evidence.parquet'
    shutil.copyfile(frozen(work / evidence), replay / evidence)
    load = importlib.util.spec_from_file_location('_gate_validation_c1_provenance_ab', source_helper)
    helper = importlib.util.module_from_spec(load)
    load.loader.exec_module(helper)
    winners = instrument(helper, cfg)
    args = (replay, work.parent / 'input', query, True, ids, base_audit, source_function,
            recipe['original_function_sha256'], recipe['files'])
    with (replay / 'matching.log').open('w', encoding='utf-8') as stream, redirect_stdout(stream):
        actual = helper.run(*args)
        audit = helper.audit(*args, 'independent_gate_class1_provenance_replay', sha(AB_RECIPE))
    check_equal(audit['status'], 'passed', 'replayed AB validation')
    check_equal(actual['status'], 'applied', 'replayed AB actual matching')
    compare_matches(actual['actual_matches'], baseline['actual_matches'])
    check_equal(set(winners), {m['molecule_id'] for m in baseline['actual_matches'] if m['smiles'] is not None},
                'every frozen scoring winner has exactly one reference origin')
    for field in ('reference_counts', 'reference_peak_counts', 'libraries', 'queries_sha256', 'details'):
        check_equal(actual[field], baseline[field], 'AB runtime parity for ' + field)
    check_equal(read(replay / MASK), baseline_mask, 'entire duplicate-mask receipt parity')
    for name, digest in expected_csvs.items():
        check_equal(sha(replay / name), digest, 'byte-identical C1 ' + name)
    for path, digest in pins.items():
        check_equal(sha(ROOT / path), digest, 'original evaluation input preserved ' + path)
    output_pins = {}
    for name in (RUNTIME, MASK, AUDIT, 'matching.log', 'configuration.json', *expected_csvs):
        seal(output_pins, replay / name)
    receipt.update(status='completed_exact_C1_AB_provenance_audit', replay_performed=True,
                   replay_output_sha256=output_pins, all_match_rows_equal=True,
                   compared_match_rows=len(actual['actual_matches']), compared_match_fields=sorted(MATCH_FIELDS),
                   exact_float_comparison=True, prediction_csv_sha256_equal=True,
                   duplicate_mask_receipt_equal=True,
                   winners=load_winner_metadata(positive_ids, winners, baseline),
                   elapsed_seconds=monotonic() - started)
    save(out, receipt)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evaluation', type=Path, default=REPORT / 'evaluation')
    parser.add_argument('--run-root', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=REPORT / 'provenance.json')
    parser.add_argument('--replay-dir', type=Path, default=REPLAY)
    args = parser.parse_args()
    result = run(inside(args.evaluation), inside(args.run_root), inside(args.out), inside(args.replay_dir))
    print(result['status'], 'correct C1 hits', result['correct_C1_hits'], flush=True)
