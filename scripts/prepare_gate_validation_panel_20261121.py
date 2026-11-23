"""Freeze Enveda-180 graph components before ranking and build C1/C2 masks."""

import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import traceback

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq
import rdkit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.network_followup_audit_20261117 import graph_from_test
from scripts.prepare_network_panel_20261117 import FIELDS, OLD, TRAIN, read, save, sha
from scripts.prepare_independent_network_panel_20261118 import (
    EXCLUSION_SCHEMA, INVENTORY, identity_mask, materialize_queries, reference_rows, require,
)
from validation.datasets import QUERY_ADDUCTS, training_exposure
from validation.metric import assert_official_rdkit, identity


OUT = ROOT / 'runs/network_gate_validation_20261121/panel'
HISTORY = [OLD, ROOT / 'runs/network_followup_20261117/panel',
           ROOT / 'runs/network_followup_20261118/panel']
SEED = 20261121
SOURCE = 'enveda-180'
PROPOSAL_SIZE = 400
RAW_SHORTLIST = 650
MIN_GRAPH_SPECTRA = 3
SPECTRUM_CAP = 5
GRAPH_ADDUCTS = ('[M+H]+', '[M-H]-')
CONNECTED_CAP = 72
ISOLATE_CAP = 10


def stable(category, key):
    return hashlib.sha256(f'{SEED}|{category}|{key}'.encode()).hexdigest()


def csv_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def frozen_history():
    split_path = OLD / 'frozen_splits.json'
    old = read(OLD / 'manifest.json')
    require(sha(split_path) == old['artifact_sha256'][split_path.name], 'Locked split SHA differs')
    frozen = read(split_path)
    # Consume only identity/raw-key exclusions from the previous locked role.
    locked = frozen['cross_final_locked']
    denied_keys = {row['official_identity'] for row in locked}
    denied_raw = {raw for row in locked for raw in row['raw_keys']}
    require(len(denied_keys) == 250, 'Expected exactly 250 locked identities')
    locked_digest = hashlib.sha256('\n'.join(sorted(denied_keys)).encode()).hexdigest()
    history = []
    old_rows, old_spectra = set(), set()
    for panel in HISTORY:
        manifest = read(panel / 'manifest.json')
        truth = panel / 'truth.csv'
        queries = panel / 'queries.parquet'
        for path in (truth, queries):
            require(sha(path) == manifest['artifact_sha256'][path.name], f'Historical artifact differs: {path}')
        panel_truth = csv_rows(truth)
        require(not denied_keys.intersection(row['official_identity'] for row in panel_truth),
                'Historical roles overlap')
        denied_keys.update(row['official_identity'] for row in panel_truth)
        selected = pq.read_table(queries, columns=['source_row', 'spectrum_sha256']).to_pydict()
        old_rows.update(selected['source_row'])
        old_spectra.update(selected['spectrum_sha256'])
        history.append(dict(path=panel.relative_to(ROOT).as_posix(), identities=len(panel_truth),
                            truth_sha256=sha(truth), queries_sha256=sha(queries)))
    return denied_keys, denied_raw, old_rows, old_spectra, locked_digest, history


def count_graph_spectra(reader):
    counts = Counter()
    columns = ['ingest_lib', 'inchikey14', 'adduct', 'num_peaks']
    for batch in reader.iter_batches(columns=columns, batch_size=65536, use_threads=False):
        mask = pc.and_(pc.equal(batch.column(0), SOURCE),
                       pc.and_(pc.is_in(batch.column(2), value_set=pa.array(GRAPH_ADDUCTS)),
                               pc.greater_equal(batch.column(3), 6)))
        for row in pc.value_counts(batch.column(1).filter(mask)).to_pylist():
            if row['values']:
                counts[row['values']] += row['counts']
    return counts


