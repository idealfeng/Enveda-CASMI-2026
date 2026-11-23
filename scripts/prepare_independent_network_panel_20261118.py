"""Materialize the frozen 189-query preview as a reference-isolated C2 panel."""

from bisect import bisect_left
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

from scripts.network_followup_audit_20261117 import GRAPH_COLUMNS, graph_from_test
from scripts.prepare_network_panel_20261117 import FIELDS, OLD, TRAIN, read, save, sha
from validation.datasets import QUERY_ADDUCTS, _spectrum_metadata_key, spectrum_digest, training_exposure
from validation.metric import assert_official_rdkit, heavy_atom_composition, identity

PRIOR = ROOT / 'runs/network_followup_20261117/panel'
PREVIEW = PRIOR.parent / 'independent_graph_preview_20261118_r2'
OUTPUT = ROOT / 'runs/network_followup_20261118/panel'
INVENTORY = OLD / 'structure_identity_audit.parquet'
PREVIEW_SCRIPT = ROOT / 'scripts/preview_independent_network_graph_20261118.py'
COUNT = 189
SPECTRA = 872
EXCLUSION_SCHEMA = pa.schema([
    ('source_row', pa.int64()), ('raw_inchikey14', pa.string()),
    ('official_identity', pa.string()), ('ingest_lib', pa.string()), ('reason', pa.string()),
])


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sources():
    prior = read(PRIOR / 'manifest.json')
    frozen = read(PREVIEW / 'frozen_selection.json')
    plan_path = PRIOR / 'selection_plan.json'
    pin = prior['artifact_sha256']
    require(sha(plan_path) == frozen['original_selection_plan_sha256'] == pin[plan_path.name], 'Selection plan hash differs')
    require(sha(PRIOR / 'cohort_identities.json') == frozen['original_cohort_sha256'] == pin['cohort_identities.json'], 'Original cohort hash differs')
    require(sha(PREVIEW_SCRIPT) == frozen['preview_source_sha256'], 'Preview source hash differs')
    plan = read(plan_path)
    inventory_manifest = read(OLD / 'manifest.json')
    inventory_hash = sha(INVENTORY)
    source_pins = {name.replace('\\', '/'): pin for name, pin in plan['source_files'].items()}
    require(inventory_hash == inventory_manifest['artifact_sha256'][INVENTORY.name]
            == source_pins[INVENTORY.relative_to(ROOT).as_posix()], 'Complete structure inventory hash differs')
    require(plan['old48_excluded'] and not plan['locked_spectra_extracted'] and not plan['locked_labels_evaluated'], 'Expected the frozen nonlocked plan')
    require(frozen['train'] == prior['train'], 'Preview train binding differs')
    source_stat = TRAIN.stat()
    train = prior['train']
    reader = pq.ParquetFile(TRAIN)
    for row in (train, inventory_manifest['train']):
        require((source_stat.st_size, source_stat.st_mtime_ns, reader.metadata.num_rows) == (row['bytes'], row['mtime_ns'], row['rows']), 'Train metadata differs from the frozen inventory')
    require(sha(TRAIN) == train['sha256'], 'Frozen train SHA differs')
    return prior, frozen, plan, inventory_hash, reader


def selected_queries(prior, frozen, plan):
    by_mid = {}
    for panel, candidates in plan['candidates'].items():
        for item in candidates:
            key = item['official_identity']
            mid = panel + '_' + hashlib.sha256(f'20261118|{panel}|{key}'.encode()).hexdigest()[:24]
            require(mid not in by_mid, 'Duplicate anonymized ID in nonlocked plan')
            by_mid[mid] = item
    rows_by_mid = frozen['selected_source_rows_by_anonymized_id']
    active = {mid: by_mid[mid] for mid in rows_by_mid}
    selected = {row: mid for mid, rows in rows_by_mid.items() for row in rows}
    require(len(active) == COUNT and len(selected) == SPECTRA == sum(map(len, rows_by_mid.values())), 'Frozen cohort/spectra counts differ')
    require(all(1 <= len(rows) <= 12 for rows in rows_by_mid.values()), 'Frozen per-query spectrum limit differs')
    prior_queries = PRIOR / 'queries.parquet'
    require(sha(prior_queries) == prior['artifact_sha256'][prior_queries.name], 'Original source row binding differs')
    prior_rows = set(pq.read_table(prior_queries, columns=['source_row']).column(0).to_pylist())
    require(not selected.keys() & prior_rows, 'New query source rows overlap the old panel')
    return active, selected


