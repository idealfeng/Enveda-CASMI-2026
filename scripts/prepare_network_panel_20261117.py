"""Freeze and prepare the approved 200-query network diagnostic cohort.

Selection depends on predeclared source quotas, identity hashes and supported
spectrum availability, never on graph connections, model scores or rankings.
No models are imported. All new data stays in the D-backed project workspace.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OLD = ROOT / 'runs/validation_pilot_v2_20261104'
OUT = ROOT / 'runs/network_followup_20261117/panel'
REPORT = ROOT / 'reports/network_followup_20261117/panel'
TRAIN = ROOT / 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'
SEED = 20261117
COUNTS = {'np': 100, 'cross': 100}
FIELDS = ['molecule_id', 'spectrum_id', 'ms2_mzs', 'ms2_normalized_intensities',
          'base_peak_intensity', 'adduct', 'ionization_mode', 'instrument_type',
          'precursor_mz', 'collision_energy_orig', 'collision_energy_ev',
          'collision_energy_orig_units']


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')


def order(value, suffix=''):
    return hashlib.sha256(f'{SEED}|{suffix}|{value}'.encode()).hexdigest()


def selection_plan():
    if (OUT / 'selection_plan.json').exists():
        raise FileExistsError('Preserve existing frozen selection plan')
    old_manifest = read(OLD / 'manifest.json')
    splits = read(OLD / 'frozen_splits.json')
    if sha(OLD / 'frozen_splits.json') != old_manifest['artifact_sha256']['frozen_splits.json']:
        raise ValueError('Original frozen split bytes changed')
    with (OLD / 'truth.csv').open(encoding='utf-8-sig', newline='') as f:
        old_ids = {r['official_identity'] for r in csv.DictReader(f)}
    # Only the identity fields of locked records are used; no locked spectra or
    # target labels are extracted or evaluated.
    locked_ids = {r['official_identity'] for r in splits['cross_final_locked']}
    blocked = old_ids | locked_ids
    np_pool = [dict(r) for r in splits['np_diagnostic'] if r['official_identity'] not in blocked]
    cross_pool = [dict(r) for r in splits['cross_development'] if r['official_identity'] not in blocked]
    np_pool.sort(key=lambda r: order(r['official_identity'], 'np-order'))
    # A fixed round-robin source order preserves source balance if one source
    # has more eligible rows; it is not selected using network density.
    by_source = defaultdict(list)
    for r in cross_pool:
        by_source[r['query_source']].append(r)
    for rows in by_source.values():
        rows.sort(key=lambda r: order(r['official_identity'], 'cross-order'))
    cross_order = []
    sources = sorted(by_source)
    while any(by_source.values()):
        for source in sources:
            if by_source[source]:
                cross_order.append(by_source[source].pop(0))
    if len(np_pool) < COUNTS['np'] or len(cross_order) < COUNTS['cross']:
        raise ValueError('Insufficient non-locked identities after old48 removal')
    plan = dict(schema_version=1, status='candidate_order_frozen_before_availability_and_graph',
                created_at_utc=datetime.now(timezone.utc).isoformat(), seed=SEED,
                requested_counts=COUNTS, max_spectra_per_query=12,
                selection_policy='100 NP and 100 cross; hash ordering and cross-source round-robin; skip only no supported source spectrum',
                old48_excluded=True, old48_ids=sorted(old_ids),
                locked_identity_count=len(locked_ids),
                locked_identities_sha256=hashlib.sha256('\n'.join(sorted(locked_ids)).encode()).hexdigest(),
                locked_spectra_extracted=False, locked_labels_evaluated=False,
                no_graph_or_score_selection=True, candidates={'np': np_pool, 'cross': cross_order},
                source_files={str(p.relative_to(ROOT)): sha(p) for p in
                              [OLD/'manifest.json', OLD/'frozen_splits.json', OLD/'truth.csv', OLD/'structure_identity_audit.parquet']})
    save(OUT / 'selection_plan.json', plan)
    return dict(status=plan['status'], np_candidates=len(np_pool), cross_candidates=len(cross_order),
                requested_counts=COUNTS, plan_sha256=sha(OUT/'selection_plan.json'))


def prepare():
    official_rdkit = ROOT/'.cache/rdkit-official-linux-2026033'
    if sys.platform.startswith('linux') and official_rdkit.is_dir():
        sys.path.insert(0,str(official_rdkit))
    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.csv as pacsv
    import pyarrow.parquet as pq
    from validation.datasets import QUERY_ADDUCTS, spectrum_digest, _spectrum_metadata_key, training_exposure
    from validation.metric import assert_official_rdkit, identity, heavy_atom_composition

    started = time.monotonic()
    if (OUT/'manifest.json').exists() or (OUT/'preparation_started.json').exists():
        raise FileExistsError('Preserve previous preparation; use a separately reviewed revision if needed')
    version = assert_official_rdkit()
    plan = read(OUT/'selection_plan.json')
    for rel, pin in plan['source_files'].items():
        if sha(ROOT/rel) != pin:
            raise ValueError('Frozen source changed: '+rel)
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    save(OUT/'preparation_started.json', dict(status='running', started_at_utc=datetime.now(timezone.utc).isoformat(),
         plan_sha256=sha(OUT/'selection_plan.json'), source_script_sha256=sha(__file__)))
    def progress(stage, **kwargs):
        save(OUT/'preparation_progress.json', dict(status='running', stage=stage, elapsed_seconds=time.monotonic()-started, **kwargs))
        print(stage, json.dumps(kwargs), flush=True)

    pools = plan['candidates']
    by_raw = defaultdict(list)
    for pool in pools.values():
        for item in pool:
            for raw in item['raw_keys']:
                by_raw[raw].append(item)
    raw_values = pa.array(sorted(by_raw), type=pa.string())
    candidates = defaultdict(list)
    reader = pq.ParquetFile(TRAIN)
    offset = 0
    columns = ['inchikey14','normalized_smiles','ingest_lib','adduct','ionization_mode','precursor_mz','collision_energy_ev']
    for batchno, batch in enumerate(reader.iter_batches(batch_size=8192, columns=columns, use_threads=False)):
        idx = pc.indices_nonzero(pc.is_in(batch.column(0), value_set=raw_values)).to_pylist()
        for j in idx:
            raw = batch.column(0)[j].as_py()
            source = batch.column(2)[j].as_py()
            adduct = batch.column(3)[j].as_py()
            if adduct not in QUERY_ADDUCTS:
                continue
            possible = [r for r in by_raw[raw] if r['query_source'] == source]
            if not possible:
                continue
            official = identity(batch.column(1)[j].as_py())
            for item in possible:
                if official == item['official_identity']:
                    candidates[official].append(dict(source_row=offset+j, adduct=adduct,
                        ionization_mode=batch.column(4)[j].as_py(), collision_energy_ev=batch.column(6)[j].as_py()))
        offset += batch.num_rows
        if batchno % 64 == 0:
            progress('availability_scan', rows=offset, identities_with_supported_spectra=len(candidates))
    active = []
    skipped = []
    for panel, pool in pools.items():
        chosen = []
        for item in pool:
            if len(chosen) == COUNTS[panel]:
                break
            if not candidates[item['official_identity']]:
                skipped.append(dict(official_identity=item['official_identity'], query_source=item['query_source'],
                                    reason='no supported query spectrum in frozen source'))
                continue
            item = dict(item)
            item['molecule_id'] = panel+'_'+item['official_identity']
            if identity(item['smiles']) != item['official_identity']:
                raise ValueError('Truth official identity changed')
            chosen.append(item)
        if len(chosen) != COUNTS[panel]:
            raise ValueError('Insufficient spectrum-eligible identities: '+panel)
        active.extend(chosen)
    active_ids = {r['official_identity'] for r in active}
    if len(active_ids) != 200:
        raise ValueError('Expected 200 unique official identities')
    selected = {}
    selection_audit = []
    for item in active:
        available = sorted(candidates[item['official_identity']], key=lambda r: order(str(r['source_row']), 'spectrum-order'))
        buckets = defaultdict(list)
        for row in available:
            buckets[(str(row['adduct']), json.dumps(row['collision_energy_ev'], default=str))].append(row)
        diverse = [buckets[k].pop(0) for k in sorted(buckets)]
        rest = [r for k in sorted(buckets) for r in buckets[k]]
        chosen = (diverse+rest)[:12]
        for row in chosen:
            selected[row['source_row']] = item
        selection_audit.append(dict(molecule_id=item['molecule_id'], available_spectra=len(available),
             selected_spectra=len(chosen), source_rows=[r['source_row'] for r in chosen],
             adducts=sorted({r['adduct'] for r in chosen}),
             development_cap=12, cap_is_official_limit=False))
    save(OUT/'cohort_identities.json', dict(active=active, skipped_no_supported_spectra=skipped,
         seed=SEED, selection_depends_on_graph_or_scores=False))
    save(OUT/'query_selection_audit.json', dict(selection=selection_audit, max_spectra=12,
         query_adduct_whitelist=list(QUERY_ADDUCTS), masks_cover_all_reference_adducts=True))
    split = dict(seed=SEED, split_unit='molecule', development_ids=[], holdout_ids=[],
                 policy='80/20 within NP/cross before new model scoring; shared graph induces dependence; holdout labels are one-use for selection',
                 independent_graph_generalization_claimed=False, locked_final250_used=False)
    for panel in COUNTS:
        ids = sorted([r['molecule_id'] for r in active if r['panel']==panel], key=lambda x: order(x,'evaluation-split'))
        split['holdout_ids'].extend(ids[:20])
        split['development_ids'].extend(ids[20:])
    save(OUT/'evaluation_split.json', split)
    progress('cohort_frozen', identities=len(active), spectra=len(selected))

    # Reuse the already audited complete unique raw-key/SMILES inventory and
    # heavy-atom compositions; canonicalize only newly relevant compositions.
    compositions = {heavy_atom_composition(r['smiles']) for r in active}
    if None in compositions:
        raise ValueError('Missing target heavy composition')
    blocked = defaultdict(set)
    unknown = set()
    matched = []
    checked = 0
    audit_reader = pq.ParquetFile(OLD/'structure_identity_audit.parquet')
    for batch in audit_reader.iter_batches(batch_size=8192, columns=['raw_inchikey14','smiles','heavy_composition'], use_threads=False):
        for raw, smiles, comp in zip(*(batch.column(i).to_pylist() for i in range(3))):
            if comp is None:
                unknown.add(raw)
                blocked[raw]
            elif tuple(tuple(x) for x in json.loads(comp)) in compositions:
                checked += 1
                key = identity(smiles)
                if key in active_ids:
                    blocked[raw].add(key)
                    matched.append(dict(raw_inchikey14=raw, smiles=smiles, official_identity=key))
    keys = dict(blocked_raw_keys=sorted(blocked), blocked_official_identities=sorted(active_ids),
                identity_by_raw_key={k:sorted(v) for k,v in blocked.items()}, unknown_raw_keys=sorted(unknown),
                policy='Full-cohort official identity families across all reference adducts; true static candidates remain available')
    save(OUT/'class2_exclusion_keys.json', keys)
    save(OUT/'identity_family_audit.json', dict(status='prepared_from_complete_cached_structure_inventory',
         cached_inventory=str((OLD/'structure_identity_audit.parquet').relative_to(ROOT)),
         cached_inventory_sha256=sha(OLD/'structure_identity_audit.parquet'),
         same_train_bytes_and_rows_required=True, canonical_checked_pairs=checked,
         blocked_raw_keys=len(blocked), unknown_raw_keys=len(unknown), matched_pairs=matched,
         stored_formula_prefilter_used=False, heavy_composition_prefilter=True,
         runtime_reference_masks_executed=False, AB_reference_mask_executed=False))
    progress('identity_families_prepared', blocked_raw_keys=len(blocked), canonical_checked_pairs=checked)

    # Materialize only selected spectra into control rows; output inference data
    # contains exactly the official test fields, without identities/source rows.
    offset = 0
    query_records = []
    for batch in reader.iter_batches(batch_size=2048, use_threads=False):
        local = [r-offset for r in selected if offset <= r < offset+batch.num_rows]
        if local:
            rows = pa.Table.from_batches([batch]).take(pa.array(local, type=pa.int64())).to_pylist()
            for row, index in zip(rows, local):
                sid = offset+index
                item = selected[sid]
                row.update(molecule_id=item['molecule_id'], spectrum_id=f'train_row_{sid:09d}', source_row=sid,
                           panel=item['panel'], official_identity=item['official_identity'])
                row['spectrum_sha256'] = spectrum_digest(row['ms2_mzs'],row['ms2_normalized_intensities'],row['adduct'],row['precursor_mz'],row['ionization_mode'])
                query_records.append(row)
        offset += batch.num_rows
    qtable = pa.Table.from_pylist(query_records).sort_by([('molecule_id','ascending'),('source_row','ascending')])
    if set(qtable.column('molecule_id').to_pylist()) != {r['molecule_id'] for r in active}:
        raise ValueError('Extracted cohort mismatch')
    pq.write_table(qtable, OUT/'queries.parquet', compression='zstd')
    pq.write_table(qtable.select(FIELDS), OUT/'test.parquet', compression='zstd')
    truth = [{k:r[k] for k in ['molecule_id','smiles','official_identity','panel','query_source']} for r in active]
    truth_table = pa.Table.from_pylist(truth).sort_by([('molecule_id','ascending')])
    pq.write_table(truth_table, OUT/'truth.parquet', compression='zstd')
    pacsv.write_csv(truth_table, OUT/'truth.csv')
    sample = pa.table({'molecule_id':truth_table.column('molecule_id'), 'smiles':['C']*len(active)})
    pacsv.write_csv(sample, OUT/'sample_submission.csv')
    progress('query_spectra_extracted', spectra=qtable.num_rows, identities=len(active))

    qhashes = defaultdict(list)
    metadata_keys = set()
    precursor_values = set()
    for row in query_records:
        qhashes[row['spectrum_sha256']].append(row['molecule_id'])
        metadata_keys.add(_spectrum_metadata_key(row['adduct'],row['precursor_mz'],row['ionization_mode']))
        precursor_values.add(float(row['precursor_mz']))
    precursors = pa.array(sorted(precursor_values), type=pa.float64())
    blocked_values = pa.array(sorted(blocked), type=pa.string())
    exclusions = {}
    duplicates = []
    offset = 0
    cols = ['inchikey14','normalized_smiles','ingest_lib','adduct','ionization_mode','precursor_mz','ms2_mzs','ms2_normalized_intensities']
    for batchno, batch in enumerate(reader.iter_batches(batch_size=2048, columns=cols, use_threads=False)):
        family_idx = pc.indices_nonzero(pc.is_in(batch.column(0), value_set=blocked_values)).to_pylist()
        for j in family_idx:
            raw = batch.column(0)[j].as_py()
            key = identity(batch.column(1)[j].as_py())
            exclusions[offset+j] = dict(source_row=offset+j, raw_inchikey14=raw, official_identity=key,
                ingest_lib=batch.column(2)[j].as_py(), reason='official_identity' if key in active_ids else 'conservative_unknown_or_raw_family')
        meta_idx = pc.indices_nonzero(pc.is_in(batch.column(5), value_set=precursors)).to_pylist()
        for j in meta_idx:
            ad, mode, prec = batch.column(3)[j].as_py(),batch.column(4)[j].as_py(),batch.column(5)[j].as_py()
            if _spectrum_metadata_key(ad,prec,mode) not in metadata_keys:
                continue
            digest = spectrum_digest(batch.column(6)[j].as_py(),batch.column(7)[j].as_py(),ad,prec,mode)
            if digest not in qhashes:
                continue
            raw = batch.column(0)[j].as_py()
            row = dict(source_row=offset+j, raw_inchikey14=raw,
                official_identity=identity(batch.column(1)[j].as_py()), ingest_lib=batch.column(2)[j].as_py(),
                reason='exact_query_spectrum_duplicate', spectrum_sha256=digest)
            duplicates.append(row)
            if offset+j in exclusions:
                exclusions[offset+j]['reason'] += '+exact_query_spectrum_duplicate'
            else:
                exclusions[offset+j] = {k:v for k,v in row.items() if k!='spectrum_sha256'}
        offset += batch.num_rows
        if batchno % 256 == 0:
            progress('reference_mask_scan', rows=offset, exclusions=len(exclusions), exact_duplicate_rows=len(duplicates))
    eschema = pa.schema([('source_row',pa.int64()),('raw_inchikey14',pa.string()),('official_identity',pa.string()),('ingest_lib',pa.string()),('reason',pa.string())])
    pq.write_table(pa.Table.from_pylist(sorted(exclusions.values(), key=lambda r:r['source_row']),schema=eschema),OUT/'class2_exclusion_rows.parquet',compression='zstd')
    pq.write_table(pa.Table.from_pylist(duplicates,schema=eschema.append(pa.field('spectrum_sha256',pa.string()))),OUT/'query_duplicate_exclusion_rows.parquet',compression='zstd')
    if not set(selected).issubset(exclusions) or not set(selected).issubset({r['source_row'] for r in duplicates}):
        raise ValueError('Query rows absent from reference masks')
    previous = read(OLD/'manifest.json')['train']
    if TRAIN.stat().st_size != previous['bytes'] or offset != previous['rows']:
        raise ValueError('Cached inventory no longer bound to exact train size/row count')
    train_sha = sha(TRAIN)
    save(OUT/'spectrum_duplicate_audit.json', dict(exact_duplicate_rows=len(duplicates),
         query_unique_hashes=len(qhashes), train_rows_scanned=offset,
         definition='Exact float64 precursor/adduct/mode and sorted peak-pair multiset; no rounding',
         near_duplicate_detection=False, all_reference_adducts_included=True))
    save(OUT/'preparation_progress.json',dict(status='completed',stage='mask_files_prepared',
         identities=len(active),spectra=qtable.num_rows,exclusion_rows=len(exclusions),
         elapsed_seconds=time.monotonic()-started))
    manifest = dict(schema_version=1,status='prepared',created_at_utc=datetime.now(timezone.utc).isoformat(),
         validation_status='reference-isolated diagnostic with known pretrained exposure', metric_rdkit=version,
         seed=SEED, processed_molecules=len(active), query_spectra=qtable.num_rows,
         active_ids=sorted(r['molecule_id'] for r in active), active_panels=COUNTS,
         queries_file='queries.parquet',inference_queries_file='test.parquet',truth_file='truth.csv',truth_parquet_file='truth.parquet',
         evaluation_split_file='evaluation_split.json',sample_submission_file='sample_submission.csv',
         reference_exclusion_rows_file='class2_exclusion_rows.parquet',reference_exclusion_keys_file='class2_exclusion_keys.json',
         query_duplicate_exclusion_rows_file='query_duplicate_exclusion_rows.parquet',
         train=dict(path=str(TRAIN),bytes=TRAIN.stat().st_size,mtime_ns=TRAIN.stat().st_mtime_ns,rows=offset,sha256=train_sha),
         reference_exclusion_rows=len(exclusions),reference_exclusion_raw_keys=len(blocked),
         original_source_split_sha256=sha(OLD/'frozen_splits.json'), old48_excluded=True,
         final_locked_evaluated=False,final_locked_query_spectra_extracted=False,
         query_columns=FIELDS,max_query_spectra_per_molecule=12,max_spectra_is_official_limit=False,
         cohort_policy='C1: delete query spectra/exact duplicates. C2: globally exclude all 200 cohort official identity families from all measured references/analog/AB; retain static truth structures.',
         labels_in_inference_test=False, reference_mask_runtime_verified=False, AB_reference_mask_runtime_verified=False,
         training_exposure=training_exposure(),models_executed=False,efficacy_metrics_computed=False,
         elapsed_seconds=time.monotonic()-started)
    manifest['artifact_sha256']={p.name:sha(p) for p in sorted(OUT.iterdir()) if p.is_file() and p.name!='manifest.json'}
    save(OUT/'manifest.json',manifest)
    REPORT.mkdir(parents=True,exist_ok=True)
    save(REPORT/'preparation_summary.json',{k:manifest[k] for k in ['status','created_at_utc','processed_molecules','query_spectra','active_panels','reference_exclusion_rows','reference_exclusion_raw_keys','validation_status','reference_mask_runtime_verified','elapsed_seconds']})
    print('PANEL_PREPARED',json.dumps(read(REPORT/'preparation_summary.json')),flush=True)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--freeze-selection','--selection-only',dest='freeze_selection',action='store_true')
    action.add_argument('--prepare','--materialize',dest='prepare',action='store_true')
    args = parser.parse_args()
    try:
        result = selection_plan() if args.freeze_selection else prepare()
    except BaseException as error:
        if args.prepare:
            save(OUT/'preparation_failure.json',dict(status='failed',error_type=type(error).__name__,
                 message=str(error),traceback=traceback.format_exc(),at_utc=datetime.now(timezone.utc).isoformat(),
                 partial_files_preserved=True))
        raise
    if args.freeze_selection:
        print(json.dumps(result,ensure_ascii=False))
