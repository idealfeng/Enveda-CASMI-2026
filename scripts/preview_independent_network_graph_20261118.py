"""Construct a graph-only feasibility cohort from the unused nonlocked pool."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import rdkit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evaluate_network_followup_20261117 import check_equal, inside, read, save, sha
from scripts.network_followup_audit_20261117 import GRAPH_COLUMNS, graph_from_test
from scripts.prepare_network_panel_20261117 import TRAIN, order
from validation.datasets import QUERY_ADDUCTS
from validation.metric import assert_official_rdkit, identity

PANEL = ROOT / 'runs/network_followup_20261117/panel'


def query_rows(reader, by_raw):
    available = defaultdict(list)
    raw_keys = pa.array(sorted(by_raw))
    columns = ['inchikey14', 'normalized_smiles', 'ingest_lib', 'adduct', 'collision_energy_ev']
    offset = 0
    for batch in reader.iter_batches(columns=columns, batch_size=8192, use_threads=False):
        indices = pc.indices_nonzero(pc.is_in(batch.column(0), raw_keys))
        for index, row in zip(indices.to_pylist(), batch.take(indices).to_pylist()):
            item = by_raw[row['inchikey14']].get(row['ingest_lib'], {})
            if not item or row['adduct'] not in QUERY_ADDUCTS:
                continue
            official = identity(row['normalized_smiles'])
            if official in item:
                available[item[official]].append((offset + index, row['adduct'], row['collision_energy_ev']))
        offset += batch.num_rows
    return available


def chosen_rows(available):
    ordered = sorted(available, key=lambda row: order(str(row[0]), 'spectrum-order'))
    buckets = defaultdict(list)
    for row, adduct, energy in ordered:
        buckets[(adduct, json.dumps(energy))].append(row)
    groups = [buckets[key] for key in sorted(buckets)]
    return ([group[0] for group in groups] + [row for group in groups for row in group[1:]])[:12]


def extract(reader, selected, out):
    indices = sorted(selected)
    records = []
    offset = 0
    columns = [col for col in GRAPH_COLUMNS if col != 'molecule_id']
    for group in range(reader.num_row_groups):
        size = reader.metadata.row_group(group).num_rows
        start, stop = bisect_left(indices, offset), bisect_left(indices, offset + size)
        if stop > start:
            rows = indices[start:stop]
            indices_in_group = pa.array([row - offset for row in rows], type=pa.int64())
            batch = reader.read_row_group(group, columns=columns, use_threads=False).take(indices_in_group)
            for source_row, record in zip(rows, batch.to_pylist()):
                records.append(dict(molecule_id=selected[source_row], **record))
        offset += size
    check_equal(len(records), len(selected), 'selected spectrum count')
    query_table = pa.Table.from_pylist(sorted(records, key=lambda row: row['molecule_id']))
    pq.write_table(query_table, out, compression='zstd')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    out = inside(parser.parse_args().out)
    started = perf_counter()
    check_equal(rdkit.__version__, assert_official_rdkit(), 'graph-only RDKit runtime')
    out.mkdir(parents=True)
    manifest = read(PANEL / 'manifest.json')
    for name in ('selection_plan.json', 'cohort_identities.json'):
        check_equal(sha(PANEL / name), manifest['artifact_sha256'][name], name)
    plan = read(PANEL / 'selection_plan.json')
    if not plan['old48_excluded'] or plan['locked_spectra_extracted'] or plan['locked_labels_evaluated']:
        raise ValueError('Expected prior nonlocked selection plan')
    cohort = read(PANEL / 'cohort_identities.json')
    excluded = {row['official_identity'] for row in cohort['active'] + cohort['skipped_no_supported_spectra']}
    by_raw = defaultdict(lambda: defaultdict(dict))
    pool_counts = Counter()
    cohort_ids = set()
    for panel, pool in plan['candidates'].items():
        for row in pool:
            official = row['official_identity']
            if official in excluded:
                continue
            mid = hashlib.sha256(f'20261118|{panel}|{official}'.encode()).hexdigest()[:24]
            if mid in cohort_ids:
                raise ValueError('Duplicate preview query ID')
            cohort_ids.add(mid)
            pool_counts[panel] += 1
            for raw in row['raw_keys']:
                by_raw[raw][row['query_source']][official] = f'{panel}_{mid}'

    check_equal(TRAIN.stat().st_size, manifest['train']['bytes'], 'frozen train bytes')
    check_equal(TRAIN.stat().st_mtime_ns, manifest['train']['mtime_ns'], 'frozen train mtime')
    reader = pq.ParquetFile(TRAIN)
    check_equal(reader.metadata.num_rows, manifest['train']['rows'], 'frozen train rows')
    print(f'Scanning metadata for {sum(pool_counts.values())} unused nonlocked identities', flush=True)
    available = query_rows(reader, by_raw)
    frozen = {mid: chosen_rows(rows) for mid, rows in sorted(available.items())}
    selected = {row: mid for mid, rows in frozen.items() for row in rows}
    check_equal(len(selected), sum(map(len, frozen.values())), 'unique selected source rows')
    save(out / 'frozen_selection.json', dict(
        policy='all unused, nonlocked source-eligible identities; original diverse 12-spectrum cap',
        original_selection_plan_sha256=sha(PANEL / 'selection_plan.json'),
        original_cohort_sha256=sha(PANEL / 'cohort_identities.json'),
        preview_source_sha256=sha(__file__), train=manifest['train'],
        eligible_pool_counts=pool_counts, selected_source_rows_by_anonymized_id=frozen,
    ))
    print(f'Extracting {len(selected)} spectra for {len(frozen)} anonymous queries', flush=True)
    query_path = out / 'query_graph_input.parquet'
    extract(reader, selected, query_path)
    graph = graph_from_test(query_path, out / 'graph')
    summary = dict(status='completed_graph_only_preview', graph=graph,
                   pool_counts=pool_counts, selected_query_counts=Counter(mid.split('_')[0] for mid in frozen),
                   total_seconds=perf_counter() - started)
    save(out / 'result.json', summary)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