def materialize_queries(reader, active, selected):
    indices = sorted(selected)
    columns = [col for col in FIELDS if col not in {'molecule_id', 'spectrum_id'}]
    records = []
    offset = 0
    for group in range(reader.num_row_groups):
        size = reader.metadata.row_group(group).num_rows
        start, stop = bisect_left(indices, offset), bisect_left(indices, offset + size)
        if stop > start:
            rows = indices[start:stop]
            local = pa.array([row - offset for row in rows], type=pa.int64())
            batch = reader.read_row_group(group, columns=columns + ['normalized_smiles', 'ingest_lib', 'inchikey14'], use_threads=False).take(local)
            for source_row, record in zip(rows, batch.to_pylist()):
                mid = selected[source_row]
                item = active[mid]
                require(record['adduct'] in QUERY_ADDUCTS and record.pop('ingest_lib') == item['query_source'] and record.pop('inchikey14') in item['raw_keys'] and identity(record.pop('normalized_smiles')) == item['official_identity'], 'Frozen source row does not match its nonlocked cohort identity')
                spectrum_sha256 = spectrum_digest(record['ms2_mzs'], record['ms2_normalized_intensities'], record['adduct'], record['precursor_mz'], record['ionization_mode'])
                records.append(dict(molecule_id=mid, spectrum_id=f'train_row_{source_row:09d}', source_row=source_row, spectrum_sha256=spectrum_sha256, **record))
        offset += size
    require(len(records) == len(selected), 'Some frozen source rows were not read')
    return sorted(records, key=lambda row: (row['molecule_id'], row['source_row']))


def verify_graph(queries, out):
    preview_path = PREVIEW / 'query_graph_input.parquet'
    prior_result = read(PREVIEW / 'result.json')['graph']
    require(sha(preview_path) == prior_result['query_test_sha256'], 'Frozen preview parquet hash differs')
    test_path = out / 'test.parquet'
    # Serialize the projected values with the preview's writer and column order.
    projected = out / 'query_graph_input.parquet'
    pq.write_table(queries.select(GRAPH_COLUMNS), projected, compression='zstd')
    require(sha(projected) == sha(preview_path) or pq.read_table(projected).equals(pq.read_table(preview_path)), 'Inference rows no longer have the frozen graph input values/order')
    graph = graph_from_test(test_path, out / 'graph')
    for name in ('nodes.csv', 'edges.csv', 'components.csv'):
        require(sha(out / 'graph' / name) == sha(PREVIEW / 'graph' / name), f'Rebuilt graph differs: {name}')
    excluded = {'query_test_sha256', 'seconds'}
    require({k: v for k, v in graph.items() if k not in excluded} == {k: v for k, v in prior_result.items() if k not in excluded}, 'Rebuilt graph summary differs')
    return graph


def identity_mask(active):
    active_keys = {row['official_identity'] for row in active.values()}
    require(len(active_keys) == len(active), 'Expected unique official cohort identities')
    compositions = {heavy_atom_composition(row['smiles']) for row in active.values()}
    require(None not in compositions, 'A target heavy atom composition is missing')
    blocked = defaultdict(set)
    unknown = set()
    matched = []
    checked = 0
    columns = ['raw_inchikey14', 'smiles', 'heavy_composition']
    for batch in pq.ParquetFile(INVENTORY).iter_batches(columns=columns, batch_size=8192, use_threads=False):
        for raw, smiles, composition in zip(*(column.to_pylist() for column in batch.columns)):
            if composition is None:
                unknown.add(raw)
                blocked[raw]
            elif tuple(map(tuple, json.loads(composition))) in compositions:
                checked += 1
                key = identity(smiles)
                if key in active_keys:
                    blocked[raw].add(key)
                    matched.append(dict(raw_inchikey14=raw, smiles=smiles, official_identity=key))
    require({item['official_identity'] for item in matched} == active_keys, 'Identity family inventory does not cover the complete cohort')
    keys = dict(blocked_raw_keys=sorted(blocked), blocked_official_identities=sorted(active_keys),
                blocked_heavy_compositions=sorted(compositions),
                identity_by_raw_key={key: sorted(value) for key, value in sorted(blocked.items())},
                unknown_raw_keys=sorted(unknown),
                policy='Full-cohort official identity families across all reference adducts; retain static structures')
    return keys, checked, matched


