%%writefile foxnet/network.py
"""Neighbour-network re-ranking of the answer lists (stage S10 of the Fox CASMI notebook).

What the stage does
-------------------
Test molecules whose consensus MS/MS spectra look alike under a precursor-shifted ("modified") cosine are joined
in a similarity graph. Every candidate of a molecule then collects support from structures the graph points at:
the leading guesses of its spectral neighbours and, optionally, known structures from the competition training
spectra ("train anchors"). Support is the Morgan-fingerprint Tanimoto similarity, weighted by the edge cosine to
the fourth power and, optionally, halved when the precursor gap between the two spectra is not a common chemical
edit. The answer order is blended with the support (z-scored -log rank plus lambda times z-scored support). The
shipped setting is arm "D" (anchors on, mass weighting on, two propagation steps) with the rank-1 lock "L1": the
leader of the plain network (no anchors, no mass weighting, one step) is put at rank 1 and the D order fills ranks
2-25. Any error, the 30-minute budget or the memory guard leaves submission.csv byte-for-byte unchanged.

Whose idea this is
------------------
* The N-1c neighbour network: analyticaobscura. Lambda 0.35: rogersjohnson.
* Arm D (train anchors, mass-edit weighting, two steps), the streaming anchor build and the rank-1 lock D-L1:
  taeyangg4, notebook ``taeyangg4/casmi26-lb-0-495-network-fr-p5-tail`` (Apache 2.0).
* Optional switches: the anchor count (mathleteutd, ``mathleteutd/casmi26-0-495-network-10-train-anchors``,
  Apache 2.0), in-edges for molecules without [M+H]+/[M-H]- spectra (sachchidanandadaki, ``sachchidanandadaki/casmi26``,
  Apache 2.0) and the off-edit factor / arm choice used by ozertuu.
* Data read: the competition test.parquet and train.parquet (competition data, CC BY-NC 4.0). No model weights.

Reimplemented for the Fox notebook (prvsiyan) from the stage contract; the behaviour (lists out, tie-breaking and
side files) is meant to equal the shipped D-L1 cell exactly, which the parity tests check.
"""
from __future__ import annotations

import csv
import io
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

try:  # package import inside foxnet
    from . import core
except ImportError:  # loaded as a loose module next to core.py
    import core  # type: ignore

STAGE = 'network'
VERSION = 'fox-network-1.0'
MAIN_ADDUCTS = ('[M+H]+', '[M-H]-')
PEAK_WINDOW = 0.0101        # Da, half-width of a fragment match in the shifted cosine
PRECURSOR_MARGIN = 1.5      # Da, fragments must sit this far below the precursor
KEEP_BINS = 120             # strongest 0.01 Da bins kept per consensus spectrum
EVIDENCE_DEPTH = 5          # leading guesses a neighbour lends as evidence
QUERY_BLOCK = 64            # queries per sparse prefilter product
# Common mass edits between related natural products (Da), as listed in the shipped cell.
EDIT_MASSES = (2.01565, 14.01565, 15.0109, 15.99491, 18.01056, 28.0313, 30.01056, 31.98983, 33.96103,
               42.01056, 43.98983, 68.0626, 79.95681, 86.00039, 104.02621, 132.04226, 146.03678,
               146.05791, 152.01096, 162.03169, 162.05282, 176.03209, 176.04734)
BACKUP_NAME = 'submission_pre_n035net.csv'
AUDIT_NAME = 'n035net_audit.json'


# ------------------------------------------------------------------------------------------------ settings
@dataclass
class NetworkSettings:
    """Switches of the stage. The defaults are the shipped arm D with the rank-1 lock (D-L1)."""
    lam: float = 0.35                 # weight of the network support against the current order
    anchors: int = 5                  # train structures kept per test spectrum (mathleteutd: 10, 20)
    use_anchors: bool = True          # arm D part A: train known-structure nodes
    mass_weighting: bool = True       # arm D part B: precursor-gap plausibility factor
    steps: int = 2                    # arm D part C: neighbours lend their step-1 order in step 2
    lock_leader: bool = True          # L1: rank 1 comes from the plain one-step network
    off_edit: float = 0.5             # edge factor when the precursor gap is no known edit (ozertuu: 0.35)
    cover_other_adducts: bool = False  # sachchidanandadaki NNET_COVER: in-edges from other adducts
    budget_s: float = 1800.0          # all-or-nothing time budget of the stage
    min_free_gb: float = 2.0          # memory guard during the anchor build (psutil available RAM)
    min_cosine: float = 0.6           # edge needs at least this cosine ...
    min_matches: int = 6              # ... over at least this many matched fragments
    rows_per_anchor: int = 8          # train rows pooled per (inchikey14, adduct)
    prefilter_keep: int = 100         # exact checks per query and adduct after the sparse prefilter
    batch_rows: int = 65536           # parquet rows per streamed peak batch

    @classmethod
    def arm(cls, name: str, **extra) -> 'NetworkSettings':
        """The upstream arm names: base, A (anchors), B (mass), C (two steps), D (all three)."""
        table = {'base': (False, False, 1), 'A': (True, False, 1), 'B': (False, True, 1),
                 'C': (False, False, 2), 'D': (True, True, 2), 'C_mass': (False, True, 2)}
        lib, mass, steps = table[name]
        return cls(use_anchors=lib, mass_weighting=mass, steps=steps, **extra)


