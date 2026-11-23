"""Evaluate the pinned gate on a new completed C2 head and two AB reference modes."""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import redirect_stdout
import importlib.util
from pathlib import Path
import shutil
import sys

import numpy as np
import pandas as pd
import rdkit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import champion_reference_masks_20261115 as masks
from scripts.evaluate_fixed_network_gate_20261121 import (
    LOW, STRONG, by_id, head_identity, metric_value, route_fixed_gate, write_rows,
)
from scripts.evaluate_independent_network_20261118 import local_path, seal, verify_original_network
from scripts.evaluate_network_followup_20261117 import check_equal, csv_rows, inside, read, save, sha
from scripts.network_component_statistics_20261118 import DEFAULT_SEED, DEFAULT_BOOTSTRAP_TRIALS, summarize_paired
from scripts.network_followup_audit_20261117 import SOURCE_PIN, graph_from_test
from scripts.replay_network_neighbor_shuffle_20261118 import (
    NETWORK, load_graph, prediction_csv, replay_ab, rerank,
)
from scripts.run_network_production_20261117 import BASE, NETWORK as CHAMPION, PIN, NETWORK_PIN
from validation.metric import assert_official_rdkit, first_correct_rank, identity


GATE_SOURCE = ROOT / 'scripts/evaluate_fixed_network_gate_20261121.py'
GATE_SHA = 'ab860140eb718a1b7f46f29e8d81971b0663e622579152b1802aea1ae8332411'
OLD_GATE = ROOT / 'reports/network_gate_20261121'
VALIDATION_REPORT = ROOT / 'reports/network_gate_validation_20261121'
AB_ARCHIVE = OLD_GATE / 'ab_only_stress/ab_a'
AB_RECIPE = BASE / 'recipe.json'
AB_HELPER = 'external_library_overlay_20261109.py'
AB_FUNCTION = 'alex_v12_external_function.py'
HEAD_ARTIFACTS = ('shared_head.csv', 'batch_variant_audit.json', 'guarded_tail_audit.json',
                  'frozen_candidate_evidence.parquet')
MODES = ('class2', 'class1')
ARMS = ('B', 'C', 'D')
METRICS = ('MRR@25', 'Top-1', 'Recall@25')
PAIRS = (('D', 'B'), ('D', 'C'), ('C', 'B'))
OLD_NONLOCKED_TRUTH = (
    ROOT / 'runs/network_followup_20261117/panel/truth.csv',
    ROOT / 'runs/network_followup_20261118/panel/truth.csv',
)


def validate_new_panel(panel):
    for key, value in (
        ('status', 'prepared'), ('seed', 20261121), ('metric_rdkit', '2026.03.3'),
        ('labels_in_inference_test', False), ('connected_component_membership_verified', True),
        ('final_locked_evaluated', False), ('final_locked_query_spectra_extracted', False),
        ('historical_or_locked_official_identity_overlap', 0), ('historical_query_rows_overlap', 0),
        ('historical_query_spectrum_hash_overlap', 0),
    ):
        check_equal(panel[key], value, 'fresh panel ' + key)


