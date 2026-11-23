%%writefile foxnet/fusion.py
"""Stage S4, last step: blend the frozen baseline order with the neural order and pick the answer file.

For every molecule the frozen 0.465 pipeline gives an ordered list (the baseline rank b of each
candidate) and the neural scorer gives one score per candidate (its descending rank n). Two
reciprocal-rank blends of b and n are written:

* the single-weight blend 1/(k+b) + w/(k+n) with w = 0.25 (the public 0.466 recipe), used only as
  a self-check of the two-weight code below;
* the two-weight blend: the first place goes to the best candidate under w_top, the remaining
  places follow w_mid. "V2" uses (0.25, 0.50), "CUSTOM" uses (0.25, 0.75). Both share their leader.

Molecules the pipeline did not process, or with any failed neural score, keep the baseline order.
The candidate set of every row never changes here. The chosen file (CUSTOM) is copied to
submission.csv and, under the historical name the later stages expect, to
submission_control_V2.csv (that file holds the CUSTOM order, not V2).

Ideas reimplemented: fixed-weight neural reciprocal-rank fusion by Saner Turhaner (public 0.466
helper notebooks) and the leader-safe two-weight consensus by Roman Rozen, as assembled in
taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (notebook code under Apache 2.0).
Reimplemented for the Fox notebook (prvsiyan).
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from .core import check_answers, read_answers, write_answers

DUMMY_LIST = ['C' * (i + 1) + 'O' for i in range(25)]   # CO, CCO, CCCO, ... for the fast commit


@dataclass(frozen=True)
class Blend:
    """One answer-file recipe: the weight that picks rank 1 and the weight that orders the rest."""
    name: str
    lead_weight: float
    tail_weight: float
    note: str

    def report_entry(self, offset: float) -> dict:
        return {'w_top': self.lead_weight, 'w_mid': self.tail_weight, 'rescue': 0, 'label': self.note,
                'offset': offset}


CHECK_V1 = Blend('V1', 0.25, 0.25, 'single neural weight 0.25 (public 0.466 recipe, self-check only)')
CONTROL_V2 = Blend('V2', 0.25, 0.50, 'leader by 0.25, ranks 2-25 by 0.50 (read by the fragment check)')


def custom_blend(w_top: float = 0.25, w_mid: float = 0.75, rescue: int = 0) -> Blend:
    """The submitted recipe. Tail rescue is not part of the live method, so only rescue=0 is accepted."""
    if int(rescue) != 0:
        raise ValueError('tail rescue is not implemented in the Fox rewrite (it is off in the live recipe)')
    return Blend('CUSTOM', float(w_top), float(w_mid), 'leader by w_top, ranks 2-25 by w_mid (submitted)')


# ---------------------------------------------------------------- ordering rules
def descending_ranks(scores: Sequence[float]) -> np.ndarray:
    """1-based rank of each score, highest first; equal scores keep their list order."""
    values = np.asarray(scores, dtype=float)
    if not np.isfinite(values).all():
        raise AssertionError('neural scores must be finite for an active molecule')
    position = np.argsort(-values, kind='stable')
    ranks = np.empty(values.shape[0], dtype=int)
    ranks[position] = np.arange(1, values.shape[0] + 1)
    return ranks


def fused_order(scores: Sequence[float], weight: float, offset: float = 3.0) -> np.ndarray:
    """Permutation (indices into the baseline order) sorting by 1/(k+b) + weight/(k+n), best first."""
    if weight < 0 or offset < 0:
        raise ValueError('weight and offset must be non-negative')
    count = len(scores)
    if weight == 0:
        return np.arange(count)
    base_rank = np.arange(1, count + 1)
    key = 1 / (offset + base_rank) + weight / (offset + descending_ranks(scores))
    return np.argsort(-key, kind='stable')


def two_weight_order(scores: Sequence[float], lead_weight: float, tail_weight: float,
                     offset: float = 3.0) -> np.ndarray:
    """Rank 1 from the lead-weight blend, everything else in tail-weight order (leader removed)."""
    if len(scores) == 0:
        return np.zeros(0, dtype=int)
    leader = int(fused_order(scores, lead_weight, offset)[0])
    others = [int(i) for i in fused_order(scores, tail_weight, offset) if int(i) != leader]
    return np.asarray([leader] + others, dtype=int)


# ---------------------------------------------------------------- evidence
@dataclass
class ListedMolecule:
    """The baseline list of one molecule with its neural evidence, in baseline-rank order."""
    smiles: List[str]
    scores: np.ndarray
    active: bool


def load_listed(evidence_path: Path | str) -> Dict[str, ListedMolecule]:
    """Group the listed-candidate evidence (neural_candidate_features.parquet) per molecule."""
    frame = pd.read_parquet(evidence_path)
    out: Dict[str, ListedMolecule] = {}
    for mid, part in frame.groupby('molecule_id', sort=False):
        part = part.sort_values('baseline_rank', kind='stable')
        active = bool(part['processed'].iloc[0]) and bool(part['neural_ok'].all())
        out[str(mid)] = ListedMolecule(part['smiles'].tolist(), part['neural_score'].to_numpy(), active)
    return out


def blend_answers(listed: Dict[str, ListedMolecule], baseline: Dict[str, List[str]], order: List[str],
                  blend: Blend, offset: float) -> Tuple[Dict[str, List[str]], dict]:
    """Apply one blend to every row of the baseline answers; returns (answers, counts)."""
    if set(listed) != set(order):
        raise AssertionError('evidence and baseline cover different molecules')
    answers: Dict[str, List[str]] = {}
    counts = {'active_rows': 0, 'changed_rows': 0, 'changed_top1': 0, 'rescued': 0}
    for mid in order:
        before = baseline[mid]
        item = listed[mid]
        if item.smiles != before:
            raise AssertionError(f'evidence order differs from the baseline: {mid}')
        if item.active:
            perm = two_weight_order(item.scores, blend.lead_weight, blend.tail_weight, offset)
            after = [before[i] for i in perm]
        else:
            after = list(before)
        if not 1 <= len(after) <= 25 or len(set(after)) != len(after):
            raise AssertionError(f'bad list for {mid}')
        if sorted(after) != sorted(before):
            raise AssertionError(f'candidate set changed: {mid}')
        counts['active_rows'] += int(item.active)
        counts['changed_rows'] += int(after != before)
        counts['changed_top1'] += int(after[0] != before[0])
        answers[mid] = after
    return answers, counts


def public_466_answers(listed: Dict[str, ListedMolecule], baseline: Dict[str, List[str]], order: List[str],
                       weight: float = 0.25, offset: float = 3.0) -> Dict[str, List[str]]:
    """The single-weight recipe on its own code path (only fused_order), for the equality gate."""
    answers = {}
    for mid in order:
        item = listed[mid]
        if item.smiles != baseline[mid]:
            raise AssertionError(f'evidence order differs from the baseline: {mid}')
        perm = fused_order(item.scores, weight, offset) if item.active else np.arange(len(item.smiles))
        answers[mid] = [item.smiles[i] for i in perm]
    return answers


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_blend(folder: Path, blend: Blend, answers, order, counts, offset) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f'submission_{blend.name}.csv'
    write_answers(target, answers, order)
    return {**blend.report_entry(offset), 'file': target.name, 'sha256': _sha(target), **counts}


def build_answer_files(root: Path | str, custom: Blend, offset: float = 3.0,
                       evidence_name: str = 'neural_candidate_features.parquet',
                       baseline_name: str = 'submission_baseline0465.csv') -> dict:
    """Write the gate files and variants/submission_{V2,CUSTOM}.csv; raise if the V1 gate fails.

    Files: submission_public0466.csv and variants_check/submission_V1.csv (must be identical),
    variants/submission_V2.csv, variants/submission_CUSTOM.csv, consensus_report.json in both folders.
    """
    root = Path(root)
    baseline, order = read_answers(root / baseline_name)
    if len(set(order)) != len(order):
        raise AssertionError('baseline has repeated molecule ids')
    listed = load_listed(root / evidence_name)

    gate_public = public_466_answers(listed, baseline, order, CHECK_V1.lead_weight, offset)
    write_answers(root / 'submission_public0466.csv', gate_public, order)
    gate_answers, gate_counts = blend_answers(listed, baseline, order, CHECK_V1, offset)
    check_report = {'V1': _write_blend(root / 'variants_check', CHECK_V1, gate_answers, order, gate_counts, offset)}
    (root / 'variants_check' / 'consensus_report.json').write_text(json.dumps(check_report, indent=2))
    if (root / 'variants_check' / 'submission_V1.csv').read_bytes() != (root / 'submission_public0466.csv').read_bytes():
        raise AssertionError('two-weight code with equal weights differs from the single-weight recipe')

    report = {}
    for blend in (CONTROL_V2, custom):
        answers, counts = blend_answers(listed, baseline, order, blend, offset)
        report[blend.name] = _write_blend(root / 'variants', blend, answers, order, counts, offset)
    (root / 'variants' / 'consensus_report.json').write_text(json.dumps(report, indent=2))
    return report


# ---------------------------------------------------------------- choice and checks
def _raw_rows(path: Path) -> Tuple[List[str], List[Tuple[str, List[str]]]]:
    with open(path, newline='') as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        rows = [(r[0], r[1].split(';')) for r in reader if r]
    return header, rows


def answer_file_problems(path: Path | str, sample_ids: List[str],
                         baseline_path: Optional[Path | str] = None) -> List[str]:
    """Everything that would make the file unusable as this stage's output (empty list = fine)."""
    header, rows = _raw_rows(Path(path))
    problems = []
    if header != ['molecule_id', 'smiles']:
        problems.append(f'header {header}')
    if [mid for mid, _ in rows] != list(sample_ids):
        problems.append('molecule rows differ from sample_submission')
    for mid, guesses in rows:
        if any(not g.strip() for g in guesses):
            problems.append(f'{mid}: blank guess')
    table = {mid: guesses for mid, guesses in rows}
    problems += check_answers(table, [mid for mid, _ in rows])
    if baseline_path is not None and Path(baseline_path).is_file():
        _, base_rows = _raw_rows(Path(baseline_path))
        if len(base_rows) != len(rows) or any(sorted(a) != sorted(b) for (_, a), (_, b) in zip(base_rows, rows)):
            problems.append('candidate sets differ from the baseline')
    return problems