class OutOfTime(TimeoutError):
    """Raised when the stage budget is used up; the caller keeps the input file."""


class Clock:
    def __init__(self, seconds: Optional[float]):
        self.until = None if seconds is None else time.monotonic() + float(seconds)

    def check(self) -> None:
        if self.until is not None and time.monotonic() >= self.until:
            raise OutOfTime('network budget used up')


def guard_memory(min_gb: float, where: str) -> None:
    """Stop the stage when too little RAM is left (no-op without psutil)."""
    if not min_gb:
        return
    try:
        import psutil
        free_gb = psutil.virtual_memory().available / 2 ** 30
    except Exception:
        return
    if free_gb < min_gb:
        raise MemoryError(f'network memory guard: {free_gb:.2f} GB available at {where}')


# ------------------------------------------------------------------------------------------------ spectra
class Peaks(NamedTuple):
    mz: np.ndarray        # ascending bin centres (Da)
    amp: np.ndarray       # sqrt intensity, unit length
    prec: float           # precursor m/z


def _rows_to_peaks(rows, lenient: bool):
    """Stack the peaks of several spectra, each scaled by its own maximum. Strict mode raises on any bad row
    (the whole stage then fails closed); lenient mode, used for the other-adduct cover, skips such rows."""
    mz_parts, w_parts = [], []
    for raw_mz, raw_w in rows:
        mz = np.asarray(raw_mz, dtype=float)
        w = np.asarray(raw_w, dtype=float)
        if lenient:
            if mz.ndim != 1 or len(mz) != len(w) or not len(mz):
                continue
            if not (np.isfinite(mz).all() and np.isfinite(w).all()) or (w < 0).any():
                continue
            top = float(w.max())
        else:
            if mz.ndim != 1 or w.ndim != 1 or len(mz) != len(w):
                raise ValueError('invalid peak dimensions')
            if not (np.isfinite(mz).all() and np.isfinite(w).all()) or (w < 0).any():
                raise ValueError('invalid peak values')
            top = float(w.max()) if len(w) else 1.0
        mz_parts.append(mz)
        w_parts.append(w / max(top, 1e-9))
    return mz_parts, w_parts


def _consensus(mz: np.ndarray, w: np.ndarray, prec: float) -> Optional[Peaks]:
    """Fragments below the precursor, 0.01 Da bins (maximum per bin), the strongest bins, sqrt + unit length."""
    below = mz < prec - PRECURSOR_MARGIN
    mz, w = mz[below], w[below]
    if not len(mz):
        return None
    grid, slot = np.unique(np.round(mz, 2), return_inverse=True)
    tallest = np.zeros(len(grid))
    np.maximum.at(tallest, slot, w)
    chosen = np.argsort(-tallest)[:KEEP_BINS]
    amp = np.sqrt(tallest[chosen])
    amp /= max(np.linalg.norm(amp), 1e-12)
    centres = grid[chosen]
    by_mass = np.argsort(centres)
    return Peaks(centres[by_mass], amp[by_mass], prec)


def molecule_spectra(test, wanted, clock: Clock, *, adducts=MAIN_ADDUCTS, exclude_main: bool = False,
                     lenient: bool = False) -> Dict[str, Dict[str, Peaks]]:
    """{molecule_id: {adduct: consensus Peaks}} for the wanted molecules.

    Default: the two main adducts, strict validation (any malformed spectrum or precursor raises).
    ``exclude_main=True, lenient=True`` gives the other-adduct spectra of the cover switch."""
    need = {'molecule_id', 'adduct', 'precursor_mz', 'ms2_mzs', 'ms2_normalized_intensities'}
    if not need.issubset(test.columns):
        raise ValueError('missing spectrum columns')
    import pandas as pd
    ids = test['molecule_id'].astype(str).to_numpy()
    add = test['adduct']
    known = add.notna().to_numpy()
    add_text = add.astype(str).to_numpy()
    in_main = np.isin(add_text, list(MAIN_ADDUCTS))
    use = known & (~in_main if exclude_main else in_main) & np.isin(ids, list(wanted))
    groups: Dict[Tuple[str, str], List[int]] = {}
    for row in np.flatnonzero(use):
        groups.setdefault((ids[row], add_text[row]), []).append(int(row))
    precursor = pd.to_numeric(test['precursor_mz'], errors='coerce').to_numpy(dtype=float)
    mz_col = test['ms2_mzs'].to_numpy()
    it_col = test['ms2_normalized_intensities'].to_numpy()
    found: Dict[str, Dict[str, Peaks]] = {}
    for (mid, adduct), rows in sorted(groups.items()):
        clock.check()
        prec = float(np.median(precursor[rows]))
        if not np.isfinite(prec):
            if lenient:
                continue
            raise ValueError('invalid precursor')
        mz_parts, w_parts = _rows_to_peaks(((mz_col[r], it_col[r]) for r in rows), lenient)
        if not mz_parts:
            continue
        spec = _consensus(np.concatenate(mz_parts), np.concatenate(w_parts), prec)
        if spec is not None:
            found.setdefault(mid, {})[adduct] = spec
    return found


