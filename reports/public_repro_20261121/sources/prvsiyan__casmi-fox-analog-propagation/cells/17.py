%%writefile foxnet/apex.py
"""External spectral-library rank-1 overlay ("APEX", stage S11 of the Fox CASMI notebook).

What the stage does
-------------------
Every test spectrum is compared with measured reference spectra from external libraries: same ion mode, precursor
within 10 ppm + 0.002 Da, sqrt-intensity cosine with greedy one-to-one peak pairing inside 0.015 Da. For a molecule
whose pipeline library match (``library_max`` in frozen_candidate_evidence.parquet) is below 0.90, the best
reference with at least 4 matched peaks and cosine >= 0.80 decides rank 1: its SMILES moves to the top if it is
listed, otherwise it is put in front and the list is cut to 25. There is no time budget and the stage also runs in
the fast commit. Two reference sources ("dual band") are read when attached:

* Source A, the extlib format (``ext_meta.parquet``, ``ext_mz.npy``, ``ext_in.npy`` float32 [N, 128], optional
  ``ext_mass.parquet``). The rebuilt GNPS dataset stores sqrt(intensity / max) and the cosine takes the square
  root again, so its references are effectively weighted by intensity^(1/4). That quirk is kept by default;
  ``undo_stored_sqrt=True`` squares the stored values first (our fix).
* Source B, MassBank harmonized ``spectra.parquet`` (rows of the CASMI subset and rows without SMILES dropped;
  precursor = exact mass +- 1.007276).

Known upstream quirk kept by default: candidates are matched by exact SMILES string, so a reference whose
structure equals a listed candidate under the metric key is inserted as a duplicate identity. ``dedup='inserted'``
(our fix) or ``dedup='changed'`` (sachchidanandadaki's rule) removes such duplicates by the metric key.

Whose idea this is
------------------
* The overlay: ozertuu (external-library rank-1 overlay), heliosli (direct-hit promotion rule), alexchilton
  (TAU 0.80), as shipped in ``taeyangg4/casmi26-lb-0-495-network-fr-p5-tail`` (notebook code Apache 2.0).
* Optional switches from ``sachchidanandadaki/casmi26`` (Apache 2.0): neutral-mass matching across adducts,
  band 2 (rank 2 for weaker matches), the fragment-only check (APEX_FRAG) and apex_hits.json.
* Libraries (licences of the attached datasets): ``taeyangg4/casmi26-extlib-gnps-full`` (CC BY-NC-SA 4.0; upstream
  GNPS CC0, MassBank per record, MoNA CC BY 4.0) in the format of Takumu Hata's extlib, and
  ``samartalwar/casmi-2026-spectral-library-massbankharmonized`` (CC BY-NC-SA 4.0).

Reimplemented for the Fox notebook (prvsiyan) from the stage contract; with default settings the answer file equals
the shipped cell's byte for byte, which the parity tests check.
"""
from __future__ import annotations

import csv
import glob
import json
import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

try:  # package import inside foxnet
    from . import core
except ImportError:  # loaded as a loose module next to core.py
    import core  # type: ignore

STAGE = 'apex'
VERSION = 'fox-apex-1.0'
PROTON = 1.007276
PRE_NAME = 'submission_pre_apex_extlib.csv'
AUDIT_NAME = 'apex_extlib_audit.json'
HITS_NAME = 'apex_hits.json'
# Exact adduct shifts of the neutral-mass switch (sachchidanandadaki's table) and the older substring rules.
ADDUCT_SHIFT = {'[M+H]+': 1.007276, '[M+NH4]+': 18.033826, '[M-H2O+H]+': -17.003288, '[M-2H2O+H]+': -35.013853,
                '[M+Na]+': 22.989221, '[M+K]+': 38.963158, '[M-H]-': -1.007276, '[M-H2O-H]-': -19.017841,
                '[M+CH2O2-H]-': 44.998203, '[M+Cl]-': 34.969401}