def choose_and_copy(root: Path | str, sample_ids: List[str], variant: str = 'CUSTOM') -> str:
    """Validate the chosen variant file, copy it to submission.csv and submission_control_V2.csv."""
    root = Path(root)
    chosen = root / 'variants' / f'submission_{variant}.csv'
    problems = answer_file_problems(chosen, sample_ids, root / 'submission_baseline0465.csv')
    if problems:
        raise RuntimeError(f'{variant} answer file rejected: {problems[:5]}')
    shutil.copyfile(chosen, root / 'submission.csv')
    shutil.copy2(root / 'submission.csv', root / 'submission_control_V2.csv')
    return variant


def write_commit_placeholders(root: Path | str, sample_ids: List[str]) -> None:
    """Fast commit: every answer file the later stages look for gets the 25 dummy SMILES."""
    root = Path(root)
    table = {mid: list(DUMMY_LIST) for mid in sample_ids}
    (root / 'variants').mkdir(parents=True, exist_ok=True)
    for name in ('submission.csv', 'submission_control_V2.csv', 'variants/submission_V2.csv',
                 'variants/submission_CUSTOM.csv'):
        write_answers(root / name, table, sample_ids)


def identity_map(root: Path | str) -> Dict[str, str]:
    """SMILES -> scorer key from the listed and outside evidence files (read by the final layer, S8)."""
    keys: Dict[str, str] = {}
    for name in ('neural_candidate_features.parquet', 'outsider_neural_features.parquet'):
        path = Path(root) / name
        if not path.is_file():
            continue
        table = pd.read_parquet(path, columns=['smiles', 'metric_key'])
        for smi, key in zip(table['smiles'], table['metric_key']):
            if isinstance(key, str):
                keys[smi] = key
    return keys