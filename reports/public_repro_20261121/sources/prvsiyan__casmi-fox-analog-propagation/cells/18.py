%%writefile foxnet/frtail.py
"""FR 3-25: a learned fragment re-ranker reorders ranks 3-25 of every answer list; ranks 1 and 2 never move.

What the stage does
    Each molecule's MS/MS spectra are merged into one peak table and every listed candidate is turned into a
    fragment-annotated graph (which atoms and bonds explain which peaks). One FRNet checkpoint gives each candidate a
    score. Scores are standardised over the whole list (ranks 1..n, population standard deviation, unscored = 0) and the
    candidates from rank 3 down are re-sorted by  -(current rank) + W * z  with W = 3.0; equal keys keep their current
    order. Nothing is added or removed, lists of three or fewer guesses are left alone, and any failure keeps the
    parent's list (per molecule for a scoring error, the whole file for a load, self-check or consistency failure).
    Scoring stops after 2,400 s; later molecules keep their lists. In a fast commit (no pipeline answer) only a dry run
    on the first 20 molecules is made and submission.csv is not touched.

Whose idea
    taeyangg4, notebook taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (Apache 2.0), the "FR 3-25 rerank" cell.
    Weights and feature code are loaded at run time from the dataset taeyangg4/casmi26-fr3to25-clean
    (CC BY-NC-SA 4.0; weights trained by taeyangg4 on the competition train set). The dataset's model.py and
    fragfeat.py (FRNet architecture and fragment features by agentili, casmi26-fr-reranker-blend) are used as a library
    from a private copy and are not part of this file.

Reimplemented for the Fox notebook (prvsiyan). This module is the layer around the dataset code: spectrum assembly,
batching, the list-standardised blend with the list's own order, the weight clamp, the two fixed ranks, the time
budget and the write-back.
"""
from __future__ import annotations

import csv
import glob
import hashlib
import importlib.util
import json
import math
import shutil
import sys
import tempfile
import time
import traceback
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    from .core import SEP, RunContext, check_answers, read_answers, write_answers
except ImportError:  # loaded as a plain module next to core.py
    from core import SEP, RunContext, check_answers, read_answers, write_answers

STAGE = 'frtail'
AUDIT_FILE = 'fr3to25_audit.json'
DATASET_SLUG = 'casmi26-fr3to25-clean'
DATASET_OWNER = 'taeyangg4'
# Every file the stage loads from the dataset, with the SHA-256 the upstream cell pins.
LIBRARY_FILES = {
    'fragfeat.py': '7b54023d89617fafebbd052e500dba30a7825d8e6893e8bf6567fe11ab7f8ecf',
    'model.py': 'b6276a285903181455df40bfe1215788f31f3ed6466066152efa68d2f21f596d',
}
WEIGHT_FILE = ('fr_model.pt', '4888123625bfff8b56ee631b4048a402c5620ab5e7d403132de39814687443df')
TEST_COLUMNS = ['molecule_id', 'ms2_mzs', 'ms2_normalized_intensities', 'adduct', 'ionization_mode', 'precursor_mz']


@dataclass(frozen=True)
class FrPlan:
    """Shipped settings of the layer (one model, W = 3.0, two fixed ranks)."""
    weight: float = 3.0
    locked_ranks: int = 2
    min_merged_peaks: int = 3
    max_guesses: int = 25
    budget_seconds: float = 2400.0
    dry_molecules: int = 20
    dry_budget_seconds: float = 300.0
    device: str = 'cpu'

    def clamped_weight(self) -> float:
        """The weight actually used: limited to [0, max(1, W)], so W itself unless it is negative."""
        ceiling = max(1.0, self.weight)
        return float(max(0.0, min(ceiling, self.weight)))


@dataclass
class ListScores:
    """Model scores aligned with one answer list (NaN = not scored)."""
    values: List[float]
    merged_peaks: int
    feature_failures: int = 0


