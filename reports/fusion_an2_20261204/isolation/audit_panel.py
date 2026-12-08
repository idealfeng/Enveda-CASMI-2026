"""Audit ExtLib2 exposure against the frozen AS355 paths without fitting or inference."""

from __future__ import annotations

import argparse
import ast
import base64
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import lzma
from pathlib import Path
import sys

import numpy as np
import pyarrow.parquet as pq
import rdkit  # Bind the current interpreter's wheel before importing the historical Linux audit.


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_extlib2_increment_20261114 import mode, normalize_peaks, signatures
from validation.metric import assert_official_rdkit, heavy_atom_composition, identity


PANEL = ROOT / 'reports/formula_group_reranking_20261125/holdout'
PREVIOUS = ROOT / 'reports/extlib2_increment_20261114'
SOURCE = ROOT / 'reports/public_high_repro_20261203/sources/kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2/source.ipynb'
CHAMPION = ROOT / 'submission/public_high_submit_20261203/as355_v2'
TRAIN = ROOT / 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'
SOURCE_A = ROOT / 'assets/kaggle/taeyangg4/casmi26-extlib-gnps-full/v1'
SOURCE_B = ROOT / 'assets/kaggle/samartalwar/casmi-2026-spectral-library-massbankharmonized/v1/spectra.parquet'
NP_TABLE = ROOT / 'assets/kaggle/dmitriigluzdov/casmi26-natural-product-knowledge-table/v10/natural_products.parquet'
PRECURSOR_TOL_DA = 0.020
FRAGMENT_TOL_DA = 0.010
MIN_MATCHED_PEAKS = 8
MIN_L2_COSINE = 0.98
MIN_MATCHED_INTENSITY_FRACTION = 0.90


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def cells(recipe):
    if digest(SOURCE) != recipe['upstream_source_sha256']:
        raise ValueError('AS355 source changed')
    src = [''.join(c.get('source', [])) for c in read(SOURCE)['cells']]
    for i, body in enumerate(src):
        if body.startswith('# Upstream V66AG'):
            call = next(n for n in ast.walk(ast.parse(body)) if isinstance(n, ast.Call)
                        and isinstance(n.func, ast.Attribute) and n.func.attr == 'b85decode')
            src[i] = lzma.decompress(base64.b85decode(ast.literal_eval(call.args[0]))).decode()
    pins = {1: ['ENABLE_EXTLIB2 = False'],
            17: ['EXTLIB_NIST_CLEAN', 'is_casmi_subset', 'prec = nm + (1.007276 * mode)'],
            20: ["pc.equal(tbl['ingest_lib'], 'enveda-180')", '.fit('],
            22: ['natural_products.parquet', 'enveda-np-examples', '.fit('],
            23: ['natural_products.parquet', 'enveda-np-examples', '.fit('],
            32: ["ac.library_from_parquet(str(COMP / 'train.parquet'))"],
            33: ["_ps['train'] = os.path.join(comp, 'train.parquet')"]}
    if not all(part in src[i] for i, parts in pins.items() for part in parts):
        raise ValueError('Audited input roles differ from AS355')
    return src


def key_matches(smiles, wanted, compositions):
    checked = {s for s in set(smiles) if isinstance(s, str) and s
               and heavy_atom_composition(s) in compositions}
    hits = {s: key for s in checked if (key := identity(s)) in wanted}
    return checked, hits


def near_similarity(q, ref):
    """Monotone one-to-one peak matches; evaluate square-root intensity cosine."""
    qm, qi = q
    rm, ri = ref
    a = b = 0
    left, right = [], []
    while a < len(qm) and b < len(rm):
        d = qm[a] - rm[b]
        if d < -FRAGMENT_TOL_DA:
            a += 1
        elif d > FRAGMENT_TOL_DA:
            b += 1
        else:
            left.append(a)
            right.append(b)
            a += 1
            b += 1
    if len(left) < MIN_MATCHED_PEAKS:
        return False
    q_total, r_total = float(qi.sum()), float(ri.sum())
    if min(qi[left].sum() / q_total, ri[right].sum() / r_total) < MIN_MATCHED_INTENSITY_FRACTION:
        return False
    cosine = np.sqrt(qi[left] * ri[right]).sum() / np.sqrt(q_total * r_total)
    return bool(cosine >= MIN_L2_COSINE)


