%%writefile foxnet/priors.py
"""Mass prior, final merge layer and mass rank-1 rule (stages S7, S8 and S9 of the post-frozen chain).

What it does
    S7  build_mass_table: for every listed candidate, the ppm error of its exact mass against the molecule's
        neutral mass (median over its test rows of precursor m/z minus the adduct shift). Candidates more than
        MASS_FREE ppm away from MASS_CENTER get a penalty that grows linearly to -MASS_W at MASS_FULL ppm.
    S8  final_layer_stage: rank 1 comes from the fragment check when it moved the V2 leader, otherwise from CUSTOM;
        ranks 2-25 are CUSTOM re-sorted by reciprocal baseline and neural ranks plus a documentation prior
        (PubChem popularity, spectral-library and natural-product flags) and the S7 mass penalty; after a leader
        move the old V2 leader is pinned at rank 2; lists are de-duplicated on the scorer's identity key and
        empty slots are filled with scored outside candidates (and LOTUS natural products when that table is
        attached), then by a last-resort fill.
    S9  mass_rank1_stage: when the leader's mass error is far off (more than MASS_LEAD_OFF ppm from the centre),
        the library match is weak and rank 2 or 3 has a mass error inside the free band, that candidate takes
        rank 1.

Whose ideas
    taeyangg4's public notebook `taeyangg4/casmi26-lb-0-495-network-fr-p5-tail` (Apache 2.0) assembles these
    layers: romanrozen (v8 timsTOF mass prior, its penalty hook and the mass rank-1 rule), busyaprime (Variant M
    merge), baidalinadilzhan (documentation prior, in-pool identity de-duplication and fills), zz3t3rn41 and
    popwenman (prior weights). The documentation prior table is `pool_popularity.csv` from the dataset
    `dmitriigluzdov/casmi26-pubchem-popularity-prior` (licence "Other": PubChem/NLM, LOTUS CC0, NPAtlas
    CC BY-NC 4.0); the optional LOTUS candidate table is `candidates_lotus.parquet`
    (`qwertykeypadapple/casmi26-lotus-candidates` in the variants that attach it).

Reimplemented for the Fox notebook (prvsiyan), Apache 2.0.

Switch added (default = reference behaviour)
    FinalLayerSettings.fill_respects_keys = False. The reference's last-resort fill re-adds any unused SMILES
    regardless of its identity key, so a short list whose distinct keys ran out gets duplicates of identities
    it already lists at its tail. With True, that fill skips guesses whose key is already listed and keeps going
    through the remaining candidates (lists may then stay shorter than 25).

Hand-off (the notebook globals of the reference)
    MassTable.penalty == MASS_PEN, MassTable.ppm == MASS_PPM (filled by S7, read by S8 and S9),
    MassTable.report == MASS_REPORT. S8 reads the fragment check's diagnostics dict only for its report.
"""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import os
import shutil
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

try:
    from . import core
except ImportError:  # pragma: no cover
    import core  # type: ignore

# ------------------------------------------------------------------------------------------------ constants
MASS_CENTER, MASS_FREE, MASS_FULL, MASS_W = -1.5, 3.0, 8.0, 0.15   # ppm, ppm, ppm, score units
MASS_LEAD_OFF, MASS_LIB_TAU = 5.0, 0.9
POP_W = SPEC_W = NP_W = 0.12
LIB_HIT_GATE = 0.78
RRF_K = 3.0
MID_NEURAL_WEIGHT = 0.75     # the final layer's own neural weight on ranks 2-25 (fixed in the reference)
LOTUS_TOL = 15e-6           # relative mass window of the LOTUS backfill (15 ppm)

# Neutral mass = precursor m/z - shift; the constants the mass band was measured with. Other adducts are dropped.
ADDUCT_SHIFT = {
    '[M+H]+': 1.007276, '[M-H]-': -1.007276, '[M+Na]+': 22.989218, '[M+NH4]+': 18.033823,
    '[M+K]+': 38.963158, '[M+CH2O2-H]-': 44.998201, '[M+Cl]-': 34.969402,
}