def _digest_file(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, 'rb') as handle:
        while True:
            block = handle.read(1 << 23)
            if not block:
                break
            sha.update(block)
    return sha.hexdigest()


# ------------------------------------------------------------------ answer text (kept verbatim)
def read_answer_text(path, *, strict_rows: bool = False) -> Tuple[List[str], Dict[str, str]]:
    """Row order and the raw `smiles` text per molecule, without any normalisation.

    core.read_answers drops blank guesses; this layer has to see them (a list with a blank guess is skipped, not
    repaired), so the text is kept as written. strict_rows also rejects rows with a missing or extra field and rows
    whose list is blank (the P5 layer's reading rule).
    """
    with open(path, newline='', encoding='utf-8') as handle:
        rows = list(csv.DictReader(handle))
    if not rows or list(rows[0]) != ['molecule_id', 'smiles']:
        raise ValueError(f'{path}: expected the columns molecule_id,smiles')
    if strict_rows:
        for row in rows:
            if list(row) != ['molecule_id', 'smiles'] or row['smiles'] is None:
                raise ValueError(f'{path}: malformed row {row!r:.120}')
    order = [row['molecule_id'] for row in rows]
    if len(set(order)) != len(order):
        raise ValueError(f'{path}: repeated molecule_id')
    if strict_rows and any(not row['smiles'].strip() for row in rows):
        raise ValueError(f'{path}: a molecule has an empty guess list')
    return order, {row['molecule_id']: row['smiles'] for row in rows}


# ------------------------------------------------------------------ assets
def find_fr_assets(inputs) -> Path:
    """The input folder that holds the pinned dataset code and weights (the usual mount points are tried first)."""
    inputs = Path(inputs)
    needed = list(LIBRARY_FILES.items()) + [WEIGHT_FILE]

    def complete(folder: Path) -> bool:
        return all((folder / name).is_file() and _digest_file(folder / name) == pin for name, pin in needed)

    usual = [inputs / 'datasets' / DATASET_OWNER / DATASET_SLUG, inputs / DATASET_SLUG]
    for folder in usual:
        if (folder / WEIGHT_FILE[0]).is_file() and complete(folder):
            return folder
    found = sorted(Path(p).parent for p in glob.glob(str(inputs / '**' / WEIGHT_FILE[0]), recursive=True))
    for folder in found:
        if complete(folder):
            return folder
    raise FileNotFoundError(f'frtail: no folder under {inputs} with the pinned {DATASET_SLUG} files')


def _import_private_copy(asset_dir: Path) -> Dict[str, object]:
    """Import fragfeat.py and model.py from a fresh temp folder, so numba's cache never lands in the working dir."""
    target = Path(tempfile.mkdtemp(prefix='fox_frtail_lib_'))
    loaded = {}
    for name, pin in LIBRARY_FILES.items():
        shutil.copyfile(Path(asset_dir) / name, target / name)
        if _digest_file(target / name) != pin:
            raise RuntimeError(f'frtail: {name} differs from its pin')
        module_name = 'fox_frtail_' + name[:-3]
        spec = importlib.util.spec_from_file_location(module_name, target / name)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        loaded[name[:-3]] = module
    loaded['folder'] = str(target)
    return loaded


