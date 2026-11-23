"""Paired network diagnostics with complete graph components as sampling units.

Use one value per query, such as reciprocal rank for MRR@25 or a top-one
indicator. The observed effect weights queries equally. Confidence intervals
resample components with replacement and calculate the query-weighted effect
within each draw. Tests describe nonzero component effects and assume component
independence under their stated nulls.

The restricted donor placebo leaves the real mapping outside the shuffle
sample space. Its empirical tails describe that synthetic reference only.
"""
from __future__ import annotations

import argparse
import json
from math import comb

import numpy as np


DEFAULT_SEED = 20261118
DEFAULT_BOOTSTRAP_TRIALS = 10_000
ZERO_TOLERANCE = 1e-12
MAX_EXACT_SIGN_FLIP_COMPONENTS = 20


def _sign_test(positive, negative):
    """Exact two-sided binomial test on the signs of nonzero effects."""
    nonzero = positive + negative
    if nonzero == 0:
        return 1.0
    tail = sum(comb(nonzero, k) for k in range(min(positive, negative) + 1))
    return min(1.0, 2 * tail / 2 ** nonzero)


def _sign_flip_test(component_sums):
    """Enumerate signs of fixed component magnitudes under a symmetric null."""
    if len(component_sums) > MAX_EXACT_SIGN_FLIP_COMPONENTS:
        return None
    null_sums = np.array([0.0])
    for value in np.abs(component_sums):
        null_sums = np.concatenate((null_sums - value, null_sums + value))
    observed = abs(component_sums.sum())
    return float(np.mean(np.abs(null_sums) >= observed - ZERO_TOLERANCE))


def summarize_paired(after, before, component_ids, *, mask=None, seed=DEFAULT_SEED,
                     bootstrap_trials=DEFAULT_BOOTSTRAP_TRIALS):
    """Summarize `after - before` for aligned one-dimensional query arrays.

    `component_ids` contains string or integer IDs from the full graph, with a
    distinct graph component for each isolate. `mask` is an optional Boolean
    vector defined before examining outcome labels. For a subset, its queries
    within each original graph component remain a single sampling unit.

    Output is JSON-serializable. `exact_component_sign_p_two_sided` tests a
    probability of one-half for each independent nonzero component sign.
    `exact_component_sign_flip_p_two_sided` additionally conditions on component
    magnitudes and tests independent, symmetric component signs. The latter is
    null if there are over 20 nonzero components. Neither is an assignment-based
    randomization test for the observed algorithm comparison.
    """
    after = np.asarray(after, dtype=float)
    before = np.asarray(before, dtype=float)
    component_ids = np.asarray(component_ids, dtype=object)
    if after.ndim != 1 or not (after.shape == before.shape == component_ids.shape):
        raise ValueError('Paired outcomes and component IDs must be aligned one-dimensional vectors')
    if not (np.isfinite(after).all() and np.isfinite(before).all()):
        raise ValueError('Paired outcomes must be finite')
    if bootstrap_trials < 1:
        raise ValueError('At least one bootstrap draw is required')
    if mask is None:
        mask = np.ones(len(after), dtype=bool)
    else:
        mask = np.asarray(mask)
        if mask.dtype != bool or mask.shape != after.shape:
            raise ValueError('Subset mask must be an aligned Boolean vector')

    groups = {}
    for idx in np.flatnonzero(mask):
        component = component_ids[idx]
        if isinstance(component, np.generic):
            component = component.item()
        if not isinstance(component, (int, str)):
            raise ValueError('Component IDs must be strings or integers')
        groups.setdefault(component, []).append(idx)

    delta = after - before
    rows = []
    for component, indices in groups.items():
        subset = delta[indices]
        positive = int(np.count_nonzero(subset > ZERO_TOLERANCE))
        negative = int(np.count_nonzero(subset < -ZERO_TOLERANCE))
        rows.append(dict(component_id=component, queries=len(indices),
                         after_mean=float(after[indices].mean()),
                         before_mean=float(before[indices].mean()),
                         delta_sum=float(subset.sum()), delta_mean=float(subset.mean()),
                         positive_queries=positive, negative_queries=negative,
                         tied_queries=len(indices) - positive - negative))

    query_count = int(mask.sum())
    component_count = len(rows)
    sums = np.asarray([row['delta_sum'] for row in rows])
    counts = np.asarray([row['queries'] for row in rows], dtype=np.int64)
    positive = int(np.count_nonzero(sums > ZERO_TOLERANCE))
    negative = int(np.count_nonzero(sums < -ZERO_TOLERANCE))
    nonzero_sums = sums[np.abs(sums) > ZERO_TOLERANCE]
    ci = None
    if component_count:
        rng = np.random.Generator(np.random.PCG64(seed))
        draws = rng.integers(component_count, size=(bootstrap_trials, component_count))
        effects = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
        ci = np.percentile(effects, [2.5, 97.5], method='linear').tolist()

    result = dict(queries=query_count, components=component_count,
                  after_mean=float(after[mask].mean()) if query_count else None,
                  before_mean=float(before[mask].mean()) if query_count else None,
                  delta_sum=float(sums.sum()), delta_mean=float(sums.sum() / query_count) if query_count else None,
                  positive_queries=sum(row['positive_queries'] for row in rows),
                  negative_queries=sum(row['negative_queries'] for row in rows),
                  tied_queries=sum(row['tied_queries'] for row in rows),
                  positive_components=positive, negative_components=negative,
                  tied_components=component_count - positive - negative,
                  component_bootstrap_ci_95=ci,
                  bootstrap_seed=seed, bootstrap_trials=bootstrap_trials,
                  zero_tolerance=ZERO_TOLERANCE,
                  exact_component_sign_p_two_sided=_sign_test(positive, negative) if component_count else None,
                  exact_component_sign_flip_p_two_sided=_sign_flip_test(nonzero_sums) if component_count else None,
                  component_rows=rows)
    return result