# ------------------------------------------------------------------------------------------------ shared io
def _rows(path) -> List[Tuple[str, str]]:
    """Answer file as (molecule_id, raw smiles field); blank lines are skipped like pandas does."""
    with open(path, newline='') as handle:
        lines = [r for r in csv.reader(handle) if r]
    if not lines or lines[0] != ['molecule_id', 'smiles']:
        raise AssertionError(f'{Path(path).name}: header is not molecule_id,smiles')
    return [(str(r[0]), r[1] if len(r) > 1 else '') for r in lines[1:]]


def _digest(path) -> str:
    sha = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(8 << 20), b''):
            sha.update(block)
    return sha.hexdigest()


def _well_formed(lists: Sequence[List[str]]) -> bool:
    return all(1 <= len(v) <= core.MAX_SLOTS and all(v) and len(set(v)) == len(v) for v in lists)


def _assert_answer_file(path, order) -> None:
    rows = _rows(path)
    ids = [m for m, _ in rows]
    assert ids == list(order) and len(set(ids)) == len(ids), 'answer rows differ from sample_submission'
    assert _well_formed([f.split(core.SEP) for _, f in rows]), 'malformed answer list'


def _write_json(path: Path, payload: dict) -> None:
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, default=str))
    os.replace(tmp, path)


# ------------------------------------------------------------------------------------------------ S7 mass table
@dataclass
class MassTable:
    penalty: Dict[str, Dict[str, float]] = field(default_factory=dict)   # MASS_PEN
    ppm: Dict[str, Dict[str, float]] = field(default_factory=dict)       # MASS_PPM
    report: dict = field(default_factory=lambda: {'status': 'off in this preset'})


def neutral_masses(test: pd.DataFrame) -> Dict[str, float]:
    """Median neutral mass per molecule from its test rows (known adducts, values above 50 Da)."""
    mass = pd.to_numeric(test.precursor_mz, errors='coerce') - test.adduct.map(ADDUCT_SHIFT)
    rows = test.assign(nm=mass)
    rows = rows[np.isfinite(rows.nm) & (rows.nm > 50)]
    return {str(mid): float(v) for mid, v in rows.groupby('molecule_id').nm.median().items()}


def mass_penalty(ppm: float, center=MASS_CENTER, free=MASS_FREE, full=MASS_FULL, weight=MASS_W) -> Optional[float]:
    """Penalty (<= 0) for a ppm error, None inside the free band."""
    off = abs(ppm - center)
    if off > free:
        return -weight * min(1.0, (off - free) / (full - free))
    return None


def build_mass_table(comp, work, enabled: bool = True, pipeline_done: bool = True, center=MASS_CENTER,
                     free=MASS_FREE, full=MASS_FULL, weight=MASS_W) -> MassTable:
    """Stage S7. Never raises: any error gives empty tables and an 'off after an error' report."""
    table = MassTable()
    try:
        if not enabled:
            return table
        if not pipeline_done:
            table.report = {'status': 'off: no pipeline answer in this run'}
            return table
        from rdkit import Chem, RDLogger
        from rdkit.Chem import Descriptors
        RDLogger.DisableLog('rdApp.*')
        test = pd.read_parquet(Path(comp) / 'test.parquet', columns=['molecule_id', 'precursor_mz', 'adduct'])
        neutral = neutral_masses(test)
        listed = pd.read_parquet(Path(work) / 'neural_candidate_features.parquet', columns=['molecule_id', 'smiles'])
        exact: Dict[str, Optional[float]] = {}
        penalised = 0
        for mid, group in listed.groupby('molecule_id', sort=False):
            mid = str(mid)
            nm = neutral.get(mid)
            if not nm:
                continue
            errors, penalties = {}, {}
            for smiles in group.smiles.astype(str):
                if smiles not in exact:
                    mol = Chem.MolFromSmiles(smiles)
                    exact[smiles] = float(Descriptors.ExactMolWt(mol)) if mol is not None else None
                if exact[smiles] is None:
                    continue
                err = (exact[smiles] - nm) / nm * 1e6
                errors[smiles] = err
                pen = mass_penalty(err, center, free, full, weight)
                if pen is not None:
                    penalties[smiles] = pen
                    penalised += 1
            table.ppm[mid] = errors
            if penalties:
                table.penalty[mid] = penalties
        offs = [abs(v - center) for errs in table.ppm.values() for v in errs.values()]
        table.report = {'status': 'on', 'molecules': len(table.ppm), 'candidates': len(offs),
                        'penalised': penalised, 'beyond_5ppm': int(sum(x > 5 for x in offs)),
                        'lists_touched': len(table.penalty)}
    except Exception as exc:
        traceback.print_exc()
        table = MassTable(report={'status': 'off after an error', 'exception': repr(exc)[:300]})
    return table