def reference_overlap(queries, columns, arrays, members, variants, key_hits):
    by_mode = {}
    for current in ('positive', 'negative'):
        valid = np.asarray([i for i in members if mode(columns['mode'][i]) == current
                            and np.isfinite(columns['precursor'][i])], dtype=np.int64)
        masses = np.asarray(columns['precursor'])[valid]
        order = np.argsort(masses, kind='stable')
        by_mode[current] = valid[order], masses[order]
    hit = {k: set() for k in ('strict', 'quantized', 'near')}
    pair_count = 0
    for q in queries:
        precursor, polarity = q['precursor_mz'], q['ionization_mode']
        indexes, masses = by_mode[polarity]
        lo = masses.searchsorted(precursor - PRECURSOR_TOL_DA, side='left')
        hi = masses.searchsorted(precursor + PRECURSOR_TOL_DA, side='right')
        spectra = q['ms2_mzs'], q['ms2_normalized_intensities']
        q_norm = normalize_peaks(*spectra, precursor)
        q_strict, q_quant = signatures(*spectra, precursor, polarity)
        for i in indexes[lo:hi]:
            mz, weights = arrays(i)
            if weights is None or mz is None:
                continue
            pair_count += 1
            for power in variants:
                inten = np.asarray(weights, dtype=np.float64)**power
                r_prec = columns['precursor'][i]
                r_strict, r_quant = signatures(mz, inten, r_prec, polarity)
                if q_strict is not None and q_strict == r_strict:
                    hit['strict'].add((q['molecule_id'], q['spectrum_id']))
                if q_quant is not None and q_quant == r_quant:
                    hit['quantized'].add((q['molecule_id'], q['spectrum_id']))
                r_norm = normalize_peaks(mz, inten, r_prec)
                if r_norm is not None and near_similarity(q_norm, r_norm):
                    hit['near'].add((q['molecule_id'], q['spectrum_id']))
    return dict(reference_rows_considered=len(members), reference_vs_query_pairs=pair_count,
                official_identity_overlap=len(set(key_hits.values())),
                spectrum_overlap={k: len(v) for k, v in hit.items()},
                flagged_molecule_count={k: len({mid for mid, _ in v}) for k, v in hit.items()},
                flagged_molecule_ids={k: sorted({mid for mid, _ in v}) for k, v in hit.items()})


