"""Prepare the prospective extlib2 formula-reranker panel without opening locked data."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import runpy
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from rdkit import Chem, rdBase
from rdkit.Chem import Descriptors

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.audit_extlib2_increment_20261114 import mode, normalize_peaks, signatures
from validation.datasets import QUERY_ADDUCTS, spectrum_digest
from validation.metric import assert_official_rdkit, heavy_atom_composition, identity

OUT = ROOT / 'reports/formula_group_reranking_20261125/holdout'
SEED = 20261125
FIRST_GENERATION_AUDIT_SHA = '050ec4f5b95e35c5bdd90024292e5a369e3044a3b24dc076c2fede941049558d'
TRAIN = 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'
TRAIN_SHA = '9423f90ec08b941a9646b535bf0606183e86ff0c5a297978f5a70693d41bcd98'
PILOT = 'runs/validation_pilot_20261104/manifest.json'
PILOT_V2 = 'runs/validation_pilot_v2_20261104/manifest.json'
LOCK_RECEIPT = 'runs/validation_pilot_v2_20261104/dataset_integrity_report.json'
TRAIN_RECEIPT = 'reports/train_update_npx_audit_20261125/train_audit_receipt.json'
INCREMENT = 'reports/extlib2_increment_20261114/'
INCREMENT_ROWS = 'runs/extlib2_increment_20261114/'
EXT = 'assets/kaggle/nakhun/casmi26-extlib2/v1/extlib2/'
GNPS = 'assets/kaggle/taeyangg4/casmi26-extlib-gnps-full/v1/'
AB_B = 'assets/kaggle/samartalwar/casmi-2026-spectral-library-massbankharmonized/v1/spectra.parquet'
BINDING = 'reports/public_high_repro_20261123/goodpjw505_v7_gnps_filter/binding.json'
CHEM = 'assets/kaggle/dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/v9/casmi26-v3-models/code/casmi/chem.py'

PINS = {
    'validation/datasets.py': 'e9c9333172c1f47ce0f5506e12bd575c41cac702194bdc4fc12502e5f3d49861',
    'validation/metric.py': 'e8e9dea166c6053af186fadf69f2de0d6982b6b00ee66d8072afeba7af4587e5',
    'scripts/audit_extlib2_novel_identity_candidates_20261114.py': 'ddd096e19110eb0533bd46c8ce010e9bf81beebaf27c05bc3ab34b3bbcb7a2f7',
    'scripts/audit_extlib2_increment_20261114.py': 'c3b32fa349ca4979c1a51ccb1570cd004448e316243009eae03ce9d48a68125b',
    PILOT: 'a017e81c54a15cbec8a88abf36d569f7dcf44ba846391a6cbb26a1497ea505be',
    PILOT_V2: '8e1ab36f2d8b7f800aa88baf845c0ffdc3790d36bdcabbb6d465ace05a571b09',
    LOCK_RECEIPT: 'f291f19dd265dfe605069638a1cbb2b61c976871e7debd507bdee16df668caef',
    TRAIN_RECEIPT: '61037d8becb89fda3d25f9fd1850d92b532d41aeda30942716c822eb360ee85b',
    INCREMENT + 'bounded_official_identity_audit.json': 'e56e82b403702e280ba913023344e2fdb116c64936f6e745e95c96b120e410e5',
    INCREMENT + 'spectrum_overlap_complete.json': 'db8fc497466fabef2091a6e936cdcc81e9f7e93f631ae48454fff006c5209c3c',
    INCREMENT_ROWS + 'novel_candidate_identity_rows.parquet': '401929d9a400f03b11c15bfca3d9efb576911b2c70dabb7d8ef57ddd7f8151ed',
    INCREMENT_ROWS + 'spectrum_membership.parquet': 'c0799a89a269cec35d0e9f6ab1d23d7269b667695b98620e7eb007ff4758fe3d',
    EXT + 'ext2_in_flat.npy': '7f28b12469a15ed577b66537867153e78fbcf10c155e94332d758e26f95c1c0c',
    EXT + 'ext2_meta.parquet': '85a20dc86673da64298656a04b6e0fcd651cba9752d0afade913caa428a75b26',
    EXT + 'ext2_mz_flat.npy': '0f1026d394c7973e81196f4223c0f29e79bbd3339c3cbd77f2fd8765fa402c9b',
    EXT + 'ext2_offsets.npy': 'c71347dfb182e73e58bf0b782eee7b9cd49e6dc0e43a64b485699eac881e6e60',
    GNPS + 'ext_meta.parquet': '617e14729dfb7eeca9ea4c4f27d4d7616b280d218ea281ba139ec09bbeb04de6',
    GNPS + 'ext_mz.npy': 'ff0e5fd070320793721b3c2457e9f4e76ad42115f5d53730195021671b7be481',
    GNPS + 'ext_in.npy': 'a47fe1d8f270d73eae9ca2d3e59eb618d55a8c1a3801ea1b7abd797c2caa61eb',
    AB_B: '6ebb46b32ddd344d988c3bdb90e7160d4ce46e6d0b900a1217607aa2234c9477',
    BINDING: '117441d144b018d75fb3d9b4385619a6c84e11dbec4b705f31d8b72c2d82a9cd',
    CHEM: '99474f23d8a67040b0c0f8c70e73592a6f7f656f50103e350ca473451e2169f1',
}

QUERY_SCHEMA = pa.schema([
    ('molecule_id', pa.string()), ('spectrum_id', pa.string()),
    ('ms2_mzs', pa.list_(pa.float64())), ('ms2_normalized_intensities', pa.list_(pa.float64())),
    ('base_peak_intensity', pa.float64()), ('adduct', pa.string()),
    ('ionization_mode', pa.string()), ('instrument_type', pa.string()), ('precursor_mz', pa.float64()),
    ('collision_energy_orig', pa.string()), ('collision_energy_ev', pa.list_(pa.float64())),
    ('collision_energy_orig_units', pa.string()),
])


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def read_json(relative):
    return json.loads((ROOT / relative).read_text(encoding='utf-8'))


def verify_provenance():
    for path, digest in PINS.items():
        require(sha(ROOT / path) == digest, f'Pinned artifact changed: {path}')

    original = read_json(PILOT)
    upgraded = read_json(PILOT_V2)
    integrity = read_json(LOCK_RECEIPT)
    train_receipt = read_json(TRAIN_RECEIPT)
    bounded = read_json(INCREMENT + 'bounded_official_identity_audit.json')
    spectra = read_json(INCREMENT + 'spectrum_overlap_complete.json')
    train = original['train']
    current = (ROOT / TRAIN).stat()

    require(original['split_sha256'] == upgraded['split_sha256'], 'Frozen split changed')
    require(original['train'] == upgraded['train'], 'Original/upgraded pilot train differs')
    require(original['frozen_panels']['cross_final_locked'] == integrity['final_locked_identities'] == 250,
            'Unexpected locked-role size')
    require(integrity['status'] == 'passed' and integrity['manifest_sha256'] == PINS[PILOT_V2]
            and integrity['final_locked_active_intersection'] == 0, 'Archived role receipt differs')
    require(current.st_size == train['bytes'] == train_receipt['old_bytes']
            and current.st_mtime_ns == train['mtime_ns'] and train_receipt['identical']
            and train_receipt['old_sha256'].lower() == train_receipt['new_sha256'].lower() == TRAIN_SHA,
            'Current train snapshot no longer matches archived role and byte-hash receipts')
    require(train['rows'] == train_receipt['total_rows'] == bounded['train_rows']
            == spectra['official_train_spectra_scanned'] == 2539608
            and train['unique_raw_smiles_pairs'] == bounded['train_unique_pairs'] == 277566
            and bounded['train_catalog_exact_match'] is True, 'Train provenance does not cover the locked role')
    require(original['metric_rdkit'] == upgraded['metric_rdkit'] == bounded['metric_rdkit'] == assert_official_rdkit(),
            'Official identity implementation changed')
    datasets = read_json(BINDING)['requested_dataset_sources']
    require('taeyangg4/casmi26-extlib-gnps-full/1' in datasets
            and 'samartalwar/casmi-2026-spectral-library-massbankharmonized/1' in datasets
            and all('casmi26-extlib2' not in path for path in datasets), 'Unexpected 0.505 reference assets')
    return bounded, spectra, original['split_sha256']


def structure_mass(smiles):
    with rdBase.BlockLogs():
        molecule = Chem.MolFromSmiles(smiles)
        return Descriptors.ExactMolWt(molecule) if molecule is not None else None


def extlib2_spectra(bounded):
    audit = pq.read_table(ROOT / (INCREMENT_ROWS + 'novel_candidate_identity_rows.parquet')).to_pylist()
    row_indices = [row['row_index'] for row in audit]
    official_ids = {row['official_identity'] for row in audit}
    require(len(audit) == len(set(row_indices)) == bounded['official_rows_absent_from_both'] == 1365
            and len(official_ids) == bounded['official_ids_absent_from_train_and_AB'] == 115,
            'Unexpected scoped extlib2 cohort')
    require(all(row['official_in_train'] is False and row['official_in_AB'] is False
                and identity(row['smiles']) == row['official_identity'] and row['official_identity']
                for row in audit), 'Identity disjointness failed')

    meta = pq.read_table(ROOT / (EXT + 'ext2_meta.parquet')).take(row_indices).to_pylist()
    membership = pq.read_table(ROOT / (INCREMENT_ROWS + 'spectrum_membership.parquet')).take(row_indices).to_pylist()
    offsets = np.load(ROOT / (EXT + 'ext2_offsets.npy'), mmap_mode='r', allow_pickle=False)
    mzs = np.load(ROOT / (EXT + 'ext2_mz_flat.npy'), mmap_mode='r', allow_pickle=False)
    intensities = np.load(ROOT / (EXT + 'ext2_in_flat.npy'), mmap_mode='r', allow_pickle=False)
    require(offsets[0] == 0 and offsets[-1] == len(mzs) == len(intensities), 'Ragged peak arrays do not agree')
    neutral_mass = runpy.run_path(str(ROOT / CHEM))['neutral_mass']
    measured_masses = neutral_mass([row['precursor_mz'] for row in meta], [row['adduct'] for row in meta])
    validated, rows = [], []
    for origin, record, previous, mass in zip(audit, meta, membership, measured_masses, strict=True):
        index = origin['row_index']
        require(index == previous['row_index'] and record['normalized_smiles'] == origin['smiles']
                and record['inchikey14'] == origin['publisher_key'] and record['source'] == origin['source']
                and record['adduct'] == origin['adduct'], 'Extlib2 row binding failed')
        start, stop = map(int, offsets[index:index + 2])
        require(stop - start == record['n_peaks'], 'Extlib2 peak count differs from publisher metadata')
        precursor = record['precursor_mz']
        polarity = record['ionization_mode']
        adduct = record['adduct']
        row = dict(origin, precursor_mz=precursor, instrument=record['instrument'], polarity=polarity,
                   strict_train=previous['strict_in_train'], quantized_train=previous['quantized_in_train'],
                   strict_historical_ab=previous['strict_in_AB'], quantized_historical_ab=previous['quantized_in_AB'],
                   source_spectrum_accession='', reason='')
        rows.append(row)
        exact_mass = structure_mass(origin['smiles'])
        peaks = normalize_peaks(mzs[start:stop], intensities[start:stop], precursor)
        if adduct not in QUERY_ADDUCTS or polarity != {'+': 'positive', '-': 'negative'}.get(adduct[-1:]):
            row['reason'] = 'unsupported_adduct_or_polarity'
        elif not np.isfinite(mass) or mass <= 0 or exact_mass is None or abs(mass - exact_mass) > 0.002 + 1e-5 * exact_mass:
            row['reason'] = 'invalid_or_inconsistent_precursor'
        elif peaks is None or len(peaks[0]) < 3:
            row['reason'] = 'fewer_than_three_positive_finite_peaks'
        else:
            mz, intensity = peaks
            strict, quantized = signatures(mz, intensity, precursor, polarity)
            row['spectrum_sha256'] = spectrum_digest(mz, intensity, adduct, precursor, polarity)
            validated.append((row, mz, intensity, strict, quantized))
    return rows, validated


def check_production_gnps(validated):
    meta = pq.read_table(ROOT / (GNPS + 'ext_meta.parquet'), columns=[
        'normalized_smiles', 'precursor_mz', 'ionization_mode', 'source_id'])
    gnps_precursor = meta['precursor_mz'].to_numpy()
    gnps_smiles = meta['normalized_smiles'].to_pylist()
    target_keys = {row['official_identity'] for row, *_ in validated}
    target_compositions = {heavy_atom_composition(row['smiles']) for row, *_ in validated}
    matching_smiles = {
        smiles for smiles in set(gnps_smiles) if isinstance(smiles, str)
        and heavy_atom_composition(smiles) in target_compositions
    }
    matching_keys = {identity(smiles) for smiles in matching_smiles} & target_keys

    strict_targets = {strict for _, _, _, strict, _ in validated}
    quant_targets = {quantized for _, _, _, _, quantized in validated}
    precursors = np.sort([row['precursor_mz'] for row, *_ in validated])
    offsets = np.searchsorted(precursors, gnps_precursor - 0.001001)
    scan = np.flatnonzero((offsets < len(precursors))
                          & (precursors[np.minimum(offsets, len(precursors) - 1)] <= gnps_precursor + 0.001001))
    mzs = np.load(ROOT / (GNPS + 'ext_mz.npy'), mmap_mode='r', allow_pickle=False)
    square_root_intensities = np.load(ROOT / (GNPS + 'ext_in.npy'), mmap_mode='r', allow_pickle=False)
    gnps_modes = meta['ionization_mode'].to_pylist()
    source_ids = meta['source_id'].to_pylist()
    require(len(mzs) == len(square_root_intensities) == len(meta) == 198581, 'Unexpected production GNPS arrays')
    strict_matches, quant_matches = set(), set()
    for index in scan:
        strict, quantized = signatures(mzs[index], square_root_intensities[index].astype(np.float64) ** 2,
                                       float(gnps_precursor[index]), mode(gnps_modes[index]))
        if strict in strict_targets:
            strict_matches.add(strict)
        if quantized in quant_targets:
            quant_matches.add(quantized)
    return matching_keys, strict_matches, quant_matches, dict(
        metadata_rows=len(meta), distinct_smiles=len(set(gnps_smiles)),
        composition_matched_smiles=len(matching_smiles), matching_identities=len(matching_keys),
        precursor_compatible_peak_rows_checked=len(scan), source_accessions_present=sum(bool(value) for value in source_ids),
        strict_matching_signatures=len(strict_matches), quantized_matching_signatures=len(quant_matches))


def accepted_queries(validated, gnps_keys, gnps_strict, gnps_quant):
    info = {}
    queries = []
    already_seen = set()
    for row, mz, intensity, strict, quantized in sorted(validated, key=lambda item: item[0]['row_index']):
        key = row['official_identity']
        row['official_in_505_gnps'] = key in gnps_keys
        row['strict_505_gnps'] = strict in gnps_strict
        row['quantized_505_gnps'] = quantized in gnps_quant
        if row['official_in_505_gnps']:
            row['reason'] = 'official_identity_in_production_gnps_A'
        elif any(row[field] for field in ('strict_train', 'quantized_train', 'strict_historical_ab',
                                          'quantized_historical_ab', 'strict_505_gnps', 'quantized_505_gnps')):
            row['reason'] = 'strict_or_quantized_reference_overlap'
        elif quantized in already_seen:
            row['reason'] = 'within_cohort_quantized_duplicate'
        else:
            already_seen.add(quantized)
            row['reason'] = 'kept'
            mid = 'extlib2_' + hashlib.sha256(f'{SEED}|{key}'.encode()).hexdigest()[:24]
            row['molecule_id'] = mid
            info.setdefault(mid, dict(molecule_id=mid, smiles=row['smiles'], official_identity=key,
                                      panel='extlib2_official_train_ab_disjoint', query_source=row['source']))
            queries.append(dict(molecule_id=mid, spectrum_id=f'extlib2_v1_row_{row["row_index"]:06d}',
                                ms2_mzs=mz.tolist(), ms2_normalized_intensities=intensity.tolist(),
                                base_peak_intensity=None, adduct=row['adduct'], ionization_mode=row['polarity'],
                                instrument_type=row['instrument'], precursor_mz=row['precursor_mz'],
                                collision_energy_orig=None, collision_energy_ev=None, collision_energy_orig_units=None))
    return sorted(queries, key=lambda row: (row['molecule_id'], row['spectrum_id'])), sorted(info.values(), key=lambda row: row['molecule_id'])


def write_csv(name, rows):
    fields = list(dict.fromkeys(field for row in rows for field in row))
    with (OUT / name).open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def write_cohort():
    audit_file = OUT / 'audit.json'
    audit = json.loads(audit_file.read_text(encoding='utf-8'))
    audit_sha = sha(audit_file)
    current_script_sha = sha(Path(__file__))
    require(audit_sha == FIRST_GENERATION_AUDIT_SHA or audit['script_sha256'] == current_script_sha,
            'Missing a known cohort production receipt')
    require(audit['status'] == 'ready_official_train_and_505_AB_disjoint_within_audited_scope'
            and audit['locked_role']['files_or_keys_opened'] is False and audit['input_sha256'] == PINS,
            'Cohort audit scope or pins changed')
    for name in ('test.parquet', 'sample_submission.csv', 'truth.csv', 'source_row_audit.csv'):
        require(sha(OUT / name) == audit['output_sha256'][name], f'Cohort artifact changed: {name}')
    with (OUT / 'sample_submission.csv').open(encoding='utf-8', newline='') as source:
        active_ids = [row['molecule_id'] for row in csv.DictReader(source)]
    with (OUT / 'truth.csv').open(encoding='utf-8', newline='') as source:
        truth_ids = [row['molecule_id'] for row in csv.DictReader(source)]
    queries = pq.read_table(OUT / 'test.parquet')
    require(len(active_ids) == len(set(active_ids)) == audit['holdout']['molecules']
            and active_ids == truth_ids and set(active_ids) == set(queries['molecule_id'].to_pylist())
            and queries.num_rows == audit['holdout']['spectra'] and queries.schema.equals(QUERY_SCHEMA),
            'Cohort input, sample and truth coverage differs')
    cohort = dict(scope='extlib2_official_train_ab_disjoint', active_ids=active_ids,
                  truth_sha256=audit['output_sha256']['truth.csv'], audit_sha256=audit_sha,
                  official_train_and_reference_disjoint=True, all_model_exposure_excluded=False,
                  locked_opened=False, producer_script_sha256=audit['script_sha256'], sealer_script_sha256=current_script_sha)
    (OUT / 'cohort.json').write_text(json.dumps(cohort, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def main():
    bounded, spectra, split = verify_provenance()
    rows, validated = extlib2_spectra(bounded)
    gnps_keys, gnps_strict, gnps_quant, gnps_audit = check_production_gnps(validated)
    queries, truth = accepted_queries(validated, gnps_keys, gnps_strict, gnps_quant)
    require(bool(queries) and bool(truth), 'Holdout is empty after admissibility checks')
    OUT.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(queries, schema=QUERY_SCHEMA), OUT / 'test.parquet', compression='zstd')
    write_csv('truth.csv', truth)
    write_csv('sample_submission.csv', [dict(molecule_id=row['molecule_id'], smiles='C') for row in truth])
    write_csv('source_row_audit.csv', rows)
    audit = dict(
        status='ready_official_train_and_505_AB_disjoint_within_audited_scope', base_submission=58783014,
        seed=SEED, rdkit=assert_official_rdkit(), numpy=np.__version__, pyarrow=pa.__version__,
        input_sha256=PINS, script_sha256=sha(Path(__file__)), official_train_sha256_from_byte_receipt=TRAIN_SHA,
        locked_role=dict(locked_identities=250, files_or_keys_opened=False, frozen_split_sha256_from_manifest=split,
                         proof='Original validation/datasets.py freeze_splits defines the locked role as official metric '
                               'identities selected solely from official train. The pinned bounded extlib2 audit verified '
                               'absence from the matching complete train catalogue. Only role metadata and checksums were read.'),
        candidate_stage=dict(source_extlib2_rows=1365, source_extlib2_identities=115,
                             chemically_valid_rows=len(validated), production_gnps_audit=gnps_audit,
                             exclusions_by_reason=dict(Counter(row['reason'] for row in rows))),
        holdout=dict(molecules=len(truth), spectra=len(queries),
                     molecules_by_source=dict(Counter(row['query_source'] for row in truth)),
                     spectra_by_adduct=dict(Counter(row['adduct'] for row in queries)),
                     spectra_by_instrument=dict(Counter(row['instrument_type'] for row in queries))),
        acquisition_duplicate_signatures=spectra['signature_definition'],
        validity=dict(precursor_mass_agreement='absolute error <= 0.002 Da + 10 ppm of structure exact mass',
                      minimum_positive_finite_peaks=3, allowed_adducts=list(QUERY_ADDUCTS), per_identity_spectra_cap=None),
        limitations=[
            'Original source accession IDs, collision energies and absolute intensities are unavailable in the extlib2 release. '
            'Synthetic spectrum IDs bind to exact publisher row numbers only.',
            'An archived full official-train strict / quantized peak audit and a pinned local production GNPS audit are available. '
            'These signatures do not exclude all differently processed or reacquired near duplicates.',
            'Canonical query identities are absent from official train, historical AB and the replacement production GNPS-A; '
            'training-positive, training-negative, monitoring and pretraining manifests for every ranker component are unavailable.',
            'This is heavily MassBank / QFT sourced. The cohort has a different instrument and collision-energy distribution '
            'from the competition and does not establish fully model-independent generalization.',
        ],
    )
    audit['output_sha256'] = {name: sha(OUT / name) for name in (
        'test.parquet', 'sample_submission.csv', 'truth.csv', 'source_row_audit.csv')}
    (OUT / 'audit.json').write_text(json.dumps(audit, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    write_cohort()
    print(json.dumps(dict(status=audit['status'], candidate_stage=audit['candidate_stage'], holdout=audit['holdout'])))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seal-existing', action='store_true', help='Verify prepared files and write only cohort.json')
    if parser.parse_args().seal_existing:
        write_cohort()
    else:
        main()