def shifted_cosine(left: Peaks, right: Peaks, *, need: int = 0, floor: float = 0.0):
    """Greedy one-to-one fragment matching with and without the precursor shift.

    Returns (score, matches) or None when the pair cannot reach ``need`` matches or a score of ``floor``
    (an exact shortcut: callers only keep pairs above both bars)."""
    lm, la, lp = left
    rm, ra, rp = right
    if not len(lm) or not len(rm):
        return None if need or floor else (0.0, 0)
    width = len(rm)
    keys = []
    for shift in (0.0, lp - rp):
        lo = np.searchsorted(rm, lm - shift - PEAK_WINDOW)
        hi = np.searchsorted(rm, lm - shift + PEAK_WINDOW, side='right')
        span = hi - lo
        total = int(span.sum())
        if total:
            owner = np.repeat(np.arange(len(lm)), span)
            step = np.arange(total) - np.repeat(np.cumsum(span) - span, span)
            keys.append(owner * width + np.repeat(lo, span) + step)
    if not keys:
        return None if need or floor else (0.0, 0)
    pair = np.unique(np.concatenate(keys))          # one entry per (left, right) peak pair
    li, ri = pair // width, pair % width
    gain = la[li] * ra[ri]
    if need or floor:
        firsts = np.flatnonzero(np.r_[True, li[1:] != li[:-1]])
        if len(firsts) < need or len(np.unique(ri)) < need:
            return None
        if float(np.maximum.reduceat(gain, firsts).sum()) < floor - 1e-9:
            return None
    rank = np.lexsort((ri, li, gain))[::-1]          # largest product first; larger indices win ties
    taken_l = bytearray(len(lm))
    taken_r = bytearray(width)
    score, matched = 0.0, 0
    for a, b, g in zip(li[rank].tolist(), ri[rank].tolist(), gain[rank].tolist()):
        if taken_l[a] or taken_r[b]:
            continue
        taken_l[a] = taken_r[b] = 1
        score += g
        matched += 1
    return np.float64(score), matched


def spectral_graph(spectra, clock: Clock, s: NetworkSettings):
    """Undirected edges between test molecules: best cosine over shared adducts (sorted adduct order, first
    best wins). Returns ({id: [(neighbour, cosine), ...]}, {(lo_id, hi_id): (|gap|, prec_lo, prec_hi)})."""
    names = sorted(spectra)
    links: Dict[str, List[tuple]] = {}
    gaps: Dict[Tuple[str, str], tuple] = {}
    for pos, a in enumerate(names):
        clock.check()
        mine = spectra[a]
        for b in names[pos + 1:]:
            theirs = spectra[b]
            best = None
            for adduct in sorted(set(mine) & set(theirs)):
                got = shifted_cosine(mine[adduct], theirs[adduct], need=s.min_matches, floor=s.min_cosine)
                if got is None:
                    continue
                score, matched = got
                if matched >= s.min_matches and score >= s.min_cosine and (best is None or score > best[0]):
                    best = (score, adduct)
            if best is None:
                continue
            links.setdefault(a, []).append((b, best[0]))
            links.setdefault(b, []).append((a, best[0]))
            pa, pb = mine[best[1]].prec, theirs[best[1]].prec
            gaps[(a, b)] = (abs(pa - pb), pa, pb)
    return links, gaps


def other_adduct_links(test, lists, spectra, clock: Clock, s: NetworkSettings):
    """Cover switch: directed in-edges for molecules without a main-adduct spectrum, from spectra of their other
    adducts (same adduct on both sides, same match/cosine bars)."""
    bare = sorted(mid for mid in lists if mid not in spectra)
    facts = dict(cover_uncovered=len(bare), cover_with_edges=0, cover_edges=0)
    if not bare:
        return {}, {}, facts
    extra = molecule_spectra(test, set(lists), clock, exclude_main=True, lenient=True)
    links: Dict[str, List[tuple]] = {}
    gaps: Dict[Tuple[str, str], tuple] = {}
    for u in bare:
        if u not in extra:
            continue
        for v in sorted(extra):
            if v == u:
                continue
            best = None
            for adduct in sorted(set(extra[u]) & set(extra[v])):
                got = shifted_cosine(extra[u][adduct], extra[v][adduct], need=s.min_matches, floor=s.min_cosine)
                if got is None:
                    continue
                score, matched = got
                if matched >= s.min_matches and score >= s.min_cosine and (best is None or score > best[0]):
                    best = (score, extra[u][adduct].prec, extra[v][adduct].prec)
            if best is None:
                continue
            links.setdefault(u, []).append((v, best[0]))
            first, second = (best[1], best[2]) if u < v else (best[2], best[1])
            gaps.setdefault((min(u, v), max(u, v)), (abs(first - second), first, second))
    facts.update(cover_with_edges=len(links), cover_edges=sum(len(x) for x in links.values()))
    return links, gaps, facts


# ------------------------------------------------------------------------------------------------ train anchors
@dataclass
class AnchorShelf:
    """Consensus spectra of one adduct: group k owns bins[offsets[k]:offsets[k+1]]."""
    offsets: np.ndarray
    bins: np.ndarray          # int64, 0.01 Da units
    amps: np.ndarray
    precursors: np.ndarray
    keys: np.ndarray          # inchikey14 per group (object)

    def peaks(self, k: int) -> Peaks:
        a, b = self.offsets[k], self.offsets[k + 1]
        return Peaks(self.bins[a:b] / 100.0, self.amps[a:b], float(self.precursors[k]))


