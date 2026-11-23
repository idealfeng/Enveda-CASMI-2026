"""Evaluate fixed production A/B/C and a shared donor-randomization reference."""

import argparse
from collections import Counter
from contextlib import redirect_stdout
import json
from pathlib import Path
import random
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from rdkit import DataStructs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evaluate_network_followup_20261117 import check_equal, csv_rows, inside, read, save, sha
from scripts.network_component_statistics_20261118 import holm_adjust, summarize_paired, summarize_placebo
from scripts.replay_network_neighbor_shuffle_20261118 import (
    NETWORK, SEED, fingerprint, load_graph, original_source, prediction_csv,
    replay_ab, rerank, write_csv, z_score,
)
from validation.metric import assert_official_rdkit, first_correct_rank, identity, molecular_formula

PREVIEW = ROOT / 'runs/network_followup_20261117/independent_graph_preview_20261118_r2'
PANEL = ROOT / 'runs/network_followup_20261118/panel'
REPORT = ROOT / 'reports/network_followup_20261118'
ARMS = ('A', 'B', 'C')
METRICS = ('MRR@25', 'Top-1', 'Recall@25')
PAIRS = (('B', 'A'), ('C', 'A'), ('C', 'B'))
N_DRAWS = 499
NO_RANK = 26


def local_path(value):
    linux_prefix = '/mnt/d/Paper/casmi/'
    if value.startswith(linux_prefix):
        return ROOT / value[len(linux_prefix):]
    return inside(value)


def seal(store, path, expected=None):
    path = inside(path)
    digest = sha(path)
    if expected is not None:
        check_equal(digest, expected, str(path))
    store[path.relative_to(ROOT).as_posix()] = digest
    return path


def inputs(run, sealed):
    shared = read(seal(sealed, run / 'verification.json'))
    config = read(seal(sealed, run / 'configuration.json', shared['configuration_sha256']))
    work = local_path(config['work_root'])
    check_equal(config['reference_mode'], 'class2', 'reference mode')
    check_equal(shared['status'], 'completed_shared_head', 'production head status')
    check_equal(shared['full_parent_initialization_executed'], True, 'production scope')
    check_equal(shared['query_sha256'], config['query_test_sha256'], 'ordered query input')
    query_path = seal(sealed, local_path(config['inference_queries_file']), config['query_test_sha256'])
    panel_path = seal(sealed, PANEL / 'manifest.json', config['panel_manifest_sha256'])
    panel = read(panel_path)
    for name in ('PIPELINE_DONE', 'NEURAL_OK', 'CONSENSUS_OK'):
        check_equal(shared['stage_flags'][name], True, 'completed ' + name)
    for name, digest in shared['shared_artifacts'].items():
        seal(sealed, work / name, digest)
    for name in ('champion_e1_mask_install.json', 'champion_e2_mask_install.json',
                 'champion_pubchem_mask_install.json', 'validation_e1_reference_audit.json',
                 'validation_e2_reference_audit.json'):
        seal(sealed, work / name)
    check_equal(read(work / 'validation_e2_reference_audit.json')['no_excluded_direct_or_representative_rows'],
                True, 'E2 reference exclusions')
    ids = config['active_ids']
    check_equal(len(set(ids)), 189, 'frozen cohort')
    check_equal(set(ids), set(panel['active_ids']), 'cohort manifest IDs')
    head = prediction_csv(work / 'shared_head.csv', ids)
    ab = run / 'AB_once'
    proof = read(seal(sealed, ab / 'verification.json'))
    check_equal(proof['status'], 'completed_frozen_AB', 'real guarded AB')
    check_equal(proof['parent_verification_sha256'], sha(run / 'verification.json'), 'AB parent')
    check_equal(proof['head_sha256'], sha(work / 'shared_head.csv'), 'AB input head')
    check_equal(proof['query_sha256'], config['query_test_sha256'], 'AB query input')
    for name, digest in proof['bindings'].items():
        seal(sealed, ab / name, digest)
    runtime = read(ab / 'external_overlay_runtime.json')
    audit = read(ab / 'external_overlay_audit.json')
    check_equal(runtime['library_matching_performed'], True, 'observed original AB')
    check_equal(runtime['queries_sha256'], config['query_test_sha256'], 'observed AB query')
    check_equal(audit['runtime_report_sha256'], sha(ab / 'external_overlay_runtime.json'), 'AB receipt')
    check_equal(audit['control_sha256'], sha(work / 'shared_head.csv'), 'AB observed input head')
    matches = {row['molecule_id']: row for row in runtime['actual_matches']}
    check_equal(len(matches), len(runtime['actual_matches']), 'unique AB observations')
    proposed, ab_control = replay_ab(head, matches)
    check_equal(proposed, prediction_csv(ab / 'submission_external_proposed.csv', ids), 'AB proposal parity')
    check_equal(ab_control, prediction_csv(ab / 'submission.csv', ids), 'AB validated proposal parity')
    evidence = pd.read_parquet(ab / 'frozen_candidate_evidence.parquet', columns=['molecule_id', 'library_max'])
    lib_max = evidence.groupby('molecule_id', sort=False).library_max.first().to_dict()
    return head, ab_control, matches, lib_max, panel, query_path, runtime


