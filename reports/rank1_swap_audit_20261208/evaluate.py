"""Evaluation harness for the rank-1 swap audit.

Reuses `validation/metric.py` for the official tautomer-canonical, stereo-free InChIKey14
identity. Computes MRR@25, Top-1/5 accuracy, Top-25 recall, per-query MRR deltas, and
paired-bootstrap confidence intervals. Stratification by ionization mode and ICE/GL
coverage is provided by the caller via a per-query "strata" dict.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from validation import metric as _metric  # noqa: E402


def identity(smiles: str) -> str | None:
    return _metric.identity(smiles)


def reciprocal_rank(truth_id: str, guesses: list[str]) -> float:
    joined = ";".join(guesses)
    return _metric.reciprocal_rank(truth_id, joined)


def first_correct_rank(truth_id: str, guesses: list[str]) -> int | None:
    return _metric.first_correct_rank(truth_id, ";".join(guesses))


def summarize(final: dict[str, list[str]], truth: dict[str, str]) -> dict:
    """MRR@25, Top-1/5 accuracy, Top-25 recall over a full panel."""
    rrs = []
    top1 = top5 = top25 = 0
    n = 0
    per_query = {}
    for mid in sorted(final):
        if mid not in truth:
            continue
        lst = final[mid]
        t = truth[mid]
        r = first_correct_rank(t, lst)
        rr = reciprocal_rank(t, lst)
        rrs.append(rr)
        per_query[mid] = rr
        n += 1
        if r is not None:
            top25 += 1
            if r == 1:
                top1 += 1
            if r <= 5:
                top5 += 1
    return dict(mrr=float(np.mean(rrs)) if rrs else 0.0, n=n,
                top1_acc=top1 / n if n else 0.0, top5_acc=top5 / n if n else 0.0,
                top25_recall=top25 / n if n else 0.0, per_query=per_query)


def delta_per_query(a: dict[str, list[str]], b: dict[str, list[str]],
                    truth: dict[str, str]) -> dict[str, float]:
    out = {}
    for mid in sorted(set(a) | set(b)):
        if mid not in truth:
            continue
        out[mid] = reciprocal_rank(truth[mid], b.get(mid, [])) - reciprocal_rank(truth[mid], a.get(mid, []))
    return out


def paired_bootstrap_ci(delta: dict[str, float], seed: int = 20261204, n_iter: int = 10000,
                        alpha: float = 0.05):
    """Paired bootstrap CI on per-query MRR deltas (resample query ids with replacement)."""
    ids = list(delta.keys())
    vals = np.array([delta[m] for m in ids], dtype=np.float64)
    rng = np.random.default_rng(seed)
    means = []
    for _ in range(n_iter):
        idx = rng.integers(0, len(ids), size=len(ids))
        means.append(float(vals[idx].mean()))
    means = np.array(means)
    lo = np.quantile(means, alpha / 2)
    hi = np.quantile(means, 1 - alpha / 2)
    return dict(mean=float(vals.mean()), n=len(ids), lo=float(lo), hi=float(hi),
                seed=seed, n_iter=n_iter)


def stratified(summaries: dict[str, dict]) -> dict:
    out = {}
    for name, s in summaries.items():
        if s.get("n", 0) == 0:
            out[name] = dict(mrr=0.0, n=0, top1_acc=0.0, top5_acc=0.0, top25_recall=0.0)
        else:
            out[name] = {k: s[k] for k in ("mrr", "n", "top1_acc", "top5_acc", "top25_recall")}
    return out