def shortlist_rows(reader, raw_ids, old_rows):
    records = defaultdict(list)
    wanted = pa.array(raw_ids)
    official_adducts = pa.array(QUERY_ADDUCTS)
    columns = ['ingest_lib', 'inchikey14', 'adduct', 'normalized_smiles', 'collision_energy_ev', 'num_peaks']
    offset = 0
    for batch in reader.iter_batches(columns=columns, batch_size=65536, use_threads=False):
        mask = pc.and_(pc.equal(batch.column(0), SOURCE),
                       pc.and_(pc.is_in(batch.column(1), value_set=wanted),
                               pc.is_in(batch.column(2), value_set=official_adducts)))
        indices = pc.indices_nonzero(mask)
        for local, row in zip(indices.to_pylist(), batch.take(indices).to_pylist()):
            absolute = offset + local
            if absolute not in old_rows:
                records[row['inchikey14']].append((absolute, row['adduct'], row['normalized_smiles'],
                                                 row['collision_energy_ev'], row['num_peaks']))
        offset += batch.num_rows
    return records


def choose_spectra(records):
    groups = defaultdict(list)
    for row, adduct, _, energy, num_peaks in records:
        supported = adduct in GRAPH_ADDUCTS and num_peaks >= 6
        groups[(not supported, adduct, json.dumps(energy))].append(row)
    groups = {group: sorted(rows, key=lambda row: stable('spectrum', row)) for group, rows in groups.items()}
    # Preserve one supported peak group, then diversify first choices by adduct and CE.
    ordered = sorted(groups, key=lambda group: (group[0], stable('adduct-ce', group)))
    firsts = [groups[group][0] for group in ordered]
    rest = [row for group in ordered for row in groups[group][1:]]
    return (firsts + rest)[:SPECTRUM_CAP]


def proposal(reader, denied_keys, denied_raw, old_rows):
    counts = count_graph_spectra(reader)
    allowed = [raw for raw, count in counts.items()
               if count >= MIN_GRAPH_SPECTRA and raw not in denied_raw]
    raw_ids = sorted(allowed, key=lambda raw: stable('identity', raw))[:RAW_SHORTLIST]
    by_raw = shortlist_rows(reader, raw_ids, old_rows)
    active, selected = {}, {}
    seen = set(denied_keys)
    for raw in raw_ids:
        by_official = defaultdict(list)
        for row in by_raw[raw]:
            official = identity(row[2])
            if official and official not in seen:
                by_official[official].append(row)
        for official, records in sorted(by_official.items(), key=lambda item: stable('alias', item[0])):
            if sum(adduct in GRAPH_ADDUCTS and peaks >= 6 for _, adduct, _, _, peaks in records) < MIN_GRAPH_SPECTRA:
                continue
            mid = 'ev_' + stable('anonymize', official)[:24]
            active[mid] = dict(official_identity=official, smiles=min(row[2] for row in records),
                               query_source=SOURCE, raw_keys=[raw], panel='enveda180')
            selected.update({row: mid for row in choose_spectra(records)})
            seen.add(official)
            break
        if len(active) == PROPOSAL_SIZE:
            break
    require(len(active) == PROPOSAL_SIZE, 'Seed-fixed shortlist cannot provide the declared proposal size')
    return active, selected, len(allowed)


def component_parts(graph):
    return [frozenset(json.loads(row['molecule_ids'])) for row in csv_rows(graph / 'components.csv')]


def choose_components(proposal_graph):
    components = component_parts(proposal_graph)
    connected = sorted((part for part in components if len(part) > 1),
                       key=lambda part: stable('connected-component', ','.join(sorted(part))))
    isolates = sorted((part for part in components if len(part) == 1),
                      key=lambda part: stable('isolate', next(iter(part))))
    chosen = []
    capacity = CONNECTED_CAP
    for part in connected:
        if len(part) <= capacity:
            chosen.append(part)
            capacity -= len(part)
    require(len(chosen) >= 3, 'Fewer than three complete connected components fit the compute cap')
    isolates = isolates[:ISOLATE_CAP]
    return chosen + isolates, len(connected), len(connected) - len(chosen)