def pack_candidates(features: Sequence[Optional[dict]], device: str = 'cpu') -> dict:
    """One FRNet batch from the featurised candidates of a list (None entries left out, order kept).

    Graphs are laid end to end (edge endpoints shifted by the atoms that come before), and each candidate's peak table
    is zero-padded to the longest one with a mask marking the real rows.
    """
    import torch
    parts = [f for f in features if f is not None]
    atoms = np.array([p['node_cat'].shape[0] for p in parts], dtype=np.int64)
    peaks = np.array([p['peak_x'].shape[0] for p in parts], dtype=np.int64)
    offsets = np.cumsum(atoms) - atoms
    bonds = np.concatenate([p['edge'].astype(np.int64) + offsets[i] for i, p in enumerate(parts)], axis=0)
    width = int(peaks.max())
    peak_table = np.zeros((len(parts), width, 7), dtype=np.float32)
    peak_valid = np.zeros((len(parts), width), dtype=bool)
    for i, part in enumerate(parts):
        rows = part['peak_x'].shape[0]
        peak_table[i, :rows] = part['peak_x']
        peak_valid[i, :rows] = True

    def tensor(array, dtype):
        return torch.from_numpy(np.ascontiguousarray(array)).to(device=device, dtype=dtype)

    def joined(key, np_type):
        return np.concatenate([p[key] for p in parts]).astype(np_type)

    return {
        'node_cat': tensor(joined('node_cat', np.int64), torch.long),
        'node_x': tensor(joined('node_x', np.float32), torch.float32),
        'edge': tensor(bonds, torch.long),
        'edge_cat': tensor(joined('edge_cat', np.int64), torch.long),
        'edge_x': tensor(joined('edge_x', np.float32), torch.float32),
        'peak_x': tensor(peak_table, torch.float32),
        'peak_mask': tensor(peak_valid, torch.bool),
        'glob_x': tensor(np.stack([p['glob_x'] for p in parts]).astype(np.float32), torch.float32),
        'graph': tensor(np.repeat(np.arange(len(parts), dtype=np.int64), atoms), torch.long),
        'n_graphs': len(parts),
    }


class FrScorer:
    """The pinned FRNet checkpoint plus the dataset's feature code, ready to score answer lists on one device."""

    def __init__(self, asset_dir, *, device: str = 'cpu', min_peaks: int = 3):
        import torch
        self.device = device
        self.min_peaks = int(min_peaks)
        library = _import_private_copy(Path(asset_dir))
        self.features, self.architecture = library['fragfeat'], library['model']
        if not getattr(self.features, 'HAVE_NUMBA', False):
            raise RuntimeError('frtail: numba is not available, fragment enumeration would be far too slow')
        weights = Path(asset_dir) / WEIGHT_FILE[0]
        if _digest_file(weights) != WEIGHT_FILE[1]:
            raise RuntimeError('frtail: fr_model.pt differs from its pin')
        checkpoint = torch.load(weights, map_location='cpu', weights_only=True)
        hyper = checkpoint.get('args', {})
        self.model = self.architecture.FRNet(d=int(hyper.get('d', 128)), layers=int(hyper.get('layers', 5)),
                                             no_frag=bool(hyper.get('no_frag', False)))
        self.model.load_state_dict(checkpoint['state'])
        self.model.to(device).eval()
        self.info = dict(models=[dict(file=WEIGHT_FILE[0], seed=hyper.get('seed'), epoch=checkpoint.get('ep'),
                                      params=int(sum(t.numel() for t in self.model.parameters())))],
                         n_models=1, code_dir=library['folder'])
        if not self.features.warmup():
            raise RuntimeError('frtail: feature warm-up failed')

    def score(self, spectra: Optional[list], smiles: Sequence[str]) -> ListScores:
        """Raw model logits for one list; NaN where the list could not be scored."""
        import torch
        values = [math.nan] * len(smiles)
        merged = self.features.merge_spectra(spectra) if spectra else None
        n_peaks = 0 if merged is None else int(len(merged['mz']))
        if merged is None or n_peaks < self.min_peaks:
            return ListScores(values, n_peaks)
        lookup = self.features.query_table(merged)
        featurised, failures = [], 0
        for text in smiles:
            if not (isinstance(text, str) and text):
                featurised.append(None)
                continue
            try:
                featurised.append(self.features.featurize(merged, lookup, text))
            except Exception:
                featurised.append(None)
                failures += 1
        usable = [i for i, item in enumerate(featurised) if item is not None]
        if not usable:
            return ListScores(values, n_peaks, failures)
        with torch.no_grad():
            logits = self.model(pack_candidates(featurised, self.device)).float().cpu().numpy()
        for slot, logit in zip(usable, logits):
            logit = float(logit)
            values[slot] = logit if math.isfinite(logit) else math.nan
        return ListScores(values, n_peaks, failures)