def _first_appearance_rank(group: np.ndarray) -> np.ndarray:
    """0, 1, 2 ... per group value in row order."""
    if not len(group):
        return np.zeros(0, dtype=np.int64)
    order = np.argsort(group, kind='stable')
    ordered = group[order]
    head = np.r_[True, ordered[1:] != ordered[:-1]]
    start = np.maximum.accumulate(np.where(head, np.arange(len(ordered)), 0))
    rank = np.empty(len(group), dtype=np.int64)
    rank[order] = np.arange(len(ordered)) - start
    return rank


def _segment_medians(values: np.ndarray, group: np.ndarray):
    """Median per group (mean of the two middle values for even counts)."""
    order = np.lexsort((values, group))
    g, v = group[order], values[order]
    head = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    size = np.diff(np.r_[head, len(g)])
    mid = head + size // 2
    med = v[mid].copy()
    even = size % 2 == 0
    med[even] = (v[mid[even] - 1] + v[mid[even]]) / 2
    return g[head], med


def _reduce_groups(mz, w, g, centre):
    """Finished groups -> (group, bin, amplitude): fragments below the group precursor, maximum per 0.01 Da bin,
    the strongest bins first (lower bin on ties), sqrt, unit length summed strongest-first."""
    below = mz < centre[g] - PRECURSOR_MARGIN
    mz, w, g = mz[below], w[below], g[below]
    if not len(mz):
        return g, g.copy(), w
    cell = np.rint(np.round(mz, 2) * 100).astype(np.int64)
    by_cell = np.lexsort((cell, g))
    g, cell, w = g[by_cell], cell[by_cell], w[by_cell]
    head = np.flatnonzero(np.r_[True, (g[1:] != g[:-1]) | (cell[1:] != cell[:-1])])
    tallest = np.maximum.reduceat(w, head)
    g, cell = g[head], cell[head]
    by_height = np.lexsort((cell, -tallest, g))
    g, cell, tallest = g[by_height], cell[by_height], tallest[by_height]
    lead = np.r_[True, g[1:] != g[:-1]]
    place = np.arange(len(g)) - np.maximum.accumulate(np.where(lead, np.arange(len(g)), 0))
    keep = place < KEEP_BINS
    g, cell, amp = g[keep], cell[keep], np.sqrt(tallest[keep])
    _, slot = np.unique(g, return_inverse=True)
    length = np.sqrt(np.bincount(slot, weights=amp * amp))   # summed strongest-first, like the shipped cell
    return g, cell, amp / np.maximum(length[slot], 1e-12)