def summarize_placebo(real_delta, placebo_deltas):
    """Compare an observed effect to a restricted donor placebo distribution.

    Use the same denominator and outcome contrast for every effect. The
    descriptive upper tail counts effects at least as large as the real effect.
    The strict percentile and tie-inclusive percentile bound expose discreteness.
    """
    real_delta = float(real_delta)
    values = np.asarray(placebo_deltas, dtype=float)
    if (values.ndim != 1 or not len(values) or not np.isfinite(values).all()
            or not np.isfinite(real_delta)):
        raise ValueError('Placebo contrast requires finite real and nonempty placebo effects')
    deviations = values - real_delta
    lower = int(np.count_nonzero(deviations < -ZERO_TOLERANCE))
    higher = int(np.count_nonzero(deviations > ZERO_TOLERANCE))
    count = len(values)
    ties = count - lower - higher
    quantiles = np.percentile(values, [2.5, 50, 97.5], method='linear').tolist()
    return dict(protocol='restricted_donor_placebo_descriptive', real_delta=real_delta,
                draws=count, placebo_mean=float(values.mean()), placebo_quantiles_025_50_975=quantiles,
                below_real=lower, tied_real=ties, above_real=higher,
                percentile_bounds=[lower / count, (lower + ties) / count],
                descriptive_upper_tail_fraction=(higher + ties) / count)


def classify_ab_confidence(cosines, matched_peaks, *, has_match=None):
    """Classify frozen AB matches using spectral evidence alone.

    The production acceptance threshold is cosine 0.80 and four matched peaks.
    Cosine 0.90 and six peaks define the stronger diagnostic bin. These bins do
    not incorporate the head-dependent library protection or proposal guard.
    """
    cosines = np.asarray(cosines, dtype=float)
    matched_peaks = np.asarray(matched_peaks, dtype=float)
    if cosines.ndim != 1 or cosines.shape != matched_peaks.shape:
        raise ValueError('AB cosine and matched-peak vectors must align')
    eligible = np.isfinite(cosines) & np.isfinite(matched_peaks)
    if has_match is not None:
        has_match = np.asarray(has_match)
        if has_match.dtype != bool or has_match.shape != cosines.shape:
            raise ValueError('AB match flags must be an aligned Boolean vector')
        eligible &= has_match
    moderate = eligible & (cosines >= .80) & (matched_peaks >= 4)
    strong = eligible & (cosines >= .90) & (matched_peaks >= 6)
    return np.select([strong, moderate], ['ab_pass_strong', 'ab_pass_moderate'],
                     default='no_production_threshold')


def holm_adjust(p_values):
    """Adjust a predeclared family of hypothesis-test p-values, keyed by label."""
    values = {label: float(value) for label, value in p_values.items()}
    if not all(0 <= p <= 1 for p in values.values()):
        raise ValueError('Holm adjustment requires p-values in [0, 1]')
    running = 0.0
    adjusted = {}
    for index, (label, p) in enumerate(sorted(values.items(), key=lambda item: item[1])):
        running = max(running, min(1.0, (len(values) - index) * p))
        adjusted[label] = running
    return {label: adjusted[label] for label in values}


def _self_check():
    after = [1, 0, 1, 0, .5]
    before = [0, 0, 0, 1, .5]
    ids = ['large', 'large', 'large', 'negative', 'isolate']
    full = summarize_paired(after, before, ids)
    assert full['queries'] == 5 and full['components'] == 3
    assert full['delta_mean'] == .2
    assert full['positive_components'] == full['negative_components'] == full['tied_components'] == 1
    assert full['exact_component_sign_p_two_sided'] == 1.0
    assert full['exact_component_sign_flip_p_two_sided'] == 1.0
    assert full['component_bootstrap_ci_95'] == [-1.0, 2 / 3]
    assert full == summarize_paired(after, before, ids)
    masked = summarize_paired(after, before, ids, mask=[True, False, True, True, False])
    assert masked['queries'] == 3 and masked['components'] == 2
    assert masked['delta_mean'] == 1 / 3
    assert masked['component_bootstrap_ci_95'] == [-1.0, 1.0]
    assert summarize_paired(after, before, ids, mask=[False] * 5)['delta_mean'] is None
    tied = summarize_paired(before, before, ids)
    assert tied['exact_component_sign_flip_p_two_sided'] == 1.0
    assert tied['component_bootstrap_ci_95'] == [0.0, 0.0]
    positive = summarize_paired([1] * 6, [0] * 6, list(range(6)))
    assert positive['exact_component_sign_p_two_sided'] == 2 / 64
    assert positive['exact_component_sign_flip_p_two_sided'] == 2 / 64
    placebo = summarize_placebo(.2, [.1, .2, .2, .3])
    assert placebo['below_real'] == placebo['above_real'] == 1
    assert placebo['percentile_bounds'] == [.25, .75]
    assert placebo['descriptive_upper_tail_fraction'] == .75
    bins = classify_ab_confidence([.799, .8, .9, .9, .95, None], [6, 4, 5, 6, 7, 0],
                                  has_match=[True, True, True, True, False, False])
    assert bins.tolist() == ['no_production_threshold', 'ab_pass_moderate', 'ab_pass_moderate',
                             'ab_pass_strong', 'no_production_threshold', 'no_production_threshold']
    assert holm_adjust({'a': .01, 'b': .03, 'c': .025}) == {'a': .03, 'b': .05, 'c': .05}
    json.dumps(dict(paired=full, placebo=placebo), allow_nan=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-check', action='store_true', required=True)
    parser.parse_args()
    _self_check()
    print('component statistics self-check passed')