def bound_data(run, manifest, sealed):
    proof = read(seal(sealed, run / 'verification.json'))
    cfg = read(seal(sealed, run / 'configuration.json', proof['configuration_sha256']))
    prep = read(seal(sealed, run / 'preparation.json'))
    for observed, expected, context in (
        (cfg['reference_mode'], 'class2', 'shared reference mode'),
        (proof['status'], 'completed_shared_head', 'production head'),
        (proof['full_parent_initialization_executed'], True, 'complete upstream initialization'),
        (proof['configuration_sha256'], prep['configuration_sha256'], 'prepared configuration'),
        (proof['query_sha256'], cfg['query_test_sha256'], 'original query binding'),
        (proof['source_pins'], prep['source_pins'], 'prepared execution inventory'),
        (proof['original_notebook_sha256'], PIN, 'production parent notebook'),
        (proof['network_notebook_sha256'], NETWORK_PIN, 'production network notebook'),
        (local_path(cfg['panel_manifest']), manifest, 'configured panel'),
        (cfg.get('canary_only', False), False, 'complete panel rather than canary'),
    ):
        check_equal(observed, expected, context)
    seal(sealed, BASE / 'notebook.ipynb', PIN)
    seal(sealed, CHAMPION / 'notebook.ipynb', NETWORK_PIN)
    for name in ('PIPELINE_DONE', 'NEURAL_OK', 'CONSENSUS_OK'):
        check_equal(proof['stage_flags'][name], True, 'production stage ' + name)
    for name, digest in proof['source_pins'].items():
        seal(sealed, run / 'executed_sources' / name, digest)
    if 'inner_export_recovery_sha256' in proof:
        recovery = read(seal(sealed, run / 'inner_export_recovery.json',
                             proof['inner_export_recovery_sha256']))
        check_equal(recovery['status'], 'verified_inner_artifacts_reused', 'verified inner export recovery')
        check_equal(recovery['query_test_sha256'], cfg['query_test_sha256'], 'same query input after recovery')
        check_equal(recovery['source_pins'], proof['source_pins'], 'same source inventory after recovery')
        seal(sealed, ROOT / 'scripts/recover_gate_validation_outer_20261121.py',
             recovery['branch_wrapper_sha256'])
    panel = read(seal(sealed, manifest, cfg['panel_manifest_sha256']))
    for flag in ('final_locked_query_spectra_extracted', 'final_locked_evaluated'):
        if panel.get(flag, False):
            raise ValueError('Locked final validation is prohibited')
    work = local_path(cfg['work_root'])
    if not work.is_relative_to(run):
        raise ValueError('Shared tapes must stay within the bound run')
    for name in HEAD_ARTIFACTS:
        seal(sealed, work / name, proof['shared_artifacts'][name])
    for name in ('batch_variant_audit.json', 'guarded_tail_audit.json'):
        audit = read(work / name)
        if audit['status'] != 'passed' or audit['mode'] != 'hidden_full' or not all(audit['checks'].values()):
            raise ValueError('Failed or incomplete original stage audit ' + name)
    head_digest = sha(work / 'shared_head.csv')
    check_equal(head_digest, proof['shared_head_csv_sha256'], 'completed head SHA')
    check_equal(head_digest, read(work / 'guarded_tail_audit.json')['csv_sha256'], 'guarded head output')
    for name in ('champion_e1_mask_install.json', 'champion_e2_mask_install.json',
                 'champion_pubchem_mask_install.json', 'validation_e1_reference_audit.json',
                 'validation_e2_reference_audit.json'):
        seal(sealed, work / name)
    for name in ('champion_e1_mask_install.json', 'champion_e2_mask_install.json',
                 'champion_pubchem_mask_install.json'):
        audit = read(work / name)
        if audit['reference_mode'] != 'class2' or audit['status'] not in ('installed', 'installed_no_static_filter'):
            raise ValueError('Unbound C2 isolation hook ' + name)
    e1 = read(work / 'validation_e1_reference_audit.json')
    e2 = read(work / 'validation_e2_reference_audit.json')
    check_equal(e1['status'], 'installed', 'E1 reference exclusion active')
    check_equal(e2['status'], 'passed', 'E2 reference exclusion active')
    check_equal(e2['no_excluded_direct_or_representative_rows'], True, 'E2 exclusions')
    ids = cfg['active_ids']
    if not ids or len(ids) != len(set(ids)):
        raise ValueError('Unique active query IDs are required')
    check_equal(set(ids), set(panel['active_ids']), 'declared panel')
    query = seal(sealed, local_path(cfg['inference_queries_file']), proof['query_sha256'])
    test_pin = panel['artifact_sha256']['test.parquet']
    panel_test = seal(sealed, manifest.parent / 'test.parquet', test_pin)
    import pyarrow.parquet as pq

    check_equal(pq.read_table(query).equals(pq.read_table(panel_test)), True, 'ordered frozen query data')
    keys_path = local_path(cfg['exclusion_keys_file'])
    sealed_keys = seal(sealed, keys_path, panel['artifact_sha256'][keys_path.name])
    keys = read(sealed_keys)
    check_equal(len(set(keys['blocked_official_identities'])), len(ids), 'one holdout identity per query')
    truth = local_path(cfg['truth_control_file'])
    check_equal(truth, manifest.parent / 'truth.csv', 'bound post-score truth path')
    panel_pins = {local_path(path): digest for path, digest in prep['panel_artifacts'].items()}
    required = {manifest, local_path(cfg['queries_file']), keys_path, local_path(cfg['exclusion_rows_file']), truth}
    if not required.issubset(panel_pins) or any(not path.is_relative_to(manifest.parent) for path in panel_pins):
        raise ValueError('Prepared production config does not bind the complete current panel')
    for path, digest in panel_pins.items():
        if path != truth:
            seal(sealed, path, digest)
    check_equal(panel_pins[truth], panel['artifact_sha256'][truth.name], 'consistent precommitted truth pin')
    return panel, work, query, ids, keys, truth


