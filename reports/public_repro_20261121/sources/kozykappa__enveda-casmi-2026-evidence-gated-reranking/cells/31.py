# ===== v15 · lossless finishing: remove what can never score, refill the freed slots =====
# Every rule here only removes a guess that cannot be the answer under the metric, so every guess behind it moves up:
#   1. unparseable SMILES, or SMILES the metric's own key (stereo removed -> RDKit tautomer canonicalisation ->
#      InChIKey14, official RDKit) cannot be computed for -- such a guess can never match, and it is the kind of row that
#      can break a scorer;
#   2. metric duplicates: the same (heavy-atom composition, InChIKey14) as a guess above it (the external library's
#      rank-1 insert compares plain SMILES strings, so a stereo or tautomer copy of the inserted structure can stay below);
#   3. salts (multi-fragment SMILES), only when no training label has a '.': replaced by their largest fragment;
#   4. mass-impossible guesses: uncharged, single-fragment structures whose exact mass (isotopes cleared) is more than
#      V15_MASS_PPM ppm + V15_MASS_DA Da away from the neutral mass of EVERY spectrum of the molecule (the organisers
#      dropped spectra inconsistent with the true structure, and timsTOF precursors sit within ~5 ppm). A list where no
#      guess passes is left alone (it would mean our neutral mass is wrong, not the guesses).
# Freed slots are refilled, in this order, with guesses that pass all four rules: earlier versions of the same list
# (snapshots, newest first, in their own order -- e.g. guesses pushed past rank 25 by P5 or the library insert), then the
# scored outside candidates (best neural score first). Nothing is ever moved up past a guess that can still be right, and
# rank order among kept guesses is unchanged. Any error keeps the input file.
def _v15_finish():
    import json
    import time
    from collections import Counter
    from functools import lru_cache

    import numpy as np
    import pandas as pd
    import rdkit
    from rdkit import Chem, RDLogger
    from rdkit.Chem import Descriptors
    from rdkit.Chem.MolStandardize import rdMolStandardize
    RDLogger.DisableLog('rdApp.*')

    t0 = time.monotonic()
    rep = dict(rdkit=rdkit.__version__, molecules=0, unparseable=0, duplicates=0, salts_replaced=0, mass_removed=0,
               lists_mass_touched=0, lists_mass_skipped_all_bad=0, top1_changed=0, lists_changed=0, refilled=0,
               short_before=0, short_after=0, labels_with_dot=None, timed_out=0)
    sub_path = ROOT / 'submission.csv'
    sub = pd.read_csv(sub_path, dtype=str, keep_default_na=False)
    assert list(sub.columns) == ['molecule_id', 'smiles'] and sub.molecule_id.tolist() == SAMPLE_IDS

    taut = rdMolStandardize.TautomerEnumerator()
    largest = rdMolStandardize.LargestFragmentChooser(preferOrganic=True)
    idmap = identity_map()      # SMILES -> metric key computed by the pipeline with the official RDKit
    for _s, _v in (globals().get('_p5_ids') or {}).items():      # P5 already keyed its inserts the same way
        if _v and isinstance(_v[1], str) and len(_v[1]) == 14:
            idmap.setdefault(_s, _v[1])
    budget = float(globals().get('FINISH_BUDGET_S', 900.0))     # past it, the remaining lists stay exactly as they are

    @lru_cache(maxsize=None)
    def info(s):
        """None when the metric key cannot be computed; else (identity, exact mass or None, n_fragments)."""
        try:
            m = Chem.MolFromSmiles(s)
            if m is None:
                return None
            comp = tuple(sorted(Counter(a.GetSymbol() for a in m.GetAtoms() if a.GetSymbol() != 'H').items()))
            k = idmap.get(s)                                        # the pipeline already computed the metric key
            if not (isinstance(k, str) and len(k) == 14):
                mm = Chem.Mol(m)
                Chem.RemoveStereochemistry(mm)
                k = Chem.MolToInchiKey(taut.Canonicalize(mm))[:14]  # the metric's own key
            if not k or len(k) != 14:
                return None
            nfrag = len(Chem.GetMolFrags(m))
            charged = any(a.GetFormalCharge() for a in m.GetAtoms())
            mass = None
            if nfrag == 1 and not charged:
                mi = Chem.Mol(m)
                for a in mi.GetAtoms():
                    a.SetIsotope(0)
                mass = float(Descriptors.ExactMolWt(mi))
            return (comp, k), mass, nfrag
        except Exception:
            return None

    @lru_cache(maxsize=None)
    def parent(s):
        try:
            m = largest.choose(Chem.MolFromSmiles(s))
            return Chem.MolToSmiles(m) if m is not None else None
        except Exception:
            return None

    # neutral masses of each molecule, one per spectrum with a known adduct
    te = pd.read_parquet(COMP / 'test.parquet', columns=['molecule_id', 'precursor_mz', 'adduct'])
    nms = {}
    for mid, p, a in zip(te.molecule_id.astype(str), pd.to_numeric(te.precursor_mz, errors='coerce'), te.adduct.astype(str)):
        if a in V15_ADDUCT_SHIFT and np.isfinite(p):
            nms.setdefault(mid, []).append(float(p) - V15_ADDUCT_SHIFT[a])

    # does any training label carry a '.'? (if none, a salt guess can only ever match through its parent fragment)
    try:
        import pyarrow.compute as pc
        import pyarrow.parquet as pq
        col = pq.read_table(COMP / 'train.parquet', columns=['normalized_smiles']).column(0)
        rep['labels_with_dot'] = int(pc.sum(pc.match_substring(col, '.')).as_py() or 0)
        del col
    except Exception as exc:
        rep['labels_with_dot_error'] = repr(exc)[:200]
    labels_single = rep['labels_with_dot'] == 0

    def mass_ok(mass, nm):
        if mass is None or not nm:
            return True
        return any(abs(mass - v) <= v * V15_MASS_PPM * 1e-6 + V15_MASS_DA for v in nm)

    # refill pools: snapshots (newest first), then the scored outside candidates
    snaps = []
    for _tag, path in reversed(SNAPS):
        try:
            f = pd.read_csv(path, dtype=str, keep_default_na=False)
            snaps.append(dict(zip(f.molecule_id.astype(str), f.smiles.astype(str))))
        except Exception:
            pass
    outs = {}
    try:
        op = ROOT / 'outsider_neural_features.parquet'
        if op.is_file():
            of = pd.read_parquet(op)
            sc = pd.to_numeric(of.neural_score, errors='coerce')
            of = of[of.neural_ok.astype(bool) & np.isfinite(sc)].assign(_s=sc)
            for m, g in of.groupby('molecule_id', sort=False):
                outs[str(m)] = g.sort_values('_s', ascending=False, kind='stable').smiles.astype(str).tolist()
    except Exception as exc:
        rep['outsiders_error'] = repr(exc)[:200]
    def clean(s):
        """(smiles, info) after the salt rule, or None when the guess can never match."""
        inf = info(s)
        if inf is None:
            return None
        if inf[2] > 1 and labels_single:
            p = parent(s)
            pinf = info(p) if p else None
            if pinf is not None and pinf[2] == 1:
                return p, pinf, True
        return s, inf, False

    out_rows = []
    for mid, row in zip(sub.molecule_id.astype(str), sub.smiles.astype(str)):
        rep['molecules'] += 1
        if time.monotonic() - t0 > budget:
            rep['timed_out'] += 1
            out_rows.append(row)
            continue
        L = [x for x in row.split(';') if x]
        nm = nms.get(mid)
        kept, seen, bad_mass = [], set(), []
        for s in L:
            c = clean(s)
            if c is None:
                rep['unparseable'] += 1
                continue
            s2, (ident, mass, _nf), salt = c
            if ident in seen:
                rep['duplicates'] += 1
                continue
            seen.add(ident)
            rep['salts_replaced'] += int(salt)
            kept.append((s2, mass))
        good = [mass_ok(mass, nm) for _s, mass in kept]
        if kept and not any(good):
            rep['lists_mass_skipped_all_bad'] += 1
            good = [True] * len(kept)
        if not all(good):
            rep['lists_mass_touched'] += 1
            rep['mass_removed'] += good.count(False)
        res = [s for (s, _m), g in zip(kept, good) if g]
        if len(L) < 25:
            rep['short_before'] += 1
        if len(res) < 25:      # refill freed / empty slots with guesses that pass every rule
            have = {info(s)[0] for s in res}
            pools = [snap_.get(mid, '').split(';') for snap_ in snaps] + [outs.get(mid, [])]
            for pool in pools:
                for s in pool:
                    if len(res) >= 25:
                        break
                    if not s:
                        continue
                    c = clean(s)
                    if c is None:
                        continue
                    s2, (ident, mass, _nf), _salt = c
                    if ident in have or not mass_ok(mass, nm):
                        continue
                    have.add(ident)
                    res.append(s2)
                    rep['refilled'] += 1
                if len(res) >= 25:
                    break
        if not res:              # never hand in an empty row: keep the input row
            res = L
        res = res[:25]
        rep['short_after'] += int(len(res) < 25)
        rep['lists_changed'] += int(res != L)
        rep['top1_changed'] += int(bool(L) and res[0] != L[0])
        out_rows.append(';'.join(res))

    new = sub.copy()
    new['smiles'] = out_rows
    lists = new.smiles.str.split(';')
    assert new.molecule_id.tolist() == SAMPLE_IDS
    assert lists.map(len).between(1, 25).all()
    assert lists.map(lambda a: all(x.strip() for x in a) and len(set(a)) == len(a)).all()
    tmp = ROOT / 'submission.finish.tmp'
    new.to_csv(tmp, index=False)
    os.replace(tmp, sub_path)
    rep['seconds'] = round(time.monotonic() - t0, 1)
    return rep


snap('pre_finish')
try:
    _v15_session_h = (time.time() - NB_T0) / 3600
    if FINISH and globals().get('PIPELINE_DONE') and _v15_session_h < 8.75:
        FINISH_BUDGET_S = max(60.0, min(900.0, (8.80 - _v15_session_h) * 3600 - 120))
        V15_FINISH_REPORT = _v15_finish()
    else:
        V15_FINISH_REPORT = dict(status='skipped: ' + ('switched off' if not FINISH else 'no pipeline answer in this run'
                                                         if not globals().get('PIPELINE_DONE') else 'session past 8.75 h'))
except Exception as _v15_exc:
    import traceback
    traceback.print_exc()
    V15_FINISH_REPORT = dict(status='input kept after an error', exception=repr(_v15_exc)[:400])
    if SNAPS and SNAPS[-1][0] == 'pre_finish':
        shutil.copyfile(SNAPS[-1][1], ROOT / 'submission.csv')
try:
    (ROOT / 'v15_finish_audit.json').write_text(json.dumps(V15_FINISH_REPORT, indent=1, default=str))
except Exception:
    pass
print('[v15 finish]', json.dumps(V15_FINISH_REPORT, default=str))