def fixed_graph(query_path, sealed):
    from scripts.network_followup_audit_20261117 import GRAPH_COLUMNS

    preview = PREVIEW / 'query_graph_input.parquet'
    seal(sealed, preview, read(PREVIEW / 'result.json')['graph']['query_test_sha256'])
    current = pd.read_parquet(query_path, columns=GRAPH_COLUMNS)
    archived = pd.read_parquet(preview, columns=GRAPH_COLUMNS)
    # Original production preparation may rewrite Parquet bytes and metadata.
    check_equal(len(current), len(archived), 'spectrum projection length')
    for name in GRAPH_COLUMNS:
        if name in ('ms2_mzs', 'ms2_normalized_intensities'):
            equal = all(np.array_equal(x, y, equal_nan=True) for x, y in zip(current[name], archived[name]))
        else:
            equal = current[name].equals(archived[name])
        check_equal(equal, True, 'ordered graph spectrum projection ' + name)
    folder = PREVIEW / 'graph'
    nodes = csv_rows(seal(sealed, folder / 'nodes.csv'))
    edges = csv_rows(seal(sealed, folder / 'edges.csv'))
    graph = load_graph(nodes, edges)
    check_equal(len(edges), 35, 'fixed graph edge count')
    check_equal(len({r['component_id'] for r in nodes if int(r['degree'])}), 19, 'fixed component count')
    connected = sorted(mid for mid, links in graph.items() if links)
    check_equal(len(connected), 51, 'fixed connected query count')
    return graph, connected, {r['molecule_id']: int(r['component_id']) for r in nodes}


def donor_draws(graph, connected):
    rng = random.Random(SEED)
    yielded = set()
    rejected = 0
    while len(yielded) < N_DRAWS:
        donors = connected.copy()
        rng.shuffle(donors)
        key = tuple(donors)
        if key in yielded or any(donor in graph[mid] for mid, donor in zip(connected, donors)):
            rejected += 1
            continue
        yielded.add(key)
        yield dict(zip(connected, donors)), rejected


def network_cache(control, connected):
    candidates = {mid: control[mid].split(';') for mid in connected}
    features = {mid: [fingerprint(smi) for smi in values] for mid, values in candidates.items()}
    support = {}
    for mid in connected:
        vector = []
        for donor in connected:
            donor_fps = features[donor][:NETWORK['neighbor_top_k']]
            weights = 1 / np.arange(1, len(donor_fps) + 1)
            weights = weights / weights.sum()
            vector.append(np.array([
                sum(w * DataStructs.TanimotoSimilarity(fp, neighbor_fp)
                    for neighbor_fp, w in zip(donor_fps, weights) if neighbor_fp is not None)
                if fp is not None else 0.0 for fp in features[mid]
            ]))
        support[mid] = {donor: values for donor, values in zip(connected, vector)}
    return candidates, support


def replay_network(control, graph, donors, cache, *, trace=None):
    lists, support = cache
    result = control.copy()
    for mid, values in lists.items():
        if len(values) < 2:
            continue
        totals = np.zeros(len(values))
        for neighbor, weight in sorted(graph[mid].items()):
            totals += weight ** NETWORK['edge_power'] * support[mid][donors[neighbor]]
        scores = z_score(-np.log(np.arange(1, len(values) + 1))) + NETWORK['LAM'] * z_score(totals)
        order = np.argsort(-scores, kind='stable')
        result[mid] = ';'.join(values[index] for index in order)
        if trace is not None:
            trace[mid] = {values[i]: (float(totals[i]), float(scores[i])) for i in range(len(values))}
    return result