# ------------------------------------------------------------------ spectra
def spectra_by_molecule(test) -> Dict[str, List[dict]]:
    """molecule_id -> the molecule's spectra in the dataset code's input form (mz, it, adduct, mode, prec).

    The ion mode comes from ionization_mode ('pos...' / 'neg...'); when that says neither, from the adduct's last
    character ('+' positive, anything else negative).
    """
    grouped: Dict[str, List[dict]] = {}
    for row in test.itertuples(index=False):
        adduct = str(row.adduct)
        label = str(getattr(row, 'ionization_mode', '') or '').lower()
        if label.startswith('pos'):
            mode = 1
        elif label.startswith('neg'):
            mode = -1
        else:
            mode = 1 if adduct.endswith('+') else -1
        grouped.setdefault(str(row.molecule_id), []).append({
            'mz': np.asarray(row.ms2_mzs, np.float64),
            'it': np.asarray(row.ms2_normalized_intensities, np.float64),
            'adduct': adduct, 'mode': mode, 'prec': float(row.precursor_mz)})
    return grouped


# ------------------------------------------------------------------ the blend
def standardised(values: Sequence[float]) -> Tuple[np.ndarray, bool]:
    """Within-list z of the finite scores (population std; spread below 1e-8 gives 0); unscored entries get 0.
    Also says whether anything was scored at all."""
    raw = np.asarray([float(v) for v in values], dtype=np.float64)
    present = ~np.isnan(raw)
    z = np.zeros_like(raw)
    if present.any():
        finite = raw[present]
        centre, spread = float(np.mean(finite)), float(np.std(finite))
        z[present] = 0.0 if spread < 1e-8 else (finite - centre) / spread
    return z, bool(present.any())


def reorder_tail(guesses: Sequence[str], values: Sequence[float], weight: float, locked: int = 2) -> List[str]:
    """New order of one list: the first `locked` guesses stay, the rest sort by -(rank) + weight * z, ties stable."""
    guesses = list(guesses)
    if len(guesses) <= locked + 1:
        return guesses
    z, scored = standardised(values[:len(guesses)])
    if not scored:
        return guesses

    def blend_key(index: int) -> float:
        return -float(index + 1) + float(weight) * float(z[index])

    moved = sorted(range(locked, len(guesses)), key=blend_key, reverse=True)
    return guesses[:locked] + [guesses[i] for i in moved]


def keeps_guesses(before: Sequence[str], after: Sequence[str], locked: int = 2, max_guesses: int = 25) -> bool:
    """Same multiset, same length (at most max_guesses) and the locked head unchanged."""
    return (len(after) == len(before) and list(after[:locked]) == list(before[:locked])
            and Counter(after) == Counter(before) and len(after) <= max_guesses)


