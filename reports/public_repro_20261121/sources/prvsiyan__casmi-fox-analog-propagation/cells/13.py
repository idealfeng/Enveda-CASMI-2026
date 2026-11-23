%%writefile foxnet/fragcheck.py
"""Fragment check on the V2 order: may promote a better-explained same-formula isomer to rank 1 (stage S5).

What it does
    For every molecule of `variants/submission_V2.csv`, in file order and within a time budget, the leader is
    compared with the V2 candidates at ranks 2-6 that share its molecular formula. A contender takes rank 1 only
    when the untrained fragment scorer (foxnet.fragscore) says it explains clearly more intensity than the leader
    under both scoring settings and on most spectrum pairs, the neural scorer agrees, the candidate is supported by
    at least one retrieval channel or the spectrum simulators, and the leader's best library match is weak.
    The stage also retains the reference's few adjacent tail moves, so intermediate answer files match as well
    as the final predictions. The final layer (S8) reads only this stage's rank 1 and discards those tail moves.
    The rank-25 outsider replacement remains unreachable: it needs the last distinct listed candidate among
    the first 12. Outside candidates are still scored, because one that fails to parse makes the reference
    skip the whole molecule.

Whose idea
    Roman Tamrazov's Spectral Parallax fragment check (`parallax_physical.py`), as embedded and gated in taeyangg4's
    public notebook `taeyangg4/casmi26-lb-0-495-network-fr-p5-tail` (Apache 2.0), with busyaprime's gate patches.
    The fragment scorer is Huseyin Emre Aksoy's MetFrag-lite idea (Apache 2.0), see foxnet.fragscore.

Reimplemented for the Fox notebook (prvsiyan), Apache 2.0.

Public API
    fragment_check_stage(ctx, pipeline_done, enabled=True, post_seconds=1500, horizon_hours=8.55) -> dict
    run_fragment_check(work, comp, max_seconds=1500, allow_tail=True, allow_top=True) -> dict
    pick_spectra(frame, limit=12) -> list[dict]
    judge_molecule(mid, order, listed, outsiders, query, payload, store, allow_tail=True, allow_top=True)
        -> (new order, verdict dict)
Files read (in work): variants/submission_V2.csv, neural_candidate_features.parquet,
    outsider_neural_features.parquet (optional), effective_query_spectra.parquet, e004_candidate_inputs.json;
    comp/test.parquet. Written: submission.csv, spectral_parallax_audit.csv, spectral_parallax_report.json.
    On failure the stage wrapper copies submission_control_V2.csv (which holds CUSTOM) over submission.csv.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import time
import traceback
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

try:  # package import inside the notebook; plain import when the folder itself is on sys.path
    from . import core, fragscore
except ImportError:  # pragma: no cover
    import core  # type: ignore
    import fragscore  # type: ignore

# ------------------------------------------------------------------------------------------------ settings
POST_SECONDS = 1500          # PHYSICAL_POST_SECONDS in the reference configuration
HORIZON_HOURS = 8.55         # the check never runs past this much session time
MIN_LEFT_SECONDS = 180       # skip the check entirely with less time left than this
RESERVE_SECONDS = 120        # time kept back for the stages after it

SPECTRA_LIMIT = 12           # spectra per molecule
PEAK_LIMIT = 120             # strongest peaks kept per spectrum
MIN_PEAKS = 5                # spectra with fewer finite positive peaks are ignored
PER_BUCKET = 2               # spectra kept per (adduct, collision energy / 10) bucket
SCORED_HEAD = 12             # V2 ranks scored by the fragment model
OUTSIDE_MIN_LIST = 20        # outside candidates are scored only for lists at least this long
OUTSIDE_MAX = 8
FUSION_TOP = 3               # a fusion-overflow rank up to this many counts as support on its own
STORE_LIMIT = 35000          # fragment ladders kept in memory before the store is emptied


@dataclass(frozen=True)
class LeaderRule:
    """Thresholds of the rank-1 rule (values of the reference stage)."""
    library_ceiling: float = 0.87     # only when the leader's best library match is below this
    min_spectra: int = 3
    last_rank: int = 6                # contenders come from V2 ranks 2..last_rank
    tuned_floor: float = 0.27         # contender's TUNED score at least this
    tuned_gain: float = 0.095         # and this much above the leader's
    classic_gain: float = 0.028       # and this much above the leader's CLASSIC score
    pair_step: float = 0.025          # spectrum pairs where the contender beats the leader by this ...
    pair_share: float = 0.70          # ... must be at least this share of all pairs
    neural_gain_sd: float = 0.23      # neural score gain in units of the list's neural standard deviation
    cos_gain: float = 0.003
    fp_slack: float = 0.012
    support_rank: int = 5             # channel ranks 1..support_rank count as support
    simulator_drop: float = 0.35      # a simulator vote turns negative below leader - this
    neural_weight: float = 0.05       # winner = tuned gain + weights x (neural gain, simulator vote, supports)
    vote_weight: float = 0.025
    support_weight: float = 0.01


RULE = LeaderRule()


# ------------------------------------------------------------------------------------------------ small helpers
def _num(value, fallback=float('nan')) -> float:
    """float(value) when it is a finite number, else `fallback`."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return fallback
    return x if math.isfinite(x) else fallback