def load_train_anchors(path, s: NetworkSettings, clock: Clock):
    """Consensus spectra per (inchikey14, adduct) from train.parquet, streamed in two passes.

    Pass 1 reads the light columns: groups in first-appearance order, the first ``rows_per_anchor`` rows of a
    group with a finite precursor become its pooled rows. Pass 2 streams the peak lists in batches and reduces a
    group as soon as its last pooled row has been read, so memory stays at a few GB on the full file."""
    import pandas as pd
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    guard_memory(s.min_free_gb, 'anchor build start')
    main = pa.array(list(MAIN_ADDUCTS))
    light = pq.read_table(path, columns=['inchikey14', 'normalized_smiles', 'adduct', 'precursor_mz'],
                          use_threads=False)
    clock.check()
    light = light.filter(pc.is_in(light.column('adduct'), value_set=main))
    n_rows = light.num_rows
    ik = light.column('inchikey14').combine_chunks()
    named = np.asarray(pc.fill_null(pc.greater(pc.utf8_length(ik), 0), False))
    ik_code = np.asarray(pc.fill_null(pc.dictionary_encode(ik).indices, -1)).astype(np.int64)
    neg = np.asarray(pc.equal(light.column('adduct'), MAIN_ADDUCTS[1])).astype(np.int64)
    group = np.full(n_rows, -1, dtype=np.int64)
    if named.any():
        group[named] = pd.factorize(ik_code[named] * 2 + neg[named], sort=False)[0]
    n_groups = int(group.max()) + 1 if n_rows else 0
    prec_row = light.column('precursor_mz').to_numpy().astype(float)
    pooled = (group >= 0) & (_first_appearance_rank(group) < s.rows_per_anchor) & np.isfinite(prec_row)
    last_pool = np.full(n_groups, -1, dtype=np.int64)
    np.maximum.at(last_pool, group[pooled], np.flatnonzero(pooled))
    first_row = np.full(n_groups, n_rows, dtype=np.int64)
    np.minimum.at(first_row, group[group >= 0], np.flatnonzero(group >= 0))
    ik_text = np.asarray(ik.to_pylist(), dtype=object)
    centre = np.full(n_groups, np.nan)
    waiting = {'mz': [], 'w': [], 'g': [], 'p': [], 'pg': []}
    pieces = []
    seen = 0
    reader = pq.ParquetFile(path)
    for batch in reader.iter_batches(batch_size=s.batch_rows, use_threads=False,
                                     columns=['adduct', 'ms2_mzs', 'ms2_normalized_intensities']):
        clock.check()
        guard_memory(s.min_free_gb, 'anchor peaks')
        part = pa.Table.from_batches([batch])
        part = part.filter(pc.is_in(part.column('adduct'), value_set=main))
        lo, hi = seen, seen + part.num_rows
        seen = hi
        if hi > lo:
            mz_list = part.column('ms2_mzs').combine_chunks()
            it_list = part.column('ms2_normalized_intensities').combine_chunks()
            len_mz = np.asarray(pc.fill_null(pc.list_value_length(mz_list), 0)).astype(np.int64)
            len_it = np.asarray(pc.fill_null(pc.list_value_length(it_list), 0)).astype(np.int64)
            if (len_mz != len_it).any() or len(pc.list_flatten(mz_list)) != len(pc.list_flatten(it_list)):
                raise ValueError('train peak arrays misaligned')
            picked = pooled[lo:hi]
            if picked.any():
                mask = pa.array(picked)
                sub_len = len_mz[picked]
                flat_mz = pc.list_flatten(mz_list.filter(mask)).to_numpy(zero_copy_only=False).astype(float)
                flat_it = pc.list_flatten(it_list.filter(mask)).to_numpy(zero_copy_only=False).astype(float)
                owner = np.repeat(np.arange(len(sub_len)), sub_len)
                broken = ~np.isfinite(flat_mz) | ~np.isfinite(flat_it) | (flat_it < 0)
                bad_row = np.bincount(owner[broken], minlength=len(sub_len)) > 0
                peak_top = np.zeros(len(sub_len))
                full = sub_len > 0
                if full.any():
                    peak_top[full] = np.maximum.reduceat(flat_it, (np.cumsum(sub_len) - sub_len)[full])
                rows_here = np.flatnonzero(picked) + lo
                good_row = ~bad_row
                keep_peak = good_row[owner]
                own = owner[keep_peak]
                waiting['mz'].append(flat_mz[keep_peak])
                waiting['w'].append(flat_it[keep_peak] / np.maximum(peak_top[own], 1e-9))
                waiting['g'].append(group[rows_here][own])
                waiting['p'].append(prec_row[rows_here[good_row]])
                waiting['pg'].append(group[rows_here[good_row]])
        if not waiting['pg']:
            continue
        stack = {k: np.concatenate(v) for k, v in waiting.items()}
        rows_done = last_pool[stack['pg']] < hi
        if rows_done.any():
            ids, med = _segment_medians(stack['p'][rows_done], stack['pg'][rows_done])
            centre[ids] = med
        peaks_done = last_pool[stack['g']] < hi
        if peaks_done.any():
            pieces.append(_reduce_groups(stack['mz'][peaks_done], stack['w'][peaks_done],
                                         stack['g'][peaks_done], centre))
        for key, done in (('mz', peaks_done), ('w', peaks_done), ('g', peaks_done),
                          ('p', rows_done), ('pg', rows_done)):
            rest = stack[key][~done]
            waiting[key] = [rest] if len(rest) else []
    if seen != n_rows or any(waiting.values()):
        raise ValueError('train batches did not cover every row')
    clock.check()
    if pieces:
        g_all = np.concatenate([p[0] for p in pieces])
        bin_all = np.concatenate([p[1] for p in pieces])
        amp_all = np.concatenate([p[2] for p in pieces])
    else:
        g_all = bin_all = np.zeros(0, dtype=np.int64)
        amp_all = np.zeros(0)
    tidy = np.lexsort((bin_all, g_all))
    g_all, bin_all, amp_all = g_all[tidy], bin_all[tidy], amp_all[tidy]
    sizes = np.bincount(g_all, minlength=n_groups)
    present = np.flatnonzero(sizes > 0)
    head_row = first_row[present]
    adduct_of = np.where(neg[head_row] == 1, MAIN_ADDUCTS[1], MAIN_ADDUCTS[0])
    shelves = {}
    for adduct in MAIN_ADDUCTS:
        mine = present[adduct_of == adduct]
        chosen = np.isin(g_all, mine)
        shelves[adduct] = AnchorShelf(offsets=np.r_[0, np.cumsum(sizes[mine])], bins=bin_all[chosen],
                                      amps=amp_all[chosen], precursors=centre[mine],
                                      keys=np.asarray([ik_text[r] for r in first_row[mine]], dtype=object))
    smiles_head = light.column('normalized_smiles').take(pa.array(head_row)).to_pylist()
    structures: Dict[str, str] = {}
    for r, smi in zip(head_row, smiles_head):
        name = ik_text[r]
        if name not in structures and isinstance(smi, str) and smi:
            structures[name] = smi
    return shelves, structures


def _sparse(rows, cols, vals, shape):
    from scipy import sparse
    return sparse.csr_matrix((vals, (rows, cols)), shape=shape)