def main(output):
    rdkit = assert_official_rdkit()
    old, recipe = read(PANEL / 'audit.json'), read(CHAMPION / 'recipe.json')
    cells(recipe)
    comparison = read(ROOT / 'reports/public_high_submit_20261203/official_final_readback.json')
    frozen = comparison['scored_branches']['as355_v2']
    if frozen['ref'] != 59325918 or digest(CHAMPION / 'notebook.ipynb') != frozen['notebook_sha256']:
        raise ValueError('Scope is the frozen AS355 V2 team champion')
    paths = {'source_A_meta': SOURCE_A / 'ext_meta.parquet', 'source_A_mz': SOURCE_A / 'ext_mz.npy',
             'source_A_intensity': SOURCE_A / 'ext_in.npy', 'source_B': SOURCE_B,
             'official_train': TRAIN, 'np_table': NP_TABLE,
             'old_structure_audit': PREVIOUS / 'bounded_official_identity_audit.json',
             'old_spectrum_audit': PREVIOUS / 'spectrum_overlap_complete.json',
             'cohort': PANEL / 'cohort.json', 'query_spectra': PANEL / 'test.parquet',
             'nonlocked_audit_records': PANEL / 'source_row_audit.csv', 'original_as355': SOURCE}
    hashes = {name: digest(path) for name, path in paths.items()}
    for name in ('source_A_meta', 'source_A_mz', 'source_A_intensity', 'source_B',
                 'old_structure_audit', 'old_spectrum_audit'):
        if hashes[name] != old['input_sha256'][paths[name].relative_to(ROOT).as_posix()]:
            raise ValueError(f'Previous audit does not bind {name}')
    if hashes['official_train'] != old['official_train_sha256_from_byte_receipt']:
        raise ValueError('Frozen official train differs from archived audit')
    if hashes['query_spectra'] != old['output_sha256']['test.parquet'] or hashes['nonlocked_audit_records'] != old['output_sha256']['source_row_audit.csv']:
        raise ValueError('Nonlocked cohort shape or labels changed')
    mounts = set(recipe['dataset_sources'])
    expected = {'taeyangg4/casmi26-extlib-gnps-full/1', 'samartalwar/casmi-2026-spectral-library-massbankharmonized/1',
                'dmitriigluzdov/casmi26-natural-product-knowledge-table/10'}
    if not expected.issubset(mounts) or any('casmi26-extlib2' in mount for mount in mounts):
        raise ValueError('AS355 deployed reference sources differ')

    import csv
    with (PANEL / 'source_row_audit.csv').open(encoding='utf-8', newline='') as handle:
        rows = list(csv.DictReader(handle))
    queries = pq.read_table(PANEL / 'test.parquet').to_pylist()
    cohort = read(PANEL / 'cohort.json')
    mids = {q['molecule_id'] for q in queries}
    if len(queries) != 1365 or len(mids) != 115 or mids != set(cohort['active_ids']):
        raise ValueError('Unexpected nonlocked query scope')
    check_fields = ('strict_train', 'quantized_train', 'official_in_train')
    if len(rows) != len(queries) or any(row['reason'] != 'kept' or any(row[k] != 'False' for k in check_fields) for row in rows):
        raise ValueError('Archived train no-overlap is missing')
    prior = read(paths['old_structure_audit'])
    if not prior['train_catalog_exact_match'] or prior['official_ids_present_in_train'] != 0:
        raise ValueError('Official train audit did not cover complete canonicalized target identities')
    targets = {row['official_identity'] for row in rows}
    compositions = {heavy_atom_composition(row['smiles']) for row in rows}
    if len(targets) != 115 or None in compositions:
        raise ValueError('Nonlocked audit identities invalid')

    a = pq.read_table(paths['source_A_meta']).to_pydict()
    kept_a = [i for i, tag in enumerate(a['source_library']) if 'nist' not in str(tag).lower()]
    am = np.load(paths['source_A_mz'], mmap_mode='r', allow_pickle=False)
    ai = np.load(paths['source_A_intensity'], mmap_mode='r', allow_pickle=False)
    a_checked, a_hit = key_matches((a['normalized_smiles'][i] for i in kept_a), targets, compositions)
    overlap_a = reference_overlap(queries, {'precursor': a['precursor_mz'], 'mode': a['ionization_mode']},
                                  lambda i: (am[i], ai[i]), kept_a, (1, 2), a_hit)
    overlap_a['composition_selected_unique_smiles'] = len(a_checked)
    overlap_a['nist_excluded_rows'] = len(a['source_library']) - len(kept_a)

    b = pq.read_table(SOURCE_B, columns=['smiles', 'exact_mass', 'ion_mode', 'mzs', 'intensities', 'is_casmi_subset'])
    b_smi, b_mode = b['smiles'].to_pylist(), b['ion_mode'].to_pylist()
    kept_b = [i for i, flag in enumerate(b['is_casmi_subset'].to_pylist()) if flag is False and b_smi[i] is not None]
    b_prec = np.asarray(b['exact_mass'].to_numpy(), dtype=np.float64) + np.asarray([1.007276 if mode(v)=='positive' else -1.007276 for v in b_mode])
    b_checked, b_hit = key_matches((b_smi[i] for i in kept_b), targets, compositions)
    overlap_b = reference_overlap(queries, {'precursor': b_prec, 'mode': b_mode},
                                  lambda i: (b['mzs'][i].as_py(), b['intensities'][i].as_py()), kept_b, (1,), b_hit)
    overlap_b['composition_selected_unique_smiles'] = len(b_checked)
    overlap_b['reference_precursor_rule'] = 'AS355 synthetic neutral exact_mass +/- 1.007276; sign from ion_mode'

    nat = pq.read_table(NP_TABLE, columns=['ik14', 'smiles', 'np_pathway']).to_pydict()
    np_checked, np_hit = key_matches(nat['smiles'], targets, compositions)
    paths_at_keys = defaultdict(set)
    for smiles, pathway in zip(nat['smiles'], nat['np_pathway']):
        if smiles in np_hit and pathway:
            paths_at_keys[np_hit[smiles]].add(pathway)

    receipt = dict(
        status='bounded_reference_and_fit_precursor_audit', checked_at_utc=datetime.now(timezone.utc).isoformat(),
        parent_ref=frozen['ref'], parent_notebook_sha256=frozen['notebook_sha256'], rdkit=rdkit,
        n_molecules=len(mids), n_spectra=len(queries), source_A_GNPS=overlap_a, source_B_MassBank=overlap_b,
        official_train=dict(structure_overlap=0, strict_signature_spectrum_overlap=0, quantized_signature_spectrum_overlap=0,
                            train_role_rows=prior['train_rows'], hash_recomputed=True,
                            sources_using_unchanged_train=['inner spectral library', 'N-1c D-L1', 'Analog reference subset', 'VT parent spectra']),
        natural_product_v10=dict(available_rows=len(nat['smiles']), composition_selected_unique_smiles=len(np_checked),
                                official_identity_pool_overlap=len(set(np_hit.values())),
                                identities_with_pathway_metadata=len(paths_at_keys),
                                used_by='NPX positive pool, NPF family/fit pool; table membership alone is not proof of fitting or exclusion'),
        exposure_boundary=['Official train and compiled reference filters are distinct from actual model training manifests.',
                           'No fitted training/holdout identity manifests observed for Analog ranker, VT learned prior, FPNet/external simulators across all training corpora.',
                           'Pretrained-model and tuning exposure remain unknown. Source C was not mounted and would overlap the held-out source.',
                           'Strict/quantized official-train results reused after a full file SHA256 check. Wider near-signature screen was run on active external A/B only.',
                           'ExtLib2 lacks original accession and acquisition linkage, so a null result does not establish acquisition independence.'],
        near_rule=dict(max_precursor_abs_da=PRECURSOR_TOL_DA, max_fragment_abs_da=FRAGMENT_TOL_DA,
                       min_matched_peaks=MIN_MATCHED_PEAKS, min_sqrt_intensity_cosine=MIN_L2_COSINE,
                       min_matched_intensity_fraction_per_spectrum=MIN_MATCHED_INTENSITY_FRACTION,
                       source_a_power_variants=[1,2], same_polarity=True),
        input_sha256={name: dict(path=path.relative_to(ROOT).as_posix(), sha256=hashes[name]) for name, path in paths.items()},
        audit_source_sha256=digest(Path(__file__)), locked_project_labels_opened=False,
        model_fit_performed=False, inference_performed=False, formal_p1_isolation_certified=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as file:
        json.dump(receipt, file, indent=2, allow_nan=False)
    print(json.dumps({k: receipt[k] for k in ('n_molecules', 'source_A_GNPS', 'source_B_MassBank', 'natural_product_v10')}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE / 'audit.json')
    main(parser.parse_args().output)