@lru_cache(maxsize=30000)
def formula_of(smiles) -> Optional[str]:
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdMolDescriptors
    RDLogger.DisableLog('rdApp.*')
    try:
        mol = Chem.MolFromSmiles(str(smiles))
        return rdMolDescriptors.CalcMolFormula(mol) if mol is not None else None
    except Exception:
        return None


def _field(row, name, fallback=None):
    """Attribute of a namedtuple row, `fallback` when the column is absent."""
    return getattr(row, name, fallback)


def pick_spectra(frame: pd.DataFrame, limit: int = SPECTRA_LIMIT) -> List[dict]:
    """Query spectra for the fragment scorer.

    Each spectrum keeps its strongest PEAK_LIMIT finite positive peaks (ordered by rising intensity, as the
    selection leaves them); spectra are grouped by (adduct, rounded collision energy / 10), the two with the most
    usable peaks of each group are kept (groups in sorted order), and at most `limit` spectra are returned.
    """
    groups: Dict[tuple, List[Tuple[int, dict]]] = {}
    for row in frame.itertuples(index=False):
        mz_all = np.asarray(row.ms2_mzs, dtype=float).ravel()
        it_all = np.asarray(row.ms2_normalized_intensities, dtype=float).ravel()
        n = min(len(mz_all), len(it_all))
        mz_all, it_all = mz_all[:n], it_all[:n]
        usable = np.isfinite(mz_all) & np.isfinite(it_all) & (it_all > 0)
        n_usable = int(usable.sum())
        if n_usable < MIN_PEAKS:
            continue
        mz_ok, it_ok = mz_all[usable], it_all[usable]
        strongest = np.argsort(it_ok)[-PEAK_LIMIT:]
        mz_sel, it_sel = mz_ok[strongest], it_ok[strongest]
        energy = _num(_field(row, 'collision_energy_ev', 30), 30.0)
        adduct = str(_field(row, 'adduct', '[M+H]+'))
        polarity = 1 if str(_field(row, 'ionization_mode', 'positive')).lower() == 'positive' else -1
        spectrum = {'mz': mz_sel, 'it': it_sel, 'adduct': adduct, 'mode': polarity,
                    'prec': _num(_field(row, 'precursor_mz', None), float(mz_sel.max()))}
        groups.setdefault((adduct, round(energy / 10)), []).append((n_usable, spectrum))
    chosen: List[dict] = []
    for key in sorted(groups):
        ranked = sorted(groups[key], key=lambda item: -item[0])     # stable: file order among equal counts
        chosen.extend(spectrum for _, spectrum in ranked[:PER_BUCKET])
    return chosen[:limit]


def source_ranks(payload: dict, mid: str, smiles: str) -> Dict[str, int]:
    """1-based position of `smiles` in each retrieval channel list of the frozen pipeline (0 = absent)."""
    lists = {
        'engine2': (payload.get('engine2', {}).get(mid) or {}).get('smiles') or [],
        'pubchem': (payload.get('pubchem', {}).get(mid) or {}).get('pc') or [],
        'main': payload.get('base_tail', {}).get(mid) or [],
        'fusion': payload.get('fusion_overflow', {}).get(mid) or [],
    }
    return {name: (seq.index(smiles) + 1 if smiles in seq else 0) for name, seq in lists.items()}