# ------------------------------------------------------------------------------------------------ S8 final layer
@dataclass(frozen=True)
class FinalLayerSettings:
    pop_w: float = POP_W
    spec_w: float = SPEC_W
    np_w: float = NP_W
    lib_hit_gate: float = LIB_HIT_GATE
    pin_old_leader: bool = True
    outsider_fill: bool = True
    fill_respects_keys: bool = False   # our fix for duplicate identities in the last-resort fill (off = reference)


@dataclass
class DocumentationPrior:
    """Lookups by identity key: PubChem popularity, spectral-library flag, natural-product flag."""
    popularity: dict = field(default_factory=dict)
    spectral: dict = field(default_factory=dict)
    natural: dict = field(default_factory=dict)
    source: str = ''


def load_documentation_prior(inputs) -> DocumentationPrior:
    """First pool_popularity.csv under `inputs` (sorted path order). Maps are filled one after another, so a
    failure part-way keeps the maps already built (as the reference does)."""
    prior = DocumentationPrior()
    try:
        found = sorted(glob.glob(str(Path(inputs) / '**/pool_popularity.csv'), recursive=True))
        if found:
            wanted = ['inchikey14', 'pop', 'src_spectral_library', 'np_coconut', 'np_lotus', 'src_natural_product']
            pool = pd.read_csv(found[0], usecols=wanted)
            prior.popularity = dict(zip(pool['inchikey14'], pool['pop']))
            prior.spectral = dict(zip(pool['inchikey14'], pool['src_spectral_library']))
            flag = pool['np_coconut'] | pool['np_lotus'] | pool['src_natural_product']
            prior.natural = dict(zip(pool['inchikey14'], flag.astype(int)))
            prior.source = found[0]
            print(f'documentation prior: {len(pool)} pool records from {Path(found[0]).name}')
    except Exception as exc:
        print(f'documentation prior unavailable ({exc}); neutral prior')
    return prior


class IdentityKeys:
    """Identity key of a SMILES: the metric key recorded by the neural/outsider evidence when present, else computed
    (stereo removed, canonical tautomer, first InChIKey block); '' when it cannot be computed."""

    def __init__(self, work: Path):
        self.known: Dict[str, str] = {}
        for name in ('neural_candidate_features.parquet', 'outsider_neural_features.parquet'):
            path = Path(work) / name
            if path.is_file():
                frame = pd.read_parquet(path, columns=['smiles', 'metric_key'])
                self.known.update({s: k for s, k in zip(frame.smiles, frame.metric_key) if isinstance(k, str)})
        self._memo: Dict[object, str] = {}

    def __call__(self, smiles) -> str:
        if smiles in self._memo:
            return self._memo[smiles]
        key = self.known.get(smiles)
        if not (isinstance(key, str) and key):
            key = core.metric_key(str(smiles)) or ''
        self._memo[smiles] = key
        return key


def _evidence_by_molecule(work: Path, key_of: IdentityKeys) -> Dict[str, Dict[str, Tuple[int, int, str]]]:
    """{molecule: {smiles: (baseline rank, ensemble neural rank, identity key)}}; built incrementally so a failure
    keeps the molecules already indexed."""
    found: Dict[str, Dict[str, Tuple[int, int, str]]] = {}
    path = work / 'neural_candidate_features.parquet'
    if not path.is_file():
        return found
    try:
        frame = pd.read_parquet(path)
        for mid, group in frame.groupby('molecule_id', sort=False):
            by_score = np.argsort(-group['neural_score'].to_numpy(), kind='stable')
            neural_rank = np.empty(len(group), dtype=int)
            neural_rank[by_score] = np.arange(1, len(group) + 1)
            info = {}
            for smiles, base, nrank, mk in zip(group['smiles'], group['baseline_rank'], neural_rank,
                                               group['metric_key']):
                key = mk if (isinstance(mk, str) and len(mk) == 14) else key_of(smiles)
                info[smiles] = (int(base), int(nrank), key)
            found[str(mid)] = info
    except Exception as exc:
        print(f'neural evidence index incomplete ({exc})')
    return found