LEGACY_SHIFT = (('[M+Na]+', 22.989218), ('[M+K]+', 38.963158), ('[M+NH4]+', 18.033823), ('[M+HCOO]-', 44.998201))


@dataclass
class ApexSettings:
    """Switches of the overlay; the defaults are the shipped taeyangg4 cell."""
    min_cosine: float = 0.80           # TAU: rank-1 cosine (flexonafft v18: 0.75)
    min_peaks: int = 4                 # matched peaks needed
    library_guard: float = 0.90        # molecules with library_max >= this are left alone
    peak_tol: float = 0.015            # Da
    prec_ppm: float = 10.0             # precursor window: ppm ...
    prec_abs: float = 0.002            # ... plus Da
    undo_stored_sqrt: bool = False     # fix: square Source A intensities so the cosine takes one sqrt only
    dedup: str = 'off'                 # 'off' (upstream), 'inserted' (our fix) or 'changed' (sachchidanandadaki)
    neutral_mass: bool = False         # also reach references of other adducts via the neutral mass
    band2_min_cosine: Optional[float] = None   # rank 2 for a best match >= this when rank 1 is not taken (0.65)
    fragment_gate: bool = False        # APEX_FRAG: rank 1 also needs a precursor-free fragment cosine
    fragment_cut: float = 1.6          # Da below the precursor
    fragment_min_cosine: float = 0.70
    fragment_min_peaks: int = 3
    write_hits: bool = False           # write apex_hits.json (rank-1 hits still leading)
    max_seconds: Optional[float] = None  # optional budget; later molecules keep their lists

    @classmethod
    def sachchidanandadaki_c(cls, **extra) -> 'ApexSettings':
        """The pulled sachchidanandadaki 'variant C' cell (APEX_FRAG on, neutral mass and band 2 always on)."""
        base = dict(neutral_mass=True, band2_min_cosine=0.65, fragment_gate=True, dedup='changed', write_hits=True)
        base.update(extra)
        return cls(**base)


# ------------------------------------------------------------------------------------------------ spectra
def unit_sqrt(intensity: np.ndarray) -> np.ndarray:
    root = np.sqrt(intensity)
    return root / (np.linalg.norm(root) + 1e-12)


def paired_cosine(qmz, qamp, rmz, ramp, tol: float, need: int = 0) -> Tuple[float, int]:
    """Greedy one-to-one pairing of peaks within ``tol`` (largest product first, larger indices on ties).
    Inputs are sorted m/z and unit sqrt amplitudes. With ``need`` a pair that cannot reach that many matches
    returns (0.0, 0) early; callers ignore such pairs anyway."""
    if not len(qmz) or not len(rmz):
        return 0.0, 0
    lo = np.searchsorted(rmz, qmz - tol, 'left')
    hi = np.searchsorted(rmz, qmz + tol, 'right')
    span = hi - lo
    total = int(span.sum())
    if not total:
        return 0.0, 0
    if need and int((span > 0).sum()) < need:
        return 0.0, 0
    qi = np.repeat(np.arange(len(qmz)), span)
    ri = np.repeat(lo, span) + (np.arange(total) - np.repeat(np.cumsum(span) - span, span))
    if need and len(np.unique(ri)) < need:
        return 0.0, 0
    gain = qamp[qi] * ramp[ri]
    rank = np.lexsort((ri, qi, gain))[::-1]
    used_q = bytearray(len(qmz))
    used_r = bytearray(len(rmz))
    score, matched = 0.0, 0
    for a, b, g in zip(qi[rank].tolist(), ri[rank].tolist(), gain[rank].tolist()):
        if used_q[a] or used_r[b]:
            continue
        used_q[a] = used_r[b] = 1
        score += g
        matched += 1
    return float(score), matched


@dataclass
class Query:
    mz: np.ndarray
    amp: np.ndarray
    prec: float
    mode: int
    neutral: float
    frag_mz: np.ndarray
    frag_it: np.ndarray
    _frag_amp: Optional[np.ndarray] = None

    @property
    def frag_amp(self) -> np.ndarray:
        if self._frag_amp is None:
            self._frag_amp = unit_sqrt(self.frag_it)
        return self._frag_amp


