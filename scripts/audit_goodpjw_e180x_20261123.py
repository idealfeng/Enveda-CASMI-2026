"""Measure published E180X on frozen, nonlocked predictions before reading labels."""

import csv
import hashlib
import json
from pathlib import Path
from time import monotonic

from rdkit import __version__ as rdkit_version

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'reports/public_high_repro_20261123'
SOURCE = REPORT / 'sources/goodpjw2008__enveda-casmi-stack-npx-e180x-1-1-lb-0-505/source.ipynb'
TRAIN = ROOT / 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'
NAT = ROOT / 'assets/kaggle/dmitriigluzdov/casmi26-natural-product-knowledge-table/v10'
POOL = ROOT / 'assets/kaggle/dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/v9/casmi26-v2-pool'
HISTORICAL = ROOT / 'reports/aprior_repro_20261122/local_hidden_component'
PANEL = ROOT / 'runs/network_followup_20261118/panel'
EXPECTED = 'a7e9b7f609ed56a24e67d90eea23ed522e5fe9ec21da9de4fb04f73e1d45eddb'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, content):
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def write(path, records):
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def run():
    from validation.metric import first_correct_rank

    started = monotonic()
    if sha(SOURCE) != EXPECTED or rdkit_version != '2026.03.3':
        raise ValueError('Use the pinned public V7 and official RDKit')
    comp = read(HISTORICAL / 'component_receipt.json')
    control = HISTORICAL / 'submission.csv'
    if sha(control) != comp['output_sha256']:
        raise ValueError('Historical APRIOR output has changed')
    work = REPORT / 'e180x_historical'
    work.mkdir(exist_ok=False)
    inp = work / 'input_view'
    inp.mkdir()
    (inp / 'natural_products.parquet').hardlink_to(NAT / 'natural_products.parquet')
    (inp / 'pool_meta.parquet').hardlink_to(POOL / 'pool_meta.parquet')
    runtime = {}
    source = ''.join(read(SOURCE)['cells'][44]['source'])
    exec(compile(source, 'frozen_public_v7_e180x', 'exec'), runtime)
    a, b, info = runtime['ex_sets'](TRAIN, inp)
    key = runtime['ex_keyer']()
    baseline = rows(control)
    output, routing = [], []
    for row in baseline:
        names = row['smiles'].split(';')
        keys = [key(name) for name in names]
        changed = runtime['ex_reorder'](names, keys, a, b)
        if sorted(changed) != sorted(names) or (changed[0] != names[0] and keys[0] not in a):
            raise ValueError('Published reordering violated candidate or Tier A guarantees')
        mid = row['molecule_id']
        output.append(dict(molecule_id=mid, smiles=';'.join(changed)))
        routing.append(dict(molecule_id=mid, original_head=names[0], final_head=changed[0],
                            head_tier_a=keys[0] in a, head_tier_b=keys[0] in b,
                            changed_list=names != changed, changed_head=names[0] != changed[0]))
    write(work / 'predictions.csv', output)
    write(work / 'routing.csv', routing)
    seal = {'predictions_sha256': sha(work / 'predictions.csv'), 'routing_sha256': sha(work / 'routing.csv'),
            'control_sha256': sha(control), 'source_sha256': sha(SOURCE),
            'e180x_cell_sha256': hashlib.sha256(source.encode()).hexdigest(),
            'train_sha256': comp['train_sha256'], 'code_sha256': sha(Path(__file__)),
            'natural_products_sha256': sha(NAT / 'natural_products.parquet'),
            'candidate_pool_sha256': sha(POOL / 'pool_meta.parquet')}
    save(work / 'sealed_predictions.json', seal)

    truth = {row['molecule_id']: row['official_identity'] for row in rows(PANEL / 'truth.csv')}
    if set(truth) != {row['molecule_id'] for row in routing} or len(truth) != 189:
        raise ValueError('Expected the nonlocked 189-query panel')
    evaluation = []
    for before, after, route in zip(baseline, output, routing):
        mid = before['molecule_id']
        r0 = first_correct_rank(truth[mid], before['smiles'])
        r1 = first_correct_rank(truth[mid], after['smiles'])
        rr0, rr1 = (1 / r0 if r0 else 0), (1 / r1 if r1 else 0)
        evaluation.append(dict(**route, baseline_rank=r0, e180x_rank=r1, baseline_rr=rr0,
                               e180x_rr=rr1, delta_rr=rr1 - rr0))
    write(work / 'paired_ranks.csv', evaluation)
    n = len(evaluation)
    metrics = {}
    for version in ('baseline', 'e180x'):
        metrics[version] = dict(mrr=sum(row[version + '_rr'] for row in evaluation) / n,
                                top1=sum(row[version + '_rank'] == 1 for row in evaluation),
                                recall=sum(row[version + '_rank'] is not None for row in evaluation))
    summary = dict(status='completed_diagnostic', scope='old .492 B plus APRIOR late component, nonlocked 189',
                   queries=n, metrics=metrics, set_counts=info,
                   changed_lists=sum(row['changed_list'] for row in evaluation),
                   changed_heads=sum(row['changed_head'] for row in evaluation),
                   repaired=sum(row['baseline_rank'] != 1 and row['e180x_rank'] == 1 for row in evaluation),
                   harmed=sum(row['baseline_rank'] == 1 and row['e180x_rank'] != 1 for row in evaluation),
                   improved=sum(row['delta_rr'] > 0 for row in evaluation),
                   worsened=sum(row['delta_rr'] < 0 for row in evaluation),
                   delta_mrr=metrics['e180x']['mrr'] - metrics['baseline']['mrr'],
                   truth_sha256=sha(PANEL / 'truth.csv'), seconds=monotonic() - started)
    save(work / 'result.json', summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    import sys

    sys.path.insert(0, str(ROOT))
    run()