def _library_and_outsiders(work: Path, use_outsiders: bool):
    """Best library match per molecule, and per molecule the scored outside candidates by v80 neural score
    (descending, ties in file order). One failure switches both off, as in the reference."""
    best_lib: Dict[str, float] = {}
    outside: Dict[str, List[str]] = {}
    try:
        lib = pd.read_parquet(work / 'neural_candidate_features.parquet', columns=['molecule_id', 'library_max'])
        best_lib = {str(m): float(v) for m, v in lib.groupby('molecule_id', sort=False).library_max.max().items()}
        path = work / 'outsider_neural_features.parquet'
        if use_outsiders and path.is_file():
            frame = pd.read_parquet(path)
            score = pd.to_numeric(frame.neural_score, errors='coerce')
            frame = frame[frame.neural_ok.astype(bool) & np.isfinite(score)].assign(_score=score)
            for mid, group in frame.groupby('molecule_id', sort=False):
                ranked = group.sort_values('_score', ascending=False, kind='stable')
                outside[str(mid)] = ranked.smiles.astype(str).tolist()
    except Exception as exc:
        print(f'final-layer inputs incomplete ({exc}); library gate off, no outsider fill')
    return best_lib, outside


def _lotus_candidates(inputs, work: Path) -> Dict[str, list]:
    """Natural products within 15 ppm (LOTUS_TOL) of the molecule's neutral mass, when candidates_lotus.parquet is attached
    (first hit of a recursive search under `inputs`)."""
    picks: Dict[str, list] = {}
    try:
        hits = list(Path(inputs).rglob('candidates_lotus.parquet'))
        spectra = work / 'effective_query_spectra.parquet'
        if hits and spectra.is_file():
            lotus = pd.read_parquet(hits[0]).sort_values('monoisotopic_mass').reset_index(drop=True)
            masses = lotus['monoisotopic_mass'].to_numpy(dtype=float)
            smiles = lotus['smiles'].to_numpy()
            nm = pd.read_parquet(spectra, columns=['molecule_id', 'nm']).drop_duplicates('molecule_id')
            for mid, value in zip(nm['molecule_id'].astype(str), nm['nm']):
                if pd.notna(value) and value > 50:
                    window = float(value) * LOTUS_TOL
                    lo = np.searchsorted(masses, value - window, 'left')
                    hi = np.searchsorted(masses, value + window, 'right')
                    if hi > lo:
                        picks[mid] = smiles[lo:hi].tolist()
            print(f'LOTUS candidates for {len(picks)} molecules from {hits[0]}')
    except Exception as exc:
        print(f'LOTUS candidates skipped ({exc})')
    return picks


@dataclass
class _Tally:
    leader_moves: int = 0
    ranks_reordered: int = 0
    old_leader_pinned: int = 0
    in_pool_fills: int = 0
    outsider_fills: int = 0
    lotus_fills: int = 0
    fallback_fills: int = 0
    fallback_skipped: int = 0
    moved_ids: List[str] = field(default_factory=list)


def _secondary_score(smiles, custom, info, lib_hit, prior: DocumentationPrior, cfg: FinalLayerSettings,
                     penalty: Dict[str, float]) -> float:
    """Sort key for ranks 2-25 (higher first). Candidates without evidence keep a CUSTOM-position score."""
    if smiles in info:
        base, nrank, key = info[smiles]
        value = (1.0 / (RRF_K + base) + MID_NEURAL_WEIGHT / (RRF_K + nrank)
                 + cfg.pop_w * (float(prior.popularity.get(key, 0.0)) / 20.0)
                 + (cfg.spec_w if lib_hit else 0.0) * float(prior.spectral.get(key, 0.0))
                 + cfg.np_w * float(prior.natural.get(key, 0.0)))
    else:
        slot = custom.index(smiles) if smiles in custom else 25
        value = 1.0 / (RRF_K + slot + 1)
    return value + penalty.get(smiles, 0.0)


