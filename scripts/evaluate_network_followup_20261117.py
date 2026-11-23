"""Evaluate only completed, SHA-bound ABC tails with the official CASMI identity.

Prediction bindings are sealed before labels are parsed. No model execution,
parameter selection, training, or external requests occur in this evaluator.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import csv
import hashlib
import json
import math
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / '.cache/rdkit-official-linux-2026033'), str(ROOT)]
ARMS = ('A', 'B', 'C')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def sha(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')


def inside(path):
    result = Path(path).resolve()
    if not result.is_relative_to(ROOT):
        raise ValueError('All experiment paths must stay in D workspace')
    return result


def csv_rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def check_equal(actual, expected, name):
    if actual != expected:
        raise ValueError('Binding differs: ' + name)


def bound_inputs(run, allow_canary=False):
    from scripts.run_network_production_20261117 import validate, BASE, NETWORK, PIN, NETWORK_PIN
    config, prep = validate(run)
    proof_path = run / 'verification.json'
    proof = read(proof_path)
    if proof.get('status') not in ('completed_shared_head', 'completed_original0488_full_csv'):
        raise ValueError('Real production completion is required')
    if proof.get('full_parent_initialization_executed') is not True:
        raise ValueError('Tail-only or synthetic results cannot count as full inference')
    if config.get('canary_only') and not allow_canary:
        raise ValueError('Single-query canary is engineering evidence; use explicit --allow-canary for its descriptive audit')
    check_equal(proof['configuration_sha256'], sha(run / 'configuration.json'), 'production configuration')
    check_equal(proof['configuration_sha256'], prep['configuration_sha256'], 'prepared production configuration')
    check_equal(proof['original_notebook_sha256'], PIN, 'production notebook')
    check_equal(proof['network_notebook_sha256'], NETWORK_PIN, 'network notebook')
    check_equal(proof['source_pins'], prep['source_pins'], 'prepared/executed source inventory')
    check_equal(config['panel_manifest_sha256'], sha(config['panel_manifest']), 'frozen panel manifest')
    check_equal(proof['query_sha256'], sha(config['inference_queries_file']), 'prediction queries')
    check_equal(proof['query_sha256'], config['query_test_sha256'], 'prepared prediction queries')
    for flag in ('PIPELINE_DONE', 'NEURAL_OK', 'CONSENSUS_OK'):
        if proof.get('stage_flags', {}).get(flag) is not True:
            raise ValueError('Required production stage did not complete: ' + flag)
    required_shared = {'shared_head.csv', 'batch_variant_audit.json', 'guarded_tail_audit.json',
                       'frozen_candidate_evidence.parquet'}
    if not required_shared.issubset(proof.get('shared_artifacts', {})):
        raise ValueError('Shared production evidence/context inventory is incomplete')
    work = Path(config['work_root']).resolve()
    if not work.is_relative_to(run.resolve()):
        raise ValueError('Shared work root must stay inside its production run')
    for name, pin in proof['shared_artifacts'].items():
        path = (work / name).resolve()
        if not path.is_relative_to(work):
            raise ValueError('Shared artifact escapes its work root')
        check_equal(sha(path), pin, 'shared artifact ' + name)
    for name, pin in proof['source_pins'].items():
        check_equal(sha(run / 'executed_sources' / name), pin, 'executed source ' + name)
    shared_audits = {name: read(work / name) for name in ('batch_variant_audit.json', 'guarded_tail_audit.json')}
    for name, audit in shared_audits.items():
        if (audit.get('status') != 'passed' or audit.get('mode') != 'hidden_full'
                or not audit.get('checks') or not all(v is True for v in audit['checks'].values())):
            raise ValueError('Original shared stage audit did not pass: ' + name)
    head_sha = sha(work / 'shared_head.csv')
    check_equal(head_sha, proof['shared_head_csv_sha256'], 'shared head receipt')
    check_equal(head_sha, shared_audits['guarded_tail_audit.json']['csv_sha256'], 'original head CSV')
    check_equal(sha(work / 'submission.csv'), proof['output_sha256'], 'completed shared output')
    tail_root = run / 'tails'
    tail = read(tail_root / 'verification.json')
    if tail.get('status') != 'completed_ABC_tail_replay' or set(tail.get('arms', {})) != set(ARMS):
        raise ValueError('All three real tails must complete')
    for name, expected in (
        ('shared_run_verification_sha256', sha(proof_path)),
        ('shared_head_csv_sha256', proof['shared_head_csv_sha256']),
        ('query_sha256', proof['query_sha256']),
        ('configuration_sha256', proof['configuration_sha256']),
    ):
        check_equal(tail[name], expected, 'tail ' + name)
    check_equal(tail.get('reference_mode'), config['reference_mode'], 'tail reference condition')
    if tail.get('full_parent_initialization_executed_in_shared_run') is not True or tail.get('tail_only_replay') is not True:
        raise ValueError('Tail execution scope must explicitly identify its shared initialization')
    tail_source = 'scripts/replay_network_tails_20261117.py'
    check_equal(tail['source_pins'].get(tail_source), sha(ROOT / tail_source), 'tail replay source')
    check_equal(tail['source_pins'].get('original_notebook'), sha(BASE / 'notebook.ipynb'), 'tail parent notebook')
    check_equal(tail['source_pins'].get('network_notebook'), sha(NETWORK / 'notebook.ipynb'), 'tail network notebook')
    for name, pin in prep['source_pins'].items():
        check_equal(tail['source_pins'].get(name), pin, 'tail shared source ' + name)
    required_masks = {'champion_e1_mask_install.json', 'champion_e2_mask_install.json',
                      'champion_pubchem_mask_install.json', 'validation_e1_reference_audit.json',
                      'validation_e2_reference_audit.json'}
    if not required_masks.issubset(tail.get('shared_isolation_evidence', {})):
        raise ValueError('Missing shared reference-isolation evidence')
    for name, pin in tail['shared_isolation_evidence'].items():
        path = (work / name).resolve()
        if not path.is_relative_to(work):
            raise ValueError('Shared isolation path escapes its work root')
        check_equal(sha(path), pin, 'shared reference isolation ' + name)
    for name in ('champion_e1_mask_install.json', 'champion_e2_mask_install.json', 'champion_pubchem_mask_install.json'):
        mask = read(work / name)
        check_equal(mask.get('reference_mode'), config['reference_mode'], 'shared reference mode ' + name)
        if mask.get('status') not in ('installed', 'installed_no_static_filter'):
            raise ValueError('Shared reference hook was not installed: ' + name)
    e1, e2 = read(work / 'validation_e1_reference_audit.json'), read(work / 'validation_e2_reference_audit.json')
    if (e1.get('status') != 'installed' or e1.get('candidate_pool_filtered') is not False
            or not e1.get('libraries') or not any(Path(v['workdir']).name != 'mask_preflight' for v in e1['libraries'])
            or not all(v.get('csr_offsets_preserved') is True and v.get('reference_mask_sha256') for v in e1['libraries'])):
        raise ValueError('E1 isolation lacks genuine runtime library evidence')
    if (e2.get('status') != 'passed' or e2.get('no_excluded_direct_or_representative_rows') is not True
            or e2.get('candidate_pool_filtered') is not False or not e2.get('reference_mask_sha256')):
        raise ValueError('E2 runtime reference indexes were not proven isolated')
    ids = list(map(str, config['active_ids']))
    if not ids or len(ids) != len(set(ids)):
        raise ValueError('Unique nonempty prediction IDs required')
    predictions, bindings = {}, {}
    def bind(path, pin=None, description='artifact'):
        path = inside(path)
        actual = sha(path)
        if pin is not None:
            check_equal(actual, pin, description)
        bindings[str(path.relative_to(ROOT))] = actual
        return actual

    for name, pin in tail['shared_isolation_evidence'].items():
        bind(work / name, pin, 'sealed shared isolation ' + name)
    for name, pin in prep['panel_artifacts'].items():
        bind(name, pin, 'sealed panel artifact ' + name)
    bind(run / 'preparation.json')
    bind(ROOT / tail_source, tail['source_pins'][tail_source], 'sealed tail replay source')
    for arm in ARMS:
        item = tail['arms'][arm]
        if item.get('status') != 'completed' or item.get('tail_only_replay') is not True or item.get('full_parent_initialization_executed_in_shared_run') is not True:
            raise ValueError('Incomplete or ambiguous arm execution scope: ' + arm)
        check_equal(item['input_head_sha256'], head_sha, arm + ' shared head')
        check_equal(item['query_sha256'], proof['query_sha256'], arm + ' query input')
        arm_root = (tail_root / arm).resolve()
        path = (tail_root / item['csv']).resolve()
        if not path.is_relative_to(tail_root.resolve()):
            raise ValueError('Arm CSV must stay inside the sealed tail directory')
        check_equal(path, arm_root / 'submission.csv', arm + ' exact CSV location')
        bind(path, item['sha256'], arm + ' CSV')
        arm_config_path = arm_root / 'configuration.json'
        bind(arm_config_path, item['arm_configuration_sha256'], arm + ' configuration')
        expected_config = dict(config, work_root=str(arm_root), run_root=str(arm_root),
                               shared_source_run_root=str(run), diagnostic_tail_arm=arm)
        check_equal(read(arm_config_path), expected_config, arm + ' isolated context inheritance')
        check_equal(read(arm_root / 'verification.json'), item, arm + ' standalone receipt')
        bind(arm_root / 'verification.json')
        for step in item.get('steps', []):
            step_path = (arm_root / (step['name'] + '.py')).resolve()
            if not step_path.is_relative_to(arm_root):
                raise ValueError('Arm executed source escapes its directory')
            bind(step_path, step['source_sha256'], arm + ' executed ' + step['name'])
        required_steps = {'A': {'cell32_AB'}, 'B': {'cell32_network', 'cell33_AB', 'cell34_chain_observer'},
                          'C': {'cell32_AB', 'cell32_network_after_AB'}}
        check_equal({step['name'] for step in item.get('steps', [])}, required_steps[arm], arm + ' completed steps')
        required_audits = {'external_overlay_audit.json', 'batch_variant_audit.json', 'guarded_tail_audit.json'}
        if arm != 'A': required_audits.add('network_audit.json')
        if arm == 'B': required_audits.add('champion_network_audit.json')
        if not required_audits.issubset(item.get('audit_file_sha256', {})):
            raise ValueError('Missing actual stage audits in arm ' + arm)
        for name, pin in item['audit_file_sha256'].items():
            audit_path = (arm_root / name).resolve()
            if not audit_path.is_relative_to(arm_root):
                raise ValueError('Arm audit path escapes its directory')
            bind(audit_path, pin, arm + ' audit ' + name)
        for name in ('batch_variant_audit.json', 'guarded_tail_audit.json'):
            check_equal(sha(arm_root / name), sha(work / name), arm + ' unchanged original receipt ' + name)
        stage_names = {'AB': 'external_overlay_audit.json'}
        if arm != 'A': stage_names['network'] = 'network_audit.json'
        if arm == 'B': stage_names['chain'] = 'champion_network_audit.json'
        audits = {}
        for label, filename in stage_names.items():
            audit = read(arm_root / filename); audits[label] = audit
            if (audit.get('status') != 'passed' or audit.get('mode') != 'hidden_full'
                    or not audit.get('checks') or not all(v is True for v in audit['checks'].values())):
                raise ValueError('Actual stage audit failed: ' + arm + '/' + label)
            check_equal(item['audits'][label], dict(status=audit['status'], csv_sha256=audit.get('csv_sha256')),
                        arm + ' summarized audit ' + label)
        ab = audits['AB']
        bind(arm_root / 'external_overlay_runtime.json', ab['runtime_report_sha256'], arm + ' AB runtime')
        check_equal(read(arm_root / 'external_overlay_runtime.json')['queries_sha256'], proof['query_sha256'], arm + ' AB observed queries')
        bind(arm_root / 'submission_external_control.csv', ab['control_sha256'], arm + ' AB input')
        bind(arm_root / 'champion_AB_reference_mask.json', item['AB_mask_sha256'], arm + ' AB reference mask')
        mask = read(arm_root / 'champion_AB_reference_mask.json')
        if mask.get('status') != 'runtime_reference_filter_observed' or mask.get('reference_mode') != config['reference_mode']:
            raise ValueError('AB reference filtering did not run under its declared condition: ' + arm)
        install = read(arm_root / 'champion_AB_mask_install.json')
        if (install.get('status') != 'installed' or install.get('reference_mode') != config['reference_mode']
                or install.get('all_A_B_references_filtered_before_index') is not True):
            raise ValueError('AB reference filters did not cover both sources: ' + arm)
        bind(arm_root / 'champion_AB_mask_install.json')
        check_equal(install['source_script_sha256'], prep['source_pins']['champion_reference_masks_20261115.py'], arm + ' AB mask source')
        if arm == 'A':
            check_equal(ab['control_sha256'], head_sha, 'A head-to-AB input')
            check_equal(ab['csv_sha256'], item['sha256'], 'A AB-to-final output')
        else:
            network = audits['network']
            bind(arm_root / 'network_runtime.json', network['runtime_sha256'], arm + ' network runtime')
            bind(arm_root / 'network_control.csv', network['control_sha256'], arm + ' network input')
            check_equal(network['function_sha256'], '33153de76fccebe4ed2325bea7649573219e4cfb964483cd5c335ac7dc7e93b8', arm + ' network function')
            check_equal(network['configuration'], dict(LAM=.35, TAU=.6, matched_peaks_min=6, neighbor_top_k=5,
                         edge_power=4, protected_prefix=0, extra_library_or_AB_protection=False), arm + ' fixed network parameters')
            if arm == 'B':
                check_equal(network['control_sha256'], head_sha, 'B head-to-network input')
                check_equal(ab['control_sha256'], network['csv_sha256'], 'B network-to-AB input')
                check_equal(ab['csv_sha256'], item['sha256'], 'B AB-to-final output')
                check_equal(audits['chain']['csv_sha256'], item['sha256'], 'B final chain observer')
            else:
                check_equal(ab['control_sha256'], head_sha, 'C head-to-AB input')
                check_equal(network['control_sha256'], ab['csv_sha256'], 'C AB-to-network input')
                check_equal(network['csv_sha256'], item['sha256'], 'C network-to-final output')
                recipe_path = arm_root / 'diagnostic_recipe.json'
                recipe_sha = bind(recipe_path, item['diagnostic_recipe_sha256'], 'C diagnostic recipe')
                recipe = read(recipe_path)
                check_equal(network['branch'], 'diagnostic_network_after_AB', 'C diagnostic branch')
                check_equal(network['recipe_sha256'], recipe_sha, 'C diagnostic recipe audit binding')
                check_equal(recipe['arm'], 'C', 'C recipe arm')
                check_equal(recipe['parent_csv_sha256'], ab['csv_sha256'], 'C recipe AB parent')
                check_equal(recipe['shared_head_csv_sha256'], head_sha, 'C recipe shared head')
                check_equal(recipe['query_sha256'], proof['query_sha256'], 'C recipe query')
                check_equal(recipe['shared_configuration_sha256'], proof['configuration_sha256'], 'C recipe context')
                check_equal(recipe['network'], network['configuration'], 'C recipe fixed network')
        rows = csv_rows(path)
        check_equal([r['molecule_id'] for r in rows], ids, arm + ' ID order')
        predictions[arm] = {r['molecule_id']: r['smiles'] for r in rows}
    for path in (run / 'configuration.json', proof_path, tail_root / 'verification.json',
                 Path(config['inference_queries_file']), Path(config['panel_manifest'])):
        bindings[str(path.resolve().relative_to(ROOT))] = sha(path)
    return config, proof, predictions, bindings


def aggregate(rows, arm):
    n = len(rows)
    return dict(n=n, mrr=sum(r[arm + '_rr'] for r in rows) / n if n else None,
                top1=sum(r[arm + '_rank'] == 1 for r in rows),
                top25=sum(r[arm + '_rank'] is not None for r in rows))


def paired(rows, before, after, seed=20261117, replicates=10000):
    import numpy as np
    values = np.asarray([r[after + '_rr'] - r[before + '_rr'] for r in rows], dtype=float)
    if not len(values):
        return dict(n=0)
    rng = np.random.default_rng(seed)
    samples = np.empty(replicates, dtype=float)
    for i in range(replicates):
        samples[i] = rng.choice(values, size=len(values), replace=True).mean()
    result = dict(n=len(values), mean_delta=float(values.mean()),
                  query_bootstrap_interval=np.quantile(samples, [.025, .975]).tolist(),
                  improved=int((values > 0).sum()), worsened=int((values < 0).sum()),
                  unchanged=int((values == 0).sum()),
                  top1_repairs=sum(r[before + '_rank'] != 1 and r[after + '_rank'] == 1 for r in rows),
                  top1_losses=sum(r[before + '_rank'] == 1 and r[after + '_rank'] != 1 for r in rows))
    groups = {}
    for row, value in zip(rows, values):
        groups.setdefault(row['component_id'], []).append(float(value))
    totals = np.asarray([sum(v) for v in groups.values()])
    counts = np.asarray([len(v) for v in groups.values()])
    result['graph_components'] = len(groups)
    result['largest_component'] = int(counts.max())
    if len(groups) >= 2:
        component_samples = np.empty(replicates)
        for i in range(replicates):
            indices = rng.integers(0, len(groups), size=len(groups))
            component_samples[i] = totals[indices].sum() / counts[indices].sum()
        result['component_bootstrap_sensitivity_interval'] = np.quantile(component_samples, [.025, .975]).tolist()
    result['uncertainty_scope'] = 'Descriptive fixed-cohort resampling; shared graph and pretrained exposure prevent clean independent generalization claims.'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', type=Path, required=True)
    parser.add_argument('--graph-root', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--allow-canary', action='store_true')
    args = parser.parse_args()
    run, graph, out = map(inside, (args.run_root, args.graph_root, args.out))
    config, proof, predictions, bindings = bound_inputs(run, args.allow_canary)
    nodes_path, edges_path, summary_path = graph / 'nodes.csv', graph / 'edges.csv', graph / 'summary.json'
    node_rows = csv_rows(nodes_path)
    if not node_rows or not {'molecule_id', 'degree', 'component_id'}.issubset(node_rows[0]):
        raise ValueError('Graph nodes require explicit molecule_id, degree, component_id columns')
    nodes = {r['molecule_id']: r for r in node_rows}
    if len(nodes) != len(node_rows) or set(config['active_ids']) != set(nodes):
        raise ValueError('Graph must describe exactly the predicted cohort, including isolated nodes')
    graph_summary = read(summary_path)
    check_equal(graph_summary['query_test_sha256'], proof['query_sha256'], 'graph observed query bytes')
    check_equal(graph_summary['source_normalized_utf8_sha256'],
                '33153de76fccebe4ed2325bea7649573219e4cfb964483cd5c335ac7dc7e93b8', 'graph original algorithm')
    check_equal(graph_summary['LAM'], .35, 'graph LAM')
    check_equal(graph_summary['TAU'], .6, 'graph TAU')
    degrees = dict.fromkeys(nodes, 0)
    seen_edges = set()
    for edge in csv_rows(edges_path):
        source, target, weight = edge['source'], edge['target'], float(edge['weight'])
        if source == target or source not in nodes or target not in nodes or not math.isfinite(weight) or weight < .6:
            raise ValueError('Invalid graph edge')
        key = tuple(sorted((source, target)))
        if key in seen_edges:
            raise ValueError('Duplicate undirected graph edge')
        seen_edges.add(key); degrees[source] += 1; degrees[target] += 1
        check_equal(nodes[source]['component_id'], nodes[target]['component_id'], 'edge component')
    for mid, degree in degrees.items():
        check_equal(int(nodes[mid]['degree']), degree, 'observed graph degree')
        if not nodes[mid]['component_id']:
            raise ValueError('Explicit component IDs required even for isolated queries')
    for path in (nodes_path, edges_path, summary_path):
        bindings[str(path.relative_to(ROOT))] = sha(path)
    panel_manifest = read(config['panel_manifest'])
    split_path = Path(config['panel_manifest']).parent / 'evaluation_split.json'
    split_map = {}
    if split_path.is_file():
        split_pin = panel_manifest.get('artifact_sha256', {}).get(split_path.name)
        if not split_pin:
            raise ValueError('Evaluation split requires a predeclared manifest fingerprint')
        check_equal(sha(split_path), split_pin, 'evaluation split')
        splits = read(split_path)
        dev, hold = splits['development_ids'], splits['holdout_ids']
        if len(dev) != len(set(dev)) or len(hold) != len(set(hold)) or set(dev) & set(hold):
            raise ValueError('Development/holdout identities overlap or repeat')
        split_map = {**dict.fromkeys(dev, 'development'), **dict.fromkeys(hold, 'holdout')}
        if not set(config['active_ids']).issubset(split_map):
            raise ValueError('All predicted queries need a frozen evaluation split')
        bindings[str(split_path.relative_to(ROOT))] = sha(split_path)
    elif not config['canary_only']:
        raise ValueError('Main cohort requires its frozen development/holdout split')
    out.mkdir(parents=True, exist_ok=False)
    save(out / 'prediction_bindings_before_labels.json', dict(
        created_at_utc=datetime.now(timezone.utc).isoformat(), bindings=bindings,
        labels_parsed=False, score_claim=False))

    from validation.metric import assert_official_rdkit, identity, molecular_formula, first_correct_rank, parse_guesses
    assert_official_rdkit()
    truth_path = inside(config['truth_control_file'])
    declared = panel_manifest.get('artifact_sha256', {}).get(truth_path.name)
    if not declared:
        raise ValueError('Frozen panel must declare the truth fingerprint')
    check_equal(sha(truth_path), declared, 'truth snapshot')
    truth_rows = csv_rows(truth_path)
    truth = {r['molecule_id']: r for r in truth_rows}
    if len(truth) != len(truth_rows) or not set(config['active_ids']).issubset(truth):
        raise ValueError('Truth identities are incomplete or duplicated')
    runtime = run / 'tails/A/external_overlay_runtime.json'
    ab = read(runtime)
    hits = {r['molecule_id'] for r in ab.get('actual_matches', []) if r.get('above_threshold')}
    evaluated = {r['molecule_id'] for r in ab['actual_matches']}
    details = {r['molecule_id']: r for r in ab.get('details', [])}
    import pandas as pd
    evidence = pd.read_parquet(Path(config['work_root']) / 'frozen_candidate_evidence.parquet',
                               columns=['molecule_id', 'library_max'])
    library_max = {str(mid): float(value) for mid, value in
                   evidence.groupby('molecule_id', sort=False).library_max.first().items()}
    protected = {mid for mid in config['active_ids'] if library_max.get(mid, 0.0) >= .90}
    if evaluated & protected:
        raise ValueError('AB evaluated a query that the original library rule should protect')
    rows = []
    for mid in config['active_ids']:
        target = truth[mid]
        check_equal(identity(target['smiles']), target['official_identity'], 'official truth identity')
        node = nodes[mid]
        row = dict(molecule_id=mid, panel=target.get('panel', 'unknown'),
                   evaluation_split=split_map.get(mid, 'canary_only'),
                   degree=int(node['degree']), component_id=node['component_id'],
                   AB_above_threshold=mid in hits,
                   AB_evaluated=mid in evaluated, AB_protected=mid in protected,
                   AB_skipped_other=mid not in evaluated and mid not in protected,
                   AB_accepted_change=bool(details.get(mid, {}).get('accepted_changed', False)))
        formula = molecular_formula(target['smiles'])
        for arm in ARMS:
            guesses = parse_guesses(predictions[arm][mid])
            identities = [identity(s) for s in guesses]
            if None in identities or len(set(identities)) != len(identities):
                raise ValueError('Invalid or duplicate official identities in actual final CSV: ' + arm + '/' + mid)
            rank = first_correct_rank(target['official_identity'], guesses)
            row[arm + '_rank'] = rank
            row[arm + '_rr'] = 1.0 / rank if rank else 0.0
            row[arm + '_same_formula_wrong_top1'] = rank != 1 and molecular_formula(guesses[0]) == formula
        row['B_minus_A'] = row['B_rr'] - row['A_rr']
        row['C_minus_B'] = row['C_rr'] - row['B_rr']
        row['B_A_changed_list'] = predictions['B'][mid] != predictions['A'][mid]
        row['C_B_changed_list'] = predictions['C'][mid] != predictions['B'][mid]
        rows.append(row)
    with (out / 'per_query.csv').open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    groups = {'all': rows, 'with_neighbors': [r for r in rows if r['degree'] > 0],
              'isolated': [r for r in rows if r['degree'] == 0],
              'AB_hit': [r for r in rows if r['AB_above_threshold']],
              'AB_no_hit_evaluated': [r for r in rows if r['AB_evaluated'] and not r['AB_above_threshold']],
              'AB_protected': [r for r in rows if r['AB_protected']],
              'AB_skipped_other': [r for r in rows if r['AB_skipped_other']]}
    for field in ('panel', 'evaluation_split'):
        for value in sorted({r[field] for r in rows}):
            groups[field + ':' + value] = [r for r in rows if r[field] == value]
    summaries = {name: {arm: aggregate(subset, arm) for arm in ARMS} for name, subset in groups.items()}
    comparisons = {name: dict(B_minus_A=paired(subset, 'A', 'B'), C_minus_B=paired(subset, 'B', 'C'))
                   for name, subset in groups.items() if subset}
    for path, pin in bindings.items():
        check_equal(sha(ROOT / path), pin, 'inputs unchanged after evaluation')
    result = dict(status='completed_official_identity_diagnostic', n=len(rows),
                  reference_mode=config['reference_mode'], canary_only=bool(config['canary_only']),
                  official_rdkit='2026.03.3', summaries=summaries, comparisons=comparisons,
                  truth_sha256=sha(truth_path), bindings=bindings, labels_parsed_after_prediction_seal=True,
                  public_score=None, private_gain_verified=False, pretrained_exposure=True,
                  graph_query_dependency=True, complete_hidden_query_attribution=False,
                  full_parent_initialization_executed=True)
    save(out / 'evaluation.json', result)
    text = ['# 网络ABC逐查询诊断', '',
            '实际冻结cohort的本地参考隔离诊断；公共模型已有曝光，非隐藏榜分或干净独立泛化验证。', '',
            '| 臂 | N | MRR@25 | Top1 | Top25 |', '| --- | ---: | ---: | ---: | ---: |']
    for arm in ARMS:
        value = summaries['all'][arm]
        text.append(f"| {arm} | {value['n']} | {value['mrr']:.6f} | {value['top1']} | {value['top25']} |")
    text += ['', '逐查询见per_query.csv，分层与图相关性敏感性分析见evaluation.json。',
             '孤立点、未改善和受损查询均保留分母。canary只能解释运行路径，不能估计算法效益。', '']
    (out / 'REPORT.md').write_text('\n'.join(text), encoding='utf-8')
    print(json.dumps(dict(status=result['status'], n=len(rows), all=summaries['all']), ensure_ascii=False))


if __name__ == '__main__':
    main()
