"""Faithful re-implementation of the 0.531 "Neural Rank-1 Swap" final cell.

Decodes cell 59 (`_c2_*`), cell 57 (STRAT) and cell 56 (weak group) of the Ozertuu V237
source notebook, then adds the three isolated experiment families:

  * Experiment A -- query-level vs identity-level library guard.
  * Experiment B -- margin selection variants (min-margin vs threshold vs fused margin).
  * Experiment C -- STRAT full-snapshot rollback vs rank-1-only rollback.

Pure Python; no model loading, no Kaggle dependency. Takes an explicit "state" interface
so it can be replayed once the e160 six-model scores and candidate lists are materialized.

State interface (dicts keyed by molecule_id):
  final : dict[str, list[str]]            -- final top-25 SMILES lists (post STRAT)
  scores: dict[str, dict[str, dict[str, float|None]]]
         -- '_v10_out','_v9_out','_cp_out','_v11_out','_ice_out','_gl_out'
  lib   : dict[str, float]                -- query-level library_max (max over candidates)
  lib_by_id : dict[str, dict[str, float]] -- candidate-level library_max keyed by metric id
  truth : dict[str, str]                  -- official metric identity (InChIKey14)
  ionization : dict[str, str]             -- 'pos' | 'neg'
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np

C2_ARM = "a"
C2_CAP = {"a": 15, "b": 15, "c": 25}
C2_LIB_GUARD = 0.825
C2_START_MAX_H = 8.80
C2_ABORT_H = 8.90

_C2_LAMS_A = (0.48, 0.22, 0.16, 0.14)
_C2_LAMS_6 = (0.25, 0.25, 0.22, 0.10, 0.10, 0.08)
_C2_LAMS_5 = (0.34, 0.26, 0.14, 0.14, 0.12)
_C2_BAD = frozenset(("", "C", "CC", "CCC"))
_C2_NEURAL = ("_v10_out", "_v9_out", "_cp_out", "_v11_out")

_FORMULA_CACHE = {}
_KEY_CACHE = {}


def _chem_runtime():
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdMolDescriptors
    from rdkit.Chem.MolStandardize import rdMolStandardize
    RDLogger.DisableLog("rdApp.*")
    return Chem, rdMolDescriptors, rdMolStandardize.TautomerEnumerator()


def formula(smiles):
    if smiles not in _FORMULA_CACHE:
        Chem, rdMolDescriptors, _ = _chem_runtime()
        try:
            m = Chem.MolFromSmiles(smiles) if smiles else None
            _FORMULA_CACHE[smiles] = rdMolDescriptors.CalcMolFormula(m) if m is not None else None
        except Exception:
            _FORMULA_CACHE[smiles] = None
    return _FORMULA_CACHE[smiles]


def key(smiles):
    if smiles not in _KEY_CACHE:
        Chem, _, te = _chem_runtime()
        try:
            m = Chem.MolFromSmiles(smiles) if smiles else None
            k = Chem.MolToInchiKey(te.Canonicalize(m))[:14] if m is not None else None
        except Exception:
            k = None
        _KEY_CACHE[smiles] = k or None
    return _KEY_CACHE[smiles]


def _c2_f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def _c2_z(L, d):
    a = np.array([_c2_f(d.get(s)) if d else math.nan for s in L], dtype=np.float64)
    ok = np.isfinite(a)
    if ok.sum() < 2:
        return {s: math.nan for s in L}
    sd = float(np.std(a[ok]))
    if sd < 1e-9:
        return {s: (0.0 if o else math.nan) for s, o in zip(L, ok)}
    mu = float(np.mean(a[ok]))
    return {s: ((float(v) - mu) / sd if o else math.nan) for s, v, o in zip(L, a, ok)}

class _C2Abort(Exception):
    """Planned no-change (time guard, no fire): list kept unchanged."""


def _c2_neural(arm, final, S, lib, guard, deadline=None):
    """Arms a (ICE-blind) and b (ICE-covered); mirrors cell 59 `_c2_neural`."""
    import time
    N = [S.get(n) or {} for n in _C2_NEURAL]
    ice, gl = S.get("_ice_out") or {}, S.get("_gl_out") or {}
    st = Counter()
    out = []
    for mid, L0 in final.items():
        if deadline is not None and time.time() > deadline:
            raise _C2Abort("time guard in arm " + arm)
        L = list(dict.fromkeys(L0[:25]))
        if len(L) < 2 or L[0] in _C2_BAD:
            continue
        di, dg = ice.get(mid) or {}, gl.get(mid) or {}
        has_i = any(v is not None for v in di.values())
        has_g = any(v is not None for v in dg.values())
        if (arm == "a") == (has_i or has_g):
            continue
        st["lists"] += 1
        if guard is not None and lib.get(mid, 0.0) >= guard:
            st["lib_guarded"] += 1
            continue
        N4 = [d.get(mid) or {} for d in N]
        if not all(N4):
            st["neural_missing"] += 1
            continue
        lead = L[0]
        fl = formula(lead)
        same = [s for s in L[1:] if s not in _C2_BAD and fl and formula(s) == fl]
        if not same:
            st["no_isomer"] += 1
            continue
        st["with_isomer"] += 1
        if arm == "a":
            M, lams = N4, _C2_LAMS_A
        elif has_i and has_g:
            M, lams = [di, dg] + N4, _C2_LAMS_6
        else:
            M, lams = [di if has_i else dg] + N4, _C2_LAMS_5
        Z = [_c2_z(L, d) for d in M]
        Zn = Z[len(M) - 4:]
        rl = [_c2_f(d.get(lead)) for d in N4]
        if not all(math.isfinite(x) for x in rl):
            st["leader_unscored"] += 1
            continue
        cands = []
        for c in same:
            rc = [_c2_f(d.get(c)) for d in N4]
            if not all(math.isfinite(x) for x in rc) or not all(x > y for x, y in zip(rc, rl)):
                continue
            agreed = min(z[c] - z[lead] for z in Zn)
            fused = sum(l * ((z[c] if math.isfinite(z[c]) else 0.0) - (z[lead] if math.isfinite(z[lead]) else 0.0))
                        for l, z in zip(lams, Z))
            if not (math.isfinite(agreed) and math.isfinite(fused)):
                continue
            if arm == "b" and not fused > 0:
                continue
            cands.append(((agreed, fused) if arm == "a" else (fused, agreed), c))
        if not cands:
            st["no_agreement"] += 1
            continue
        kl = key(lead)
        if kl is None:
            st["leader_key_none"] += 1
            continue
        cands.sort(key=lambda t: (-t[0][0], -t[0][1], L.index(t[1])))
        pick = next(((m, c) for m, c in cands if key(c) is not None and key(c) != kl), None)
        if pick is None:
            st["same_key_only"] += 1
            continue
        (m1, m2), c = pick
        st["eligible"] += 1
        out.append(dict(mid=mid, lead=lead, chal=c, rank=L.index(c) + 1, metric=round(m1, 6),
                        second=round(m2, 6), n_agree=len(cands), lib=round(lib.get(mid, 0.0), 4),
                        branch="blind" if arm == "a" else ("ice+gl" if has_i and has_g else ("ice" if has_i else "gl"))))
    out.sort(key=lambda e: (-e["metric"], -e["second"], e["mid"]))
    return out, st


def _swap_list(lst, lead, chal):
    return [chal, lead] + [t for t in lst[1:] if t != chal]


def run_swap(final, S, lib, arm=C2_ARM, cap=None, guard=C2_LIB_GUARD, deadline=None):
    """Run the swap; only `arm`'s eligible entries fire (cap applied). guard=None disables."""
    cap = C2_CAP.get(arm, 25) if cap is None else cap
    fires, stats = {}, {}
    for a in ("a", "b"):
        e, s = _c2_neural(a, final, S, lib, guard, deadline)
        fires[a] = e[:cap]
        stats[a] = dict(s, eligible=len(e), fired=min(len(e), cap))
    sel = fires[arm]
    picks = {e["mid"]: (e["lead"], e["chal"]) for e in sel}
    new_final = {}
    for mid, lst in final.items():
        if mid not in picks:
            new_final[mid] = list(lst)
            continue
        lead, chal = picks[mid]
        L = [t for t in lst if t]
        assert L and L[0] == lead and chal in L[1:], (mid, lead, chal, L)
        new_final[mid] = _swap_list(L, lead, chal)
    audit = dict(arm=arm, cap=cap, guard=guard, stats=stats, fired=[dict(e) for e in sel],
                 changed=len(picks), written=len(picks))
    return new_final, audit