def _outside_candidates(order, outsiders, payload, mid, formula) -> List[str]:
    """Outside candidates scored alongside the head of the list: neural-scored, unlisted, same formula as the
    leader, and supported by two channels (or by a top fusion-overflow rank). Baseline-rank order, at most 8."""
    picked: List[str] = []
    for row in outsiders.sort_values('baseline_rank').itertuples(index=False):
        if not bool(row.neural_ok) or not bool(row.processed):
            continue
        smiles = str(row.smiles)
        if smiles in order or formula_of(smiles) != formula:
            continue
        ranks = source_ranks(payload, mid, smiles)
        channels = int(bool(ranks['engine2'])) + int(bool(ranks['pubchem'])) + int(bool(ranks['main']))
        if channels < 2 and not (0 < ranks['fusion'] <= FUSION_TOP):
            continue
        picked.append(smiles)
        if len(picked) >= OUTSIDE_MAX:
            break
    return picked


def _fragment_evidence(spectra, cands, store):
    """TUNED mean, CLASSIC mean and TUNED mean per consecutive pair of spectra, for every candidate;
    None when any candidate cannot be scored."""
    t_grid, t_ok, t_use = fragscore.spectrum_scores(spectra, cands, fragscore.TUNED, store)
    c_grid, c_ok, c_use = fragscore.spectrum_scores(spectra, cands, fragscore.CLASSIC, store)
    if not (t_ok.all() and c_ok.all()):
        return None
    span = range(len(cands))
    tuned = np.array([fragscore.mean_share(t_grid, t_ok, t_use, j) for j in span], float)
    classic = np.array([fragscore.mean_share(c_grid, c_ok, c_use, j) for j in span], float)
    pairs = [list(range(start, min(start + 2, len(spectra)))) for start in range(0, len(spectra), 2)]
    by_pair = np.array([[fragscore.mean_share(t_grid, t_ok, t_use, j, rows) for j in span] for rows in pairs], float)
    if not (np.isfinite(tuned).all() and np.isfinite(classic).all()):
        return None
    return tuned, classic, by_pair


def judge_molecule(mid: str, order: List[str], listed: pd.DataFrame, outsiders: Optional[pd.DataFrame],
                   query: pd.DataFrame, payload: dict, store: dict, allow_tail: bool = True,
                   allow_top: bool = True, rule: LeaderRule = RULE, evidence_fn=None):
    """Apply the rank-1 rule to one V2 list. Returns (order, verdict); the order is the input unless a contender
    wins, in which case it moves to rank 1 and everything else keeps its relative order. `evidence_fn(spectra,
    cands, store)` replaces the fragment scorer (tests only); it returns (tuned, classic, by_pair) or None."""
    verdict = {'molecule_id': mid, 'top1_changed': False, 'reason': 'unchanged', 'n_spectra': 0,
               'candidate_count': len(order), 'top1_frag_margin': 0.0, 'top1_neural_margin': 0.0}
    rows = {str(r['smiles']): r for r in listed.to_dict('records')}
    if len(rows) != len(listed) or any(s not in rows for s in order):
        verdict['reason'] = 'evidence_mismatch'
        return order, verdict
    if not bool(listed.neural_ok.all()) or not bool(listed.processed.all()):
        verdict['reason'] = 'unscored'
        return order, verdict
    n = len(order)
    if n < 3:
        return order, verdict
    formula = formula_of(order[0])
    if formula is None:
        verdict['reason'] = 'formula_missing'
        return order, verdict
    cands = list(order[:min(SCORED_HEAD, n)])
    if allow_tail and outsiders is not None and len(outsiders) and n >= OUTSIDE_MIN_LIST:
        cands += _outside_candidates(order, outsiders, payload, mid, formula)
    spectra = pick_spectra(query)
    verdict['n_spectra'] = len(spectra)
    if len(spectra) < 2:
        verdict['reason'] = 'few_spectra'
        return order, verdict
    evidence = (evidence_fn or _fragment_evidence)(spectra, cands, store)
    if evidence is None:
        verdict['reason'] = 'frag_unavailable'
        return order, verdict
    tuned, classic, by_pair = evidence
    where = {s: i for i, s in enumerate(cands)}
    leader = order[0]
    li = where[leader]
    head = rows[leader]
    neural = np.asarray([_num(x) for x in listed.neural_score], float)
    spread = max(float(np.nanstd(neural)), 1e-6)
    if not (allow_top and _num(head['library_max'], 0.0) < rule.library_ceiling and len(spectra) >= rule.min_spectra):
        return order, verdict

    best = None
    for s in order[1:min(rule.last_rank, n)]:
        if formula_of(s) != formula:
            continue
        j = where[s]
        mine = rows[s]
        if not np.isfinite(tuned[j]) or tuned[j] < rule.tuned_floor:
            continue
        gain = float(tuned[j] - tuned[li])
        classic_gain = float(classic[j] - classic[li])
        if gain < rule.tuned_gain or classic_gain < rule.classic_gain:
            continue
        if float((by_pair[:, j] > by_pair[:, li] + rule.pair_step).mean()) < rule.pair_share:
            continue
        neural_gain = (_num(mine['neural_score']) - _num(head['neural_score'])) / spread
        if not np.isfinite(neural_gain) or neural_gain < rule.neural_gain_sd:
            continue
        # written as "fails when below" so that a missing (NaN) cosine or fingerprint term does not block
        if _num(mine['neural_cos']) < _num(head['neural_cos']) + rule.cos_gain:
            continue
        if _num(mine['neural_fp']) < _num(head['neural_fp']) - rule.fp_slack:
            continue
        backing = sum(1 for col in ('engine2_rank', 'pubchem_rank', 'main_rank')
                      if 0 < _num(mine.get(col), 0) <= rule.support_rank)
        vote = 0
        for col in ('ice', 'gl'):
            ours, theirs = _num(mine.get(col)), _num(head.get(col))
            if np.isfinite(ours) and np.isfinite(theirs):
                if ours >= theirs:
                    vote += 1
                elif ours < theirs - rule.simulator_drop:
                    vote -= 1
        if (backing < 1 and vote < 1) or vote <= -1:
            continue
        merit = gain + rule.neural_weight * neural_gain + rule.vote_weight * vote + rule.support_weight * backing
        if best is None or merit > best[0]:          # first of equal merits wins
            best = (merit, s, gain, neural_gain)
    if best is None:
        return order, verdict
    _, winner, gain, neural_gain = best
    verdict.update(top1_changed=True, top1_frag_margin=round(gain, 5), top1_neural_margin=round(neural_gain, 5),
                   reason='fragment_neural_top1')
    return [winner] + [s for s in order if s != winner], verdict


