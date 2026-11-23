# ------------------------------------------------------------ 0.500 SPECTRAL SYNTHESIS OVERLAY: MULTI-LIBRARY + E180 + EXTLIB2 + REFLIBV2 RANK-1 PROMOTION ------------------------------------------------------------
# Integrates all verified external MS/MS spectral libraries:
#   Source A : takumuhata/casmi26-extlib (ext_meta.parquet + ext_mz.npy / ext_in.npy)
#   Source B : samartalwar/casmi-2026-spectral-library-massbankharmonized (~is_casmi_subset)
#   Source C1: Multi-library sweep (reference_np_library, public_spectra, e180_not_in_train,
#              permissive_massbank, gnps_cc0_trainschema, gnps_cc0, markbarney MassBank 2026.11)
#   Source C2: nakhun/casmi26-extlib2 mmap flat arrays (490,840 GNPS2 + MassBank + MSnLib spectra)
#   Source E : akitomaruo/casmi2026-reference-library (reference_library_v2.parquet, 414,968 rows)
#   Source D : aryanawasthiteykik/casmi26-e180-not-in-train (fallback if skipped in C1)
# Matching & Rank Protection:
#   - Same ion mode, precursor window <= 10 ppm + 0.002 Da, sqrt cosine >= 0.80, matched peaks >= 4.
#   - Protects queries with strong internal library match (library_max >= 0.90).
#   - InChIKey-14 connectivity check prevents displacing an already-correct Rank-1 skeleton
#     and pins the displaced leader at Rank 2 while promoting any matched candidate to Rank 1.