def rerank_answers(order: Sequence[str], texts: Dict[str, str], spectra: Dict[str, list], scorer: FrScorer,
                   plan: FrPlan, budget_seconds: Optional[float] = None) -> Tuple[Dict[str, str], dict]:
    """New list text per molecule (the parent's text wherever FR did not run) and the audit counts."""
    budget = plan.budget_seconds if budget_seconds is None else float(budget_seconds)
    weight = plan.clamped_weight()
    clock = time.monotonic()
    result: Dict[str, str] = {}
    tally: Counter = Counter()
    for mid in order:
        text = texts[mid]
        guesses = text.split(SEP)
        result[mid] = text
        if time.monotonic() - clock > budget:
            tally['skipped_budget'] += 1
            continue
        if len(guesses) <= plan.locked_ranks + 1 or '' in guesses:
            tally['skipped_short_or_empty'] += 1
            continue
        try:
            scores = scorer.score(spectra.get(mid), guesses)
            tally['feature_errors'] += scores.feature_failures
            if not any(math.isfinite(v) for v in scores.values):
                enough = scores.merged_peaks >= plan.min_merged_peaks
                tally['skipped_no_scores' if enough else 'skipped_few_peaks'] += 1
                continue
            reordered = reorder_tail(guesses, scores.values, weight, plan.locked_ranks)
            if not keeps_guesses(guesses, reordered, plan.locked_ranks, plan.max_guesses):
                tally['check_failed'] += 1
                continue
            tally['scored'] += 1
            if reordered != guesses:
                tally['changed'] += 1
                tally['moved_candidates'] += sum(a != b for a, b in zip(guesses, reordered))
                tally['rank3_changed'] += int(reordered[plan.locked_ranks] != guesses[plan.locked_ranks])
                result[mid] = SEP.join(reordered)
        except Exception:
            tally['molecule_errors'] += 1
    tally['seconds'] = round(time.monotonic() - clock, 1)
    return result, dict(tally)


def self_check(plan: FrPlan, scorer: Optional[FrScorer] = None) -> dict:
    """Invariants of the blend on hand-made score vectors, then (with a scorer) a toy spectrum that must score."""
    nan = math.nan
    head = ['P', 'Q']
    six = head + ['r', 's', 't', 'u']
    w = plan.clamped_weight()
    assert reorder_tail(six, [1.0] * 6, w) == six, 'flat scores must not move anything'
    assert reorder_tail(six, [nan] * 6, w) == six, 'unscored lists must not move'
    assert reorder_tail(six, [5, -5, 4, 0, 1, 2], 0.0) == six, 'weight 0 must not move anything'
    lifted = reorder_tail(six, [0.0, 0.0, -1.0, -1.0, -1.0, 6.0], 3.0)
    assert lifted[:3] == ['P', 'Q', 'u'] and sorted(lifted) == sorted(six), lifted
    gentle = reorder_tail(six, [0.0, 0.0, -1.0, -1.0, -1.0, 6.0], 0.2)
    assert gentle == six, gentle
    assert reorder_tail(six, [-9.0, -9.0, 0.0, 0.0, 0.0, 0.0], w)[:2] == head, 'the head is fixed'
    assert reorder_tail(head + ['r'], [0.0, 0.0, 9.0], w) == head + ['r'], 'three guesses cannot change'
    four = head + ['r', 's']
    assert reorder_tail(four, [nan, nan, 0.0, 2.0], 0.5) == four, 'an exact tie keeps the current order'
    assert reorder_tail(four, [nan, nan, 0.0, 2.0], 0.75) == head + ['s', 'r'], 'just past the tie the order flips'
    assert keeps_guesses(six, lifted) and not keeps_guesses(six, ['Q', 'P'] + six[2:])
    assert not keeps_guesses(six, six[:5] + ['x']) and not keeps_guesses(six * 5, six * 5)
    assert FrPlan(weight=-2.0).clamped_weight() == 0.0 and FrPlan(weight=3.8).clamped_weight() == 3.8
    report = dict(blend_checks='passed', max_w=max(1.0, plan.weight), keep=plan.locked_ranks)
    if scorer is not None:
        toy = [dict(mz=np.array([65.0386, 93.0335, 121.0284, 139.0390]), it=np.array([0.2, 0.7, 1.0, 0.3]),
                    adduct='[M+H]+', mode=1, prec=167.0703)]
        probe = scorer.score(toy, ['CCOC(=O)c1ccccc1O', 'COC(=O)c1ccc(O)cc1C', 'Cc1ccccc1OC(=O)OC'])
        assert probe.merged_peaks == 4 and probe.feature_failures == 0, probe
        assert all(math.isfinite(v) for v in probe.values), probe
        report['toy_scores'] = [round(v, 4) for v in probe.values]
    return report