def anchor_candidates(spectra, shelves, s: NetworkSettings, clock: Clock):
    """Exact shifted-cosine links from each test spectrum to train anchors of the same adduct. A sparse prefilter
    (fragment bins +-1 and neutral-loss bins +-2) picks at most ``prefilter_keep`` anchors per query; the exact
    cosine then needs ``min_matches`` and ``min_cosine``. Returns (query, ik, adduct, cos, matches, qprec, lprec)."""
    found = []
    floor = s.min_cosine - 1e-9
    for adduct in MAIN_ADDUCTS:
        shelf = shelves.get(adduct)
        if shelf is None:
            continue
        n_lib = len(shelf.precursors)
        queries = sorted(mid for mid in spectra if adduct in spectra[mid])
        if not n_lib or not queries:
            continue
        per_group = np.diff(shelf.offsets)
        owner = np.repeat(np.arange(n_lib), per_group)
        frag = shelf.bins
        loss = np.rint((np.repeat(shelf.precursors, per_group) - frag / 100.0) * 100).astype(np.int64)
        q_frag = [np.rint(np.asarray(spectra[q][adduct].mz) * 100).astype(np.int64) for q in queries]
        q_loss = [np.rint((spectra[q][adduct].prec - np.asarray(spectra[q][adduct].mz)) * 100).astype(np.int64)
                  for q in queries]
        top = max(frag.max(initial=0), loss.max(initial=0), max(x.max(initial=0) for x in q_frag),
                  max(x.max(initial=0) for x in q_loss))
        width = int(top) + 4
        loss = np.clip(loss, 0, width - 1)
        lib_frag = _sparse(owner, frag, shelf.amps, (n_lib, width)).T.tocsr()
        lib_loss = _sparse(owner, loss, shelf.amps, (n_lib, width)).T.tocsr()
        for first in range(0, len(queries), QUERY_BLOCK):
            clock.check()
            block = list(range(first, min(first + QUERY_BLOCK, len(queries))))
            f_rows, f_cols, f_vals, l_rows, l_cols, l_vals = [], [], [], [], [], []
            for row, qi in enumerate(block):
                amp = np.asarray(spectra[queries[qi]][adduct].amp)
                tag = np.full(len(amp), row)
                for off in (-1, 0, 1):
                    f_rows.append(tag)
                    f_cols.append(q_frag[qi] + off)
                    f_vals.append(amp)
                for off in (-2, -1, 0, 1, 2):
                    l_rows.append(tag)
                    l_cols.append(np.clip(q_loss[qi] + off, 0, width - 1))
                    l_vals.append(amp)
            shape = (len(block), width)
            q_f = _sparse(np.concatenate(f_rows), np.clip(np.concatenate(f_cols), 0, width - 1),
                          np.concatenate(f_vals), shape)
            q_l = _sparse(np.concatenate(l_rows), np.concatenate(l_cols), np.concatenate(l_vals), shape)
            rough = (q_f @ lib_frag + q_l @ lib_loss).toarray()
            for row, qi in enumerate(block):
                name = queries[qi]
                line = rough[row]
                near = np.flatnonzero(line >= floor)
                if len(near) > s.prefilter_keep:
                    near = near[np.lexsort((near, -line[near]))[:s.prefilter_keep]]
                mine = spectra[name][adduct]
                for k in np.sort(near).tolist():
                    clock.check()
                    other = shelf.peaks(k)
                    got = shifted_cosine(mine, other, need=s.min_matches, floor=s.min_cosine)
                    if got is None:
                        continue
                    score, matched = got
                    if matched >= s.min_matches and score >= s.min_cosine:
                        found.append((name, str(shelf.keys[k]), adduct, float(score), int(matched),
                                      float(mine.prec), float(other.prec)))
    return found


def strongest_anchors(found, count: int):
    """Per query: best cosine per structure (the first adduct in sorted order wins ties), then the ``count``
    best structures by (-cosine, inchikey14). Values: (ik, cosine, |gap|, qprec, lprec)."""
    per_query: Dict[str, Dict[str, tuple]] = {}
    for name, ik, adduct, score, _, qprec, lprec in found:
        slot = per_query.setdefault(name, {})
        old = slot.get(ik)
        if old is None or score > old[0] or (score == old[0] and adduct < old[1]):
            slot[ik] = (score, adduct, qprec, lprec)
    chosen = {}
    for name, slot in per_query.items():
        ranked = sorted(slot.items(), key=lambda kv: (-kv[1][0], kv[0]))[:count]
        chosen[name] = [(ik, v[0], abs(v[2] - v[3]), v[2], v[3]) for ik, v in ranked]
    return chosen


# ------------------------------------------------------------------------------------------------ scoring
def gap_is_edit(gap: float, pa: float, pb: float) -> bool:
    """Precursor gap equal to zero or to a common edit mass, within max(0.01 Da, 10 ppm)."""
    tol = max(0.01, 1e-05 * max(pa, pb))
    gap = abs(gap)
    return gap <= tol or any(abs(gap - edit) <= tol for edit in EDIT_MASSES)


class Prints:
    """Morgan radius-2 2048-bit fingerprints, cached per SMILES (None when RDKit cannot parse it)."""

    def __init__(self):
        from rdkit import Chem, DataStructs
        from rdkit.Chem import rdFingerprintGenerator
        self._parse = Chem.MolFromSmiles
        self.bulk = DataStructs.BulkTanimotoSimilarity
        self._gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
        self._memo: Dict[str, object] = {}

    def __call__(self, smiles: str):
        if smiles not in self._memo:
            mol = self._parse(smiles)
            self._memo[smiles] = self._gen.GetFingerprint(mol) if mol is not None else None
        return self._memo[smiles]