def verify_original_network(control, calculated, query_path, directory):
    directory.mkdir()
    csv_path = directory / 'submission.csv'
    write_csv(csv_path, ('molecule_id', 'smiles'),
              ({'molecule_id': mid, 'smiles': raw} for mid, raw in control.items()))
    scope = {}
    exec(compile(original_source(), 'pinned_rogers_network', 'exec'), scope)
    with (directory / 'original_network.log').open('w', encoding='utf-8') as log, redirect_stdout(log):
        scope['_n1c'](work=str(directory), inp=str(query_path.parent), LAM=NETWORK['LAM'], TAU=NETWORK['TAU'])
    check_equal(prediction_csv(csv_path, list(control)), calculated, 'pinned network implementation parity')
    return csv_path


def output_array(predictions, ids, index):
    array = np.full((len(ids), 25), -1, dtype=np.int16)
    for i, mid in enumerate(ids):
        ids_in_row = [index[mid][smi] for smi in predictions[mid].split(';')]
        array[i, :len(ids_in_row)] = ids_in_row
    return array


def ranks(array, key_indices):
    matches = np.any(array[..., None] == key_indices[:, None, :], axis=-1)
    return np.where(np.any(matches, axis=-1), np.argmax(matches, axis=-1) + 1, NO_RANK)


def metric_values(rank):
    return {'MRR@25': np.where(rank < NO_RANK, 1 / rank, 0.0),
            'Top-1': rank == 1, 'Recall@25': rank < NO_RANK}


def rates(after, before):
    correct = int(np.count_nonzero(before))
    count = len(before)
    gain = int(np.count_nonzero(after & ~before))
    loss = int(np.count_nonzero(~after & before))
    return dict(top1_repairs=gain, top1_harms=loss, repair_opportunities=count - correct,
                harm_opportunities=correct, repair_rate=gain / (count - correct) if count > correct else None,
                harm_rate=loss / correct if correct else None)


def stats(r, placebo, components, groups):
    results, draws = {}, {}
    for label, subset in groups.items():
        values = {arm: metric_values(r[arm][subset]) for arm in ARMS}
        sample = {arm: metric_values(placebo[arm][:, subset]) for arm in ('B', 'C')}
        results[label] = {'n': int(subset.sum()), 'metrics': {}, 'paired': {}, 'real_vs_placebo': {}}
        row = results[label]
        if not row['n']:
            continue
        row['metrics'] = {arm: {k: float(v.mean()) for k, v in metrics.items()}
                          for arm, metrics in values.items()}
        row['top1_repair_harm'] = {f'{a}-{b}': rates(values[a]['Top-1'], values[b]['Top-1']) for a, b in PAIRS}
        row['top1_repair_harm_placebo_mean'] = {}
        for a, b in PAIRS:
            before = values[b]['Top-1'] if b == 'A' else sample[b]['Top-1']
            after = sample[a]['Top-1']
            row['top1_repair_harm_placebo_mean'][f'{a}-{b}'] = dict(
                repairs=float(np.count_nonzero(after & ~before, axis=1).mean()),
                harms=float(np.count_nonzero(~after & before, axis=1).mean()),
            )
        for arm in ('B', 'C'):
            row['metrics'][arm + '_placebo_mean'] = {k: float(v.mean()) for k, v in sample[arm].items()}
        for left, right in PAIRS:
            key = f'{left}-{right}'
            row['paired'][key] = {}
            row['real_vs_placebo'][key] = {}
            for metric in METRICS:
                first, second = values[left][metric], values[right][metric]
                paired = summarize_paired(first, second, components[subset])
                paired.pop('component_rows')
                row['paired'][key][metric] = paired
                null_left = sample[left][metric].mean(axis=1)
                null_right = float(second.mean()) if right == 'A' else sample[right][metric].mean(axis=1)
                null_deltas = null_left - null_right
                placebo_summary = summarize_placebo(paired['delta_mean'], null_deltas)
                placebo_summary['protocol'] = 'conditional_fixed_graph_permutation'
                placebo_summary['conditional_one_sided_p_under_donor_exchangeability'] = (
                    (1 + placebo_summary['above_real'] + placebo_summary['tied_real']) / (1 + N_DRAWS)
                )
                placebo_summary['real_minus_placebo_mean'] = paired['delta_mean'] - null_deltas.mean()
                row['real_vs_placebo'][key][metric] = placebo_summary
                if label in ('all', 'connected'):
                    draws[label, key, metric] = null_deltas
    primary = results['connected']['paired']
    adjusted = holm_adjust({key: metrics['MRR@25']['exact_component_sign_flip_p_two_sided']
                            for key, metrics in primary.items()})
    return results, draws, adjusted


