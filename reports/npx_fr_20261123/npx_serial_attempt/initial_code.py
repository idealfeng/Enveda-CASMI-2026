"""Replay the public V7 NPX tail with a source- and identity-disjoint local fit."""

from argparse import ArgumentParser
from collections import Counter
import csv
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys
from time import monotonic

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# The project Windows wheel provides the competition's identity implementation.
RDKit_SITE = ROOT / '.venv-network-win/Lib/site-packages'
if sys.platform == 'win32':
    sys.path.insert(0, str(RDKit_SITE))
try:
    from rdkit import Chem, rdBase
finally:
    if sys.platform == 'win32':
        sys.path.remove(str(RDKit_SITE))
from validation.metric import assert_official_rdkit, identity

OUT = ROOT / 'reports/npx_fr_20261123/npx'
NOTEBOOK = (ROOT / 'reports/public_high_repro_20261123/sources'
            / 'goodpjw2008__enveda-casmi-stack-npx-e180x-1-1-lb-0-505/source.ipynb')
NOTEBOOK_SHA = 'a7e9b7f609ed56a24e67d90eea23ed522e5fe9ec21da9de4fb04f73e1d45eddb'
PARENT = ROOT / 'submission/aprior_repro_20261122/taey0495_aprior/notebook.ipynb'
PARENT_SHA = 'd2f882201f5213e64ac8f56228c74bfd12cafdb091d591a9b7e774ca800fb62a'
TRAIN = ROOT / 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'
NP = (ROOT / 'assets/kaggle/dmitriigluzdov/casmi26-natural-product-knowledge-table/v10'
      / 'natural_products.parquet')
OLD = ROOT / 'runs/validation_pilot_v2_20261104'
EVALUATION_PANELS = ('runs/network_followup_20261118/panel',
                     'runs/network_gate_validation_20261121/panel')
SEED = 0
PRESPLIT_PER_CLASS = 27000
HOLDOUT = 4000
MODEL_KWARGS = dict(n_estimators=300, learning_rate=0.05, num_leaves=63,
                    min_child_samples=40, subsample=0.8, subsample_freq=1,
                    colsample_bytree=0.5, random_state=SEED, n_jobs=4, verbose=-1)


def sha(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def sha_keys(keys):
    return sha256('\n'.join(sorted(keys)).encode('utf-8')).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, data):
    pending = path.with_suffix(path.suffix + '.tmp')
    pending.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    pending.replace(path)


def csv_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def write_csv(path, fields, rows):
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def published_cell():
    if sha(NOTEBOOK) != NOTEBOOK_SHA or sha(PARENT) != PARENT_SHA:
        raise ValueError('The public V7 or team 0.498 notebook does not match its pin')
    code = ''.join(read(NOTEBOOK)['cells'][42]['source'])
    scope = {}
    exec(compile(code, 'frozen_v7_npx_cell_42', 'exec'), scope)
    if (scope['_NPX_N'], scope['_NPX_LAM'], scope['_NPX_GAMMA'], scope['_NPX_CLIP']) != (25000, .35, 1.5, 4.):
        raise ValueError('Unexpected source NPX settings')
    return scope, sha256(code.encode('utf-8')).hexdigest()


def pinned_file(directory, filename):
    path = directory / filename
    pin = read(directory / 'manifest.json')['artifact_sha256'][filename]
    if sha(path) != pin:
        raise ValueError(f'Frozen artifact differs: {path}')
    return path, pin


def denylist():
    # The manifest holds role IDs. Consume no SMILES, sources, or outcomes of its locked rows.
    split, pin = pinned_file(OLD, 'frozen_splits.json')
    locked = read(split)['cross_final_locked']
    locked_keys = {row['official_identity'] for row in locked}
    locked_raw = {raw for row in locked for raw in row['raw_keys']}
    if len(locked_keys) != 250:
        raise ValueError('Expected the frozen 250 locked identity exclusions')
    official = set(locked_keys)
    raw = locked_raw | locked_keys
    panel_pins = {}
    for name in EVALUATION_PANELS:
        panel = ROOT / name
        path, digest = pinned_file(panel, 'class2_exclusion_keys.json')
        keys = read(path)
        active = set(keys['blocked_official_identities'])
        if not active or active & official:
            raise ValueError('Evaluation panels must be disjoint from the locked identity set and each other')
        official.update(active)
        raw.update(keys['blocked_raw_keys'])
        raw.update(active)
        panel_pins[name] = dict(official_keys=len(active), official_keys_sha256=sha_keys(active),
                                exclusion_file_sha256=digest)
    return official, raw, dict(
        split_sha256=pin, locked_official_keys=len(locked_keys), locked_keys_sha256=sha_keys(locked_keys),
        locked_raw_keys=len(locked_raw), excluded_official_total=len(official),
        excluded_raw_total=len(raw), panels=panel_pins,
        locked_labels_used=False, locked_spectra_used=False, eval_ranks_or_labels_read=False,
    )