def verify_gate_freeze(path, sealed):
    frozen = read(seal(sealed, path))
    check_equal(frozen['status'], 'frozen_before_new_evaluation', 'precommitted experiment')
    check_equal(frozen['official_rdkit'], assert_official_rdkit(), 'official identity version')
    check_equal(frozen['cohort_seed'], 20261121, 'cohort seed')
    check_equal(frozen['bootstrap_seed'], DEFAULT_SEED, 'resampling seed')
    check_equal(frozen['bootstrap_trials'], DEFAULT_BOOTSTRAP_TRIALS, 'resampling repetitions')
    check_equal(
        {k: frozen['gate'][k] for k in ('ab_min_cosine', 'ab_min_peaks', 'strong_cosine', 'strong_peaks')},
        dict(ab_min_cosine=.80, ab_min_peaks=4, strong_cosine=.90, strong_peaks=6), 'gate thresholds',
    )
    check_equal(frozen['network'],
                dict(lam=NETWORK['LAM'], tau=NETWORK['TAU'], min_matched_peaks=NETWORK['matched_peaks_min'],
                     edge_power=NETWORK['edge_power'], neighbor_top_k=NETWORK['neighbor_top_k'],
                     original_normalized_source_sha256=SOURCE_PIN), 'network freeze')
    bindings = frozen['bindings']
    check_equal(bindings[GATE_SOURCE.relative_to(ROOT).as_posix()], GATE_SHA, 'public fixed gate function')
    for name, digest in bindings.items():
        if Path(name).is_absolute():
            raise ValueError('Frozen gate binding must be relative to the project')
        seal(sealed, ROOT / name, digest)
    return frozen


def graph_inputs(panel, base, query, out, ids, sealed):
    graph_dir = out / 'original_graph'
    summary = graph_from_test(query, graph_dir)
    for observed, expected, context in (
        (summary['molecules'], panel['processed_molecules'], 'panel size'),
        (summary['input_rows'], panel['query_spectra'], 'panel spectra'),
        (summary['with_neighbors'], panel['connected_queries'], 'connected queries'),
        (summary['edges'], panel['edges'], 'network edges'),
        (sum(n > 1 for n in summary['component_sizes']), panel['nonisolated_components'], 'linked components'),
    ):
        check_equal(observed, expected, context)
    for name in ('nodes.csv', 'edges.csv', 'components.csv', 'summary.json'):
        current = seal(sealed, graph_dir / name)
        prior = seal(sealed, base / 'graph' / name, panel['artifact_sha256']['graph/' + name])
        if name != 'summary.json':
            check_equal(sha(current), sha(prior), 'frozen component graph ' + name)
    nodes = by_id(csv_rows(graph_dir / 'nodes.csv'))
    check_equal(set(nodes), set(ids), 'graph cohort')
    graph = load_graph(list(nodes.values()), csv_rows(graph_dir / 'edges.csv'))
    return nodes, graph, summary