def bins(ids, matches, lib_max, head, a):
    rows = {}
    for mid in ids:
        match = matches.get(mid, {})
        cosine = match.get('cosine')
        peaks = match.get('matched_peaks')
        hit = match.get('above_threshold', False)
        protected = bool(lib_max.get(mid, 0.0) >= .90)
        if protected and match:
            raise ValueError('Protected query was observed by AB: ' + mid)
        confidence = 'no_hit'
        reason = 'internal_protected' if protected else 'other_not_evaluated'
        if match:
            reason = 'evaluated_below_threshold'
        if hit:
            confidence = 'high' if cosine >= .90 and peaks >= 6 else 'low'
            reason = ('hit_guard_rejected' if a[mid] == head[mid]
                      and head[mid].split(';')[0] != match['smiles'] else 'hit_passed_guard')
        value = lib_max.get(mid)
        rows[mid] = dict(ab_confidence=confidence, ab_reason=reason, ab_cosine=cosine,
                         ab_matched_peaks=peaks, ab_match_smiles=match.get('smiles'),
                         internal_library_max=float(value) if value is not None and np.isfinite(value) else None,
                         ab_changed_list=a[mid] != head[mid],
                         ab_changed_top1=a[mid].split(';')[0] != head[mid].split(';')[0])
    return rows


def component_rows(ids, components, connected, metadata, r, placebo):
    rows = []
    connected_mask = np.isin(ids, connected)
    for component in sorted(set(components[connected_mask])):
        subset = components == component
        row = dict(component_id=int(component), queries=int(subset.sum()),
                   high_hits=sum(metadata[mid]['ab_confidence'] == 'high' for mid in np.asarray(ids)[subset]),
                   low_hits=sum(metadata[mid]['ab_confidence'] == 'low' for mid in np.asarray(ids)[subset]),
                   accepted_ab_top1_changes=sum(metadata[mid]['ab_changed_top1'] for mid in np.asarray(ids)[subset]))
        metrics = {arm: metric_values(r[arm][subset]) for arm in ARMS}
        for arm, values in metrics.items():
            for k, v in values.items():
                row[f'{arm}_{k}'] = float(v.mean())
        for left, right in PAIRS:
            for k in METRICS:
                row[f'{left}-{right}_{k}'] = float(metrics[left][k].mean() - metrics[right][k].mean())
            for key, measure in rates(metrics[left]['Top-1'], metrics[right]['Top-1']).items():
                row[f'{left}-{right}_{key}'] = measure
        for arm in ('B', 'C'):
            for key, baseline in metric_values(placebo[arm][:, subset]).items():
                summary = summarize_placebo(metrics[arm][key].mean(), baseline.mean(axis=1))
                row[f'{arm}_placebo_mean_{key}'] = summary['placebo_mean']
                row[f'{arm}_minus_placebo_{key}'] = summary['real_delta'] - summary['placebo_mean']
                row[f'{arm}_placebo_025_{key}'], _, row[f'{arm}_placebo_975_{key}'] = summary['placebo_quantiles_025_50_975']
        rows.append(row)
    return rows