@dataclass(frozen=True)
class Row:
    label: int
    raw_key: str
    official: str
    smiles: str


def sample(source, label, official_deny, raw_deny, seen, featurize):
    arrays = []
    selected = []
    stats = Counter()
    for row in source.sample(frac=1, random_state=SEED).itertuples(index=False):
        if row.raw in raw_deny:
            stats['raw_deny'] += 1
            continue
        # Canonicalize every proposed structure, including alternate raw InChIKeys.
        key = identity(row.smiles)
        if key is None:
            stats['invalid_identity'] += 1
            continue
        if key in official_deny:
            stats['canonical_deny'] += 1
            continue
        if key in seen:
            stats['canonical_duplicate'] += 1
            continue
        feat = featurize(row.smiles)
        if feat is None or not np.isfinite(feat).all():
            stats['invalid_features'] += 1
            continue
        seen.add(key)
        selected.append(Row(label, row.raw, key, row.smiles))
        arrays.append(feat)
        if len(selected) == PRESPLIT_PER_CLASS:
            break
    if len(selected) != PRESPLIT_PER_CLASS:
        raise ValueError(f'Insufficient class {label} structures')
    return selected, arrays, dict(stats)


def training(out):
    start = monotonic()
    assert_official_rdkit()
    out.mkdir(parents=True, exist_ok=False)
    scope, code_pin = published_cell()
    official_deny, raw_deny, deny_proof = denylist()
    feature = scope['npx_featurizer']()
    rdBase.DisableLog('rdApp.*')
    nat = pq.read_table(NP, columns=['ik14', 'smiles']).to_pandas().dropna().drop_duplicates('ik14')
    e180 = pq.read_table(
        TRAIN, columns=['normalized_smiles', 'inchikey14'],
        filters=[('ingest_lib', '=', 'enveda-180')],
    ).to_pandas().dropna().drop_duplicates('inchikey14')
    e180 = e180[~e180['inchikey14'].isin(set(nat['ik14']))]
    positive = nat.rename(columns={'ik14': 'raw'})
    negative = e180.rename(columns={'inchikey14': 'raw', 'normalized_smiles': 'smiles'})
    print(f'NPX pools positive={len(positive)} negative={len(negative)}; canonical sampling', flush=True)
    seen = set()
    p, xp, pstats = sample(positive, 1, official_deny, raw_deny, seen, feature)
    print(f'NPX selected {len(p)} positives', flush=True)
    q, xq, qstats = sample(negative, 0, official_deny, raw_deny, seen, feature)
    print(f'NPX selected {len(q)} negatives', flush=True)
    items = p + q
    x = np.stack(xp + xq)
    perm = np.random.default_rng(SEED).permutation(len(items))
    items = [items[i] for i in perm]
    x = x[perm]
    y = np.array([row.label for row in items])
    held, fitted = items[:HOLDOUT], items[HOLDOUT:]
    held_keys = {row.official for row in held}
    fitted_keys = {row.official for row in fitted}
    if (held_keys & fitted_keys or seen & official_deny
            or {row.raw_key for row in items} & raw_deny or len(seen) != len(items)):
        raise ValueError('Fit, holdout, local evaluation, and locked identities must not overlap')
    tape = out / 'fit_and_holdout.csv'
    write_csv(tape, ['row', 'split', 'class', 'raw_key', 'official_key', 'smiles'],
              (dict(row=i, split='holdout' if i < HOLDOUT else 'fit', **{
                  'class': r.label, 'raw_key': r.raw_key, 'official_key': r.official, 'smiles': r.smiles})
               for i, r in enumerate(items)))
    config = dict(
        status='fitting', source_cell_sha256=code_pin, source_notebook_sha256=NOTEBOOK_SHA,
        team_parent_sha256=PARENT_SHA, seed=SEED, model_parameters=MODEL_KWARGS,
        rdkit_version=assert_official_rdkit(), lightgbm_version=lgb.__version__,
        numpy_version=np.__version__, pandas_version=pd.__version__,
        data_pins={'train_sha256': sha(TRAIN), 'natural_table_sha256': sha(NP),
                   'sample_manifest_sha256': sha(tape), 'metric_code_sha256': sha(ROOT / 'validation/metric.py')},
        own_code_sha256=sha(Path(__file__)), denylist=deny_proof,
        pools={'positive': len(positive), 'negative_raw_non_np_enveda180': len(negative)},
        sample_counts={'positive': len(p), 'negative': len(q), 'class_counts_fit': dict(Counter(y[HOLDOUT:].tolist())),
                       'class_counts_holdout': dict(Counter(y[:HOLDOUT].tolist()))},
        exclusions_seen={'positives': pstats, 'negatives': qstats},
        identity_overlap={'fit_vs_holdout': 0, 'fit_or_holdout_vs_eval_or_lock': 0},
        frozen_order={'rank1': 'locked', 'target_ranks': [2, 25], 'lambda': .35,
                      'gamma': 1.5, 'logit_clip': 4.0},
        fit_sha256=sha_keys(fitted_keys), holdout_sha256=sha_keys(held_keys), feature_count=x.shape[1],
        public_gate_adaptation='No enveda-np-examples spectra or truth read; intra-fit holdout AUC reported and .9 gate retained.',
    )
    save(out / 'training_receipt.json', config)
    model = lgb.LGBMClassifier(**MODEL_KWARGS).fit(x[HOLDOUT:], y[HOLDOUT:])
    # NumPy predictions preserve the identical feature order used by the published code.
    probs = model.booster_.predict(x[:HOLDOUT], num_threads=4)
    auc = float(roc_auc_score(y[:HOLDOUT], probs))
    model_file = out / 'npx_model.txt'
    model.booster_.save_model(str(model_file))
    config.update(status='passed' if auc >= .9 else 'gate_failed_retained_model', holdout_auc=auc,
                  auc_gate=.9, model_sha256=sha(model_file), trees=model.booster_.num_trees(),
                  elapsed_seconds=round(monotonic() - start, 3))
    save(out / 'training_receipt.json', config)
    print(json.dumps({'status': config['status'], 'auc': auc, 'seconds': config['elapsed_seconds']}), flush=True)