def _neutral_mass(prec: float, mode: int, adduct: str) -> float:
    """Neutral mass as the neutral-mass switch computes it (exact table first, older substring rules second)."""
    guess = prec - PROTON if mode == 1 else prec + PROTON
    for text, shift in LEGACY_SHIFT:
        if text in adduct:
            guess = prec - shift
            break
    exact = ADDUCT_SHIFT.get(adduct.strip())
    return prec - exact if exact is not None else guess


def query_spectra(test, frag_cut: float) -> Dict[str, List[Query]]:
    """Every test row as a query (all molecules, file order): positive peaks up to precursor + 0.5 Da."""
    have_mode = 'ionization_mode' in test.columns
    have_adduct = 'adduct' in test.columns
    ids = test['molecule_id'].tolist()
    mzs = test['ms2_mzs'].tolist()
    its = test['ms2_normalized_intensities'].tolist()
    precs = test['precursor_mz'].tolist()
    modes = test['ionization_mode'].tolist() if have_mode else ['positive'] * len(ids)
    adducts = test['adduct'].tolist() if have_adduct else [''] * len(ids)
    found: Dict[str, List[Query]] = {}
    for mid, raw_mz, raw_it, raw_prec, raw_mode, raw_add in zip(ids, mzs, its, precs, modes, adducts):
        mz = np.asarray(raw_mz, dtype=np.float64)
        it = np.asarray(raw_it, dtype=np.float64)
        prec = float(raw_prec)
        mode = 1 if 'pos' in str(raw_mode).lower() else -1
        keep = (mz > 0) & (it > 0) & (mz <= prec + 0.5)
        mz, it = mz[keep], it[keep]
        order = np.argsort(mz)
        mz, it = mz[order], it[order]
        frag = mz < prec - frag_cut
        found.setdefault(str(mid), []).append(
            Query(mz, unit_sqrt(it), prec, mode, _neutral_mass(prec, mode, str(raw_add)), mz[frag], it[frag]))
    return found