def neighbour_support(lists, links, evidence, anchors, structures, gaps, s: NetworkSettings, mass: bool,
                      prints: Prints, clock: Clock):
    """Support per candidate: sum over edges of weight x sum over lent structures of share x Tanimoto."""
    out = {}
    for mid, cands in lists.items():
        clock.check()
        near = links.get(mid) or ()
        known = anchors.get(mid) or ()
        if len(cands) < 2 or not (near or known):
            continue
        votes = []
        for other, cosine in near:
            lent = evidence.get(other, [])[:EVIDENCE_DEPTH]
            share = 1.0 / np.arange(1, len(lent) + 1)
            if len(lent):
                share /= share.sum()
            weight = cosine ** 4
            if mass and not gap_is_edit(*gaps[(min(mid, other), max(mid, other))]):
                weight = weight * s.off_edit
            votes.append((weight, [(prints(x), w) for x, w in zip(lent, share)]))
        for ik, cosine, gap, qprec, lprec in known:
            weight = cosine ** 4
            if mass and not gap_is_edit(gap, qprec, lprec):
                weight = weight * s.off_edit
            votes.append((weight, [(prints(structures[ik]), 1.0)]))
        total = np.zeros(len(cands), dtype=float)
        mine = [prints(x) for x in cands]
        live = [i for i, f in enumerate(mine) if f is not None]
        if live:
            live_prints = [mine[i] for i in live]
            for weight, lent in votes:
                acc = None
                for fp, share_w in lent:
                    if fp is None:
                        continue
                    part = share_w * np.asarray(prints.bulk(fp, live_prints), dtype=float)
                    acc = part if acc is None else acc + part
                if acc is not None:
                    total[live] += weight * acc
        out[mid] = total
    return out


def blend(lists, support, lam: float):
    """New order per scored molecule: stable descending z(-log rank) + lam z(support)."""
    if not np.isfinite(lam) or lam < 0:
        raise ValueError('invalid lambda')
    out = {}
    for mid, cands in lists.items():
        order = list(cands)
        if lam and mid in support and len(order) > 1:
            vals = np.asarray(support[mid], dtype=float)
            if vals.shape != (len(order),) or not np.isfinite(vals).all():
                raise ValueError('invalid neighbour scores')
            prior = -np.log(np.arange(1, len(order) + 1))
            zp = (prior - prior.mean()) / (prior.std() + 1e-9)
            zs = (vals - vals.mean()) / (vals.std() + 1e-9)
            order = [order[k] for k in np.argsort(-(zp + lam * zs), kind='stable')]
        out[mid] = order
    return out


def propagate(lists, links, s: NetworkSettings, *, steps: int, anchors=None, structures=None, gaps=None,
              mass: bool = False, prints: Optional[Prints] = None, clock: Optional[Clock] = None):
    """Step 1 lends the input lists; each further step lends the previous output, always re-ranking the input."""
    prints = prints or Prints()
    clock = clock or Clock(None)
    anchors = anchors or {}
    lent = lists
    out = lists
    for _ in range(max(int(steps), 1)):
        support = neighbour_support(lists, links, lent, anchors, structures or {}, gaps or {}, s, mass,
                                    prints, clock)
        out = blend(lists, support, s.lam)
        lent = out
    return out


def pin_leader(base, arm):
    """Rank 1 from ``base``; the arm order (without that structure) fills the remaining ranks."""
    out = {}
    for mid, cands in arm.items():
        if sorted(base[mid]) != sorted(cands):
            raise ValueError('lock: base and arm lists are not permutations')
        lead = base[mid][0]
        out[mid] = [lead] + [x for x in cands if x != lead]
    return out


def rerank_lists(lists, test, train_path, s: NetworkSettings, clock: Clock, facts: dict):
    """The whole stage on in-memory lists; ``facts`` receives the audit counts."""
    spectra = molecule_spectra(test, set(lists), clock)
    links, gaps = spectral_graph(spectra, clock, s)
    anchors, structures = {}, {}
    if s.use_anchors:
        if train_path is None:
            raise FileNotFoundError('train.parquet absent')
        shelves, structures = load_train_anchors(train_path, s, clock)
        guard_memory(s.min_free_gb, 'anchor edges')
        found = anchor_candidates(spectra, shelves, s, clock)
        anchors = strongest_anchors(found, s.anchors)
        facts.update(library=dict(raw_edges=len(found),
                                  library_entries={a: int(len(shelves[a].precursors)) for a in shelves}),
                     with_library_neighbours=len(anchors),
                     library_edges=sum(len(v) for v in anchors.values()))
    if s.cover_other_adducts:
        extra, extra_gaps, cover = other_adduct_links(test, lists, spectra, clock, s)
        facts.update(cover)
        for u, edges in extra.items():
            links.setdefault(u, []).extend(edges)
        for key, val in extra_gaps.items():
            gaps.setdefault(key, val)
    prints = Prints()
    out = propagate(lists, links, s, steps=s.steps, anchors=anchors, structures=structures, gaps=gaps,
                    mass=s.mass_weighting, prints=prints, clock=clock)
    if s.lock_leader:
        plain = propagate(lists, links, s, steps=1, gaps=gaps, prints=prints, clock=clock)
        facts.update(lock_moved_to_rank2=sum(out[m][0] != plain[m][0] for m in lists),
                     base_top1_changed=sum(plain[m][0] != lists[m][0] for m in lists))
        out = pin_leader(plain, out)
    facts.update(molecules=len(lists), with_spectra=len(spectra), with_neighbours=len(links),
                 edges=sum(len(v) for v in links.values()) // 2,
                 changed_lists=sum(out[m] != lists[m] for m in lists),
                 top1_changed=sum(out[m][0] != lists[m][0] for m in lists))
    return out


