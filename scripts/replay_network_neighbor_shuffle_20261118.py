"""Replay frozen CASMI network tails with shuffled top-five candidate donors."""

import argparse
from collections import Counter
import csv
from functools import lru_cache
from math import fsum
from pathlib import Path
import random
import sys
from time import perf_counter

import numpy as np
from rdkit import Chem, DataStructs
from rdkit.Chem import rdFingerprintGenerator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evaluate_network_followup_20261117 import (
    check_equal, csv_rows, inside, read, save, sha,
)
from scripts.external_library_overlay_20261109 import valid
from scripts.network_followup_audit_20261117 import SOURCE_PIN, original_source
from validation.metric import assert_official_rdkit, first_correct_rank, identity

RUNS = ROOT / 'runs/network_followup_20261117'
REPORTS = ROOT / 'reports/network_followup_20261117'
PANELS = {'C1': 'panel_class1_r3', 'C2': 'panel_class2_r2'}
SEED = 20261118
LAM = 0.35
NETWORK = dict(LAM=LAM, TAU=.6, matched_peaks_min=6, neighbor_top_k=5,
               edge_power=4, protected_prefix=0, extra_library_or_AB_protection=False)
FP = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)


def write_csv(path, fields, rows):
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def prediction_csv(path, ids):
    rows = csv_rows(path)
    check_equal([row['molecule_id'] for row in rows], ids, str(path))
    return {row['molecule_id']: row['smiles'] for row in rows}


def load_graph(node_rows, edge_rows):
    nodes = {row['molecule_id']: row for row in node_rows}
    check_equal(len(nodes), len(node_rows), 'unique graph nodes')
    graph = {mid: {} for mid in nodes}
    for row in edge_rows:
        a, b = row['source'], row['target']
        weight = float(row['weight'])
        if a == b or b in graph[a] or not np.isfinite(weight) or weight < NETWORK['TAU']:
            raise ValueError(f'Invalid graph edge {a}, {b}')
        check_equal(nodes[a]['component_id'], nodes[b]['component_id'], 'edge component')
        graph[a][b] = graph[b][a] = weight
    for mid, links in graph.items():
        check_equal(len(links), int(nodes[mid]['degree']), mid + ' graph degree')
    return graph


def donor_permutation(graph):
    connected = sorted(mid for mid, links in graph.items() if links)
    rng = random.Random(SEED)
    for attempt in range(1, 10001):
        shuffled = connected.copy()
        rng.shuffle(shuffled)
        mapping = dict(zip(connected, shuffled))
        if all(donor != node and donor not in graph[node] for node, donor in mapping.items()):
            return mapping, attempt
    raise ValueError('Fixed-seed donor permutation did not meet graph constraints')


@lru_cache(maxsize=20000)
def fingerprint(smiles):
    mol = Chem.MolFromSmiles(smiles)
    return FP.GetFingerprint(mol) if mol is not None else None


def z_score(values):
    return (values - values.mean()) / (values.std() + 1e-9)


def rerank(control, graph, donors):
    lists = {mid: [smi for smi in raw.split(';') if smi] for mid, raw in control.items()}
    output = control.copy()
    for mid, links in graph.items():
        candidates = lists[mid][:25]
        if not links or len(candidates) < 2:
            continue
        base = -np.log(np.arange(1, len(candidates) + 1))
        support = np.zeros(len(candidates))
        fingerprints = [fingerprint(smi) for smi in candidates]
        for neighbor, weight in sorted(links.items()):
            evidence = lists[donors[neighbor]][:NETWORK['neighbor_top_k']]
            weights = 1 / np.arange(1, len(evidence) + 1)
            if len(weights):
                weights = weights / weights.sum()
            weighted_fp = [(fingerprint(smi), w) for smi, w in zip(evidence, weights)]
            for index, candidate_fp in enumerate(fingerprints):
                if candidate_fp is not None:
                    support[index] += weight ** NETWORK['edge_power'] * sum(
                        w * DataStructs.TanimotoSimilarity(candidate_fp, donor_fp)
                        for donor_fp, w in weighted_fp if donor_fp is not None
                    )
        order = np.argsort(-(z_score(base) + LAM * z_score(support)), kind='stable')
        output[mid] = ';'.join(candidates[index] for index in order)
        check_equal(Counter(output[mid].split(';')), Counter(control[mid].split(';')),
                    mid + ' network candidate multiset')
    return output


def replay_ab(control, matches):
    proposed = control.copy()
    accepted = control.copy()
    for mid, match in matches.items():
        above = (match['smiles'] is not None and match['cosine'] is not None
                 and match['cosine'] >= .80 and match['matched_peaks'] >= 4)
        check_equal(above, match['above_threshold'], mid + ' AB threshold')
        if not above:
            continue
        smi = match['smiles']
        candidates = control[mid].split(';')
        if smi in candidates:
            proposal = [smi] + [candidate for candidate in candidates if candidate != smi]
        else:
            proposal = ([smi] + candidates)[:25]
        proposed[mid] = ';'.join(proposal)
        if valid(proposed[mid]):
            accepted[mid] = proposed[mid]
    return proposed, accepted