# ------------------------------------------------------------------------------------------------ libraries
@dataclass
class References:
    """Reference spectra sorted by precursor (stable over load order: Source A rows, then Source B rows)."""
    mode: np.ndarray
    prec: np.ndarray
    neutral: np.ndarray
    smiles: List[str]
    mz: List[np.ndarray]
    it: List[np.ndarray]
    counts: Dict[str, int] = field(default_factory=dict)
    _amp: Dict[int, np.ndarray] = field(default_factory=dict)
    _frag: Dict[int, Tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    _nm_order: Optional[np.ndarray] = None
    _nm_sorted: Optional[np.ndarray] = None

    def __len__(self) -> int:
        return len(self.smiles)

    def amp(self, k: int) -> np.ndarray:
        if k not in self._amp:
            self._amp[k] = unit_sqrt(self.it[k])
        return self._amp[k]

    def fragments(self, k: int, cut: float):
        if k not in self._frag:
            keep = self.mz[k] < self.prec[k] - cut
            self._frag[k] = (self.mz[k][keep], unit_sqrt(self.it[k][keep]))
        return self._frag[k]

    def window(self, centre: float, ppm: float, extra: float) -> range:
        tol = centre * (ppm / 1e6) + extra
        return range(int(np.searchsorted(self.prec, centre - tol, 'left')),
                     int(np.searchsorted(self.prec, centre + tol, 'right')))

    def neutral_window(self, centre: float, ppm: float, extra: float) -> List[int]:
        if self._nm_order is None:
            usable = np.array([v if np.isfinite(v) else -1.0 for v in self.neutral.tolist()], dtype=float)
            self._nm_order = np.argsort(usable, kind='stable')
            self._nm_sorted = usable[self._nm_order]
        tol = centre * (ppm / 1e6) + extra
        a = np.searchsorted(self._nm_sorted, centre - tol, 'left')
        b = np.searchsorted(self._nm_sorted, centre + tol, 'right')
        return [int(k) for k in self._nm_order[a:b]]


def _shortest(inputs: str, name: str) -> Optional[str]:
    hits = sorted(glob.glob(str(inputs) + '/**/' + name, recursive=True), key=len)
    return hits[0] if hits else None


def _as_float(value):
    try:
        return float(value)
    except Exception:
        return None


def load_extlib(meta_path, mz_path, in_path, mass_path=None, *, undo_stored_sqrt: bool = False):
    """Source A rows as (mode, prec, mz, it, smiles, neutral) in meta order. Row label = array row; rows with
    fewer than 3 positive peaks, an unreadable precursor or an array row out of range are skipped."""
    import pandas as pd
    meta = pd.read_parquet(meta_path)
    mz_all = np.load(mz_path, mmap_mode='r')
    in_all = np.load(in_path, mmap_mode='r')
    extra = pd.read_parquet(mass_path) if mass_path else None
    if extra is not None and 'exact_mass' in extra.columns:
        meta['exact_mass'] = extra['exact_mass'].values
        meta = meta[meta['exact_mass'].notna() & (meta['exact_mass'] > 0)].copy()
    n = len(meta)
    labels = meta.index.tolist()
    modes = ([1 if 'pos' in str(v).lower() else -1 for v in meta['ionization_mode'].tolist()]
             if 'ionization_mode' in meta.columns else [1] * n)
    precs = [_as_float(v) for v in meta['precursor_mz'].tolist()]
    masses = [_as_float(v) for v in meta['exact_mass'].tolist()] if 'exact_mass' in meta.columns else None
    smiles = [str(v) for v in meta['normalized_smiles'].tolist()]
    rows = []
    limit = len(mz_all)
    for pos, label in enumerate(labels):
        prec = precs[pos]
        if prec is None:
            continue
        mode = modes[pos]
        if masses is None:
            neutral = prec - PROTON * mode
        else:
            neutral = masses[pos]
            if neutral is None:
                continue
        if not isinstance(label, (int, np.integer)):
            continue
        row = int(label)
        if not (-limit <= row < limit and -len(in_all) <= row < len(in_all)):
            continue
        try:
            mz = np.asarray(mz_all[row], dtype=np.float64)
            it = np.asarray(in_all[row], dtype=np.float64)
            keep = (mz > 0) & (it > 0)
            mz, it = mz[keep], it[keep]
        except Exception:
            continue
        if len(mz) < 3:
            continue
        order = np.argsort(mz)
        it = it[order]
        if undo_stored_sqrt:
            it = it * it
        rows.append((mode, prec, mz[order], it, smiles[pos], neutral))
    return rows


def load_massbank(path):
    """Source B rows (MassBank harmonized spectra.parquet): CASMI-subset rows and rows without SMILES dropped."""
    import pandas as pd
    table = pd.read_parquet(path, columns=['smiles', 'exact_mass', 'ion_mode', 'mzs', 'intensities',
                                           'is_casmi_subset'])
    table = table[(~table.is_casmi_subset.astype(bool)) & table.smiles.notna()]
    rows = []
    for smi, mass, ion, raw_mz, raw_it in zip(table['smiles'].tolist(), table['exact_mass'].tolist(),
                                              table['ion_mode'].tolist(), table['mzs'].tolist(),
                                              table['intensities'].tolist()):
        neutral = _as_float(mass)
        if neutral is None:
            continue
        mode = 1 if 'pos' in str(ion).lower() else -1
        try:
            mz = np.asarray(raw_mz, dtype=np.float64)
            it = np.asarray(raw_it, dtype=np.float64)
            keep = (mz > 0) & (it > 0)
            mz, it = mz[keep], it[keep]
        except Exception:
            continue
        if len(mz) < 3:
            continue
        order = np.argsort(mz)
        rows.append((mode, neutral + PROTON * mode, mz[order], it[order], str(smi), neutral))
    return rows


def gather_references(inputs, s: ApexSettings, log=print) -> References:
    """Both sources as the shipped cell finds them (shortest matching path per file; MassBank only when the
    chosen spectra.parquet path names massbank). A source that fails to load is skipped."""
    rows, counts = [], {}
    meta, mz, it, mass = (_shortest(inputs, n) for n in
                          ('ext_meta.parquet', 'ext_mz.npy', 'ext_in.npy', 'ext_mass.parquet'))
    if meta and mz and it:
        try:
            got = load_extlib(meta, mz, it, mass, undo_stored_sqrt=s.undo_stored_sqrt)
            rows.extend(got)
            counts['source_a'] = len(got)
        except Exception as error:
            log(f'[{STAGE}] source A not loaded: {error!r}'[:300])
    hits = sorted(glob.glob(str(inputs) + '/**/spectra.parquet', recursive=True),
                  key=lambda p: ('massbank' not in p.lower(), len(p)))
    if hits and 'massbank' in hits[0].lower():
        try:
            got = load_massbank(hits[0])
            rows.extend(got)
            counts['source_b'] = len(got)
        except Exception as error:
            log(f'[{STAGE}] source B not loaded: {error!r}'[:300])
    order = np.argsort(np.array([r[1] for r in rows], dtype=float), kind='stable') if rows else []
    rows = [rows[k] for k in order]
    return References(mode=np.array([r[0] for r in rows], dtype=np.int64),
                      prec=np.array([r[1] for r in rows], dtype=float),
                      neutral=np.array([np.nan if r[5] is None else r[5] for r in rows], dtype=float),
                      smiles=[r[4] for r in rows], mz=[r[2] for r in rows], it=[r[3] for r in rows],
                      counts=counts)


# ------------------------------------------------------------------------------------------------ decision
@lru_cache(maxsize=200_000)
def _plain_block(smiles: str):
    """First InChIKey block without tautomer handling; '' when RDKit parses but cannot make a key."""
    try:
        from rdkit import Chem, RDLogger
        RDLogger.DisableLog('rdApp.*')
        mol = Chem.MolFromSmiles(smiles)
        return Chem.MolToInchiKey(mol)[:14] if mol is not None else None
    except Exception:
        return None


def drop_repeated_identities(cands: List[str]) -> List[str]:
    """Keep the first SMILES of each metric key (unparsable SMILES are keyed by their text)."""
    seen, kept = set(), []
    for smi in cands:
        tag = core.metric_key(smi) or ('smiles:' + smi)
        if tag not in seen:
            seen.add(tag)
            kept.append(smi)
    return kept


@dataclass
class Match:
    cosine: float = 0.0
    peaks: int = 0
    smiles: Optional[str] = None
    frag: Tuple[float, float] = (-1.0, -1.0)    # (fragment cosine, full cosine) of the best rank-1 pass
    frag_smiles: Optional[str] = None


def best_reference(queries: List[Query], refs: References, s: ApexSettings) -> Match:
    """Scan every query of a molecule; the first reference with the highest cosine (and enough peaks) wins."""
    best = Match()
    for q in queries:
        pool = list(refs.window(q.prec, s.prec_ppm, s.prec_abs))
        if s.neutral_mass:
            inside = set(pool)
            pool += [k for k in refs.neutral_window(float(q.neutral), s.prec_ppm, s.prec_abs) if k not in inside]
        for k in pool:
            if refs.mode[k] != q.mode:
                continue
            cos, n = paired_cosine(q.mz, q.amp, refs.mz[k], refs.amp(k), s.peak_tol, need=s.min_peaks)
            if n < s.min_peaks:
                continue
            if cos > best.cosine:
                best.cosine, best.peaks, best.smiles = cos, n, refs.smiles[k]
            if s.fragment_gate and cos >= s.min_cosine:
                fmz, famp = refs.fragments(k, s.fragment_cut)
                fcos, fn = paired_cosine(q.frag_mz, q.frag_amp, fmz, famp, s.peak_tol,
                                         need=s.fragment_min_peaks)
                if fn >= s.fragment_min_peaks and fcos >= s.fragment_min_cosine and (fcos, cos) > best.frag:
                    best.frag, best.frag_smiles = (fcos, cos), refs.smiles[k]
    return best


def decide(cands: List[str], found: Match, s: ApexSettings, tally: dict):
    """New list for one molecule plus whether a structure was rank-1 promoted (for apex_hits.json)."""
    out, inserted = list(cands), False
    chosen = found.smiles
    rank1 = chosen is not None and found.cosine >= s.min_cosine
    if s.fragment_gate and rank1:
        if found.frag_smiles is not None:
            chosen = found.frag_smiles
        else:
            rank1 = False
            tally['frag_demoted'] += 1
    if rank1:
        tally['hits'] += 1
        if chosen in cands:
            out = [chosen] + [x for x in cands if x != chosen]
            tally['promoted'] += int(cands[0] != chosen)
        else:
            out = ([chosen] + cands)[:core.MAX_SLOTS]
            tally['promoted'] += 1
            inserted = True
    elif (s.band2_min_cosine is not None and chosen is not None and found.cosine >= s.band2_min_cosine
          and len(cands) >= 2):
        target = _plain_block(chosen)
        blocks = [_plain_block(x) for x in cands]
        if target is not None and target not in blocks[:2]:
            if target in blocks:
                rest = [x for x, b in zip(cands[1:], blocks[1:]) if b != target]
                out = [cands[0], cands[blocks.index(target)]] + rest
            else:
                out = ([cands[0], chosen] + cands[1:])[:core.MAX_SLOTS]
                inserted = True
            tally['band2_rank2'] += 1
    if (s.dedup == 'changed' and out != cands) or (s.dedup == 'inserted' and inserted):
        before = len(out)
        out = drop_repeated_identities(out)
        tally['dedup_removed'] += before - len(out)
    return out, (chosen if rank1 else None)


def library_strength(work: Path) -> Dict[str, float]:
    """First non-null library_max per molecule from frozen_candidate_evidence.parquet ({} if unreadable)."""
    path = work / 'frozen_candidate_evidence.parquet'
    if not path.exists():
        return {}
    try:
        import pandas as pd
        table = pd.read_parquet(path, columns=['molecule_id', 'library_max'])
        first = table.groupby('molecule_id', sort=False).library_max.first()
        return {str(m): float(v) for m, v in first.items()}
    except Exception:
        return {}


def _raw_rows(path: Path):
    """(molecule_id, raw smiles text) per data row, as the shipped cell's string-typed CSV read sees them."""
    with open(path, newline='', encoding='utf-8-sig') as handle:
        rows = [r for r in csv.reader(handle) if r]
    if not rows or rows[0][:2] != ['molecule_id', 'smiles'] or len(rows[0]) != 2:
        raise ValueError('unexpected answer header')
    return [(r[0], r[1] if len(r) > 1 else '') for r in rows[1:]]


def _write_rows(target: Path, rows, table, kept) -> None:
    tmp = target.with_suffix('.csv.tmp')
    with open(tmp, 'w', newline='') as handle:
        out = csv.writer(handle, lineterminator='\n')
        out.writerow(['molecule_id', 'smiles'])
        for (mid, _), cands in zip(rows, kept):
            out.writerow([mid, core.SEP.join(cands)])
    os.replace(tmp, target)


def run_stage(work, inputs, settings: Optional[ApexSettings] = None, *, log=print) -> dict:
    """Apply the overlay to ``work/submission.csv``; report skipped or failed work explicitly."""
    s = settings or ApexSettings()
    work = Path(work)
    started = time.monotonic()
    target = work / 'submission.csv'
    facts: dict = {}
    try:
        if not target.exists():
            log(f'[{STAGE}] submission.csv not found; overlay skipped')
            return {'status': 'skipped', 'reason': 'submission.csv absent'}
        rows = _raw_rows(target)
        shutil.copy(target, work / PRE_NAME)
        hits_path = work / HITS_NAME
        if s.write_hits and hits_path.exists():
            os.remove(hits_path)
        test_hits = sorted(glob.glob(str(inputs) + '/**/test.parquet', recursive=True),
                           key=lambda p: ('mass-spectra' not in p.lower(), len(p)))
        if not test_hits:
            log(f'[{STAGE}] test.parquet not found; overlay skipped')
            return {'status': 'skipped', 'reason': 'test.parquet absent'}
        import pandas as pd
        queries = query_spectra(pd.read_parquet(test_hits[0]), s.fragment_cut)
        strength = library_strength(work)
        refs = gather_references(inputs, s, log)
        if not len(refs):
            log(f'[{STAGE}] no external reference spectra; submission untouched')
            return {'status': 'skipped', 'reason': 'external reference spectra absent',
                    'references': refs.counts}
        tally = dict(hits=0, promoted=0, band2_rank2=0, frag_demoted=0, dedup_removed=0, out_of_time=0)
        leaders: Dict[str, str] = {}
        table, order, kept = {}, [], []
        for mid, raw in rows:
            cands = [x for x in raw.split(core.SEP) if x]
            new = list(cands)
            order.append(mid)
            try:
                over = s.max_seconds is not None and time.monotonic() - started > s.max_seconds
                if strength.get(mid, 0.0) >= s.library_guard or not queries.get(mid) or over:
                    tally['out_of_time'] += int(over)
                    table[mid] = raw.split(core.SEP)
                    continue
                new, leader = decide(cands, best_reference(queries[mid], refs, s), s, tally)
                if leader is not None:
                    leaders[mid] = leader
            except Exception:
                new = cands
                leaders.pop(mid, None)
            table[mid] = new if new else raw.split(core.SEP)
            kept.append(table[mid])
        if max(len(v) for v in table.values()) > core.MAX_SLOTS:
            raise ValueError('more than 25 guesses in a row')
        if len(set(order)) == len(order):
            core.write_answers(target, table, order)
        else:  # repeated ids: keep every row as the shipped cell does (invalid file, but not ours to fix)
            _write_rows(target, rows, table, kept)
        facts = dict(status='applied', molecules=len(rows), hits=tally['hits'], promoted=tally['promoted'])
        if s != ApexSettings():
            facts.update(band2_rank2=tally['band2_rank2'], tau2=s.band2_min_cosine, nm_match=s.neutral_mass,
                         frag_on=s.fragment_gate, frag_demoted=tally['frag_demoted'],
                         dedup_removed=tally['dedup_removed'], out_of_time=tally['out_of_time'],
                         settings=asdict(s))
        if s.write_hits:
            final_lead = {m: (table[m][0] if table[m] else '') for m in order}
            leaders = {m: x for m, x in leaders.items() if final_lead.get(m, '') == x}
            with open(str(hits_path) + '.tmp', 'w') as handle:
                json.dump(leaders, handle)
            os.replace(str(hits_path) + '.tmp', hits_path)
            facts['hits_exported'] = len(leaders)
        facts['references'] = refs.counts
        facts['elapsed_s'] = round(time.monotonic() - started, 1)
        with open(work / AUDIT_NAME, 'w') as handle:
            json.dump(facts, handle, indent=2)
        log(f'[{STAGE}] {facts["hits"]} library matches, {facts["promoted"]} rank-1 changes, '
            f'{facts["elapsed_s"]}s')
    except Exception as error:  # the answer file is written last, so it is unchanged here
        log(f'[{STAGE}] overlay failed ({error!r}); existing submission preserved'[:300])
        facts.update(status='failed', exception=repr(error)[:500])
    return facts


def run_with_context(ctx: 'core.RunContext', settings: Optional[ApexSettings] = None) -> dict:
    """Notebook entry: ``ctx.settings['apex']`` may hold ApexSettings fields."""
    if settings is None:
        settings = ApexSettings(**dict(ctx.get('apex', {}) or {}))
    facts = run_stage(ctx.work, ctx.inputs, settings)
    ctx.note(STAGE, **{k: facts.get(k) for k in ('status', 'hits', 'promoted', 'elapsed_s', 'exception')})
    return facts