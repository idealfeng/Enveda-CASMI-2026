"""Score the sealed APRIOR component paired with the historical nonlocked B lists."""

import csv
from hashlib import sha256
import json
from math import fsum
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
REPORT = Path(__file__).resolve().parent
COMPONENT = REPORT / 'local_hidden_component'
PANEL = ROOT / 'runs/network_followup_20261118/panel'
BASE_REPORT = ROOT / 'reports/network_followup_20261118/evaluation'
sys.path.insert(0, str(ROOT))

from validation.metric import assert_official_rdkit, first_correct_rank, parse_guesses


def rows(path):
    with path.open('r', encoding='utf-8-sig', newline='') as handle:
        records = {row['molecule_id']: row for row in csv.DictReader(handle)}
    return records


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def reciprocal_rank(rank):
    return 1 / rank if rank is not None else 0.0


def summarize(ranks):
    return dict(
        mrr_at_25=fsum(reciprocal_rank(rank) for rank in ranks) / len(ranks),
        top1_hits=sum(rank == 1 for rank in ranks),
        recall_at_25_hits=sum(rank is not None for rank in ranks),
    )


def main():
    version = assert_official_rdkit()
    receipt_path = COMPONENT / 'component_receipt.json'
    receipt = read(receipt_path)
    base_path = BASE_REPORT / 'B.csv'
    result_path = COMPONENT / 'submission.csv'
    truth_path = PANEL / 'truth.csv'
    base_sha, pred_sha = digest(base_path), digest(result_path)
    if (receipt['status'] != 'passed' or receipt['reads_truth']
            or base_sha != receipt['initial_csv_sha256'] or pred_sha != receipt['output_sha256']):
        raise ValueError('Predictions no longer match the pre-label component receipt')
    before, after = rows(base_path), rows(result_path)
    if list(before) != list(after):
        raise ValueError('Query membership changed')
    for mid in before:
        left = parse_guesses(before[mid]['smiles'])
        right = parse_guesses(after[mid]['smiles'])
        if left[0] != right[0] or sorted(left) != sorted(right):
            raise ValueError('APRIOR changed a candidate multiset or the first candidate')
    truth_sha = digest(truth_path)
    if truth_sha != read(BASE_REPORT / 'result.json')['truth_sha256']:
        raise ValueError('Historical truth sha differs from original independent B report')
    truth = rows(truth_path)
    if len(truth) != 189 or set(truth) != set(before):
        raise ValueError('Unexpected historical panel membership')

    paired = []
    for mid, answer in truth.items():
        left = first_correct_rank(answer['official_identity'], before[mid]['smiles'])
        right = first_correct_rank(answer['official_identity'], after[mid]['smiles'])
        lrr, rrr = reciprocal_rank(left), reciprocal_rank(right)
        paired.append(dict(molecule_id=mid, original_rank=left, aprior_rank=right,
                           original_rr=lrr, aprior_rr=rrr, delta_rr=rrr - lrr))
    original = summarize([p['original_rank'] for p in paired])
    aprior = summarize([p['aprior_rank'] for p in paired])
    if any(original[key] != aprior[key] for key in ('top1_hits', 'recall_at_25_hits')):
        raise ValueError('Fixed candidate sets and first ranks must preserve top1 and recall')
    differences = [row['delta_rr'] for row in paired]
    result = dict(
        scope='historical_nonlocked_B_component_diagnostic_possible_training_identity_exposure',
        official_rdkit=version, n=len(paired), pre_label_component_receipt_sha256=digest(receipt_path),
        original_sha256=base_sha, prediction_sha256=pred_sha, truth_sha256=truth_sha,
        predictions_verified_before_truth_read=True, original=original, aprior=aprior,
        delta_mrr_at_25=fsum(differences) / len(paired),
        improved=sum(x > 0 for x in differences), declined=sum(x < 0 for x in differences),
        unchanged=sum(x == 0 for x in differences), ranking_lists_changed=receipt['changed_lists'],
        used_for_tuning_or_submission_selection=False,
    )
    with (COMPONENT / 'paired_ranks.csv').open('x', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(paired[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(paired)
    with (COMPONENT / 'paired_score.json').open('x', encoding='utf-8') as handle:
        handle.write(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
