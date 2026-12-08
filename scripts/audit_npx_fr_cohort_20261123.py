"""Audit frozen historical panel membership, candidate ceiling, and APRIOR exposure."""

import argparse
from collections import Counter
import csv
from hashlib import file_digest, sha256
import io
import json
from math import fsum
from pathlib import Path
import re
import sys

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from validation.metric import (assert_official_rdkit, first_correct_rank, heavy_atom_composition,
                               identity, parse_guesses)

PANEL = ROOT / 'runs/network_followup_20261118/panel'
OLD_EVAL = ROOT / 'reports/network_followup_20261118/evaluation'
GATE = ROOT / 'runs/network_gate_validation_20261121/panel'
OLD_SPLIT = ROOT / 'runs/validation_pilot_v2_20261104'
AP_REPORT = ROOT / 'reports/aprior_repro_20261122'
AP_RUN = AP_REPORT / 'local_hidden_component'
AP_RECIPE = ROOT / 'submission/aprior_repro_20261122/taey0495_aprior'
FR = ROOT / 'assets/kaggle/taeyangg4/casmi26-fr3to25-clean/v1'
TRAIN = ROOT / 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def csv_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    result = {row['molecule_id']: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f'Duplicate molecule IDs: {path}')
    return result


def write(path, data):
    if path.exists():
        if path.read_bytes() != data.encode('utf-8'):
            raise ValueError(f'Existing result differs: {path}. Use a new output directory.')
        return
    path.write_bytes(data.encode('utf-8'))


def locked_exclusion_metadata(split, inventory, expected):
    # The archived role manifest also contains old descriptive fields. Project only
    # official_identity and raw_keys. Never parse the locked records as JSON objects.
    key_field = re.compile(rb'"official_identity"\s*:\s*"([A-Z]{14})"\s*,?')
    raw_value = re.compile(rb'"([A-Z]{14})"\s*,?')
    locked, raw = set(), set()
    in_locked = in_raw = False
    with split.open('rb') as stream:
        for line in stream:
            field = line.strip()
            if not in_locked:
                if field == b'"cross_final_locked": [':
                    in_locked = True
                continue
            if line.startswith(b'  ]'):
                break
            if in_raw:
                if field.startswith(b']'):
                    in_raw = False
                else:
                    raw.add(raw_value.fullmatch(field).group(1).decode('ascii'))
            elif field == b'"raw_keys": [':
                in_raw = True
            elif match := key_field.fullmatch(field):
                locked.add(match.group(1).decode('ascii'))
    if len(locked) != 250 or len(raw) != 250 or sha256('\n'.join(sorted(locked)).encode()).hexdigest() != expected:
        raise ValueError('Locked role keys do not match the historical cohort protocol')
    lookup = pq.read_table(inventory, columns=['raw_inchikey14', 'heavy_composition'],
                           filters=[('raw_inchikey14', 'in', sorted(raw))]).to_pydict()
    pairs = [(key, json.loads(composition)) for key, composition in
             zip(lookup['raw_inchikey14'], lookup['heavy_composition']) if composition is not None]
    if set(key for key, _ in pairs) != raw:
        raise ValueError('Heavy-composition metadata does not cover the locked exclusion keys')
    compositions = {tuple(map(tuple, composition)) for _, composition in pairs}
    return locked, raw, compositions