def adjacent_tail(mid, original, ranked, listed, outsiders, query, payload, store,
                  *, allow_tail=True, evidence_fn=None):
    """Retain the two local swaps exposed by the independent GPU control.

    This pass also runs when the library gate protects the leader. Candidate
    scores stay indexed by the original V2 head, while comparisons follow the
    current list after any accepted move. S8 subsequently discards this tail.
    """
    records = {str(row['smiles']): row for row in listed.to_dict('records')}
    if len(records) != len(listed) or any(s not in records for s in original):
        return list(ranked), 0
    if not bool(listed.neural_ok.all()) or not bool(listed.processed.all()) or len(original) < 3:
        return list(ranked), 0
    anchor = formula_of(original[0])
    if anchor is None:
        return list(ranked), 0
    candidates = list(original[:SCORED_HEAD])
    if allow_tail and outsiders is not None and len(outsiders) and len(original) >= OUTSIDE_MIN_LIST:
        candidates += _outside_candidates(original, outsiders, payload, mid, anchor)
    spectra = pick_spectra(query)
    if len(spectra) < 2:
        return list(ranked), 0
    scores = (evidence_fn or _fragment_evidence)(spectra, candidates, store)
    if scores is None:
        return list(ranked), 0
    tuned, classic, pairs = scores
    index = {s: i for i, s in enumerate(candidates)}
    spread = max(float(np.nanstd([_num(x) for x in listed.neural_score])), 1e-6)
    result, swaps = list(ranked), 0
    for right in range(2, min(11, len(original))):
        earlier, later = result[right - 1:right + 1]
        if formula_of(earlier) != formula_of(later):
            continue
        a, b = index.get(earlier), index.get(later)
        if a is None or b is None:
            continue
        gains = tuned[b] - tuned[a], classic[b] - classic[a]
        if gains[0] < .085 or gains[1] < .015:
            continue
        agreement = float(np.mean(pairs[:, b] > pairs[:, a] + .010))
        if agreement < .65:
            continue
        new_score = _num(records[later]['neural_score'])
        old_score = _num(records[earlier]['neural_score'])
        if not math.isfinite(new_score) or new_score < old_score - .08 * spread:
            continue
        result[right - 1:right + 1] = [later, earlier]
        swaps += 1
        if swaps == 2:
            break
    return result, swaps


