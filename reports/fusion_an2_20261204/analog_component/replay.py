"""Bounded label-free replay of the public AS355 Analog component on ExtLib2 spectra."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow.dataset as ds
import pyarrow.parquet as pq
from rdkit import rdBase


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HOLDOUT = ROOT / 'reports/formula_group_reranking_20261125/holdout'
TRAIN = ROOT / 'enveda-CASMI26-molecule-id-mass-spectra/train.parquet'
AS355 = ROOT / ('reports/public_high_repro_20261203/sources/'
               'kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2/source.ipynb')
ANALOG = ROOT / 'reports/public_high_submit_20261203/v66ag_provenance'
ASSETS = ROOT / 'assets/kaggle/dmitriigluzdov'
STACK = ASSETS / 'casmi26-attributed-v4g-reproduction-assets/v9'
FP = STACK / 'casmi26-v3-models'
FOLD0 = ASSETS / 'casmi26-fold-safe-fpnet/v5/fpnet_fold0.pt'
BITS = STACK / 'casmi26-v2-pool/fp_bits.npy'
SKIP = ('enveda-180', 'enveda-np-examples')
COLS = ['ingest_lib', 'inchikey14', 'normalized_smiles', 'adduct', 'precursor_mz',
        'ms2_mzs', 'ms2_normalized_intensities']


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, payload):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(payload, stream, indent=2, sort_keys=False, allow_nan=False)


def load_bindings(out, limit):
    if rdBase.rdkitVersion != '2026.03.3':
        raise RuntimeError('Use the official metric RDKit 2026.03.3')
    cohort = json.loads((HOLDOUT / 'cohort.json').read_text(encoding='utf-8'))
    query_input = HOLDOUT / 'test.parquet'
    test = pd.read_parquet(query_input)
    expected = cohort['active_ids']
    if len(expected) != 115 or list(dict.fromkeys(test.molecule_id)) != expected:
        raise ValueError('Prepared nonlocked 115-query manifest does not match spectra')
    if set(test.columns) & {'smiles', 'normalized_smiles', 'inchikey14'}:
        raise ValueError('Query spectra contain answer columns')
    mids = expected[:limit]
    query = test.loc[test.molecule_id.isin(mids)].copy()
    query.to_parquet(out / 'test.parquet', index=False)

    staged = out / 'analog_src'
    staged.mkdir()
    receipt = json.loads((ANALOG / 'receipt.json').read_text(encoding='utf-8'))
    inputs = [AS355, query_input, HOLDOUT / 'cohort.json', TRAIN, FOLD0, BITS,
              FP / 'fpnet_0.pt', FP / 'fpnet_1.pt']
    for key, row in receipt['artifacts'].items():
        path = ANALOG / Path(key).name
        if sha(path) != row['sha256']:
            raise ValueError('Public artifact changed: ' + path.name)
        shutil.copyfile(path, staged / path.name)
        inputs.append(path)
    inputs.extend(FP.glob('code/casmi/*.py'))
    write(out / 'inputs.json', dict(
        sha256={str(p.relative_to(ROOT)): sha(p) for p in inputs},
        query_ids=mids, query_count=len(mids), query_rows=len(query),
        query_tape_sha256=sha(out / 'test.parquet'),
        public_source_cell=32, cpu_threads=4, python_hash_seed=os.environ.get('PYTHONHASHSEED'),
        rdkit=rdBase.rdkitVersion, numpy=np.__version__, pandas=pd.__version__,
        lightgbm=lgb.__version__, reference_omitted_roles=list(SKIP),
        labels_read=False, locked_panel_read=False, new_training=False,
    ))
    return query, mids, staged


def author_scan_windows(ac, query):
    qspecs = defaultdict(list)
    for row in query.sort_values('base_peak_intensity', ascending=False).itertuples(index=False):
        mz, it = ac.top_peaks(row.ms2_mzs, row.ms2_normalized_intensities, row.precursor_mz)
        if len(mz) >= 3:
            qspecs[row.molecule_id].append((row.adduct, float(row.precursor_mz), mz, it))
    wanted = defaultdict(list)
    deltas = np.unique([0., *ac.DELTAS])
    for q in qspecs.values():
        for adduct, precursor, _, _ in q[:ac.MAX_QUERY_SPECTRA]:
            if adduct in ac.ADDUCT_MASS:
                lo = precursor - deltas - ac.PREC_TOL
                hi = precursor - deltas + ac.PREC_TOL
                wanted[adduct].extend(zip(lo, hi))
    windows = {}
    for adduct, values in wanted.items():
        merged = []
        for lo, hi in sorted(values):
            if merged and lo <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        windows[adduct] = np.asarray(merged)
    return qspecs, windows


def prepare_reference(out, windows):
    if not windows:
        raise ValueError('No reference windows eligible under original adduct/peak handling')
    excluded = ds.field('ingest_lib').isin(SKIP)
    eligible = ~excluded & ds.field('adduct').isin(sorted(windows))
    scanner = ds.dataset(TRAIN, format='parquet').scanner(columns=COLS, filter=eligible,
                                                          batch_size=16384, use_threads=False)
    counters = Counter()
    destination = out / 'reference_windows.parquet'
    with pq.ParquetWriter(destination, scanner.projected_schema) as writer:
        for batch in scanner.to_batches():
            if not batch.num_rows:
                continue
            adduct = batch.column('adduct').to_numpy(zero_copy_only=False)
            precursor = batch.column('precursor_mz').to_numpy(zero_copy_only=False)
            keep = np.zeros(len(adduct), dtype=bool)
            for a, intervals in windows.items():
                ix = np.flatnonzero(adduct == a)
                masses = precursor[ix]
                pos = np.searchsorted(intervals[:, 0], masses, side='right') - 1
                keep[ix] = (pos >= 0) & (masses <= intervals[np.maximum(0, pos), 1])
            subset = batch.filter(keep)
            counters.update(subset.column('ingest_lib').to_pylist())
            if subset.num_rows:
                writer.write_batch(subset)
    if not counters or set(counters) & set(SKIP):
        raise ValueError('Reference windows empty or contain an excluded role')
    write(out / 'reference_selection.json', dict(
        rows_by_source=counters, merged_windows_per_adduct={a: len(w) for a, w in windows.items()},
        reference_windows_sha256=sha(destination),
        scope='All Analog-search precursor windows of this subset, excluding two train roles.',
        limits='Within-window SMILES representatives and equal-precursor tie order may differ from a full library build.',
    ))
    print('Reference windows', sum(counters.values()), 'spectra', flush=True)
    return destination


def main(out, limit):
    start = time.monotonic()
    out.mkdir(parents=True, exist_ok=False)
    query, mids, staged = load_bindings(out, limit)
    sys.path.insert(0, str(staged))
    import analog_core as ac

    child = [sys.executable, '-B', '-X', 'utf8', str(staged / 'analog_fpnet.py'), str(out / 'test.parquet'),
             str(out / 'analog_logits.npz'), str(FP / 'code'), str(FOLD0), str(FP / 'fpnet_0.pt'), str(FP / 'fpnet_1.pt')]
    env = dict(os.environ, OMP_NUM_THREADS='4', MKL_NUM_THREADS='4', OPENBLAS_NUM_THREADS='4',
               TEMP=str(out), TMP=str(out), NUMBA_CACHE_DIR=str(out / 'numba_cache'))
    with (out / 'fpnet.log').open('xb') as log:
        with subprocess.Popen(child, env=env, stdout=log, stderr=subprocess.STDOUT) as gpu:
            qspecs, windows = author_scan_windows(ac, query)
            reference = prepare_reference(out, windows)
            lib = ac.library_from_parquet(str(reference), skip_libs=SKIP)
            if gpu.wait(timeout=120):
                raise RuntimeError('Frozen Analog FPNet subprocess failed')
    with np.load(out / 'analog_logits.npz', allow_pickle=False) as z:
        logits = {k: (a.astype(np.float32), b.astype(np.float32)) for k, a, b in zip(z['keys'], z['ab'], z['f0'])}
    if set(logits) != set(mids):
        raise RuntimeError('FPNet score coverage differs from the entire canary')

    bits = np.load(BITS, allow_pickle=False)
    model = lgb.Booster(model_file=str(staged / 'analog_ranker3.txt'))
    feats = model.feature_name()
    audits, out_rows, all_dumps, cache = [], [], {}, {}
    for mid in mids:
        q = qspecs.get(mid, [])
        dm, _ = ac.direct_match(lib, q)
        nb = ac.neighbours(lib, q)
        cands = ac.generate_candidates(lib, nb) if nb else None
        if cands is None or cands.empty:
            audits.append(dict(molecule_id=mid, direct=float(dm), n_nb=len(nb), n_cands=0, dump_count=0, eligible=False))
            print(mid, 'no Analog candidate', flush=True)
            continue
        f = ac.features(cands, q, frag_cache=cache)
        f = ac.add_fp_features(f, *logits[mid], bits)
        f['pred'] = model.predict(f[feats], num_threads=4)
        f = f.sort_values('pred', ascending=False)
        if not np.isfinite(f.pred).all():
            raise ValueError('Analog prediction is nonfinite')
        top = f.drop_duplicates('ik14').head(200)
        all_dumps[mid] = dict(direct=float(dm), cands={k: float(p) for k, p in zip(top.ik14, top.pred)})
        for i, row in enumerate(top.itertuples(index=False), 1):
            out_rows.append(dict(molecule_id=mid, raw_rank=i, ik14=row.ik14, smiles=row.smiles,
                                 pred=float(row.pred), direct=float(dm)))
        audits.append(dict(molecule_id=mid, direct=float(dm), n_nb=len(nb), n_cands=len(f), dump_count=len(top),
                           top_pred=float(f.pred.iloc[0]), eligible=bool(dm < .80 and f.pred.iloc[0] >= -.5)))
        print(mid, len(f), float(f.pred.iloc[0]), flush=True)
        if len(cache) > 20000:
            cache.clear()
    write(out / 'analog_cands.json', all_dumps)
    pd.DataFrame(audits).to_csv(out / 'analog_audit.csv', index=False)
    pd.DataFrame(out_rows, columns=['molecule_id', 'raw_rank', 'ik14', 'smiles', 'pred', 'direct']).to_csv(
        out / 'analog_scored_smiles.csv', index=False)
    eligible_count = sum(row['eligible'] for row in audits)
    write(out / 'receipt.json', dict(
        status='component_complete', scope='Real Analog inference, not full 0.521 and not an AN2 paired gain estimate.',
        queries=len(mids), spectra=len(query), fpnet_complete=len(logits), available_dumps=len(all_dumps),
        candidates_scored=sum(row['n_cands'] for row in audits), dumped_candidate_rows=len(out_rows),
        eligible_before_top_half=eligible_count, top_half_cap=round(.5 * eligible_count),
        labels_read=False, locked_panel_read=False, new_training=False, captured_seconds=round(time.monotonic()-start, 3),
        input_sha256=sha(out / 'inputs.json'), runner_sha256=sha(Path(__file__)),
        outputs={n: sha(out / n) for n in ('analog_logits.npz', 'analog_cands.json', 'analog_audit.csv',
                                          'reference_selection.json', 'analog_scored_smiles.csv')},
    ))
    print('Complete', len(all_dumps), '/', len(mids), 'queries with a scored candidate dump, eligible', eligible_count, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--limit', type=int, default=12)
    args = parser.parse_args()
    target = args.output.resolve()
    permitted = ROOT / 'runs/fusion_an2_20261204/analog'
    if not target.is_relative_to(permitted) or not 1 <= args.limit <= 115:
        parser.error('Use a new run path below runs/fusion_an2_20261204/analog and limit 1–115')
    main(target, args.limit)