def apply(out, source, tag):
    assert_official_rdkit()
    if not tag or any(not (char.isalnum() or char in '-_') for char in tag):
        raise ValueError('Use a short alphanumeric output name')
    receipt = read(out / 'training_receipt.json')
    model_file = out / 'npx_model.txt'
    if receipt['status'] != 'passed' or sha(model_file) != receipt['model_sha256']:
        raise ValueError('NPX model or held-out AUC gate did not validate')
    scope, code_pin = published_cell()
    if receipt['source_cell_sha256'] != code_pin:
        raise ValueError('Source NPX ordering changed')
    rows = csv_rows(source)
    if not rows or list(rows[0]) != ['molecule_id', 'smiles']:
        raise ValueError('Expected submission-style molecule_id and smiles columns')
    if len({row['molecule_id'] for row in rows}) != len(rows):
        raise ValueError('Repeated molecule IDs')
    tokenized = [row['smiles'].split(';') for row in rows]
    if any(not (1 <= len(x) <= 25 and all(x)) for x in tokenized):
        raise ValueError('Unexpected control row length or empty structure')
    feat = scope['npx_featurizer']()
    rdBase.DisableLog('rdApp.*')
    seen = list(dict.fromkeys(smiles for line in tokenized for smiles in line))
    feasible = {smiles: f for smiles in seen if (f := feat(smiles)) is not None and np.isfinite(f).all()}
    if not feasible:
        raise ValueError('NPX could not score any candidate')
    model = lgb.Booster(model_file=str(model_file))
    scores = dict(zip(feasible, model.predict(np.stack(list(feasible.values())), num_threads=4)))
    if not all(np.isfinite(p) and 0 <= p <= 1 for p in scores.values()):
        raise ValueError('NPX produced an invalid probability')
    shuffled, observations = [], []
    for row, current in zip(rows, tokenized):
        p = [scores.get(candidate) for candidate in current]
        # With rank1=False, in_table has no effect on the original score or tie-breaking.
        new = scope['npx_reorder'](current, p, [False] * len(current), rank1=False)
        if current[0] != new[0] or Counter(new) != Counter(current):
            raise ValueError('NPX changed rank 1 or the fixed candidate multiset')
        mid = row['molecule_id']
        shuffled.append(dict(molecule_id=mid, smiles=';'.join(new)))
        for i, (candidate, prob) in enumerate(zip(current, p), 1):
            observations.append(dict(molecule_id=mid, original_rank=i, smiles=candidate, npx_probability=prob))
    target = out / (tag + '.csv')
    probs_file = out / (tag + '_candidate_probs.csv')
    write_csv(target, ['molecule_id', 'smiles'], shuffled)
    write_csv(probs_file, ['molecule_id', 'original_rank', 'smiles', 'npx_probability'], observations)
    changed = sum(a != b for a, b in zip(rows, shuffled))
    audit = dict(status='passed', source_sha256=sha(source), output_sha256=sha(target),
                 probabilities_sha256=sha(probs_file), model_sha256=receipt['model_sha256'],
                 source_cell_sha256=code_pin, queries=len(rows), changed_lists=changed,
                 finite_unique_smiles_scored=len(scores), unscored_unique_smiles=len(seen) - len(scores),
                 rank1_changed=0, candidate_multiset_changed=0, read_evaluation_truth=False)
    save(out / (tag + '_audit.json'), audit)
    print(json.dumps(audit), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('train')
    scorer = sub.add_parser('apply')
    scorer.add_argument('--input', type=Path, required=True)
    scorer.add_argument('--tag', required=True)
    args = parser.parse_args()
    if args.mode == 'train':
        training(args.out)
    else:
        apply(args.out, args.input, args.tag)


if __name__ == '__main__':
    main()