def component_sensitivity(path, manifest, nodes, sealed):
    if not path.is_file():
        return None
    audit = read(seal(sealed, path))
    for name, source in (('panel_manifest_sha256', manifest),
                         ('fresh_graph_nodes_sha256', manifest.parent / 'graph/nodes.csv'),
                         ('fresh_graph_edges_sha256', manifest.parent / 'graph/edges.csv')):
        check_equal(audit[name], sha(source), 'spectral separation binding ' + name)
    selected = audit['strictly_separated_fresh_ids']
    eligible = set(selected)
    if len(eligible) != len(selected) or not eligible.issubset(nodes):
        raise ValueError('Component-independence sidecar names unknown or duplicate queries')
    components = {nodes[mid]['component_id'] for mid in eligible}
    if eligible != {mid for mid, row in nodes.items() if row['component_id'] in components}:
        raise ValueError('Spectral independence sensitivity must preserve entire fresh components')
    check_equal({mid for mid in eligible if int(nodes[mid]['degree']) > 0},
                set(audit['strictly_separated_connected_ids']), 'spectral separation connected subset')
    return eligible


def observed_ab(mode, out, query, work, ids, keys, recipe, sealed):
    ab = out / 'ab_a'
    ab.mkdir()
    cfg_path = ab / 'configuration.json'
    cfg = dict(reference_mode=mode, work_root=str(ab), queries_file=str(query),
               inference_queries_file=str(query))
    if mode == 'class2':
        cfg['blocked_official_identities'] = keys['blocked_official_identities']
    save(cfg_path, cfg)
    seal(sealed, cfg_path)
    for name, pin in ((AB_HELPER, recipe['helper_sha256']), (AB_FUNCTION, recipe['original_function_sha256'])):
        source = seal(sealed, AB_ARCHIVE / name, pin)
        shutil.copyfile(source, ab / name)
        seal(sealed, ab / name, pin)
    shutil.copyfile(work / 'frozen_candidate_evidence.parquet', ab / 'frozen_candidate_evidence.parquet')
    seal(sealed, ab / 'frozen_candidate_evidence.parquet', sha(work / 'frozen_candidate_evidence.parquet'))
    shutil.copyfile(work / 'shared_head.csv', ab / 'submission.csv')
    code = importlib.util.spec_from_file_location('_new_gate_ab_' + mode, ab / AB_HELPER)
    helper = importlib.util.module_from_spec(code)
    code.loader.exec_module(helper)
    masks.install_ab_observer_filter(cfg_path, helper)
    # This accelerator consumes prepared mask annotations. Evaluation labels
    # and the query-to-label mapping are withheld until both arms are sealed.
    compositions = frozenset(tuple(map(tuple, row)) for row in keys['blocked_heavy_compositions'])
    if not compositions:
        raise ValueError('C2 heavy-atom composition exclusion is missing')
    source_digest = recipe['original_function_sha256']
    args = (ab, work.parent / 'input', query, True, ids, read(work / 'guarded_tail_audit.json'),
            ab / AB_FUNCTION, source_digest, recipe['files'])
    original_prefilter = masks._blocked_compositions
    masks._blocked_compositions = lambda path: compositions
    try:
        with (ab / 'matching.log').open('w', encoding='utf-8') as stream, redirect_stdout(stream):
            runtime = helper.run(*args)
            audit = helper.audit(*args, 'independent_gate_' + mode, sha(AB_RECIPE))
    finally:
        masks._blocked_compositions = original_prefilter
    receipt = read(ab / 'champion_AB_reference_mask.json')
    check_equal(receipt['reference_mode'], mode, 'AB reference mode')
    check_equal(receipt['status'], 'runtime_reference_filter_observed', 'real duplicate mask observed')
    check_equal(runtime['library_matching_performed'], True, 'real AB matcher')
    check_equal(audit['status'], 'passed', 'guarded AB observer passes')
    for name, pin in (
        ('external_overlay_runtime.json', audit['runtime_report_sha256']),
        ('submission.csv', audit['csv_sha256']),
        ('submission_external_control.csv', sha(work / 'shared_head.csv')),
        ('submission_external_proposed.csv', None), ('external_overlay_audit.json', None),
        ('champion_AB_reference_mask.json', None), ('champion_AB_mask_install.json', None),
        ('matching.log', None),
    ):
        seal(sealed, ab / name, pin)
    for ref in runtime['libraries'].values():
        seal(sealed, local_path(ref['path']), ref['sha256'])
    return runtime, receipt, ab