# ------------------------------------------------------------------ the stage
def _invariant_issues(path) -> Optional[int]:
    """Number of answer-file invariant problems (core.check_answers) in the written file; informational only."""
    try:
        table, order = read_answers(path)
        return len(check_answers(table, order))
    except Exception:
        return None


def run_fr_stage(ctx: RunContext, plan: FrPlan = FrPlan(), *, pipeline_done: Optional[bool] = None,
                 asset_dir=None, test_path=None) -> dict:
    """Apply FR 3-25 to ctx.work/submission.csv in place; returns (and writes) the audit.

    pipeline_done: True when the frozen pipeline produced a real answer (the scoring rerun or a full commit); when
    False only a dry run is made. Defaults to ctx.get('pipeline_done').
    """
    started = time.monotonic()
    audit = dict(stage='FR 3-25 learned fragment re-ranker (Fox reimplementation)', w=plan.weight,
                 keep=plan.locked_ranks, n_models=1, status='not started')
    answers = Path(ctx.answers_path)
    parent_bytes: Optional[bytes] = None
    done = ctx.get('pipeline_done') if pipeline_done is None else pipeline_done
    try:
        folder = Path(asset_dir) if asset_dir is not None else find_fr_assets(ctx.inputs)
        scorer = FrScorer(folder, device=plan.device, min_peaks=plan.min_merged_peaks)
        audit.update(assets=str(folder), model=scorer.info, selftest=self_check(plan, scorer),
                     load_s=round(time.monotonic() - started, 1))
        order, texts = read_answer_text(answers)
        import pandas as pd
        test = pd.read_parquet(Path(test_path) if test_path else Path(ctx.comp) / 'test.parquet', columns=TEST_COLUMNS)
        spectra = spectra_by_molecule(test)
        if done:
            parent_bytes = answers.read_bytes()
            audit['input_sha256'] = hashlib.sha256(parent_bytes).hexdigest()
            updated, audit['counts'] = rerank_answers(order, texts, spectra, scorer, plan)
            for mid in order:
                if not keeps_guesses(texts[mid].split(SEP), updated[mid].split(SEP), plan.locked_ranks,
                                     plan.max_guesses):
                    raise AssertionError(f'frtail: list of {mid} changed its guesses or is too long')
            if any(updated[mid] != texts[mid] for mid in order):
                # every list has passed keeps_guesses (<= 25 guesses), so splitting and re-joining is lossless
                write_answers(answers, {mid: updated[mid].split(SEP) for mid in order}, order)
                if read_answer_text(answers) != (list(order), updated):
                    raise AssertionError('frtail: the written file does not read back as intended')
            audit.update(status='applied', output_sha256=_digest_file(answers), issues=_invariant_issues(answers))
        else:
            dry = list(order)[:plan.dry_molecules]
            _, audit['dry_counts'] = rerank_answers(dry, texts, spectra, scorer, plan, plan.dry_budget_seconds)
            audit['status'] = 'fast commit: dry run only, submission.csv unchanged'
    except Exception as exc:
        traceback.print_exc()
        audit.update(status='parent list kept after an error', exception=repr(exc)[:500])
        try:
            if parent_bytes is not None and answers.read_bytes() != parent_bytes:
                answers.write_bytes(parent_bytes)
                audit['restored_parent_bytes'] = True
        except Exception as restore_exc:
            audit['restore_error'] = repr(restore_exc)[:300]
    audit['total_s'] = round(time.monotonic() - started, 1)
    try:
        (Path(ctx.work) / AUDIT_FILE).write_text(json.dumps(audit, indent=1, default=str), encoding='utf-8')
    except Exception:
        pass
    ctx.note(STAGE, **{k: audit.get(k) for k in ('status', 'w', 'counts', 'dry_counts', 'total_s', 'exception')})
    return audit