# ------------------------------------------------------------------------------------------------ files
def _raw_rows(path: Path) -> List[Tuple[str, str]]:
    """(molecule_id, smiles field) pairs exactly as written; the header must be molecule_id,smiles."""
    with open(path, newline='') as handle:
        reader = csv.reader(handle)
        header = next(reader)
        if header != ['molecule_id', 'smiles']:
            raise ValueError(f'{path.name}: unexpected header {header}')
        return [(str(r[0]), r[1] if len(r) > 1 else '') for r in reader]


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _check_output(before_rows, after_lists, test_ids):
    """The reference's safety checks: same molecules, valid lists, rank 1 and ranks 1..n-1 from the old list,
    at most one new candidate per list."""
    if set(test_ids) != {mid for mid, _ in before_rows}:
        raise AssertionError('Molecule coverage changed')
    for (mid, field), after in zip(before_rows, after_lists):
        before = field.split(core.SEP)
        if not 1 <= len(after) <= core.MAX_SLOTS or len(after) != len(set(after)) or any(not s for s in after):
            raise AssertionError(f'Submission format ({mid})')
        if after[0] not in before or not set(after[:-1]).issubset(before):
            raise AssertionError(f'Unsafe candidate replacement ({mid})')
        if len(set(after) - set(before)) > 1:
            raise AssertionError(f'Too many outsiders ({mid})')


def run_fragment_check(work, comp, max_seconds: float = POST_SECONDS, allow_tail: bool = True,
                       allow_top: bool = True) -> dict:
    """Run the check over the V2 file and write submission.csv plus the audit files. Raises on bad inputs or a
    failed safety check (the stage wrapper then restores the control file)."""
    work, comp = Path(work), Path(comp)
    control = work / 'variants' / 'submission_V2.csv'
    if not control.is_file():
        raise FileNotFoundError(control)
    source = _raw_rows(control)
    listed_all = pd.read_parquet(work / 'neural_candidate_features.parquet')
    required = {'molecule_id', 'smiles', 'metric_key', 'processed', 'neural_ok', 'neural_score', 'neural_cos',
                'neural_fp', 'baseline_rank'}
    if not required.issubset(listed_all.columns):
        raise ValueError('Neural evidence columns missing')
    out_path = work / 'outsider_neural_features.parquet'
    outside_all = pd.read_parquet(out_path) if out_path.is_file() else pd.DataFrame()
    spectra_all = pd.read_parquet(work / 'effective_query_spectra.parquet')
    payload = json.loads((work / 'e004_candidate_inputs.json').read_text())
    listed_by = {str(m): g.sort_values('baseline_rank') for m, g in listed_all.groupby('molecule_id', sort=False)}
    outside_by = ({str(m): g for m, g in outside_all.groupby('molecule_id', sort=False)}
                  if len(outside_all) else {})
    query_by = {str(m): g for m, g in spectra_all.groupby('molecule_id', sort=False)}

    t0 = time.monotonic()
    store: dict = {}
    fragscore.warm_up()
    lists: List[List[str]] = []
    verdicts: List[dict] = []
    ran_out = False
    for i, (mid, field) in enumerate(source):
        old = field.split(core.SEP)
        if time.monotonic() - t0 > max_seconds:
            ran_out = True
            lists.append(old)
            verdicts.append({'molecule_id': mid, 'top1_changed': False, 'reason': 'time_budget'})
            continue
        if mid not in listed_by or mid not in query_by:
            lists.append(old)
            verdicts.append({'molecule_id': mid, 'top1_changed': False, 'reason': 'not_processed'})
            continue
        try:
            new, verdict = judge_molecule(mid, old, listed_by[mid], outside_by.get(mid), query_by[mid], payload,
                                          store, allow_tail=allow_tail, allow_top=allow_top)
            new, swaps = adjacent_tail(mid, old, new, listed_by[mid], outside_by.get(mid), query_by[mid],
                                       payload, store, allow_tail=allow_tail)
            verdict['local_swaps'] = swaps
            if swaps and not verdict['top1_changed']:
                verdict['reason'] = 'adjacent_fragment_consensus'
        except Exception as exc:
            new, verdict = old, {'molecule_id': mid, 'top1_changed': False, 'reason': 'error:' + type(exc).__name__}
        lists.append(new)
        verdicts.append(verdict)
        if (i + 1) % 40 == 0:
            print(f'fragment check {i + 1}/{len(source)} after {time.monotonic() - t0:.1f} s', flush=True)
        if len(store) > STORE_LIMIT:
            store.clear()

    test_ids = pd.read_parquet(comp / 'test.parquet', columns=['molecule_id']).molecule_id.astype(str).unique()
    _check_output(source, lists, test_ids.tolist())
    out = work / 'submission.csv'
    order = [mid for mid, _ in source]
    core.write_answers(out, dict(zip(order, lists)), order)
    _write_audit(work / 'spectral_parallax_audit.csv', verdicts)
    changed = sum(core.SEP.join(new) != field for (_, field), new in zip(source, lists))
    report = {
        'control_sha256': _sha256(control), 'submission_sha256': _sha256(out), 'rows': len(lists),
        'changed_rows': int(changed), 'top1_changed': int(sum(bool(v.get('top1_changed')) for v in verdicts)),
        'tail_changed': 0, 'adjacent_swaps': sum(v.get('local_swaps', 0) for v in verdicts),
        'time_budget_exceeded': ran_out,
        'elapsed_seconds': round(time.monotonic() - t0, 2),
        'omitted': 'rank-25 outsider replacement (last distinct candidate is outside the scored head)',
    }
    (work / 'spectral_parallax_report.json').write_text(json.dumps(report, indent=2))
    print('fragment check report', json.dumps(report), flush=True)
    return report