def compare_reference_masks(c2, c1):
    runtime2, mask2, _ = c2
    runtime1, mask1, _ = c1
    check_equal(runtime2['libraries'], runtime1['libraries'], 'identical AB libraries')
    check_equal(mask2['query_signature_count'], mask1['query_signature_count'], 'identical query duplicate fingerprints')
    for label in ('A', 'B'):
        a, b = mask2['counters'], mask1['counters']
        for key in ('considered', 'query_content_removed'):
            field = f'{label}_{key}'
            check_equal(a.get(field, 0), b.get(field, 0), 'duplicate/reference counter ' + field)
        removed = f'{label}_target_identity_removed'
        check_equal(b.get(removed, 0), 0, 'C1 same-id allowed')
        check_equal(runtime1['reference_counts'][label],
                    runtime2['reference_counts'][label] + a.get(removed, 0), 'only AB identity exclusion differs')


def save_predictions(out, predictions, rows, sealed):
    for name, values in predictions.items():
        target = out / (name + '.csv')
        write_rows(target, ('molecule_id', 'smiles'),
                   ({'molecule_id': mid, 'smiles': raw} for mid, raw in values.items()))
        seal(sealed, target)
    routing = out / 'routing.csv'
    write_rows(routing, tuple(rows[0]), rows)
    seal(sealed, routing)


def predict(out, ids, head, b_pre, nodes, graph, donors, query, observed, library_max, sealed):
    runtime, _, ab = observed
    matches = by_id(runtime['actual_matches'])
    a = prediction_csv(ab / 'submission.csv', ids)
    proposed, accepted = replay_ab(head, matches)
    check_equal(proposed, prediction_csv(ab / 'submission_external_proposed.csv', ids), 'AB ranking proof')
    check_equal(a, accepted, 'official metric guard reproduction for A')
    _, b = replay_ab(b_pre, matches)
    c = rerank(a, graph, donors)
    seal(sealed, verify_original_network(a, c, query, out / 'original_network_C'))
    predictions = dict(head=head, A=a, B=b, C=c)
    rows = route_fixed_gate(ids, predictions, nodes, runtime, dict.fromkeys(ids, 'fresh_components'))
    predictions['D'] = predictions.pop('G')
    details = by_id(runtime['details'])
    for row in rows:
        mid = row['molecule_id']
        row['attempted_c'] = row['gate_arm'] == 'C'
        row['ab_observed'] = mid in matches
        row['ab_above_threshold'] = matches.get(mid, {}).get('above_threshold', False)
        internal = library_max.get(mid, 0.0)
        row['internal_library_max'] = internal if np.isfinite(internal) else None
        row['ab_skipped_internal_protection'] = not row['ab_observed'] and internal >= .90
        row['ab_guard_preserved_control'] = details[mid]['validity_guard_preserved_control']
        for arm in predictions:
            row[arm + '_top1_identity'] = head_identity(predictions[arm][mid])
    save_predictions(out, predictions, rows, sealed)
    return rows, predictions


def paired_events(rows, after, before):
    success = failure = damage = 0
    for row in rows:
        valid_before = row[before + '_rank'] == 1
        valid_after = row[after + '_rank'] == 1
        changed = row[before + '_top1_identity'] != row[after + '_top1_identity']
        success += not valid_before and valid_after
        failure += changed and not valid_before and not valid_after
        damage += valid_before and not valid_after
    wrong = sum(row[before + '_rank'] != 1 for row in rows)
    correct = len(rows) - wrong
    return dict(correct_repairs=success, wrong_redirects=failure, harms=damage,
                initially_wrong=wrong, initially_correct=correct,
                repair_rate=success / wrong if wrong else None,
                harm_rate=damage / correct if correct else None)


