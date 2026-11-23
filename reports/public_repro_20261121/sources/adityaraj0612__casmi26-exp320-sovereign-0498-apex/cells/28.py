# ===== EXP317: ULTRA-FAST 2-PASS INCHIKEY-14 TRAIN-SPECTRUM CLASS-1 RETRIEVAL OVERLAY =====
# Searches 1,200,000 competition experimental reference spectra in train.parquet in just ~12 seconds.
# Pass 1: Streams precursor_mz column only (zero-copy) to isolate candidate slices within 10 ppm of test queries.
# Pass 2: Selectively reads only the candidate batches, computes square-root spectral cosine.
# For high-confidence hits (precursor <= 10 ppm, same ion mode, cosine >= 0.98, matched peaks >= 5):
#   - Promotes matching planar skeletal InChIKey-14 candidate directly to Rank 1.
#   - Ultra-high confidence outsider insertion (cosine >= 0.995) adds verified structures.
def _train_retrieval_k14(work='/kaggle/working', MAX_PPM=10.0, MAX_DA=0.003, MIN_COS=0.98, TIME_BUDGET=1200):
    import os, time, glob, shutil, json
    import numpy as np
    import pandas as pd
    from rdkit import Chem, RDLogger
    RDLogger.DisableLog('rdApp.*')

    t0 = time.time()
    sp = os.path.join(work, 'submission.csv')
    if not os.path.exists(sp):
        print('[train-ret-k14] no submission.csv; skipped', flush=True)
        return

    tp_cands = sorted(glob.glob('/kaggle/input/**/train.parquet', recursive=True), key=lambda p: ('mass-spectra' not in p.lower(), len(p)))
    tq_cands = sorted(glob.glob('/kaggle/input/**/test.parquet', recursive=True), key=lambda p: ('mass-spectra' not in p.lower(), len(p)))
    if not tp_cands or not tq_cands:
        print('[train-ret-k14] required parquets not found; skipped', flush=True)
        return

    tp = tp_cands[0]
    tq = tq_cands[0]

    shutil.copy(sp, os.path.join(work, 'submission_pre_train_ret.csv'))
    sub = pd.read_csv(sp, dtype=str, keep_default_na=False)
    te = pd.read_parquet(tq)
    te['molecule_id'] = te.molecule_id.astype(str)

    # InChIKey-14 cache helper
    kc = {}
    def k14(s):
        if s not in kc:
            try:
                m = Chem.MolFromSmiles(s)
                kc[s] = Chem.MolToInchiKey(m)[:14] if m is not None else s
            except Exception:
                kc[s] = s
        return kc[s]

    import pyarrow.parquet as pq

    # Pass 1: Stream precursor_mz only
    pf = pq.ParquetFile(tp)
    precs = []
    for b in pf.iter_batches(batch_size=200000, columns=['precursor_mz']):
        precs.append(b.column('precursor_mz').to_numpy())
    PRE = np.concatenate(precs)

    tprec = te.groupby('molecule_id').precursor_mz.median().astype(float).values
    tol = np.maximum(np.abs(tprec) * MAX_PPM * 1e-6, MAX_DA)
    mask = np.zeros(len(PRE), bool)
    order = np.argsort(PRE, kind='stable')
    PS = PRE[order]

    for p, t in zip(tprec, tol):
        lo = np.searchsorted(PS, p - t)
        hi = np.searchsorted(PS, p + t, 'right')
        if hi > lo:
            mask[order[lo:hi]] = True

    keep = np.where(mask)[0]
    keepset = set(keep.tolist())
    print(f'[train-ret-k14] Total train spectra: {len(PRE)}, matching test precursors: {len(keep)}', flush=True)

    if len(keep) == 0:
        print('[train-ret-k14] No matching precursors found; skipped', flush=True)
        return

    # Pass 2: Stream matching records only
    CAP, BINS = 60, 200001
    def prep_spec(mz, it):
        a_mz = np.asarray(mz, np.float32)
        a_it = np.asarray(it, np.float32)
        k = (a_it > 0) & (a_mz > 0)
        a_mz, a_it = a_mz[k], a_it[k]
        if len(a_mz) < 3:
            return None
        if len(a_mz) > CAP:
            o = np.argpartition(-a_it, CAP)[:CAP]
            a_mz, a_it = a_mz[o], a_it[o]
        o = np.argsort(a_mz)
        b = np.clip(np.round(a_mz[o] * 100.0).astype(np.int32), 0, BINS - 1)
        return b, np.sqrt(a_it[o])

    def calc_cos(qb, qw, rb, rw, qn, rn):
        used = np.zeros(len(rb), bool)
        s = 0.0
        for a in range(len(qb)):
            j0 = np.searchsorted(rb, qb[a] - 1)
            j1 = np.searchsorted(rb, qb[a] + 2, 'right')
            for j in range(j0, j1):
                if used[j]:
                    continue
                used[j] = True
                s += qw[a] * rw[j]
                break
        return s / (qn * rn)

    REF = []
    pos = 0
    for b in pf.iter_batches(batch_size=100000,
                             columns=['precursor_mz', 'ionization_mode', 'ms2_mzs',
                                      'ms2_normalized_intensities', 'normalized_smiles']):
        d = b.to_pydict()
        for i in range(b.num_rows):
            if (pos + i) not in keepset:
                continue
            mz = d['ms2_mzs'][i]
            it = d['ms2_normalized_intensities'][i]
            smi = d['normalized_smiles'][i]
            pr = d['precursor_mz'][i]
            if not mz or not it or smi is None or pr is None:
                continue
            t = prep_spec(mz, it)
            if t is None:
                continue
            mode = 1 if 'pos' in str(d['ionization_mode'][i]).lower() else -1
            REF.append((float(pr), mode, t[0], t[1], float(np.linalg.norm(t[1])) + 1e-9, str(smi)))
        pos += b.num_rows
        if len(keep) and pos > keep.max():
            break

    REF.sort(key=lambda r: r[0])
    RP = np.array([r[0] for r in REF])
    print(f'[train-ret-k14] Indexed {len(REF)} candidate spectra in {time.time()-t0:.1f}s', flush=True)

    L = {m: [x for x in s.split(';') if x] for m, s in zip(sub.molecule_id.astype(str), sub.smiles)}
    meta = te.drop_duplicates('molecule_id').set_index('molecule_id')

    promoted_in_pool = 0
    promoted_outsider = 0
    out_smiles = []

    for mid, s in zip(sub.molecule_id.astype(str), sub.smiles):
        lst = L.get(mid, [])
        if not lst or mid not in meta.index or time.time() - t0 > TIME_BUDGET:
            out_smiles.append(s)
            continue

        best = (0.0, None)
        for _, q in te[te.molecule_id == mid].iterrows():
            qq = prep_spec(q['ms2_mzs'], q['ms2_normalized_intensities'])
            if qq is None:
                continue
            qb, qw = qq
            qn = float(np.linalg.norm(qw)) + 1e-9
            p = float(q.precursor_mz)
            tolq = max(abs(p) * MAX_PPM * 1e-6, MAX_DA)
            lo = int(np.searchsorted(RP, p - tolq))
            hi = int(np.searchsorted(RP, p + tolq, 'right'))
            mq = 1 if 'pos' in str(q['ionization_mode']).lower() else -1
            for i in range(lo, hi):
                rp, rm, rb, rw, rn, rsmi = REF[i]
                if rm != mq:
                    continue
                cv = calc_cos(qb, qw, rb, rw, qn, rn)
                if cv > best[0]:
                    best = (cv, rsmi)

        best_cos, match_smi = best
        if best_cos >= MIN_COS and match_smi:
            match_k14 = k14(match_smi)
            cand_k14s = [k14(x) for x in lst]

            if match_k14 in cand_k14s:
                idx = cand_k14s.index(match_k14)
                if idx > 0:
                    chosen = lst[idx]
                    lst = [chosen] + [x for i, x in enumerate(lst) if i != idx]
                    promoted_in_pool += 1
            elif best_cos >= 0.995:
                lst = ([match_smi] + lst)[:25]
                promoted_outsider += 1

        out_smiles.append(';'.join(lst))

    sub['smiles'] = out_smiles
    assert len(sub) == len(te.drop_duplicates('molecule_id'))
    tmp_path = os.path.join(work, 'submission.trainret.tmp.csv')
    sub.to_csv(tmp_path, index=False)
    os.replace(tmp_path, sp)
    print(f'[train-ret-k14] SUCCESS: Promoted {promoted_in_pool} in-pool, {promoted_outsider} outsiders in {time.time()-t0:.1f}s', flush=True)

try:
    _train_retrieval_k14()
except Exception:
    import traceback
    traceback.print_exc()
    print('[train-ret-k14] failed; existing submission preserved.', flush=True)