def build(out):
    started = time.monotonic()
    require(rdkit.__version__ == assert_official_rdkit(), 'Wrong official RDKit runtime')
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    denied, denied_raw, old_rows, old_spectra, locked_digest, history = frozen_history()
    prior = read(HISTORY[1] / 'manifest.json')
    old = read(OLD / 'manifest.json')
    train = prior['train']
    reader = pq.ParquetFile(TRAIN)
    require((TRAIN.stat().st_size, reader.metadata.num_rows) == (train['bytes'], train['rows'])
            and sha(TRAIN) == train['sha256'], 'Training parquet differs from the frozen source')
    inventory_sha = sha(INVENTORY)
    require(inventory_sha == old['artifact_sha256'][INVENTORY.name], 'Frozen identity inventory differs')
    plan = dict(seed=SEED, source=SOURCE, instrument='timsTOF', source_selection='Enveda-180',
                proposal_size=PROPOSAL_SIZE, raw_hash_shortlist=RAW_SHORTLIST,
                query_eligibility=f'Minimum {MIN_GRAPH_SPECTRA} H+/H- spectra of at least six peaks',
                per_query_spectrum_cap=SPECTRUM_CAP, connected_node_cap=CONNECTED_CAP,
                isolate_cap=ISOLATE_CAP, historical_panels=history, final_locked_identity_sha256=locked_digest,
                locked_usage='Denylist official identity and raw key only. No locked outcome, ranks, or spectra used.',
                selection='Hash order over eligible raw IDs, graph-only selection of complete nonisolated components, hash-selected isolates',
                historical_exact_spectrum_exclusion=True,
                selected_using_model_scores=False, selected_using_evaluation_outcomes=False,
                implementation_sha256=sha(__file__), network_graph_source_sha256=sha(ROOT / 'scripts/network_followup_audit_20261117.py'))
    save(out / 'cohort_protocol.json', plan)
    print('Frozen protocol; reading only public train metadata for the proposal', flush=True)
    active, selected, eligible = proposal(reader, denied, denied_raw, old_rows)
    all_records = materialize_queries(reader, active, selected)
    duplicate_historical_ids = {r['molecule_id'] for r in all_records
                                if r['spectrum_sha256'] in old_spectra}
    proposal_records = [r for r in all_records if r['molecule_id'] not in duplicate_historical_ids]
    require(len({r['source_row'] for r in proposal_records} & old_rows) == 0, 'Historical source row overlaps')
    pq.write_table(pa.Table.from_pylist(proposal_records).select(FIELDS), out / 'proposal_test.parquet', compression='zstd')
    proposal_graph = graph_from_test(out / 'proposal_test.parquet', out / 'proposal_graph')
    chosen, initial_connected, skipped = choose_components(out / 'proposal_graph')
    members = set().union(*chosen)
    records = [r for r in proposal_records if r['molecule_id'] in members]
    active = {mid: item for mid, item in active.items() if mid in members}
    queries = pa.Table.from_pylist(records).select(FIELDS + ['source_row', 'spectrum_sha256'])
    pq.write_table(queries, out / 'queries.parquet', compression='zstd')
    pq.write_table(queries.select(FIELDS), out / 'test.parquet', compression='zstd')
    graph = graph_from_test(out / 'test.parquet', out / 'graph')
    require(set(component_parts(out / 'graph')) == set(chosen), 'Induced graph split or merged a frozen component')
    def edges(path):
        return {(row['source'], row['target'], row['weight']) for row in csv_rows(path / 'edges.csv')}
    initial_edges = {item for item in edges(out / 'proposal_graph') if set(item[:2]) <= members}
    require(initial_edges == edges(out / 'graph'), 'Induced graph edge/weight parity failed')
    selection = dict(proposal_queries=len({r['molecule_id'] for r in proposal_records}),
                     eligible_raw_structures=eligible, historical_spectrum_duplicate_proposals=len(duplicate_historical_ids),
                     proposal_connected_queries=proposal_graph['with_neighbors'], proposal_components=initial_connected,
                     skipped_connected_components_for_compute_cap=skipped,
                     selected_source_rows_by_anonymized_id={mid: [r['source_row'] for r in records if r['molecule_id'] == mid]
                                                           for mid in sorted(active)},
                     selected_complete_components=[sorted(part) for part in chosen], graph_edge_weight_parity=True,
                     historical_source_row_overlap=0, historical_spectrum_hash_overlap=0,
                     historical_or_locked_official_identity_overlap=0)
    require(not denied.intersection(item['official_identity'] for item in active.values()), 'Identity overlap in selected cohort')
    save(out / 'frozen_selection.json', selection)
    print(f'Frozen {len(active)} queries with {graph["with_neighbors"]} connected nodes, '
          f'{sum(len(part)>1 for part in chosen)} nonisolated components and {graph["edges"]} edges', flush=True)

    # Labels are exported only once all membership and graph decisions are frozen.
    truth = [dict(molecule_id=mid, **{key: row[key] for key in ('smiles', 'official_identity', 'panel', 'query_source')})
             for mid, row in sorted(active.items())]
    truths = pa.Table.from_pylist(truth)
    pacsv.write_csv(truths, out / 'truth.csv')
    pq.write_table(truths, out / 'truth.parquet', compression='zstd')
    pacsv.write_csv(pa.table({'molecule_id': sorted(active), 'smiles': ['C'] * len(active)}), out / 'sample_submission.csv')
    keys, checked, matched = identity_mask(active)
    save(out / 'class2_exclusion_keys.json', keys)
    save(out / 'identity_family_audit.json', dict(cached_inventory_sha256=inventory_sha,
                                                  canonical_checked_pairs=checked, matched_pairs=matched))
    exclusions, duplicates, unique = reference_rows(reader, records, keys)
    pq.write_table(pa.Table.from_pylist(exclusions, schema=EXCLUSION_SCHEMA), out / 'class2_exclusion_rows.parquet', compression='zstd')
    pq.write_table(pa.Table.from_pylist(duplicates, schema=EXCLUSION_SCHEMA.append(pa.field('spectrum_sha256', pa.string()))),
                   out / 'query_duplicate_exclusion_rows.parquet', compression='zstd')
    save(out / 'spectrum_duplicate_audit.json', dict(exact_duplicate_rows=len(duplicates), query_unique_hashes=unique,
         definition='Exact float64 precursor/adduct/mode and sorted peak-pair multiset; no rounding',
         all_reference_adducts_included=True, near_duplicate_detection=False, train_rows_scanned=train['rows']))
    artifacts = {path.relative_to(out).as_posix(): sha(path) for path in sorted(out.rglob('*')) if path.is_file()}
    manifest = dict(schema_version=1, status='prepared', created_at_utc=datetime.now(timezone.utc).isoformat(),
                    train=train, seed=SEED, metric_rdkit=rdkit.__version__, active_ids=sorted(active),
                    processed_molecules=len(active), query_spectra=len(records), active_panels={'enveda180': len(active)},
                    graph_directory='graph', queries_file='queries.parquet', inference_queries_file='test.parquet',
                    sample_submission_file='sample_submission.csv', truth_file='truth.csv', truth_parquet_file='truth.parquet',
                    reference_exclusion_rows_file='class2_exclusion_rows.parquet',
                    reference_exclusion_keys_file='class2_exclusion_keys.json',
                    query_duplicate_exclusion_rows_file='query_duplicate_exclusion_rows.parquet',
                    reference_exclusion_rows=len(exclusions), reference_exclusion_raw_keys=len(keys['blocked_raw_keys']),
                    exact_query_duplicate_rows=len(duplicates), query_columns=FIELDS, labels_in_inference_test=False,
                    connected_queries=graph['with_neighbors'], nonisolated_components=sum(len(part) > 1 for part in chosen),
                    edges=graph['edges'], connected_component_membership_verified=True, final_locked_evaluated=False,
                    final_locked_query_spectra_extracted=False, historical_or_locked_official_identity_overlap=0,
                    historical_query_rows_overlap=0, historical_query_spectrum_hash_overlap=0,
                    training_exposure=training_exposure(), cohort_policy=keys['policy'], artifact_sha256=artifacts,
                    preparation_source_sha256=sha(__file__), elapsed_seconds=time.monotonic() - started)
    save(out / 'manifest.json', manifest)
    return manifest


def main():
    if OUT.exists():
        raise FileExistsError('Preserve prepared panel')
    temporary = OUT.with_name(f'panel_attempt_{time.time_ns()}')
    temporary.mkdir(parents=True)
    try:
        manifest = build(temporary)
        temporary.rename(OUT)
    except Exception as error:
        save(temporary / 'preparation_failure.json', dict(error_type=type(error).__name__, message=str(error),
                                                         traceback=traceback.format_exc(), status='failed'))
        raise
    print(f'Prepared {manifest["processed_molecules"]} queries, {manifest["query_spectra"]} spectra: {OUT}', flush=True)


if __name__ == '__main__':
    main()