def summarize(rows, *, inference=True):
    n = len(rows)
    switched = [row for row in rows if row['attempted_c']]
    counts = dict(n=n, components=len({row['component_id'] for row in rows}),
                  triggered=len(switched), changed_lists=sum(row['gate_changed_list'] for row in rows),
                  trigger_rate=len(switched) / n if n else None,
                  ab_accepted_identity_change=sum(row['actual_ab_changed_identity'] for row in rows),
                  ab_guard_rollbacks=sum(row['ab_guard_preserved_control'] for row in rows))
    if not n:
        return counts
    values = {m: {arm: np.array([metric_value(row[arm + '_rank'], m) for row in rows]) for arm in ARMS}
              for m in METRICS}
    counts['metrics'] = {arm: {m: float(values[m][arm].mean()) for m in METRICS} for arm in ARMS}
    counts['triggered_events_against_B'] = paired_events(switched, 'D', 'B')
    counts['ab_correct_top1_kept'] = {arm: sum(row[arm + '_rank'] == 1 and row['A_rank'] == 1 and row['ab_match_correct'] is True
                                               for row in rows) for arm in ARMS}
    counts['ab_correct_top1_opportunities'] = sum(row['A_rank'] == 1 and row['ab_match_correct'] is True for row in rows)
    counts['top1_events'] = {f'{a}_minus_{b}': paired_events(rows, a, b) for a, b in PAIRS}
    if inference:
        components = [row['component_id'] for row in rows]
        counts['paired'] = {
            f'{a}_minus_{b}': {m: summarize_paired(values[m][a], values[m][b], components) for m in METRICS}
            for a, b in PAIRS
        }
    return counts


def evaluate_mode(data, truth, out, strict_ids):
    rows, predictions = data
    for row in rows:
        mid = row['molecule_id']
        label = truth[mid]['official_identity']
        hit = row['ab_match_identity']
        row['ab_match_correct'] = hit == label if row['ab_above_threshold'] else None
        for arm, values in predictions.items():
            row[arm + '_rank'] = first_correct_rank(label, values[mid])
        row['effect_D_vs_B'] = ('repair' if row['B_rank'] != 1 and row['D_rank'] == 1
                                else 'harm' if row['B_rank'] == 1 and row['D_rank'] != 1
                                else 'wrong_redirect' if row['B_rank'] != 1 and
                                row['B_top1_identity'] != row['D_top1_identity'] else 'no_top1_change')
    bins = {'all': rows, 'connected': [row for row in rows if row['degree'] > 0],
            'triggered': [row for row in rows if row['attempted_c']],
            'no_threshold_match': [row for row in rows if not row['ab_above_threshold']],
            'preexisting_library_protected': [row for row in rows if row['ab_skipped_internal_protection']],
            'matched_below_threshold': [row for row in rows if row['ab_observed'] and not row['ab_above_threshold']]}
    if strict_ids is not None:
        bins['strictly_separated'] = [row for row in rows if row['molecule_id'] in strict_ids]
        bins['strictly_separated_connected'] = [row for row in bins['strictly_separated'] if row['degree'] > 0]
    for prefix, level in (('high', STRONG), ('low', LOW)):
        selected = [row for row in rows if row['ab_confidence'] == level]
        bins[prefix] = selected
        for name, correct in (('correct', True), ('incorrect', False)):
            bins[f'{prefix}_{name}'] = [row for row in selected if row['ab_match_correct'] is correct]
        bins[f'{prefix}_correct_actual_promotions'] = [
            row for row in selected if row['ab_match_correct'] is True and row['actual_ab_changed_identity']
        ]
    group = defaultdict(list)
    for row in rows:
        group[row['component_id']].append(row)
    records = [{'component_id': comp, **summarize(values, inference=False)}
               for comp, values in sorted(group.items()) if any(row['degree'] for row in values)]
    write_rows(out / 'per_query.csv', tuple(rows[0]), rows)
    save(out / 'by_component.json', records)
    return {name: summarize(value) for name, value in bins.items()}, records


def reference_transitions(c2, c1, ids, out):
    rows = [
        dict(molecule_id=mid, component_id=c2[mid]['component_id'], degree=c2[mid]['degree'],
             **{f'{mode}_{column}': source[mid][column]
                for mode, source in zip(MODES, (c2, c1))
                for column in ('ab_confidence', 'ab_match_identity', 'ab_match_correct', 'ab_cosine',
                               'ab_matched_peaks', 'actual_ab_changed_identity', 'attempted_c',
                               'A_rank', 'B_rank', 'C_rank', 'D_rank')})
        for mid in ids
    ]
    write_rows(out / 'paired_AB_reference_conditions.csv', tuple(rows[0]), rows)
    return {
        arm: {metric: summarize_paired(
            np.array([metric_value(c1[mid][arm + '_rank'], metric) for mid in ids]),
            np.array([metric_value(c2[mid][arm + '_rank'], metric) for mid in ids]),
            [c2[mid]['component_id'] for mid in ids],
        ) for metric in METRICS}
        for arm in ARMS
    }