def reference_rows(reader, records, keys):
    metadata_keys = {_spectrum_metadata_key(r['adduct'], r['precursor_mz'], r['ionization_mode']) for r in records}
    query_hashes = {r['spectrum_sha256'] for r in records}
    active_keys = set(keys['blocked_official_identities'])
    precursors = pa.array(sorted({r['precursor_mz'] for r in records}), type=pa.float64())
    blocked = pa.array(keys['blocked_raw_keys'], type=pa.string())
    columns = ['inchikey14', 'normalized_smiles', 'ingest_lib', 'adduct', 'ionization_mode', 'precursor_mz']
    peak_columns = ['ms2_mzs', 'ms2_normalized_intensities']
    exclusions = {}
    duplicates = []
    offset = 0
    for segment in range(reader.num_row_groups):
        table = reader.read_row_group(segment, columns=columns, use_threads=False).combine_chunks()
        families = pc.indices_nonzero(pc.is_in(table['inchikey14'], value_set=blocked)).to_pylist()
        precursor_matches = pc.indices_nonzero(pc.is_in(table['precursor_mz'], value_set=precursors)).to_pylist()
        precursor_table = table.take(pa.array(precursor_matches, type=pa.int64()))
        duplicates_to_test = []
        for index, row in zip(precursor_matches, precursor_table.to_pylist()):
            if _spectrum_metadata_key(row['adduct'], row['precursor_mz'], row['ionization_mode']) in metadata_keys:
                duplicates_to_test.append((index, row))
        for index, row in zip(families, table.take(pa.array(families, type=pa.int64())).to_pylist()):
            key = identity(row['normalized_smiles'])
            exclusions[offset + index] = dict(source_row=offset + index, raw_inchikey14=row['inchikey14'],
                                              official_identity=key, ingest_lib=row['ingest_lib'],
                                              reason='official_identity' if key in active_keys else 'conservative_unknown_or_raw_family')
        if duplicates_to_test:
            local = pa.array([index for index, _ in duplicates_to_test], type=pa.int64())
            peaks = reader.read_row_group(segment, columns=peak_columns, use_threads=False).take(local)
            for (index, row), peak in zip(duplicates_to_test, peaks.to_pylist()):
                digest = spectrum_digest(peak['ms2_mzs'], peak['ms2_normalized_intensities'], row['adduct'], row['precursor_mz'], row['ionization_mode'])
                if digest not in query_hashes:
                    continue
                source_row = offset + index
                reason = 'exact_query_spectrum_duplicate'
                duplicate = dict(source_row=source_row, raw_inchikey14=row['inchikey14'],
                                 official_identity=identity(row['normalized_smiles']), ingest_lib=row['ingest_lib'], reason=reason)
                duplicates.append(dict(duplicate, spectrum_sha256=digest))
                if source_row in exclusions:
                    exclusions[source_row]['reason'] += '+' + reason
                else:
                    exclusions[source_row] = duplicate
        offset += table.num_rows
        print(f'Reference rows {offset:,}/{reader.metadata.num_rows:,} | C2 exclusions {len(exclusions):,} | exact duplicates {len(duplicates):,}', flush=True)
    query_rows = {r['source_row'] for r in records}
    exact_rows = {r['source_row'] for r in duplicates}
    require(query_rows <= exclusions.keys() and query_rows <= exact_rows and offset == reader.metadata.num_rows, 'Incomplete train scan or query rows missing from the masks')
    return sorted(exclusions.values(), key=lambda row: row['source_row']), duplicates, len(query_hashes)