def _write_audit(path: Path, verdicts: List[dict]) -> None:
    columns = ['molecule_id', 'top1_changed', 'reason', 'n_spectra', 'candidate_count', 'top1_frag_margin',
               'top1_neural_margin']
    with open(path, 'w', newline='') as handle:
        out = csv.DictWriter(handle, fieldnames=columns, extrasaction='ignore', lineterminator='\n')
        out.writeheader()
        for v in verdicts:
            out.writerow(v)


def _assert_well_formed(path: Path, order: List[str]) -> None:
    rows = _raw_rows(path)
    ids = [mid for mid, _ in rows]
    assert ids == list(order) and len(set(ids)) == len(ids), 'answer rows differ from sample_submission'
    for mid, field in rows:
        items = field.split(core.SEP)
        assert 1 <= len(items) <= core.MAX_SLOTS, f'{mid}: list length'
        assert all(s.strip() for s in items), f'{mid}: blank guess'


def fragment_check_stage(ctx: core.RunContext, pipeline_done: bool, enabled: bool = True,
                         post_seconds: float = POST_SECONDS, horizon_hours: float = HORIZON_HOURS,
                         allow_tail: bool = True, allow_top: bool = True) -> dict:
    """Stage S5 with the reference gate: skipped in a fast commit without a pipeline answer; otherwise the budget
    is min(post_seconds, seconds left before horizon_hours - 120 s), and nothing runs with under 180 s left.
    Any failure restores submission_control_V2.csv. The returned dict is what the final layer reports."""
    work = Path(ctx.work)
    if not pipeline_done and not ctx.rerun and ctx.get('COMMIT_MODE', 'fast') == 'fast':
        return {'status': 'skipped_fast_commit'}
    try:
        left = max(0, int(horizon_hours * 3600 - ctx.elapsed()))
        if not enabled:
            diag = {'status': 'disabled in this experiment'}
        elif left < MIN_LEFT_SECONDS:
            diag = {'status': 'skipped_due_to_runtime_budget', 'remaining_seconds': left, 'control_retained': True}
        else:
            diag = run_fragment_check(work, ctx.comp, max_seconds=min(post_seconds, left - RESERVE_SECONDS),
                                      allow_tail=allow_tail, allow_top=allow_top)
    except Exception:
        traceback.print_exc()
        shutil.copy2(work / 'submission_control_V2.csv', work / 'submission.csv')
        diag = {'error': 'physical_overlay_failed', 'control_restored': True}
        (work / 'spectral_parallax_report.json').write_text(json.dumps(diag, indent=2))
    _assert_well_formed(work / 'submission.csv', ctx.order)
    ctx.note('fragcheck', **{k: diag[k] for k in ('status', 'error', 'top1_changed', 'elapsed_seconds') if k in diag})
    return diag


__all__ = ['LeaderRule', 'RULE', 'fragment_check_stage', 'run_fragment_check', 'judge_molecule', 'pick_spectra',
           'source_ranks', 'formula_of']