def write_table(out, results):
    lines = ['# 固定门控评分摘要', '',
             '| AB 参考条件 | 范围 | 题数 | 触发 | D 对 B 纠错／误改／误伤 | B／C／D MRR@25 | B／C／D Top-1 | B／C／D Recall@25 | D−B MRR@25 95% CI |',
             '|---|---|---:|---:|---:|---|---|---|---|']
    for mode, result in results.items():
        for group, data in result['summaries'].items():
            n = data['n']
            if not n:
                lines.append(f'| {mode} | {group} | 0 | — | — | — | — | — | — |')
                continue
            metrics = data['metrics']
            mrr = '／'.join(f'{metrics[arm]["MRR@25"]:.6f}' for arm in ARMS)
            top1 = '／'.join(str(round(metrics[arm]['Top-1'] * n)) for arm in ARMS)
            recall = '／'.join(str(round(metrics[arm]['Recall@25'] * n)) for arm in ARMS)
            events = data['top1_events']['D_minus_B']
            outcome = '／'.join(str(events[key]) for key in ('correct_repairs', 'wrong_redirects', 'harms'))
            interval = data['paired']['D_minus_B']['MRR@25']['component_bootstrap_ci_95']
            span = '—' if interval is None else f'[{interval[0]:+.6f}, {interval[1]:+.6f}]'
            lines.append(f'| {mode} | {group} | {n} | {data["triggered"]} | {outcome} | {mrr} | {top1} | {recall} | {span} |')
    lines += ['', '同一批新分量的 C2 共享头固定。class1 和 class2 仅指 AB 参考处是否允许同身份参考。',
              '两者均应用原谱内容重复过滤。采集独立性仍需有来源证明。',
              'Top-1 与 Recall@25 表内为题数。95% 区间按整分量重采样。',
              '', '[机器结果](result.json) · [AB 参考条件配对](paired_AB_reference_conditions.csv)']
    (out / 'METRICS.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run_experiment(run, manifest, out, independence_audit, gate_freeze):
    assert_official_rdkit()
    if out.exists():
        raise FileExistsError('Preserve any previously frozen result')
    out.mkdir(parents=True)
    sealed = {}
    frozen = verify_gate_freeze(gate_freeze, sealed)
    for name in ('network_component_statistics_20261118.py', 'replay_network_neighbor_shuffle_20261118.py',
                 'network_followup_audit_20261117.py', 'evaluate_independent_network_20261118.py',
                 'evaluate_network_followup_20261117.py'):
        seal(sealed, ROOT / 'scripts' / name)
    for path in (Path(__file__), OLD_GATE / 'PROTOCOL.md', Path(masks.__file__),
                 ROOT / 'validation/metric.py', AB_RECIPE):
        seal(sealed, path)
    panel, work, query, ids, keys, truth_path = bound_data(run, manifest, sealed)
    validate_new_panel(panel)
    nodes, graph, graph_summary = graph_inputs(panel, manifest.parent, query, out, ids, sealed)
    strict_ids = component_sensitivity(independence_audit, manifest, nodes, sealed)
    head = prediction_csv(work / 'shared_head.csv', ids)
    evidence = pd.read_parquet(work / 'frozen_candidate_evidence.parquet', columns=['molecule_id', 'library_max'])
    library_max = {str(mid): float(value) for mid, value in
                   evidence.groupby('molecule_id', sort=False).library_max.first().items()}
    donors = {mid: mid for mid in graph}
    b_pre = rerank(head, graph, donors)
    seal(sealed, verify_original_network(head, b_pre, query, out / 'original_network_B'))
    recipe = read(AB_RECIPE)
    prepared, observations = {}, {}
    for mode in MODES:
        target = out / mode
        target.mkdir()
        print('Running genuine AB with external reference condition', mode, flush=True)
        observations[mode] = observed_ab(mode, target, query, work, ids, keys, recipe, sealed)
        prepared[mode] = predict(target, ids, head, b_pre, nodes, graph, donors, query, observations[mode],
                                 library_max, sealed)
    compare_reference_masks(observations['class2'], observations['class1'])
    seal_path = out / 'prediction_bindings_before_labels.json'
    save(seal_path, dict(status='predictions_sealed', shared_head_reference_mode='class2',
                         ab_reference_modes=MODES, network=NETWORK, gate_source_sha256=GATE_SHA,
                         cohort_seed=frozen['cohort_seed'], seed=DEFAULT_SEED,
                         component_bootstrap_trials=DEFAULT_BOOTSTRAP_TRIALS,
                         rdkit=rdkit.__version__, bindings=sealed))
    print('Predictions and routing sealed. Scoring labeled outcomes.', flush=True)
    truth_pin = panel['artifact_sha256'][truth_path.name]
    check_equal(sha(truth_path), truth_pin, 'nonlocked scoring labels')
    truth = by_id(csv_rows(truth_path))
    check_equal(set(truth), set(ids), 'scoring cohort')
    label_ids = {row['official_identity'] for row in truth.values()}
    if len(label_ids) != len(ids) or any(identity(row['smiles']) != row['official_identity'] for row in truth.values()):
        raise ValueError('Invalid or duplicate identities in scoring labels')
    check_equal(label_ids, set(keys['blocked_official_identities']), 'C2 exclusion identities')
    old_ids = {row['official_identity'] for path in OLD_NONLOCKED_TRUTH for row in csv_rows(path)}
    check_equal(label_ids & old_ids, set(), 'new queries disjoint from previously scored gate panels')
    score_results, mode_detailed = {}, {}
    for mode, data in prepared.items():
        summary, components = evaluate_mode(data, truth, out / mode, strict_ids)
        mode_detailed[mode] = data[0]
        score_results[mode] = dict(summaries=summary, components=components,
                                   library_counts=observations[mode][0]['reference_counts'],
                                   reference_mask=observations[mode][1])
    c2, c1 = (by_id(mode_detailed[mode]) for mode in MODES)
    if any(row['ab_match_correct'] is True for row in c2.values()):
        raise ValueError('C2 accepted a match of a masked query identity')
    added = [mid for mid in ids if c1[mid]['ab_match_correct'] is True and c2[mid]['ab_match_correct'] is not True]
    transitions = reference_transitions(c2, c1, ids, out)
    for path, expected in sealed.items():
        check_equal(sha(ROOT / path), expected, 'sealed experimental input and prediction ' + path)
    save(out / 'result.json', dict(status='completed_new_component_gate_validation', queries=len(ids),
                                  connected_queries=sum(int(row['degree']) > 0 for row in nodes.values()),
                                  strict_sensitivity_available=strict_ids is not None,
                                  graph=graph_summary, seed=DEFAULT_SEED, modes=score_results,
                                  AB_ref_class1_minus_class2=transitions,
                                  same_id_AB_correct_hits_enabled=added, truth_sha256=truth_pin,
                                  prediction_seal_sha256=sha(seal_path), no_gate_design_id_overlap=True,
                                  reference_caveat='AB condition changes same-identity reference availability only. '
                                  'Original duplicate suppression is applied in both modes. '
                                  'Winner acquisition independence is not established by that suppression.'))
    write_table(out, score_results)
    for mode, result in score_results.items():
        all_results = result['summaries']['all']
        print(mode, 'queries', all_results['n'], 'triggered', all_results['triggered'],
              'D-B MRR', all_results['paired']['D_minus_B']['MRR@25']['delta_mean'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', type=Path, required=True)
    parser.add_argument('--panel-manifest', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--component-independence', type=Path,
                        default=VALIDATION_REPORT / 'component_independence.json')
    parser.add_argument('--frozen-gate', type=Path, default=VALIDATION_REPORT / 'frozen_gate.json')
    args = parser.parse_args()
    run_experiment(inside(args.run_root), inside(args.panel_manifest), inside(args.out),
                   inside(args.component_independence), inside(args.frozen_gate))