def _order_molecule(mid, fragment, v2, custom, evidence, best_lib, prior, cfg, mass: MassTable, tally: _Tally):
    """Variant M merge for one molecule: [leader] + re-sorted ranks 2-25 (+ old leader pin)."""
    moved = fragment[0] != v2[0]
    if moved:
        leader, rest = fragment[0], [s for s in custom if s != fragment[0]]
        tally.leader_moves += 1
        tally.moved_ids.append(mid)
    else:
        leader, rest = custom[0], custom[1:]
    info = evidence.get(str(mid), {})
    lib_hit = float(best_lib.get(str(mid), 0.0)) >= cfg.lib_hit_gate
    if rest and info:
        penalty = mass.penalty.get(str(mid), {})
        before = list(rest)
        rest.sort(key=lambda s: _secondary_score(s, custom, info, lib_hit, prior, cfg, penalty), reverse=True)
        if rest != before:
            tally.ranks_reordered += 1
    if cfg.pin_old_leader and moved and v2[0] in rest and rest[0] != v2[0]:
        rest = [v2[0]] + [s for s in rest if s != v2[0]]
        tally.old_leader_pinned += 1
    return [leader] + rest


def _dedupe_and_fill(primary, custom, v2, outside, lotus, key_of, cfg, tally: _Tally) -> List[str]:
    """Keep the first guess of each identity key (empty keys always kept), then fill empty slots: unused CUSTOM/V2
    guesses with a new key, outside candidates with a new key, LOTUS natural products with a new key, and finally
    any unused guess (any key, or only new keys with fill_respects_keys)."""
    seen = set()
    picked: List[str] = []

    def full():
        return len(picked) >= core.MAX_SLOTS

    for s in primary:
        if not s:
            continue
        key = key_of(s)
        if not key or key not in seen:
            if key:
                seen.add(key)
            picked.append(s)
            if full():
                break
    for pool in (custom, v2):
        if full():
            break
        for s in pool:
            if not s or s in picked:
                continue
            key = key_of(s)
            if not key or key not in seen:
                if key:
                    seen.add(key)
                picked.append(s)
                tally.in_pool_fills += 1
                if full():
                    break
    for pool, counter in ((outside, 'outsider_fills'), (lotus, 'lotus_fills')):
        if full() or not pool:
            continue
        for s in pool:
            if s in picked:
                continue
            key = key_of(s)
            if not key or key in seen:
                continue
            seen.add(key)
            picked.append(s)
            setattr(tally, counter, getattr(tally, counter) + 1)
            if full():
                break
    for pool in (primary, custom, v2):
        if full():
            break
        for s in pool:
            if not s or s in picked:
                continue
            if cfg.fill_respects_keys:
                key = key_of(s)
                if key and key in seen:
                    tally.fallback_skipped += 1
                    continue
                if key:
                    seen.add(key)
            picked.append(s)
            tally.fallback_fills += 1
            if full():
                break
    return picked[:core.MAX_SLOTS]


