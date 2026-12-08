"""Score the isolated NPX tail on the historical .492 B to APRIOR diagnostic."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from math import exp, fsum
from pathlib import Path

import numpy as np

from npx_rank25_validation_20261123 import OUT, ROOT, csv_rows, read, save, sha, write_csv
from validation.metric import assert_official_rdkit, first_correct_rank

COMPONENT = ROOT / 'reports/aprior_repro_20261122/local_hidden_component'
CLEAN = ROOT / 'runs/npx_fr_20261123/historical_aprior_pipeline_check'
PANEL = ROOT / 'runs/network_followup_20261118/panel'
BOOTSTRAP_DRAW = 20000
BOOTSTRAP_SEED = 20261123


def metrics(ranks):
    n = len(ranks)
    top1 = sum(rank == 1 for rank in ranks)
    hits = sum(rank is not None for rank in ranks)
    return dict(mrr_at_25=fsum(1 / rank if rank else 0 for rank in ranks) / n,
                top1_accuracy=top1 / n, recall_at_25=hits / n, top1_hits=top1, recall_hits=hits)


def saturation(rows, probs_path):
    low, high = 1 / (1 + exp(4)), 1 / (1 + exp(-4))
    bins = defaultdict(dict)
    for record in csv_rows(probs_path):
        rank, p = int(record['original_rank']), float(record['npx_probability'])
        if rank > 1:
            bins[record['molecule_id']][rank] = ('clip_low' if p <= low else
                                                  'clip_high' if p >= high else 'interior')
    movable = [row for row in rows if row['rank_before'] is not None and row['rank_before'] > 1]
    return dict(logit_clip=4, tail_probability_bins=dict(Counter(group for query in bins.values()
                                                                for group in query.values())),
                queries_with_entire_tail_clipped_high=sum(set(query.values()) == {'clip_high'} for query in bins.values()),
                movable_truth=len(movable), movable_truth_probability_bins=dict(Counter(
                    bins[row['molecule_id']][row['rank_before']] for row in movable)),
                movable_truth_query_with_changed_list=sum(row['candidate_list_changed'] for row in movable))


def main(clean=False, npx_dir=OUT):
    assert_official_rdkit()
    tag = 'historical_492_b_aprior_clean_npx' if clean else 'historical_492_b_aprior_npx'
    if clean:
        before = CLEAN / 'historical_B_clean.csv'
        prior_path = CLEAN / 'aprior_application_receipt.json'
        previous = read(prior_path)
        baseline_pin = previous['arms']['historical_B_clean']['output_sha256']
    else:
        before = COMPONENT / 'submission.csv'
        prior_path = COMPONENT / 'component_receipt.json'
        previous = read(prior_path)
        if previous['reads_truth']:
            raise ValueError('Historical APRIOR applied with evaluation truth')
        baseline_pin = previous['output_sha256']
    after = npx_dir / (tag + '.csv')
    before_pin, after_pin = sha(before), sha(after)
    audit = npx_dir / (tag + '_audit.json')
    replay = read(audit)
    probs_path = npx_dir / (tag + '_candidate_probs.csv')
    if (previous['status'] != 'passed' or replay['status'] != 'passed'
            or replay['read_evaluation_truth'] or baseline_pin != before_pin
            or replay['source_sha256'] != before_pin or replay['output_sha256'] != after_pin
            or replay['probabilities_sha256'] != sha(probs_path)):
        raise ValueError('Expected the sealed APRIOR and NPX output snapshots')
    before_rows, after_rows = csv_rows(before), csv_rows(after)
    for left, right in zip(before_rows, after_rows, strict=True):
        a, b = left['smiles'].split(';'), right['smiles'].split(';')
        if left['molecule_id'] != right['molecule_id'] or a[0] != b[0] or Counter(a) != Counter(b):
            raise ValueError('Historical NPX unexpectedly changed the first candidate or multiset')
    truth_file = PANEL / 'truth.csv'
    truth_pin = sha(truth_file)
    if truth_pin != read(PANEL / 'manifest.json')['artifact_sha256']['truth.csv']:
        raise ValueError('Historical truth does not match the prepared panel')
    truth = {row['molecule_id']: row for row in csv_rows(truth_file)}
    if len(truth) != 189 or set(truth) != {row['molecule_id'] for row in before_rows}:
        raise ValueError('Unexpected query membership')

    rows = []
    for before_row, after_row in zip(before_rows, after_rows, strict=True):
        mid = before_row['molecule_id']
        label = truth[mid]
        before_rank = first_correct_rank(label['official_identity'], before_row['smiles'])
        after_rank = first_correct_rank(label['official_identity'], after_row['smiles'])
        delta = (1 / after_rank if after_rank else 0.0) - (1 / before_rank if before_rank else 0.0)
        rows.append(dict(molecule_id=mid, source=label['query_source'], rank_before=before_rank,
                         rank_after=after_rank, delta_rr=delta,
                         candidate_list_changed=before_row['smiles'] != after_row['smiles']))
    differences = np.asarray([row['delta_rr'] for row in rows])
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    ci = np.quantile(rng.choice(differences, (BOOTSTRAP_DRAW, len(rows))).mean(axis=1), [.025, .975])
    base_metrics = metrics([row['rank_before'] for row in rows])
    npx_metrics = metrics([row['rank_after'] for row in rows])
    if any(base_metrics[key] != npx_metrics[key] for key in ('top1_hits', 'recall_hits')):
        raise ValueError('Top-1 and Recall@25 should be invariant')
    paired = npx_dir / (tag + '_paired.csv')
    if paired.exists():
        expected = [{key: str(val) if val is not None else '' for key, val in row.items()} for row in rows]
        if csv_rows(paired) != expected:
            raise ValueError('Paired ranks differ from the saved historical result')
    else:
        write_csv(paired, list(rows[0]), rows)
    by_source = {}
    for source in sorted({row['source'] for row in rows}):
        values = [row['delta_rr'] for row in rows if row['source'] == source]
        by_source[source] = dict(n=len(values), improved=sum(value > 0 for value in values),
                                 harmed=sum(value < 0 for value in values), delta_mrr=fsum(values) / len(values))
    result = dict(scope='189_query_historical_492_B_APRIOR_component_diagnostic',
                  aprior_variant='refit_without_eval_or_locked_identities' if clean else 'frozen',
                  n=len(rows), baseline=base_metrics, npx=npx_metrics,
                  improved=int((differences > 0).sum()), harmed=int((differences < 0).sum()),
                  unchanged=int((differences == 0).sum()), delta_mrr_at_25=float(differences.mean()),
                  bootstrap_method='paired_query_percentile_descriptive_unclustered',
                  bootstrap_seed=BOOTSTRAP_SEED, bootstrap_draws=BOOTSTRAP_DRAW, ci95=ci.tolist(),
                  by_query_source=by_source,
                  score_saturation=saturation(rows, probs_path),
                  output_sha256=after_pin, baseline_sha256=before_pin, truth_sha256=truth_pin,
                  scorer_sha256=sha(Path(__file__)), replay_audit_sha256=sha(audit), paired_sha256=sha(paired),
                  aprior_receipt_sha256=sha(prior_path))
    save(npx_dir / (tag + '_score.json'), result)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--clean-aprior', action='store_true')
    parser.add_argument('--npx-dir', type=Path, default=OUT)
    args = parser.parse_args()
    main(args.clean_aprior, args.npx_dir)