def frozen_predictions(run, archive, graph, donors, sealed):
    ids = read(run / 'configuration.json')['active_ids']
    check_equal(set(ids), set(graph), 'graph query IDs')

    def bind(path, pin=None):
        path = inside(path)
        key = path.relative_to(ROOT).as_posix()
        digest = sha(path)
        if pin is None:
            pin = archive['bindings'][key]
        check_equal(digest, pin, key)
        sealed[key] = digest
        return path

    bind(run / 'configuration.json')
    bind(run / 'graph/nodes.csv')
    bind(run / 'graph/edges.csv')
    bind(run / 'verification.json')
    tails = run / 'tails'
    receipt = read(bind(tails / 'verification.json'))
    check_equal(receipt['status'], 'completed_ABC_tail_replay', 'production tails')
    matches_by_arm = {}
    for arm in ('A', 'B', 'C'):
        folder = tails / arm
        runtime = read(bind(folder / 'external_overlay_runtime.json'))
        matches = {row['molecule_id']: row for row in runtime['actual_matches']}
        check_equal(len(matches), len(runtime['actual_matches']), arm + ' unique AB matches')
        if not set(matches) <= set(ids) or not runtime['library_matching_performed']:
            raise ValueError(f'Invalid archived AB matching in arm {arm}')
        matches_by_arm[arm] = matches
        control_path = bind(folder / 'submission_external_control.csv')
        check_equal(sha(control_path), runtime['control_sha256'], arm + ' AB input receipt')
        control = prediction_csv(control_path, ids)
        proposed, accepted = replay_ab(control, matches)
        proposal_path = bind(folder / 'submission_external_proposed.csv',
                             sha(folder / 'submission_external_proposed.csv'))
        check_equal(proposed, prediction_csv(proposal_path, ids), arm + ' AB proposal rows')
        guarded_path = folder / ('network_control.csv' if arm == 'C' else 'submission.csv')
        guarded_path = bind(guarded_path)
        check_equal(sha(guarded_path), runtime['output_sha256'], arm + ' AB output receipt')
        check_equal(accepted, prediction_csv(guarded_path, ids), arm + ' guarded AB rows')
        if arm == 'A':
            head, a = control, accepted
        elif arm == 'B':
            real_before_ab, b = control, accepted
    check_equal(matches_by_arm['B'], matches_by_arm['A'], 'B versus A AB matches')
    check_equal(matches_by_arm['C'], matches_by_arm['A'], 'C versus A AB matches')

    c_path = bind(tails / 'C/submission.csv')
    c = prediction_csv(c_path, ids)
    for arm, source, result in (
        ('B', tails / 'B/network_control.csv', tails / 'B/submission_external_control.csv'),
        ('C', tails / 'C/network_control.csv', c_path),
    ):
        folder = tails / arm
        audit = read(bind(folder / 'network_audit.json'))
        check_equal(audit['configuration'], NETWORK, arm + ' frozen network parameters')
        check_equal(audit['function_sha256'], SOURCE_PIN, arm + ' frozen network source')
        check_equal(sha(bind(source)), audit['control_sha256'], arm + ' network input receipt')
        check_equal(sha(bind(result)), audit['csv_sha256'], arm + ' network output receipt')
    check_equal(prediction_csv(tails / 'B/network_control.csv', ids), head, 'B shared head')
    check_equal(prediction_csv(tails / 'C/network_control.csv', ids), a, 'C same A result')
    actual_donors = {mid: mid for mid in donors}
    check_equal(rerank(head, graph, actual_donors), real_before_ab, 'B original network rows')
    check_equal(rerank(a, graph, actual_donors), c, 'C original network rows')
    shuffled_before_ab = rerank(head, graph, donors)
    _, shuffled_b = replay_ab(shuffled_before_ab, matches_by_arm['B'])
    shuffled_c = rerank(a, graph, donors)
    return {
        'A': a, 'B': b, 'C': c, 'B_shuffle': shuffled_b, 'C_shuffle': shuffled_c,
        'head': head, 'B_pre_AB': real_before_ab, 'B_shuffle_pre_AB': shuffled_before_ab,
    }