# ------------------------------------------------------------------------------------------------ files
def locate(inputs, name: str) -> Optional[Path]:
    """The input file the shipped cell would pick: competition-looking paths ('mass-spectra') first, then the
    shortest path."""
    hits = sorted(Path(inputs).rglob(name), key=lambda p: ('mass-spectra' not in str(p).lower(), len(str(p))))
    return hits[0] if hits else None


def strict_lists(raw: bytes):
    """Parse answer bytes, refusing anything the stage must not touch (bad header, repeated ids, 0 or >25
    guesses, blank guesses). Returns (lists, order) via the shared reader."""
    rows = list(csv.reader(io.StringIO(raw.decode('utf-8'), newline='')))
    if len(rows) < 2 or rows[0] != ['molecule_id', 'smiles']:
        raise ValueError('invalid submission header or no rows')
    seen = set()
    for row in rows[1:]:
        if len(row) != 2 or not row[0] or row[0] in seen:
            raise ValueError('invalid or repeated molecule id')
        seen.add(row[0])
        parts = row[1].split(core.SEP)
        if not 1 <= len(parts) <= core.MAX_SLOTS or any(not p.strip() for p in parts):
            raise ValueError('invalid candidate list')
    return {row[0]: row[1].split(core.SEP) for row in rows[1:]}, [row[0] for row in rows[1:]]


def run_stage(work, inputs, settings: Optional[NetworkSettings] = None, *, pipeline_done: bool = True,
              enabled: bool = True, test_path=None, train_path=None) -> dict:
    """Run the stage on ``work/submission.csv``. Never raises; returns (and writes) the audit."""
    s = settings or NetworkSettings()
    work = Path(work)
    started = time.monotonic()
    facts = dict(version=VERSION, settings=asdict(s), status='started')
    target = work / 'submission.csv'
    try:
        if not enabled or s.lam == 0:
            facts['status'] = 'disabled'
        elif not pipeline_done:
            facts['status'] = 'fast commit: original bytes kept'
        else:
            clock = Clock(s.budget_s)
            clock.check()
            before = target.read_bytes()
            lists, order = strict_lists(before)
            test_file = Path(test_path) if test_path else locate(inputs, 'test.parquet')
            if test_file is None:
                raise FileNotFoundError('test.parquet absent')
            import pandas as pd
            test = pd.read_parquet(test_file)
            if not set(lists) <= set(test['molecule_id'].astype(str)):
                raise ValueError('spectrum molecule ids missing')
            train_file = None
            if s.use_anchors:
                train_file = Path(train_path) if train_path else locate(inputs, 'train.parquet')
            out = rerank_lists(lists, test, train_file, s, clock, facts)
            clock.check()
            if facts['changed_lists']:
                if any(sorted(out[m]) != sorted(lists[m]) for m in order) or list(out) != order:
                    raise ValueError('candidate permutation check failed')
                problems = core.check_answers(out, order)
                if problems:
                    raise ValueError('answer check failed: ' + '; '.join(problems[:3]))
                if target.read_bytes() != before:
                    raise RuntimeError('submission changed concurrently')
                with (work / BACKUP_NAME).open('xb') as handle:
                    handle.write(before)
                clock.check()
                if target.read_bytes() != before:
                    raise RuntimeError('submission changed before commit')
                core.write_answers(target, out, order)
            facts['status'] = 'applied'
    except Exception as error:  # fail closed: the answer file is only replaced after every check passed
        facts.update(status='failed closed: original bytes kept', exception=repr(error)[:500])
    facts['elapsed_s'] = round(time.monotonic() - started, 3)
    try:
        with (work / AUDIT_NAME).open('w', encoding='utf-8', newline='\n') as handle:
            json.dump(facts, handle, ensure_ascii=False, indent=2, default=str)
            handle.write('\n')
    except Exception:
        pass
    return facts


def run_with_context(ctx: 'core.RunContext', settings: Optional[NetworkSettings] = None) -> dict:
    """Notebook entry: ``ctx.settings`` may hold 'pipeline_done' and a 'network' dict of NetworkSettings fields."""
    if settings is None:
        settings = NetworkSettings(**dict(ctx.get('network', {}) or {}))
    facts = run_stage(ctx.work, ctx.inputs, settings, pipeline_done=bool(ctx.get('pipeline_done', True)),
                      test_path=ctx.get('test_path'), train_path=ctx.get('train_path'))
    ctx.note(STAGE, **{k: facts.get(k) for k in ('status', 'changed_lists', 'top1_changed', 'elapsed_s')})
    return facts