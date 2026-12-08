"""Score sealed, label-free Analog donor candidates on the nonlocked cohort."""

import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HOLDOUT = ROOT / 'reports/formula_group_reranking_20261125/holdout'
sys.path.insert(0, str(ROOT))
from validation.metric import assert_official_rdkit, identity


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def write(path, data):
    with path.open('x', encoding='utf-8') as file:
        json.dump(data, file, indent=2)


def keys_from_donor(run, cohort):
    receipt = read(run / 'receipt.json')
    configuration = read(run / 'inputs.json')
    if receipt['status'] != 'component_complete' or any(receipt[k] for k in ('labels_read', 'locked_panel_read', 'new_training')):
        raise ValueError('Unexpected donor execution scope')
    if receipt['input_sha256'] != sha(run / 'inputs.json'):
        raise ValueError('Sealed input file changed')
    for name, pin in receipt['outputs'].items():
        if sha(run / name) != pin:
            raise ValueError(f'Sealed Analog output changed: {name}')
    cohort_pin = next(v for k, v in configuration['sha256'].items() if k.replace('\\', '/').endswith('/holdout/cohort.json'))
    if cohort_pin != sha(HOLDOUT / 'cohort.json'):
        raise ValueError('Analog component predictions came from another cohort')
    mids = configuration['query_ids']
    if mids != cohort['active_ids'][:receipt['queries']] or len(set(mids)) != len(mids):
        raise ValueError('Unexpected ordered donor subset')

    raw = read(run / 'analog_cands.json')
    by_mid = defaultdict(list)
    with (run / 'analog_scored_smiles.csv').open(encoding='utf-8', newline='') as file:
        for row in csv.DictReader(file):
            by_mid[row['molecule_id']].append(row)
    if set(by_mid) != set(raw) or not set(raw) <= set(mids):
        raise ValueError('Sidecar and score tape have different query sets')
    ranks, eligible = {}, []
    for mid, rows in by_mid.items():
        candidate_scores = raw[mid]['cands']
        if [(r['ik14'], float(r['pred'])) for r in rows] != list(candidate_scores.items()):
            raise ValueError(f'Candidate sidecar score or identity mismatch: {mid}')
        if any(int(r['raw_rank']) != i for i, r in enumerate(rows, 1)):
            raise ValueError('Raw ranks are not continuous')
        ranks[mid] = [(int(r['raw_rank']), identity(r['smiles'])) for r in rows]
        score = float(rows[0]['pred'])
        if raw[mid]['direct'] < .80 and score >= -.5:
            eligible.append((score, mid))
    if len(eligible) != receipt['eligible_before_top_half']:
        raise ValueError('Recorded gate coverage differs from the frozen rule')
    picked = {m for _, m in sorted(eligible, reverse=True)[:round(.5 * len(eligible))]}
    return mids, ranks, dict((m, s) for s, m in eligible), picked


def score(run, out):
    assert_official_rdkit()
    cohort = read(HOLDOUT / 'cohort.json')
    mids, ranks, eligibility, picked = keys_from_donor(run, cohort)
    out.mkdir(parents=True, exist_ok=False)
    write(out / 'predictions_seal.json', dict(input_receipt_sha256=sha(run / 'receipt.json'),
          semantic_ranks=ranks, selected_queries=sorted(picked), cohort_sha256=sha(HOLDOUT / 'cohort.json'),
          evaluator_sha256=sha(Path(__file__)), truth_read=False))
    truth_file = HOLDOUT / 'truth.csv'
    if cohort['truth_sha256'] != sha(truth_file):
        raise ValueError('Nonlocked truth hash mismatch')
    with truth_file.open(encoding='utf-8', newline='') as file:
        truth = {row['molecule_id']: row for row in csv.DictReader(file)}

    rows = []
    for mid in mids:
        scored = ranks.get(mid, [])
        y = truth[mid]['official_identity']
        dedup = list(dict.fromkeys(key for _, key in scored if key is not None))
        raw_rank = next((r for r, key in scored if y == key), None)
        rank = dedup.index(y) + 1 if y in dedup else None
        rows.append(dict(molecule_id=mid, query_source=truth[mid]['query_source'],
            raw_candidates=len(scored), canonical_candidates=len(dedup), raw_truth_rank=raw_rank,
            canonical_truth_rank=rank, eligible=mid in eligibility, selected=mid in picked,
            top_analog_correct=bool(scored and scored[0][1] == y)))
    with (out / 'per_query.csv').open('x', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = dict(status='component_coverage_only', n=len(rows), donors_with_candidates=len(ranks),
        unranked_no_candidate=len(rows) - len(ranks), canonical_candidates=sum(r['canonical_candidates'] for r in rows),
        valid_hit_at_200=sum(r['canonical_truth_rank'] is not None for r in rows),
        canonical_hit_at_25=sum(r['canonical_truth_rank'] is not None and r['canonical_truth_rank'] <= 25 for r in rows),
        top_analog_correct=sum(r['top_analog_correct'] for r in rows), eligible=len(eligibility), selected=len(picked),
        eligible_top_correct=sum(r['eligible'] and r['top_analog_correct'] for r in rows),
        selected_top_correct=sum(r['selected'] and r['top_analog_correct'] for r in rows),
        full_as355_paired_metrics=None, truth_sha256=sha(truth_file), predictions_seal_sha256=sha(out / 'predictions_seal.json'))
    write(out / 'metrics.json', result)
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    score(args.run, args.out)