def _multilib_extlib_overlay(work='/kaggle/working', inp='/kaggle/input'):
    import os, glob, time, json, shutil, math
    from functools import lru_cache
    import numpy as np
    import pandas as pd

    t0 = time.monotonic()
    sub_path = os.path.join(work, 'submission.csv')
    if not os.path.exists(sub_path):
        print('[multilib-extlib] submission.csv not found; overlay skipped')
        return

    sub = pd.read_csv(sub_path, dtype=str, keep_default_na=False)
    shutil.copy(sub_path, os.path.join(work, 'submission_pre_multilib_extlib.csv'))

    test_paths = sorted(glob.glob(inp + '/**/test.parquet', recursive=True),
                        key=lambda p: ('mass-spectra' not in p.lower(), len(p)))
    if not test_paths:
        print('[multilib-extlib] test.parquet not found; overlay skipped')
        return
    te = pd.read_parquet(test_paths[0])

    # Optional RDKit InChIKey-14 helper for connectivity-preserving Rank-1 promotion
    try:
        from rdkit import Chem, RDLogger
        RDLogger.DisableLog('rdApp.*')
        _HAS_RDKIT = True
    except Exception:
        _HAS_RDKIT = False

    @lru_cache(maxsize=60000)
    def _to_k14(smi):
        if not _HAS_RDKIT or not smi:
            return ''
        try:
            m = Chem.MolFromSmiles(smi)
            if m is not None:
                return Chem.MolToInchiKey(m)[:14]
        except Exception:
            pass
        return ''

    def _parse_mode(val, adduct_str=''):
        if val is not None:
            if isinstance(val, (int, float, np.integer, np.floating)):
                if math.isfinite(float(val)) and float(val) != 0.0:
                    return 1 if float(val) > 0 else -1
            s = str(val).strip().lower()
            if s in ('1', '+1', 'pos', 'positive', '+') or 'pos' in s:
                return 1
            if s in ('-1', 'neg', 'negative', '-') or 'neg' in s:
                return -1
        ad = str(adduct_str or '').strip()
        if ad.endswith(']-') or ad.endswith('-') or '[M-H' in ad or 'HCOO' in ad or 'CH2O2' in ad or 'formate' in ad.lower():
            return -1
        return 1

    # Pre-parse query spectra
    queries = {}
    for r in te.itertuples(index=False):
        mid = str(r.molecule_id)
        m = np.asarray(r.ms2_mzs, dtype=np.float64)
        it = np.asarray(r.ms2_normalized_intensities, dtype=np.float64)
        prec = float(r.precursor_mz)
        adduct = str(getattr(r, 'adduct', ''))
        mode = _parse_mode(getattr(r, 'ionization_mode', 'positive'), adduct)

        ok = (m > 0) & (it > 0) & (m <= prec + 0.5)
        m, it = m[ok], it[ok]
        if len(m) == 0:
            continue
        o = np.argsort(m)
        m, it = m[o], it[o]

        nm = prec - 1.007276 if mode == 1 else prec + 1.007276
        if '[M+Na]+' in adduct: nm = prec - 22.989218
        elif '[M+K]+' in adduct: nm = prec - 38.963158
        elif '[M+NH4]+' in adduct: nm = prec - 18.033823
        elif '[M+HCOO]-' in adduct or '[M+CH2O2-H]-' in adduct: nm = prec - 44.998201
        elif '[M-H2O+H]+' in adduct: nm = prec + 17.003289

        queries.setdefault(mid, []).append(dict(mz=m, it=it, prec=prec, mode=mode, nm=nm))

    # Read existing pipeline library confidence
    lib_max = {}
    ev_path = os.path.join(work, 'frozen_candidate_evidence.parquet')
    if os.path.exists(ev_path):
        try:
            ev = pd.read_parquet(ev_path, columns=['molecule_id', 'library_max'])
            lib_max = {str(m): float(v) for m, v in ev.groupby('molecule_id', sort=False).library_max.first().items()}
        except Exception:
            pass

    # Reference tuples: (mode, prec, mz_arr, it_arr, key, smiles, neutral_mass)
    refs = []
    _used_paths = set()
    MAX_REF = 3_500_000

    # Source A: Takumu Hata extlib
    meta_hits = sorted(glob.glob(inp + '/**/ext_meta.parquet', recursive=True), key=len)
    mz_hits = sorted(glob.glob(inp + '/**/ext_mz.npy', recursive=True), key=len)
    in_hits = sorted(glob.glob(inp + '/**/ext_in.npy', recursive=True), key=len)
    mass_hits = sorted(glob.glob(inp + '/**/ext_mass.parquet', recursive=True), key=len)

    if meta_hits and mz_hits and in_hits:
        try:
            print(f'[multilib-extlib] Loading Source A (Takumu Hata extlib) from {meta_hits[0]}...')
            meta_df = pd.read_parquet(meta_hits[0]).reset_index(drop=True)
            mz_all = np.load(mz_hits[0], mmap_mode='r')
            in_all = np.load(in_hits[0], mmap_mode='r')
            mass_df = pd.read_parquet(mass_hits[0]) if mass_hits else None

            if mass_df is not None and 'exact_mass' in mass_df.columns and len(mass_df) == len(meta_df):
                meta_df['exact_mass'] = mass_df['exact_mass'].values
                meta_df = meta_df[meta_df['exact_mass'].notna() & (meta_df['exact_mass'] > 0)]

            for idx, row in meta_df.iterrows():
                try:
                    mode = _parse_mode(row.get('ionization_mode', 'pos'), row.get('adduct', ''))
                    prec = float(row['precursor_mz'])
                    nm_val = row.get('exact_mass', None)
                    nm = float(nm_val) if (nm_val is not None and math.isfinite(float(nm_val))) else (prec - 1.007276 * mode)
                    smi = str(row['normalized_smiles'])
                    key = str(row.get('inchikey14', ''))

                    mz_p = np.asarray(mz_all[idx], dtype=np.float64)
                    it_p = np.asarray(in_all[idx], dtype=np.float64)
                    mask = (mz_p > 0) & (it_p > 0)
                    mz_p, it_p = mz_p[mask], it_p[mask]
                    if len(mz_p) < 3:
                        continue
                    o = np.argsort(mz_p)
                    refs.append((mode, prec, mz_p[o], it_p[o], key, smi, nm))
                except Exception:
                    continue
            _used_paths.add(meta_hits[0])
            print(f'[multilib-extlib] Loaded {len(refs)} reference spectra from Source A.')
        except Exception as e:
            print(f'[multilib-extlib] Source A loading error: {e}')

    # Source B: MassBank harmonized spectra.parquet (~is_casmi_subset)
    mb_hits = sorted(
        glob.glob(inp + '/**/spectra.parquet', recursive=True),
        key=lambda p: ('casmi-2026-spectral-library-massbankharmonized' not in p.lower(), 'massbank' not in p.lower(), len(p)),
    )
    if mb_hits and 'massbank' in mb_hits[0].lower():
        try:
            print(f'[multilib-extlib] Loading Source B (MassBank harmonized) from {mb_hits[0]}...')
            mb_df = pd.read_parquet(mb_hits[0], columns=['smiles', 'exact_mass', 'ion_mode', 'mzs', 'intensities', 'is_casmi_subset'])
            mb_df = mb_df[(~mb_df.is_casmi_subset.astype(bool)) & mb_df.smiles.notna()]

            for row in mb_df.itertuples(index=False):
                try:
                    mode = _parse_mode(row.ion_mode)
                    nm = float(row.exact_mass)
                    prec = nm + (1.007276 * mode)
                    smi = str(row.smiles)
                    mz_p = np.asarray(row.mzs, dtype=np.float64)
                    it_p = np.asarray(row.intensities, dtype=np.float64)
                    mask = (mz_p > 0) & (it_p > 0)
                    mz_p, it_p = mz_p[mask], it_p[mask]
                    if len(mz_p) < 3:
                        continue
                    o = np.argsort(mz_p)
                    refs.append((mode, prec, mz_p[o], it_p[o], '', smi, nm))
                except Exception:
                    continue
            _used_paths.add(mb_hits[0])
            print(f'[multilib-extlib] Total references after Source B: {len(refs)} spectra.')
        except Exception as e:
            print(f'[multilib-extlib] Source B loading error: {e}')

    def _pick(cols, names):
        low = {c.lower(): c for c in cols}
        for n in names:
            if n in low:
                return low[n]
        return None

    def _add_generic(df, tag, cap):
        cols = list(df.columns)
        c_smi = _pick(cols, ['smiles', 'canonical_smiles', 'normalized_smiles', 'smiles_std', 'canonical_smiles_std', 'structure', 'smiles_true'])
        c_nm = _pick(cols, ['exact_mass', 'monoisotopic_mass', 'neutral_mass', 'parent_mass', 'exactmass', 'mass'])
        c_prec = _pick(cols, ['precursor_mz', 'prec_mz'])
        c_mode = _pick(cols, ['ion_mode', 'mode', 'polarity', 'ionization_mode'])
        c_addu = _pick(cols, ['adduct'])
        c_mz = _pick(cols, ['mzs', 'ms2_mzs', 'ms2_mz', 'mz', 'peaks_mz', 'mz_array', 'frag_mz', 'peaks', 'mz_values'])
        c_it = _pick(cols, ['intensities', 'ms2_normalized_intensities', 'ms2_intensities', 'normalized_intensities', 'intensity', 'peaks_intensity', 'intensity_array', 'intensities_normalized'])
        if not (c_smi and c_mz and c_it and (c_nm or c_prec)):
            print('[multilib-extlib]   %s: skipped (schema) cols=%s' % (tag, cols))
            return 0

        s_col = df[c_smi].tolist()
        mz_col = df[c_mz].tolist()
        it_col = df[c_it].tolist()
        nm_col = df[c_nm].tolist() if c_nm is not None else [None] * len(s_col)
        pr_col = df[c_prec].tolist() if c_prec is not None else [None] * len(s_col)
        md_col = df[c_mode].tolist() if c_mode is not None else [None] * len(s_col)
        ad_col = df[c_addu].tolist() if c_addu is not None else [''] * len(s_col)

        n_add = 0
        for smi_v, mz_v, it_v, nm_v, pr_v, md_v, ad_v in zip(s_col, mz_col, it_col, nm_col, pr_col, md_col, ad_col):
            if n_add >= cap or len(refs) >= MAX_REF:
                break
            try:
                smi = str(smi_v)
                if not smi or smi.lower() in ('nan', 'none'):
                    continue
                mz_p = np.asarray(mz_v, dtype=np.float64)
                it_p = np.asarray(it_v, dtype=np.float64)
                ok = (mz_p > 0) & (it_p > 0)
                mz_p, it_p = mz_p[ok], it_p[ok]
                if len(mz_p) < 3:
                    continue
                mode = _parse_mode(md_v, ad_v)
                raw_nm = float(nm_v) if nm_v is not None else float('nan')
                raw_prec = float(pr_v) if pr_v is not None else float('nan')
                if math.isfinite(raw_prec) and raw_prec > 0:
                    prec = raw_prec
                elif math.isfinite(raw_nm) and raw_nm > 0:
                    prec = raw_nm + 1.007276 * mode
                else:
                    continue
                nm = raw_nm if (math.isfinite(raw_nm) and raw_nm > 0) else (prec - 1.007276 * mode)
                if not math.isfinite(prec) or prec <= 0:
                    continue
                o = np.argsort(mz_p)
                refs.append((mode, float(prec), mz_p[o], it_p[o], '', smi, float(nm)))
                n_add += 1
            except Exception:
                continue
        return n_add

    # Source C1: multi-library parquet sweep
    _C_PATTERNS = [
        '**/reference_np_library.parquet',
        '**/public_spectra.parquet',
        '**/e180_not_in_train.parquet',
        '**/permissive_massbank.parquet',
        '**/gnps_cc0_trainschema.parquet',
        '**/gnps_cc0.parquet',
        '**/spectra.parquet',
    ]
    for _pat in _C_PATTERNS:
        if len(refs) >= MAX_REF:
            break
        for _p in sorted(glob.glob(inp + '/' + _pat, recursive=True), key=len):
            if len(refs) >= MAX_REF:
                break
            if _p in _used_paths:
                continue
            _used_paths.add(_p)
            try:
                _df = pd.read_parquet(_p)
                _n = _add_generic(_df, os.path.basename(_p), 800000)
                del _df
                if _n:
                    print('[multilib-extlib]   +%d refs from %s' % (_n, _p.split('/input/')[-1]))
            except Exception as _e:
                print('[multilib-extlib]   %s: %s' % (os.path.basename(_p), type(_e).__name__))
    print('[multilib-extlib] Total references after Source C1: %d spectra.' % len(refs))

    # Source C2: nakhun/casmi26-extlib2 flat mmap arrays (GNPS2 + MassBank 2026.11 + MSnLib)
    ext2_meta_hits = sorted(glob.glob(inp + '/**/ext2_meta.parquet', recursive=True), key=len)
    ext2_off_hits = sorted(glob.glob(inp + '/**/ext2_offsets.npy', recursive=True), key=len)
    ext2_mz_hits = sorted(glob.glob(inp + '/**/ext2_mz_flat.npy', recursive=True), key=len)
    ext2_in_hits = sorted(glob.glob(inp + '/**/ext2_in_flat.npy', recursive=True), key=len)

    if ext2_meta_hits and ext2_off_hits and ext2_mz_hits and ext2_in_hits and len(refs) < MAX_REF:
        try:
            print(f'[multilib-extlib] Loading Source C2 (nakhun extlib2) from {ext2_meta_hits[0]}...')
            meta2_df = pd.read_parquet(ext2_meta_hits[0])
            offsets2 = np.load(ext2_off_hits[0])
            mz2_flat = np.load(ext2_mz_hits[0], mmap_mode='r')
            in2_flat = np.load(ext2_in_hits[0], mmap_mode='r')

            smiles_arr = meta2_df['normalized_smiles'].astype(str).values
            mode_arr = meta2_df['ionization_mode'].astype(str).values
            adduct_arr = meta2_df['adduct'].astype(str).values
            prec_arr = meta2_df['precursor_mz'].astype(float).values
            nm_arr = meta2_df['exact_mass'].astype(float).values if 'exact_mass' in meta2_df.columns else None
            k14_arr = meta2_df['inchikey14'].astype(str).values if 'inchikey14' in meta2_df.columns else None

            n_added_c2 = 0
            for idx in range(len(smiles_arr)):
                if len(refs) >= MAX_REF:
                    break
                try:
                    smi = smiles_arr[idx]
                    if not smi or smi.lower() in ('none', 'nan'):
                        continue
                    mode = _parse_mode(mode_arr[idx], adduct_arr[idx])
                    prec = float(prec_arr[idx])
                    if not math.isfinite(prec) or prec <= 0:
                        continue
                    nm = float(nm_arr[idx]) if (nm_arr is not None and math.isfinite(float(nm_arr[idx]))) else (prec - 1.007276 * mode)
                    key = str(k14_arr[idx]) if k14_arr is not None else ''

                    st = int(offsets2[idx])
                    en = int(offsets2[idx + 1]) if idx + 1 < len(offsets2) else len(mz2_flat)
                    mz_p = np.asarray(mz2_flat[st:en], dtype=np.float64)
                    it_p = np.asarray(in2_flat[st:en], dtype=np.float64)
                    mask = (mz_p > 0) & (it_p > 0)
                    mz_p, it_p = mz_p[mask], it_p[mask]
                    if len(mz_p) < 3:
                        continue
                    o = np.argsort(mz_p)
                    refs.append((mode, prec, mz_p[o], it_p[o], key, smi, nm))
                    n_added_c2 += 1
                except Exception:
                    continue
            del meta2_df, offsets2
            print(f'[multilib-extlib] Total references after Source C2 (ExtLib2): {len(refs)} spectra (+{n_added_c2}).')
        except Exception as e:
            print(f'[multilib-extlib] Source C2 loading error: {e}')

    # Source E: akitomaruo/casmi2026-reference-library (reference_library_v2.parquet)
    _n_e = 0
    for _p in sorted(glob.glob(inp + '/**/reference_library_v2.parquet', recursive=True), key=len):
        if _p in _used_paths or len(refs) >= MAX_REF:
            continue
        _used_paths.add(_p)
        try:
            _df = pd.read_parquet(_p)
            _n_e += _add_generic(_df, os.path.basename(_p), 500000)
            del _df
        except Exception as _e:
            print('[multilib-extlib]   %s: %s' % (os.path.basename(_p), type(_e).__name__))
    if _n_e:
        print('[multilib-extlib] Total references after Source E (RefLibV2): %d spectra (+%d).' % (len(refs), _n_e))

    # Source D: aryanawasthiteykik/casmi26-e180-not-in-train (fallback if not loaded in Source C1)
    _n_d = 0
    for _p in sorted(glob.glob(inp + '/**/e180_not_in_train.parquet', recursive=True), key=len):
        if _p in _used_paths or len(refs) >= MAX_REF:
            continue
        _used_paths.add(_p)
        try:
            _df = pd.read_parquet(_p)
            _n_d += _add_generic(_df, os.path.basename(_p), 400000)
            del _df
        except Exception as _e:
            print('[multilib-extlib]   %s: %s' % (os.path.basename(_p), type(_e).__name__))
    if _n_d:
        print('[multilib-extlib] Total references after Source D (E180): %d spectra (+%d).' % (len(refs), _n_d))

    if not refs:
        print('[multilib-extlib] No external reference spectra available; keeping submission untouched.')
        return

    # Sort references by precursor mass for fast binary search
    order = np.argsort([r[1] for r in refs], kind='stable')
    sorted_refs = [refs[i] for i in order]
    prec_array = np.array([r[1] for r in sorted_refs])

    def calc_cosine(qm, qi, rm, ri, tol=0.015):
        if len(qm) == 0 or len(rm) == 0:
            return 0.0, 0
        qa, ra = np.sqrt(qi), np.sqrt(ri)
        qa = qa / (np.linalg.norm(qa) + 1e-12)
        ra = ra / (np.linalg.norm(ra) + 1e-12)

        j0 = np.searchsorted(rm, qm - tol, 'left')
        j1 = np.searchsorted(rm, qm + tol, 'right')
        pairs = [(qa[i] * ra[j], i, j) for i in range(len(qm)) for j in range(j0[i], j1[i])]
        if not pairs:
            return 0.0, 0
        pairs.sort(reverse=True)
        ui, uj, s, n = set(), set(), 0.0, 0
        for p, i, j in pairs:
            if i in ui or j in uj:
                continue
            ui.add(i); uj.add(j)
            s += p; n += 1
        return float(s), n

    TAU = 0.80          # Minimum cosine similarity for direct Rank-1 hit
    K_PEAKS = 4         # Minimum matching peaks
    LIB_TAU = 0.90      # Protect queries already strong in pipeline library

    hits_count = 0
    promoted_count = 0
    same_k14_kept = 0
    new_smiles_list = []

    for mid, smiles_str in zip(sub['molecule_id'].astype(str), sub['smiles'].astype(str)):
        smis = [s for s in smiles_str.split(';') if s]
        new_smis = list(smis)

        try:
            if lib_max.get(mid, 0.0) >= LIB_TAU:
                new_smiles_list.append(smiles_str)
                continue

            q_list = queries.get(mid, [])
            if not q_list:
                new_smiles_list.append(smiles_str)
                continue

            best_match = (0.0, 0, None)  # (cosine, n_peaks, smi)
            for q in q_list:
                q_mode, q_prec = q['mode'], q['prec']
                q_mz, q_it = q['mz'], q['it']

                tol = q_prec * 10e-6 + 0.002
                idx_lo = np.searchsorted(prec_array, q_prec - tol, 'left')
                idx_hi = np.searchsorted(prec_array, q_prec + tol, 'right')

                for ri in range(idx_lo, idx_hi):
                    ref = sorted_refs[ri]
                    if ref[0] != q_mode:
                        continue
                    cos, n_matched = calc_cosine(q_mz, q_it, ref[2], ref[3])
                    if n_matched >= K_PEAKS and cos > best_match[0]:
                        best_match = (cos, n_matched, ref[5])

            best_cos, best_k, match_smi = best_match
            if match_smi is not None and best_cos >= TAU:
                hits_count += 1
                curr_keys = [_to_k14(s) for s in smis]
                match_k14 = _to_k14(match_smi)

                if match_k14 and curr_keys and match_k14 == curr_keys[0]:
                    # Rank 1 already holds the exact same connectivity skeleton (InChIKey-14)
                    new_smis = list(smis)
                    same_k14_kept += 1
                elif match_k14 and match_k14 in curr_keys[1:]:
                    idx = curr_keys.index(match_k14)
                    new_smis = [smis[idx]] + [s for i, s in enumerate(smis) if i != idx]
                    promoted_count += 1
                elif match_smi in smis:
                    new_smis = [match_smi] + [s for s in smis if s != match_smi]
                    promoted_count += int(smis[0] != match_smi)
                else:
                    new_smis = ([match_smi] + smis)[:25]
                    promoted_count += 1

        except Exception:
            new_smis = smis

        new_smiles_list.append(';'.join(new_smis) if new_smis else smiles_str)

    res_df = sub.copy()
    res_df['smiles'] = new_smiles_list
    assert len(res_df) == len(sub)
    assert res_df['smiles'].str.split(';').map(len).between(1, 25).all()
    assert res_df['smiles'].str.split(';').map(lambda a: len(set(a)) == len(a)).all()

    tmp_path = os.path.join(work, 'submission.tmp.csv')
    res_df.to_csv(tmp_path, index=False)
    os.replace(tmp_path, sub_path)

    elapsed = round(time.monotonic() - t0, 1)
    audit = dict(
        molecules=len(sub),
        refs_loaded=len(refs),
        hits=hits_count,
        promoted=promoted_count,
        same_k14_kept=same_k14_kept,
        elapsed_s=elapsed,
    )
    with open(os.path.join(work, 'multilib_extlib_audit.json'), 'w') as f:
        json.dump(audit, f, indent=2)

    print(
        f'[multilib-extlib] SUCCESS: {len(refs)} refs, {hits_count} library matches '
        f'(TAU={TAU}, K={K_PEAKS}), {promoted_count} Rank-1 promotions, '
        f'{same_k14_kept} Rank-1 skeletons preserved in {elapsed}s.'
    )


try:
    _multilib_extlib_overlay()
except Exception:
    import traceback
    traceback.print_exc()
    print('[multilib-extlib] overlay failed; existing submission preserved.')