def _identity_lib_guard(final, lib_by_id, guard):
    """A1: per-query library_max of the CURRENT rank-1 candidate's own metric identity."""
    out = {}
    for mid, lst in final.items():
        if not lst:
            out[mid] = 0.0
            continue
        k = key(lst[0])
        out[mid] = float(lib_by_id.get(mid, {}).get(k, 0.0))
    return out

def weak_group(final, lib, ionization, pr, pu, bv, lib_tau=0.825):
    """Mirrors cell 56 `_weak_group`. pr/pu/bv map molecule_id -> ';'-joined rank list."""
    weak = set()
    for m, x in final.items():
        x0 = bv.get(m, ";".join(x))
        if (not lib.get(m, 0.0) >= lib_tau
                and _r1(pr.get(m, x0)) == _r1(pu.get(m, x0))
                and bool(str(ionization.get(m, "pos")).lower().startswith("pos"))):
            weak.add(m)
    return weak


def _r1(s):
    return s.split(";")[0]


def strat(final, snap, weak, group="weak", rank1_only=False):
    """Mirrors cell 57 `_strat`. rank1_only=True implements Experiment C1."""
    ids = list(final.keys())
    pick = {m for m in ids if (m in weak) == (group == "weak")}
    new = {}
    changed = r1_changed = missing = 0
    for m in ids:
        x = final[m]
        y = list(x)
        if m in pick:
            s = snap.get(m)
            s_list = [t for t in (s or "").split(";") if t][:25]
            if s_list:
                if rank1_only:
                    head = s_list[0]
                    y = [head] + [t for t in y if t != head]
                    y = y[:25]
                else:
                    y = s_list
            else:
                missing += 1
        new[m] = y
        changed += int(y != list(x))
        r1_changed += int((y or [None])[0] != (list(x) or [None])[0])
    return new, dict(group=group, snapshot=("rank1" if rank1_only else "full"),
                     molecules=len(ids), weak=len(weak), picked=len(pick),
                     changed=changed, rank1_changed=r1_changed, missing=missing)