def _final_layer(ctx: core.RunContext, mass: MassTable, parallax: Optional[dict], cfg: FinalLayerSettings,
                 frag_on_v2: bool, provenance: bool) -> dict:
    report: dict = {'status': 'disabled'}
    if not frag_on_v2:
        return report
    if provenance:
        raise AssertionError('variant M is defined without the provenance reranker')
    work = Path(ctx.work)
    paths = {'physical_v2': work / 'submission.csv', 'v2': work / 'variants' / 'submission_V2.csv',
             'custom': work / 'variants' / 'submission_CUSTOM.csv'}
    report['input_sha256'] = {name: _digest(p) for name, p in paths.items()}
    diag = parallax or {}
    report['overlay'] = {k: diag[k] for k in ('status', 'error', 'control_sha256', 'submission_sha256',
                                              'changed_rows', 'top1_changed', 'tail_changed', 'adjacent_swaps')
                         if k in diag}
    if diag.get('control_sha256') and diag['control_sha256'] != report['input_sha256']['v2']:
        print('warning: the fragment check saw a different V2 file')
    if diag.get('submission_sha256') and diag['submission_sha256'] != report['input_sha256']['physical_v2']:
        print('warning: submission.csv changed after the fragment check')
    frames = {name: _rows(p) for name, p in paths.items()}
    for name, rows in frames.items():
        assert [m for m, _ in rows] == list(ctx.order), f'{name}: rows differ from sample_submission'

    key_of = IdentityKeys(work)
    best_lib, outside = _library_and_outsiders(work, cfg.outsider_fill)
    report['lib_hit_molecules'] = int(sum(v >= cfg.lib_hit_gate for v in best_lib.values()))
    lotus = _lotus_candidates(ctx.inputs, work)
    prior = load_documentation_prior(ctx.inputs)
    evidence = _evidence_by_molecule(work, key_of)

    tally = _Tally()
    table: Dict[str, List[str]] = {}
    order = []
    for (mid, frag_field), (_, v2_field), (_, custom_field) in zip(frames['physical_v2'], frames['v2'],
                                                                   frames['custom']):
        fragment, v2, custom = frag_field.split(core.SEP), v2_field.split(core.SEP), custom_field.split(core.SEP)
        primary = _order_molecule(mid, fragment, v2, custom, evidence, best_lib, prior, cfg, mass, tally)
        table[mid] = _dedupe_and_fill(primary, custom, v2, outside.get(str(mid), []), lotus.get(str(mid), []),
                                      key_of, cfg, tally)
        order.append(mid)
    assert order == list(ctx.order)
    assert _well_formed(list(table.values())), 'final layer produced a malformed list'
    out = paths['physical_v2']
    core.write_answers(out, table, order)
    out_sha = _digest(out)
    report.update({
        'dedup_swaps': tally.in_pool_fills, 'outsider_fills': tally.outsider_fills, 'lotus_fills': tally.lotus_fills,
        'old_leader_pinned': tally.old_leader_pinned, 'ranks_reordered': tally.ranks_reordered,
        'fallback_fills': tally.fallback_fills, 'fallback_skipped_duplicates': tally.fallback_skipped,
        'fill_respects_keys': cfg.fill_respects_keys, 'status': 'applied', 'rows': len(order), 'merged': len(order),
        'leader_moves': tally.leader_moves, 'moved_ids': tally.moved_ids, 'output_sha256': out_sha,
        'output_equals_custom': out_sha == report['input_sha256']['custom'],
    })
    print(f"final layer: leader moves {tally.leader_moves}, old leader pinned {tally.old_leader_pinned}, "
          f"reordered {tally.ranks_reordered}/{len(order)}, outsider fills {tally.outsider_fills}, "
          f"LOTUS fills {tally.lotus_fills}, last-resort fills {tally.fallback_fills}", flush=True)
    return report


def final_layer_stage(ctx: core.RunContext, mass: MassTable, pipeline_done: bool, parallax: Optional[dict] = None,
                      settings: Optional[FinalLayerSettings] = None, frag_on_v2: bool = True,
                      provenance: bool = False) -> dict:
    """Stage S8. Skipped in a fast commit without a pipeline answer; any error restores CUSTOM. Writes
    submission.csv and merge_report.json and returns the report."""
    work = Path(ctx.work)
    cfg = settings or FinalLayerSettings()
    if not pipeline_done and not ctx.rerun and ctx.get('COMMIT_MODE', 'fast') == 'fast':
        report = {'status': 'skipped_fast_commit'}
    else:
        try:
            report = _final_layer(ctx, mass, parallax, cfg, frag_on_v2, provenance)
        except Exception as exc:
            traceback.print_exc()
            report = {'status': 'restored_custom_after_error', 'exception': repr(exc)[:600]}
            try:
                tmp = work / 'submission.merge.tmp'
                shutil.copyfile(work / 'variants' / 'submission_CUSTOM.csv', tmp)
                os.replace(tmp, work / 'submission.csv')
                report['output_sha256'] = _digest(work / 'submission.csv')
            except Exception as exc2:
                traceback.print_exc()
                report['restore_error'] = repr(exc2)[:300]
    try:
        _write_json(work / 'merge_report.json', report)
    except Exception:
        traceback.print_exc()
    _assert_answer_file(work / 'submission.csv', ctx.order)
    ctx.note('final_layer', **{k: report.get(k) for k in ('status', 'leader_moves', 'ranks_reordered',
                                                         'outsider_fills', 'old_leader_pinned') if k in report})
    return report