def evaluate(run, out):
    started = perf_counter()
    rdkit = assert_official_rdkit()
    original_source()
    sealed = {}
    seal(sealed, REPORT / 'PROTOCOL.md')
    seal(sealed, Path(__file__))
    for name in ('network_component_statistics_20261118.py', 'replay_network_neighbor_shuffle_20261118.py',
                 'external_library_overlay_20261109.py', 'network_followup_audit_20261117.py'):
        seal(sealed, ROOT / 'scripts' / name)
    head, a, matches, lib_max, panel, query, ab_runtime = inputs(run, sealed)
    graph, connected, by_component = fixed_graph(query, sealed)
    metadata = bins(list(head), matches, lib_max, head, a)
    cache_b, cache_c = network_cache(head, connected), network_cache(a, connected)
    ids = list(head)
    real = {mid: mid for mid in connected}
    trace_b, trace_c = {}, {}
    b_before_ab = replay_network(head, graph, real, cache_b, trace=trace_b)
    c = replay_network(a, graph, real, cache_c, trace=trace_c)
    check_equal(b_before_ab, rerank(head, graph, real), 'B exact network parity')
    check_equal(c, rerank(a, graph, real), 'C exact network parity')
    for arm, before, after in (('B', head, b_before_ab), ('C', a, c)):
        spot = verify_original_network(before, after, query, out / f'{arm}_original_network')
        seal(sealed, spot)
    _, b = replay_ab(b_before_ab, matches)
    predictions = dict(A=a, B=b, C=c, head=head, B_pre_AB=b_before_ab)
    candidate_universe = {mid: sorted(set(head[mid].split(';')) | set(a[mid].split(';'))
                                     | ({matches[mid]['smiles']} if matches.get(mid, {}).get('above_threshold') else set()))
                          for mid in ids}
    index = {mid: {smi: i for i, smi in enumerate(values)} for mid, values in candidate_universe.items()}
    for arm, values in predictions.items():
        path = out / f'{arm}.csv'
        write_csv(path, ('molecule_id', 'smiles'), ({'molecule_id': mid, 'smiles': values[mid]} for mid in ids))
        seal(sealed, path)
    placebo = {arm: [] for arm in ('B', 'C')}
    mappings = []
    for number, (donors, rejected) in enumerate(donor_draws(graph, connected), 1):
        pre_ab = replay_network(head, graph, donors, cache_b)
        _, mock_b = replay_ab(pre_ab, matches)
        mock_c = replay_network(a, graph, donors, cache_c)
        placebo['B'].append(output_array(mock_b, ids, index))
        placebo['C'].append(output_array(mock_c, ids, index))
        mappings.append(dict(draw=number, rejected_so_far=rejected,
                             fixed_points=sum(node == donor for node, donor in donors.items()),
                             donors_in_connected_id_order=list(donors.values())))
    save(out / 'donor_mappings.json', dict(seed=SEED, node_order=connected, draws=mappings))
    save(out / 'candidate_index.json', candidate_universe)
    np.savez_compressed(out / 'placebo_predictions.npz', **{arm: np.stack(rows) for arm, rows in placebo.items()})
    for name in ('donor_mappings.json', 'candidate_index.json', 'placebo_predictions.npz'):
        seal(sealed, out / name)
    save(out / 'prediction_bindings_before_labels.json', dict(
        status='predictions_sealed', seed=SEED, permutation_trials=N_DRAWS,
        bootstrap_trials=10000, official_rdkit=rdkit, network=NETWORK, bindings=sealed,
    ))
    print(f'Sealed predictions for {len(ids)} queries and {N_DRAWS} permutations', flush=True)

    truth_file = seal({}, PANEL / 'truth.csv', panel['artifact_sha256']['truth.csv'])
    truth = {r['molecule_id']: r for r in csv_rows(truth_file)}
    check_equal(set(truth), set(ids), 'truth cohort')
    for row in truth.values():
        check_equal(identity(row['smiles']), row['official_identity'], row['molecule_id'] + ' truth identity')
    cohort_truth = {row['official_identity'] for row in truth.values()}
    if any(identity(match['smiles']) in cohort_truth for match in matches.values() if match['smiles']):
        raise ValueError('An observed AB reference survived its C2 identity mask')
    key_indices = np.full((len(ids), 26), -2, dtype=np.int16)
    for i, mid in enumerate(ids):
        for j, candidate in enumerate(candidate_universe[mid]):
            if identity(candidate) == truth[mid]['official_identity']:
                key_indices[i, j] = j
    observed_ranks = {arm: ranks(output_array(values, ids, index), key_indices)
                      for arm, values in predictions.items()}
    for arm in ARMS:
        direct = [first_correct_rank(truth[mid]['official_identity'], predictions[arm][mid]) or NO_RANK
                  for mid in ids]
        check_equal(observed_ranks[arm].tolist(), direct, arm + ' official metric rank parity')
    placebo_ranks = {arm: ranks(np.stack(values), key_indices) for arm, values in placebo.items()}
    components = np.array([by_component[mid] for mid in ids])
    is_connected = np.isin(ids, connected)
    largest_component = Counter(components[is_connected]).most_common(1)[0][0]
    groups = dict(all=np.ones(len(ids), dtype=bool), connected=is_connected,
                  connected_minus_largest=is_connected & (components != largest_component))
    for level in ('high', 'low', 'no_hit'):
        selected = np.array([metadata[mid]['ab_confidence'] == level for mid in ids])
        groups['all_' + level] = selected
        groups['connected_' + level] = is_connected & selected
    results, draws, adjusted = stats(observed_ranks, placebo_ranks, components, groups)
    rows = component_rows(ids, components, connected, metadata, observed_ranks, placebo_ranks)
    write_csv(out / 'components.csv', list(rows[0]), rows)

    per_query, cases = [], []
    for i, mid in enumerate(ids):
        row = dict(molecule_id=mid, component_id=int(components[i]), degree=len(graph[mid]), **metadata[mid])
        for arm, values in observed_ranks.items():
            rank = int(values[i])
            row[arm + '_rank'] = rank if rank < NO_RANK else None
            row[arm + '_rr'] = 1 / rank if rank < NO_RANK else 0.0
        for arm, matrix in placebo_ranks.items():
            row[arm + '_placebo_mrr'] = float(np.where(matrix[:, i] < NO_RANK, 1 / matrix[:, i], 0).mean())
            row[arm + '_placebo_top1_rate'] = float((matrix[:, i] == 1).mean())
        for left, right in PAIRS:
            row[f'{left}-{right}_rr'] = row[left + '_rr'] - row[right + '_rr']
        per_query.append(row)
        if row['head_rank'] != row['A_rank'] or any(row[f'{left}-{right}_rr'] != 0 for left, right in PAIRS):
            target = truth[mid]['official_identity']
            true_formula = molecular_formula(truth[mid]['smiles'])
            case = dict(row, truth_formula=true_formula, truth_smiles=truth[mid]['smiles'])
            for arm in ARMS:
                top = predictions[arm][mid].split(';')[0]
                case[arm + '_top1'] = top
                case[arm + '_same_formula_wrong_top1'] = bool(identity(top) != target and molecular_formula(top) == true_formula)
            for stage, trace, base in (('B', trace_b, head), ('C', trace_c, a)):
                score = trace.get(mid, {})
                selected = {base[mid].split(';')[0], predictions[stage][mid].split(';')[0]}
                selected.update(smi for smi in score if identity(smi) == target)
                case[stage + '_network_support_and_combined_score'] = {smi: score[smi] for smi in sorted(selected) if smi in score}
            cases.append(case)
    write_csv(out / 'per_query.csv', list(per_query[0]), per_query)
    save(out / 'changed_cases.json', cases)
    draw_rows = [dict(draw=i + 1, **{'|'.join(key): float(vals[i]) for key, vals in draws.items()}) for i in range(N_DRAWS)]
    write_csv(out / 'placebo_scores.csv', list(draw_rows[0]), draw_rows)
    for key, digest in sealed.items():
        check_equal(sha(ROOT / key), digest, 'post-score ' + key)
    not_connected = ~is_connected
    for base in ('B', 'C'):
        check_equal(np.array_equal(observed_ranks[base][not_connected], observed_ranks['A'][not_connected]),
                    True, 'isolated queries keep the same result')
    save(out / 'result.json', dict(
        status='completed_independent_c2_evaluation', n=len(ids), edges=35, connected_queries=int(is_connected.sum()),
        components=len(rows), largest_component=int(largest_component), seed=SEED, placebo_draws=N_DRAWS,
        truth_sha256=sha(truth_file), official_rdkit=rdkit, elapsed_seconds=perf_counter() - started,
        labels_parsed_after_predictions_sealed=True,
        ab_counters=dict(observed=len(matches), accepted_top1=ab_runtime['changed_top1'],
                         invalid_preserved=ab_runtime['invalid_proposals_preserved']),
        ab_reason_counts=Counter(row['ab_reason'] for row in per_query),
        primary_holm_adjusted_p=adjusted, by_group=results,
    ))
    print(json.dumps({'all': results['all']['metrics'], 'connected': results['connected']['metrics']}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    out = inside(args.out)
    out.mkdir(parents=True)
    evaluate(inside(args.run_root), out)
