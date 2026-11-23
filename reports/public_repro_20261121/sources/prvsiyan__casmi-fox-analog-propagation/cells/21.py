%%writefile foxnet/finish.py
"""Last step of the Fox CASMI run: make every guess count under the scorer's own identity.

The scorer compares the first InChIKey block after stereo removal and tautomer canonicalisation, and only the
first correct guess of a list scores. A second guess with an identity already listed can therefore never score,
and a guess RDKit cannot read can never match; both only push later guesses down. Several layers insert
structures by SMILES string (the library overlay, the tail generators, the fills), so such repeats do appear.

This step removes them and then tops each list up to 25 from structures the run itself proposed earlier (the
consensus list, the leader-safe V2 list, the frozen baseline answer, in that order), skipping identities that
are already present. Removing a guess that cannot score only moves the guesses after it up, and appending at
the end never moves a listed guess down, so for any answer key the reciprocal rank of every molecule is at least
what it was before this step. Our own addition for the Fox notebook (prvsiyan); Apache 2.0.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional

from . import core

METRIC_RDKIT = '2026.03.3'
RESERVES = ('variants/submission_CUSTOM.csv', 'variants/submission_V2.csv', 'submission_baseline0465.csv')


def rdkit_matches_scorer() -> bool:
    try:
        import rdkit
        return rdkit.__version__ == METRIC_RDKIT
    except Exception:
        return False


def tidy(guesses: List[str], reserve: List[str], *, drop_unreadable: bool) -> tuple:
    """One list: first occurrence of each identity kept, then topped up from `reserve`. Returns (list, facts)."""
    seen, kept, dropped = set(), [], 0
    for s in guesses:
        key = core.metric_key(s)
        if key is None:
            if drop_unreadable:
                dropped += 1
                continue
            key = ('text', s)                      # keep it, but never let it hide a readable structure
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        kept.append(s)
    added = 0
    for s in reserve:
        if len(kept) >= core.MAX_SLOTS:
            break
        key = core.metric_key(s)
        if key is None or key in seen or s in kept:
            continue
        seen.add(key)
        kept.append(s)
        added += 1
    return kept[:core.MAX_SLOTS], {'dropped': dropped, 'added': added}


def run_stage(work: Path, order: List[str], *, refill: bool = True, budget_s: float = 900.0) -> dict:
    work = Path(work)
    path = work / 'submission.csv'
    table, rows = core.read_answers(path)
    if rows != list(order):
        return {'skipped': 'row order differs from sample_submission'}
    exact = rdkit_matches_scorer()
    if not exact:
        return {'skipped': 'RDKit differs from the scorer; keep the original identity decisions',
                'rdkit_matches_scorer': False}
    reserves: List[Dict[str, List[str]]] = []
    if refill:
        for name in RESERVES:
            p = work / name
            if p.exists():
                reserves.append(core.read_answers(p)[0])
    out, totals, touched, unfinished = {}, {'dropped': 0, 'added': 0}, 0, 0
    deadline = time.monotonic() + budget_s
    for mid in rows:
        if time.monotonic() > deadline:          # slow canonicalisations: leave the rest as they are
            out[mid] = table[mid]
            unfinished += 1
            continue
        pool: List[str] = []
        for r in reserves:
            pool.extend(r.get(mid, []))
        new, facts = tidy(table[mid], pool, drop_unreadable=exact)
        if not new:                                 # never empty a list
            new = table[mid]
        out[mid] = new
        totals['dropped'] += facts['dropped']
        totals['added'] += facts['added']
        touched += int(new != table[mid])
    problems = core.check_answers(out, rows)
    if problems:
        return {'skipped': 'result failed checks', 'problems': problems[:5]}
    for mid in rows:                                # the guarantee above, checked rather than assumed
        before, after = table[mid], out[mid]
        if after == before:                        # includes rows left untouched by the time budget
            continue
        assert after[:1] == before[:1] or core.metric_key(before[0]) in (None,) or \
            [core.metric_key(x) for x in after[:1]] == [core.metric_key(before[0])], mid
        first_before, first_after = {}, {}
        for rank, smiles in enumerate(before, 1):
            key = core.metric_key(smiles)
            if key is not None:
                first_before.setdefault(key, rank)
        for rank, smiles in enumerate(after, 1):
            key = core.metric_key(smiles)
            if key is not None:
                first_after.setdefault(key, rank)
        assert all(first_after.get(key, core.MAX_SLOTS + 1) <= rank
                   for key, rank in first_before.items()), mid
    core.write_answers(path, out, rows)
    report = {'rdkit_matches_scorer': exact, 'lists_changed': touched, 'left_for_time': unfinished, **totals}
    (work / 'fox_finish.json').write_text(json.dumps(report, indent=1))
    return report


def run_with_context(ctx: core.RunContext) -> dict:
    return run_stage(ctx.work, list(ctx.order), refill=bool(ctx.get('finish_refill', True)),
                     budget_s=float(ctx.get('finish_budget_s', 900.0)))