# ------------------------------------------------------------------------------------------------ S9 mass rule
def library_best(work) -> Dict[str, float]:
    """Best library match per molecule from the frozen evidence ({} when unreadable)."""
    try:
        frame = pd.read_parquet(Path(work) / 'frozen_candidate_evidence.parquet', columns=['molecule_id', 'library_max'])
        return {str(m): float(v) for m, v in frame.groupby('molecule_id').library_max.max().items()}
    except Exception:
        return {}


def promote_by_mass(guesses: List[str], errors: Dict[str, float], library: float, center=MASS_CENTER,
                    lead_off=MASS_LEAD_OFF, free=MASS_FREE, lib_tau=MASS_LIB_TAU) -> Tuple[List[str], bool]:
    """One list: if the leader's ppm error is beyond lead_off and the library match is below lib_tau, the first of
    ranks 2-3 inside the free band becomes rank 1 (the others keep their order)."""
    if len(guesses) < 2 or not library < lib_tau:
        return guesses, False
    lead = guesses[0]
    if lead not in errors or not abs(errors[lead] - center) > lead_off:
        return guesses, False
    for s in guesses[1:3]:
        if s in errors and abs(errors[s] - center) <= free:
            return [s] + [x for x in guesses if x != s], True
    return guesses, False


def mass_rank1_stage(ctx: core.RunContext, mass: MassTable, enabled: bool = True, center=MASS_CENTER,
                     lead_off=MASS_LEAD_OFF, free=MASS_FREE, lib_tau=MASS_LIB_TAU) -> dict:
    """Stage S9 (mass rule only; the learned isomer reranker of the reference never runs and is omitted).
    Backs up submission_before_mass_lead.csv, writes submission.csv only when every list keeps its candidate set,
    and writes v8_report.json."""
    work = Path(ctx.work)
    answers = work / 'submission.csv'
    backup = work / 'submission_before_mass_lead.csv'
    library = library_best(work)
    report: dict = {'status': 'off in this preset'}
    try:
        if enabled and mass.ppm:
            shutil.copyfile(answers, backup)
            rows = _rows(answers)
            before = [f.split(core.SEP) for _, f in rows]
            after, moves = [], 0
            for (mid, _), guesses in zip(rows, before):
                new, moved = promote_by_mass(guesses, mass.ppm.get(mid, {}), library.get(mid, 0.0), center,
                                             lead_off, free, lib_tau)
                after.append(new)
                moves += int(moved)
            ids = [m for m, _ in rows]
            same = (ids == list(ctx.order) and
                    all(set(x) == set(y) and len(x) == len(y) == len(set(y)) and all(y)
                        for x, y in zip(before, after)))
            if same:
                core.write_answers(answers, dict(zip(ids, after)), ids)
                report = {'status': 'ran', 'leader_moves': moves}
            else:
                report = {'status': 'check failed: answer kept'}
        elif enabled:
            report = {'status': 'off: no mass table'}
    except Exception as exc:
        traceback.print_exc()
        report = {'status': 'off after an error', 'exception': repr(exc)[:300]}
        if backup.is_file():
            shutil.copyfile(backup, answers)
    try:
        (work / 'v8_report.json').write_text(json.dumps(
            {'mass': mass.report, 'mass_lead': report, 'rr': {'status': 'off in this preset'}}, indent=2, default=str))
    except Exception:
        traceback.print_exc()
    _assert_answer_file(answers, ctx.order)
    ctx.note('mass_rank1', **report)
    return report


__all__ = ['MassTable', 'build_mass_table', 'neutral_masses', 'mass_penalty', 'FinalLayerSettings',
           'DocumentationPrior', 'load_documentation_prior', 'IdentityKeys', 'final_layer_stage', 'library_best',
           'promote_by_mass', 'mass_rank1_stage', 'MASS_CENTER', 'MASS_FREE', 'MASS_FULL', 'MASS_W',
           'MASS_LEAD_OFF', 'MASS_LIB_TAU', 'POP_W', 'SPEC_W', 'NP_W', 'LIB_HIT_GATE']