def analyze(rows, arms):
    summary = {}
    comparisons = (
        ('B', 'A'), ('C', 'A'), ('C', 'B'), ('B_shuffle', 'A'), ('C_shuffle', 'A'),
        ('C_shuffle', 'B_shuffle'), ('B', 'B_shuffle'), ('C', 'C_shuffle'),
        ('B_pre_AB', 'head'), ('B_shuffle_pre_AB', 'head'),
    )
    for name, group in (
        ('all', rows),
        ('connected', [r for r in rows if r['degree']]),
        ('holdout', [r for r in rows if r['evaluation_split'] == 'holdout']),
    ):
        n = len(group)
        arm_metrics = {
            arm: dict(mrr=fsum(r[arm + '_rr'] for r in group) / n,
                      top1=sum(r[arm + '_rank'] == 1 for r in group),
                      top25=sum(r[arm + '_rank'] is not None for r in group))
            for arm in arms
        }
        pairs = {}
        for arm, ref in comparisons:
            deltas = [(r[arm + '_rr'] - r[ref + '_rr'], r[arm + '_rank'], r[ref + '_rank'])
                      for r in group]
            pairs[arm + '_minus_' + ref] = dict(
                delta_mrr=fsum(delta for delta, _, _ in deltas) / n,
                improved=sum(delta > 0 for delta, _, _ in deltas),
                worsened=sum(delta < 0 for delta, _, _ in deltas),
                gained_top1=sum(rank == 1 and base != 1 for _, rank, base in deltas),
                lost_top1=sum(rank != 1 and base == 1 for _, rank, base in deltas),
            )
        summary[name] = dict(n=n, arms=arm_metrics, comparisons=pairs)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    out = inside(parser.parse_args().out)
    out.mkdir(parents=True)
    started = perf_counter()
    rdkit_version = assert_official_rdkit()
    original_source()
    sealed = {}
    archives = {mode: read(REPORTS / f'panel_class{mode[-1]}_evaluation/evaluation.json')
                for mode in PANELS}
    nodes, edges = [csv_rows(RUNS / PANELS['C1'] / 'graph' / name)
                    for name in ('nodes.csv', 'edges.csv')]
    for name, rows in (('nodes.csv', nodes), ('edges.csv', edges)):
        check_equal(rows, csv_rows(RUNS / PANELS['C2'] / 'graph' / name), 'C1/C2 ' + name)
    graph = load_graph(nodes, edges)
    donors, attempt = donor_permutation(graph)
    map_path = out / 'donor_map.csv'
    write_csv(map_path, ('neighbor_id', 'donor_id'),
              ({'neighbor_id': node, 'donor_id': donor} for node, donor in donors.items()))
    predictions = {
        mode: frozen_predictions(RUNS / run_name, archives[mode], graph, donors, sealed)
        for mode, run_name in PANELS.items()
    }
    for mode, arms in predictions.items():
        for arm in ('B_shuffle', 'C_shuffle', 'B_shuffle_pre_AB'):
            path = out / f'{mode}_{arm}.csv'
            write_csv(path, ('molecule_id', 'smiles'),
                      ({'molecule_id': mid, 'smiles': raw} for mid, raw in arms[arm].items()))
            sealed[path.relative_to(ROOT).as_posix()] = sha(path)
    save(out / 'prediction_bindings_before_labels.json', dict(
        seed=SEED, accepted_shuffle_attempt=attempt, donor_map_sha256=sha(map_path),
        donor_constraints=['bijection on connected nodes', 'no original donor',
                           'no recipient supplies its own evidence'],
        network=NETWORK, original_network_sha256=SOURCE_PIN, official_rdkit=rdkit_version,
        replay_script_sha256=sha(__file__), bindings=sealed,
    ))

    truth_path = RUNS / 'panel/truth.csv'
    truth_digest = sha(truth_path)
    for archive in archives.values():
        check_equal(truth_digest, archive['truth_sha256'], 'archived truth fingerprint')
    truth = {r['molecule_id']: r for r in csv_rows(truth_path)}
    summaries = {}
    for mode, arms in predictions.items():
        archived = csv_rows(REPORTS / f'panel_class{mode[-1]}_evaluation/per_query.csv')
        rows = []
        for old in archived:
            mid = old['molecule_id']
            target = truth[mid]['official_identity']
            check_equal(identity(truth[mid]['smiles']), target, mid + ' official truth')
            row = {key: old[key] for key in ('molecule_id', 'component_id', 'evaluation_split')}
            row['degree'] = len(graph[mid])
            for arm, guesses in arms.items():
                rank = first_correct_rank(target, guesses[mid])
                row[arm + '_rank'] = rank
                row[arm + '_rr'] = 1 / rank if rank is not None else 0.0
                if arm in ('A', 'B', 'C'):
                    check_equal('' if rank is None else str(rank), old[arm + '_rank'],
                                f'{mode} {mid} {arm} archived rank')
            rows.append(row)
        write_csv(out / f'{mode}_per_query.csv', list(rows[0]), rows)
        summaries[mode] = analyze(rows, arms)
    for key, digest in sealed.items():
        check_equal(sha(ROOT / key), digest, 'post-score ' + key)
    check_equal(sha(truth_path), truth_digest, 'post-score truth')
    check_equal(sha(map_path), read(out / 'prediction_bindings_before_labels.json')['donor_map_sha256'],
                'post-score donor map')
    save(out / 'result.json', dict(
        status='completed_frozen_network_donor_shuffle', seconds=perf_counter() - started,
        truth_sha256=truth_digest, seed=SEED, accepted_shuffle_attempt=attempt,
        nodes=len(nodes), connected_nodes=len(donors), edges=len(edges),
        connected_component_sizes=sorted(Counter(r['component_id'] for r in nodes
                                                 if int(r['degree'])).values(), reverse=True),
        summaries=summaries,
    ))
    for mode, summary in summaries.items():
        print(mode, summary['all']['arms'])


if __name__ == '__main__':
    main()