def prepare(out):
    started = time.monotonic()
    require(rdkit.__version__ == assert_official_rdkit(), 'Wrong official RDKit runtime')
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    print('Verifying the frozen source rows, selection and inventory', flush=True)
    prior, frozen, plan, inventory_hash, reader = sources()
    active, selected = selected_queries(prior, frozen, plan)
    records = materialize_queries(reader, active, selected)
    queries = pa.Table.from_pylist(records).select(FIELDS + ['source_row', 'spectrum_sha256'])
    pq.write_table(queries, out / 'queries.parquet', compression='zstd')
    pq.write_table(queries.select(FIELDS), out / 'test.parquet', compression='zstd')
    graph = verify_graph(queries, out)
    print('Projected query inputs and rebuilt graph matched the preview', flush=True)

    truth = []
    for mid, item in sorted(active.items()):
        require(identity(item['smiles']) == item['official_identity'], 'Cohort label fails official identity check')
        truth.append(dict(molecule_id=mid, **{key: item[key] for key in ('smiles', 'official_identity', 'panel', 'query_source')}))
    truth_table = pa.Table.from_pylist(truth)
    pacsv.write_csv(truth_table, out / 'truth.csv')
    pq.write_table(truth_table, out / 'truth.parquet', compression='zstd')
    pacsv.write_csv(pa.table({'molecule_id': sorted(active), 'smiles': ['C'] * len(active)}), out / 'sample_submission.csv')

    keys, checked, matched = identity_mask(active)
    save(out / 'class2_exclusion_keys.json', keys)
    save(out / 'identity_family_audit.json', dict(cached_inventory=INVENTORY.relative_to(ROOT).as_posix(),
         cached_inventory_sha256=inventory_hash, canonical_checked_pairs=checked, heavy_composition_prefilter=True,
         blocked_raw_keys=len(keys['blocked_raw_keys']), unknown_raw_keys=len(keys['unknown_raw_keys']), matched_pairs=matched))
    print(f"Identity families prepared | {len(keys['blocked_raw_keys'])} raw keys | {checked} canonical identity checks", flush=True)
    exclusions, duplicates, unique_hashes = reference_rows(reader, records, keys)
    pq.write_table(pa.Table.from_pylist(exclusions, schema=EXCLUSION_SCHEMA), out / 'class2_exclusion_rows.parquet', compression='zstd')
    pq.write_table(pa.Table.from_pylist(duplicates, schema=EXCLUSION_SCHEMA.append(pa.field('spectrum_sha256', pa.string()))),
                   out / 'query_duplicate_exclusion_rows.parquet', compression='zstd')
    save(out / 'spectrum_duplicate_audit.json', dict(exact_duplicate_rows=len(duplicates), query_unique_hashes=unique_hashes,
         train_rows_scanned=reader.metadata.num_rows, all_reference_adducts_included=True, near_duplicate_detection=False,
         definition='Exact float64 precursor/adduct/mode and sorted peak-pair multiset; no rounding'))
    save(out / 'frozen_selection.json', frozen)
    paths = {path.relative_to(out).as_posix(): sha(path) for path in sorted(out.rglob('*')) if path.is_file()}
    manifest = dict(schema_version=1, status='prepared', reference_mode='class2',
        created_at_utc=datetime.now(timezone.utc).isoformat(), metric_rdkit=rdkit.__version__,
        processed_molecules=len(active), query_spectra=len(records), active_ids=sorted(active),
        active_panels=dict(Counter(row['panel'] for row in active.values())), train=prior['train'],
        queries_file='queries.parquet', inference_queries_file='test.parquet', sample_submission_file='sample_submission.csv',
        truth_file='truth.csv', truth_parquet_file='truth.parquet', graph_directory='graph',
        reference_exclusion_rows_file='class2_exclusion_rows.parquet', reference_exclusion_keys_file='class2_exclusion_keys.json',
        query_duplicate_exclusion_rows_file='query_duplicate_exclusion_rows.parquet',
        reference_exclusion_rows=len(exclusions), reference_exclusion_raw_keys=len(keys['blocked_raw_keys']),
        exact_query_duplicate_rows=len(duplicates), query_columns=FIELDS, labels_in_inference_test=False,
        original_selection_plan_sha256=frozen['original_selection_plan_sha256'],
        preview_frozen_selection_sha256=sha(PREVIEW / 'frozen_selection.json'),
        preview_query_graph_input_sha256=sha(PREVIEW / 'query_graph_input.parquet'),
        graph_query_test_sha256=graph['query_test_sha256'], graph_matches_preview=True, prior_panel_source_rows_overlap=0,
        old48_excluded=True, final_locked_identity_set_read=False, final_locked_query_spectra_extracted=False,
        final_locked_evaluated=False, reference_mask_runtime_verified=False, AB_reference_mask_runtime_verified=False,
        max_query_spectra_per_molecule=12, max_spectra_is_official_limit=False,
        cohort_policy=keys['policy'], training_exposure=training_exposure(), models_executed=False,
        efficacy_metrics_computed=False, artifact_sha256=paths, preparation_source_sha256=sha(__file__),
        elapsed_seconds=time.monotonic() - started)
    save(out / 'manifest.json', manifest)
    return manifest


def main():
    destination = OUTPUT.resolve()
    root = (ROOT / 'runs/network_followup_20261118').resolve()
    require(destination.parent == root and root.is_relative_to(ROOT.resolve()), 'Panel destination escaped the run directory')
    if destination.exists():
        raise FileExistsError(f'Preserve existing prepared panel: {destination}')
    temporary = root / f'panel_attempt_{time.time_ns()}'
    temporary.mkdir(parents=True)
    try:
        manifest = prepare(temporary)
        temporary.rename(destination)
    except Exception as error:
        save(temporary / 'preparation_failure.json', dict(error_type=type(error).__name__, message=str(error),
             traceback=traceback.format_exc(), status='failed'))
        raise
    print(f"Prepared {manifest['processed_molecules']} queries and {manifest['query_spectra']} spectra at {destination}", flush=True)


if __name__ == '__main__':
    main()
