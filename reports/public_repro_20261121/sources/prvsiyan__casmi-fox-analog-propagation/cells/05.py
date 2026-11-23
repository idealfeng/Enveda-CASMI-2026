%%writefile foxnet/core.py
"""Shared plumbing for the Fox CASMI layers: answer files, identity keys and the run context.

Every layer in this package reads the current answer file, changes some ranked lists and writes
the file back. Keeping that round trip here means each layer only has to describe its own rule.
Written for the Fox notebook (prvsiyan); Apache 2.0.
"""
from __future__ import annotations

import csv
import json
import os
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional

MAX_SLOTS = 25
SEP = ';'


# ---------------------------------------------------------------- run context
@dataclass
class RunContext:
    """Where things live and how much time is left. One instance is shared by all layers."""
    work: Path                      # /kaggle/working on Kaggle, a scratch folder in tests
    inputs: Path                    # /kaggle/input
    comp: Path                      # competition folder (train/test/sample_submission)
    order: List[str]                # molecule ids in the required row order
    rerun: bool = False             # True on the hidden-test scoring rerun
    started: float = field(default_factory=time.time)
    settings: Dict[str, object] = field(default_factory=dict)
    log: List[dict] = field(default_factory=list)

    @property
    def answers_path(self) -> Path:
        return self.work / 'submission.csv'

    def elapsed(self) -> float:
        return time.time() - self.started

    def seconds_left(self, horizon_hours: float) -> float:
        return horizon_hours * 3600.0 - self.elapsed()

    def note(self, layer: str, **facts) -> None:
        entry = {'layer': layer, 't': round(self.elapsed(), 1), **facts}
        self.log.append(entry)
        print(f'[{layer}] ' + json.dumps(facts, default=str)[:400], flush=True)

    def get(self, key: str, default=None):
        return self.settings.get(key, default)


# ---------------------------------------------------------------- answer files
Answers = Dict[str, List[str]]


def read_answers(path: Path | str) -> tuple[Answers, List[str]]:
    """Return ({molecule_id: [smiles, ...]}, row order). Empty fields give an empty list."""
    table: Answers = {}
    order: List[str] = []
    with open(path, newline='') as handle:
        for row in csv.DictReader(handle):
            mid = str(row['molecule_id'])
            text = row.get('smiles') or ''
            table[mid] = [s for s in text.split(SEP) if s.strip()] if text else []
            order.append(mid)
    return table, order


def write_answers(path: Path | str, table: Answers, order: Iterable[str]) -> None:
    """Write atomically (temp file then rename) in the given row order."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open(tmp, 'w', newline='') as handle:
        out = csv.writer(handle, lineterminator='\n')
        out.writerow(['molecule_id', 'smiles'])
        for mid in order:
            out.writerow([mid, SEP.join(table.get(mid, [])[:MAX_SLOTS])])
    os.replace(tmp, path)


def check_answers(table: Answers, order: List[str], *, require_full: bool = True) -> List[str]:
    """Problems that would get a file rejected (or that the pipeline promises never to emit)."""
    issues = []
    if len(set(order)) != len(order):
        issues.append('repeated molecule_id')
    missing = [m for m in order if m not in table]
    if missing:
        issues.append(f'{len(missing)} molecules missing')
    for mid in order:
        cands = table.get(mid, [])
        if require_full and not cands:
            issues.append(f'{mid}: empty list')
        if len(cands) > MAX_SLOTS:
            issues.append(f'{mid}: {len(cands)} > {MAX_SLOTS} guesses')
        if any((not c.strip()) or (SEP in c) for c in cands):
            issues.append(f'{mid}: blank or malformed guess')
        if len(set(cands)) != len(cands):
            issues.append(f'{mid}: repeated SMILES string')
    return issues


# ---------------------------------------------------------------- identity keys
@lru_cache(maxsize=None)
def _rdkit():
    from rdkit import Chem, RDLogger
    from rdkit.Chem.MolStandardize import rdMolStandardize
    RDLogger.DisableLog('rdApp.*')
    return Chem, rdMolStandardize.TautomerEnumerator()


@lru_cache(maxsize=500_000)
def metric_key(smiles: str) -> Optional[str]:
    """The scorer's identity: stereo removed, canonical tautomer, first InChIKey block."""
    if not isinstance(smiles, str) or not smiles:
        return None
    Chem, tautomers = _rdkit()
    try:
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            return None
        Chem.RemoveStereochemistry(mol)
        mol = tautomers.Canonicalize(mol)
        key = Chem.MolToInchiKey(mol)
        return key[:14] if key else None
    except Exception:
        return None


@lru_cache(maxsize=500_000)
def plain_key(smiles: str) -> Optional[str]:
    """First InChIKey block without tautomer canonicalisation (what several upstream layers compare)."""
    if not isinstance(smiles, str) or not smiles:
        return None
    Chem, _ = _rdkit()
    try:
        mol = Chem.MolFromSmiles(smiles)
        key = Chem.MolToInchiKey(mol) if mol is not None else ''
        return key[:14] if key else None
    except Exception:
        return None


def first_hit_rank(cands: List[str], truth_key: str, key=metric_key) -> int:
    """1-based rank of the first guess whose key matches, 0 when absent (top 25 only)."""
    for i, s in enumerate(cands[:MAX_SLOTS], 1):
        if key(s) == truth_key:
            return i
    return 0


def mrr(table: Answers, truth: Dict[str, str], key=metric_key) -> float:
    """MRR@25 over the molecules in `truth` ({molecule_id: truth metric key})."""
    if not truth:
        return 0.0
    total = 0.0
    for mid, tkey in truth.items():
        r = first_hit_rank(table.get(mid, []), tkey, key)
        total += 1.0 / r if r else 0.0
    return total / len(truth)