def aprior_membership(test_rows, notebook, locked_keys, locked_raw, locked_compositions):
    # Reproduce only the sample and representative-SMILES selection of ap_train.
    # The frozen notebook's function definitions supply its adduct and sample pins.
    from rdkit import Chem, rdBase

    code = ''.join(read(notebook)['cells'][-2]['source'])
    scope = {}
    exec(compile(code, str(notebook), 'exec'), scope)
    if (scope['_AP_N_TRAIN'], scope['_AP_TREES'], scope['_AP_KEEP1']) != (60000, 300, True):
        raise ValueError('Unexpected frozen APRIOR settings')
    source = pq.read_table(TRAIN, columns=['ingest_lib', 'inchikey14', 'normalized_smiles', 'adduct'],
                           filters=[('ingest_lib', '=', 'enveda-180')])
    source = source.filter(pc.is_in(source['adduct'], value_set=pa.array(scope['_AP_TA'])))
    keys = np.array(sorted(pc.unique(source['inchikey14']).to_pylist()))
    chosen = keys[np.random.default_rng(0).permutation(len(keys))[:scope['_AP_N_TRAIN']]]
    selected = source.filter(pc.is_in(source['inchikey14'], value_set=pa.array(chosen)))
    representative = selected.select(['inchikey14', 'normalized_smiles']).to_pandas().drop_duplicates('inchikey14')
    if len(representative) != len(chosen):
        raise ValueError('APRIOR sample has incomplete representative SMILES')
    compositions = {heavy_atom_composition(row['smiles']) for row in test_rows.values()}
    if None in compositions:
        raise ValueError('Missing heavy atom composition for an evaluation structure')
    with rdBase.BlockLogs():
        truth_raw_keys = {row['official_identity']: Chem.MolToInchiKey(Chem.MolFromSmiles(row['smiles']))[:14]
                          for row in test_rows.values()}
    official_test = set(truth_raw_keys)
    chosen_raw = set(chosen)
    raw_hits = {key for key, raw_key in truth_raw_keys.items() if raw_key in chosen_raw}
    official_hits, locked_hits = set(), set()
    trial_skip_raw, locked_skip_raw = chosen_raw & set(truth_raw_keys.values()), chosen_raw & locked_raw
    comparisons = locked_comparisons = unknown = 0
    for raw_key, smiles in representative.itertuples(index=False, name=None):
        composition = heavy_atom_composition(smiles)
        matches_test, matches_locked = composition in compositions, composition in locked_compositions
        if not (matches_test or matches_locked):
            continue
        comparisons += matches_test
        locked_comparisons += matches_locked
        key = identity(smiles)
        if key is None:
            unknown += 1
        if key in official_test:
            official_hits.add(key)
            trial_skip_raw.add(raw_key)
        if key in locked_keys:
            locked_hits.add(key)
            locked_skip_raw.add(raw_key)
    membership = dict(
        seed=0, selected_raw_keys=len(chosen), eligible_raw_keys=len(keys), adducts=scope['_AP_TA'],
        selected_raw_membership_sha256=sha256('\n'.join(sorted(chosen)).encode()).hexdigest(),
        compared_equal_heavy_composition=comparisons, unresolvable_official_identity=unknown,
        official_overlap=len(official_hits), raw_overlap=len(raw_hits), model_refit=False,
        locked_exclusion_keys_compared=len(locked_keys),
        locked_compared_equal_heavy_composition=locked_comparisons,
        locked_official_overlap=len(locked_hits), locked_raw_overlap=len(chosen_raw & locked_raw),
    )
    positions = {raw_key: i for i, raw_key in enumerate(chosen)}
    exclusions = dict(
        seed=0, index_origin=0, sampled_keys=len(chosen),
        sampled_order_sha256=sha256('\n'.join(chosen).encode()).hexdigest(),
        locked_positions=sorted(positions[key] for key in locked_skip_raw),
        evaluation_positions=sorted(positions[key] for key in trial_skip_raw),
        excluded_positions=sorted(positions[key] for key in locked_skip_raw | trial_skip_raw),
        retained_order_sha256=sha256('\n'.join(key for key in chosen if key not in locked_skip_raw | trial_skip_raw).encode()).hexdigest(),
    )
    return official_hits, raw_hits, membership, exclusions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'reports/npx_fr_20261123')
    parser.add_argument('--exclusion-only', action='store_true')
    args = parser.parse_args()
    out = args.out
    rdkit_version = assert_official_rdkit()
    panel = read(PANEL / 'manifest.json')
    gate = read(GATE / 'manifest.json')
    protocol_path = GATE / 'cohort_protocol.json'
    protocol = read(protocol_path)
    split_manifest = read(OLD_SPLIT / 'manifest.json')
    prev = next(row for row in protocol['historical_panels'] if row['path'] == PANEL.relative_to(ROOT).as_posix())
    receipt = read(AP_RUN / 'component_receipt.json')
    owner = read(AP_REPORT / 'taey0495_aprior/binding.json')
    old_preds = read(OLD_EVAL / 'prediction_bindings_before_labels.json')['bindings']
    notebook = AP_RECIPE / 'notebook.ipynb'
    truth_path, query_path = PANEL / 'truth.csv', PANEL / 'test.parquet'
    base_path, prior_path = OLD_EVAL / 'B.csv', AP_RUN / 'submission.csv'
    universe_path = OLD_EVAL / 'candidate_index.json'
    model, fr_trainer = FR / 'fr_model.pt', FR / 'fr_train_clean_v1.py'
    fr_prov = read(FR / 'train_provenance.json')
    split = OLD_SPLIT / 'frozen_splits.json'
    inventory = OLD_SPLIT / 'structure_identity_audit.parquet'
    pins = {
        protocol_path: gate['artifact_sha256'][protocol_path.name],
        truth_path: prev['truth_sha256'],
        PANEL / 'queries.parquet': prev['queries_sha256'],
        query_path: receipt['test_sha256'],
        TRAIN: receipt['train_sha256'],
        base_path: receipt['initial_csv_sha256'],
        prior_path: receipt['output_sha256'],
        notebook: owner['notebook_sha256'],
        universe_path: old_preds[universe_path.relative_to(ROOT).as_posix()],
        model: read(FR / 'train_result.json')['best_sha256'],
        fr_trainer: fr_prov['script_sha256'],
        split: split_manifest['artifact_sha256'][split.name],
        inventory: split_manifest['artifact_sha256'][inventory.name],
    }
    for path, expected in pins.items():
        if digest(path) != expected:
            raise ValueError(f'Frozen SHA mismatch: {path}')
    if query_path.name not in panel['artifact_sha256'] or pins[query_path] != panel['artifact_sha256'][query_path.name]:
        raise ValueError('Panel and APRIOR disagree on the frozen spectral input')
    truth, base, prior, universe = csv_rows(truth_path), csv_rows(base_path), csv_rows(prior_path), read(universe_path)
    if not (len(truth) == prev['identities'] == 189 and truth.keys() == base.keys() == prior.keys() == universe.keys()):
        raise ValueError('Frozen panel and ranking membership mismatch')
    locked_meta = locked_exclusion_metadata(split, inventory, protocol['final_locked_identity_sha256'])
    if locked_meta[0] & {row['official_identity'] for row in truth.values()}:
        raise ValueError('Nonlocked evaluation cohort intersects the locked denylist')
    official_hits, raw_hits, aprior, exclusions = aprior_membership(truth, notebook, *locked_meta)
    out.mkdir(parents=True, exist_ok=True)
    exclusions.update(status='passed', train_sha256=pins[TRAIN], notebook_sha256=pins[notebook],
                      locked_role_keys_sha256=protocol['final_locked_identity_sha256'],
                      nonlocked_truth_sha256=pins[truth_path], locked_roles_manifest_sha256=pins[split],
                      locked_composition_metadata_sha256=pins[inventory], source_sha256=digest(Path(__file__)),
                      metric_rdkit=rdkit_version, sampled_official_overlap=aprior['official_overlap'],
                      locked_sampled_official_overlap=aprior['locked_official_overlap'],
                      retained_keys=exclusions['sampled_keys'] - len(exclusions['excluded_positions']),
                      locked_spectra_and_label_smiles_used=False)
    write(out / 'aprior_exclusion_keys.json', json.dumps(exclusions, indent=2) + '\n')
    if args.exclusion_only:
        print(f"APRIOR exclusion plan written with {exclusions['retained_keys']} retained rows")
        return
    query_rows = []
    for mid, row in truth.items():
        key = row['official_identity']
        before = parse_guesses(base[mid]['smiles'])
        after = parse_guesses(prior[mid]['smiles'])
        if before[0] != after[0] or Counter(before) != Counter(after) or set(before) - set(universe[mid]):
            raise ValueError(f'Frozen APRIOR invariant failed: {mid}')
        base_rank = first_correct_rank(key, before)
        prior_rank = first_correct_rank(key, after)
        # This is documented candidate coverage only. It contains no P5 generation tape.
        in_observed_union = prior_rank is not None or any(identity(smiles) == key for smiles in set(universe[mid]) - set(before))
        fr_hash_val = int(sha256(f'20261115:{key}'.encode()).hexdigest()[:16], 16) % 100 < 4
        query_rows.append(dict(molecule_id=mid, panel=row['panel'], query_source=row['query_source'],
                               historical_B_rank=base_rank, historical_B_plus_APRIOR_rank=prior_rank,
                               in_observed_head_AB_union=in_observed_union,
                               aprior_training_official_match=key in official_hits,
                               aprior_training_raw_match=key in raw_hits,
                               fr_declared_hash_partition='validation' if fr_hash_val else 'training'))
    ranks = Counter(row['historical_B_plus_APRIOR_rank'] for row in query_rows)
    n = len(query_rows)
    min_rr, max_rr = [], []
    for guard in (1, 2):
        min_rr.append(fsum(count / (rank if rank <= guard else 25) for rank, count in ranks.items() if rank) / n)
        max_rr.append(fsum(count / min(rank, guard + 1) for rank, count in ranks.items() if rank) / n)
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(query_rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(query_rows)
    result = dict(
        status='passed', n=n, scope='historical_nonlocked_0.492_B_plus_frozen_0.498_APRIOR_component',
        spectral_reference_mode=panel['reference_mode'], rdkit_version=rdkit_version,
        locked250=dict(method='Project archived role keys and key/composition inventory columns only. The key-set hash agrees with the gate protocol.',
                       historical_identity_overlap=0, locked_identity_set_sha256=protocol['final_locked_identity_sha256'],
                       locked_role_manifest_opened_for_exclusion_keys=True,
                       locked_labels_or_spectra_used_for_scoring=False),
        cohort_sources=dict(Counter(row['query_source'] for row in query_rows)),
        component_training=dict(aprior=aprior, historical_parent_declarations=panel['training_exposure'],
                                fr_train_query_partition=sum(row['fr_declared_hash_partition'] == 'training' for row in query_rows),
                                fr_validation_query_partition=sum(row['fr_declared_hash_partition'] == 'validation' for row in query_rows),
                                fr_membership_limit='Declared partition only. Exact input groups seen by the frozen FR checkpoint cannot be established without its materialized queries and feature-generation receipt.'),
        historical_rank_distribution={str(rank): count for rank, count in ranks.items()},
        historical_mrr_at_25=fsum(count / rank for rank, count in ranks.items() if rank) / n,
        historical_top1=ranks[1] / n, historical_recall_at_25=(n - ranks[None]) / n,
        historical_candidate_opportunity=dict(
            movable_truth_keep1=sum(count for rank, count in ranks.items() if rank and rank >= 2),
            movable_truth_keep2=sum(count for rank, count in ranks.items() if rank and rank >= 3),
            theoretical_mrr_range_keep1=[min_rr[0], max_rr[0]], theoretical_mrr_range_keep2=[min_rr[1], max_rr[1]],
            observed_head_AB_union_truth_hits=sum(row['in_observed_head_AB_union'] for row in query_rows),
            note='Union is the historical head/guarded AB output and qualifying AB matches. It is not the generation pool nor the P5 candidate tape.'),
        source_sha256=digest(Path(__file__)),
        input_sha256={path.relative_to(ROOT).as_posix(): sha for path, sha in pins.items()},
        per_query_sha256=sha256(stream.getvalue().encode()).hexdigest(),
    )
    write(out / 'cohort_per_query.csv', stream.getvalue())
    write(out / 'cohort_audit.json', json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