def _neural_candidates(arm, final, S, lib, guard):
    """Return eligible challengers with full margin info (no capping). Used by Experiment B."""
    N = [S.get(n) or {} for n in _C2_NEURAL]
    ice, gl = S.get("_ice_out") or {}, S.get("_gl_out") or {}
    rows = []
    for mid, L0 in final.items():
        L = list(dict.fromkeys(L0[:25]))
        if len(L) < 2 or L[0] in _C2_BAD:
            continue
        di, dg = ice.get(mid) or {}, gl.get(mid) or {}
        has_i = any(v is not None for v in di.values())
        has_g = any(v is not None for v in dg.values())
        if (arm == "a") == (has_i or has_g):
            continue
        if guard is not None and lib.get(mid, 0.0) >= guard:
            continue
        N4 = [d.get(mid) or {} for d in N]
        if not all(N4):
            continue
        lead = L[0]
        fl = formula(lead)
        same = [s for s in L[1:] if s not in _C2_BAD and fl and formula(s) == fl]
        if not same:
            continue
        if arm == "a":
            M, lams = N4, _C2_LAMS_A
        elif has_i and has_g:
            M, lams = [di, dg] + N4, _C2_LAMS_6
        else:
            M, lams = [di if has_i else dg] + N4, _C2_LAMS_5
        Z = [_c2_z(L, d) for d in M]
        Zn = Z[len(M) - 4:]
        rl = [_c2_f(d.get(lead)) for d in N4]
        if not all(math.isfinite(x) for x in rl):
            continue
        kl = key(lead)
        if kl is None:
            continue
        for c in same:
            rc = [_c2_f(d.get(c)) for d in N4]
            if not all(math.isfinite(x) for x in rc) or not all(x > y for x, y in zip(rc, rl)):
                continue
            agreed = min(z[c] - z[lead] for z in Zn)
            fused = sum(l * ((z[c] if math.isfinite(z[c]) else 0.0) - (z[lead] if math.isfinite(z[lead]) else 0.0))
                        for l, z in zip(lams, Z))
            if not (math.isfinite(agreed) and math.isfinite(fused)):
                continue
            if key(c) is None or key(c) == kl:
                continue
            rows.append(dict(mid=mid, lead=lead, chal=c, rank=L.index(c) + 1,
                             agreed=agreed, fused=fused))
    return rows


def select_margin(rows, mode, margin_min=None):
    """Re-select challengers under a margin rule (Experiment B: B0/B1/B2)."""
    if mode == "min_margin":
        best = {}
        for r in rows:
            if r["mid"] not in best or r["agreed"] > best[r["mid"]]["agreed"] or (
                    r["agreed"] == best[r["mid"]]["agreed"] and r["fused"] > best[r["mid"]]["fused"]):
                best[r["mid"]] = r
        out = list(best.values())
        out.sort(key=lambda r: (-r["agreed"], -r["fused"], r["mid"]))
    elif mode == "threshold":
        keep = [r for r in rows if r["agreed"] >= (margin_min if margin_min is not None else 0.0)]
        best = {}
        for r in keep:
            if r["mid"] not in best or r["agreed"] > best[r["mid"]]["agreed"]:
                best[r["mid"]] = r
        out = list(best.values())
        out.sort(key=lambda r: (-r["agreed"], -r["fused"], r["mid"]))
    elif mode == "fused":
        best = {}
        for r in rows:
            if r["mid"] not in best or r["fused"] > best[r["mid"]]["fused"] or (
                    r["fused"] == best[r["mid"]]["fused"] and r["agreed"] > best[r["mid"]]["agreed"]):
                best[r["mid"]] = r
        out = list(best.values())
        out.sort(key=lambda r: (-r["fused"], -r["agreed"], r["mid"]))
    else:
        raise ValueError("unknown margin mode " + repr(mode))
    return out
