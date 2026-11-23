%%writefile experiments/ranking/rank.py
"""Train on source-held-out auxiliary molecules and rerank a fixed candidate set."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
CHEMISTRY = ["theory_linear_mean", "theory_sqrt_mean", "theory_linear_best",
             "theory_specific_mean", "theory_chance_adjusted", "theory_resolved_fraction"]
MI_FEATURES = ["ecfp_rival_similarity", "ecfp_neighbor_support", "ecfp_top3_affinity",
               "ecfp_isolated_environments", "ecfp_bits_per_atom", "ecfp_local_competition",
               "mirror_overlap", "mirror_query_unmatched", "mirror_ref_unmatched",
               "mirror_query_peak_coverage", "mirror_ref_peak_coverage", "mirror_matched_peaks",
               "mirror_usable"]
KEYS = ["query_id", "candidate_id", "baseline_rank"]
AUXILIARY = ("gnps", "massbank", "pluskal_ms2")


def file_hash(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def save(path, obj):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def paired_keys(table):
    return list(zip(table["query_id"].to_pylist(), table["candidate_id"].to_pylist()))


def arrange(table, features, chemistry=None, mi=None):
    """Join optional structure evidence by exact keys and retain original candidates."""
    table = table.sort_by([("query_id", "ascending"), ("baseline_rank", "ascending")])
    keys = paired_keys(table)
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate query/candidate pair")
    for sidecar, names, source in ((chemistry, CHEMISTRY, "Chemistry"), (mi, MI_FEATURES, "MI")):
        if sidecar is None:
            continue
        incoming = paired_keys(sidecar)
        if len(incoming) != len(keys) or set(incoming) != set(keys):
            raise ValueError(f"{source} candidate set differs from frozen spectral candidate set")
        index = {key: i for i, key in enumerate(incoming)}
        aligned = sidecar.take(pa.array([index[key] for key in keys], type=pa.int64()))
        for name in names:
            if name in features:
                table = table.append_column(name, aligned[name])
    rank = table["baseline_rank"].to_numpy()
    query = np.array(table["query_id"].to_pylist(), dtype=object)
    if len(query):
        starts = np.r_[0, np.flatnonzero(query[1:] != query[:-1]) + 1]
        counts = np.diff(np.r_[starts, len(query)])
        if max(counts) > 25 or not np.array_equal(rank, np.arange(len(rank)) - np.repeat(starts, counts) + 1):
            raise ValueError("Expected contiguous baseline ranks 1 through at most 25")
    for name in features:
        if name not in table.column_names:
            raise ValueError(f"Missing frozen inference feature {name}")
    return table.select(KEYS + features)


def columns(table, names):
    return np.column_stack([np.asarray(table[name].to_numpy(), dtype=float) for name in names])


def group_offsets(table):
    ids = np.array(table["query_id"].to_pylist(), dtype=object)
    starts = np.r_[0, np.flatnonzero(ids[1:] != ids[:-1]) + 1] if len(ids) else np.empty(0, dtype=int)
    sizes = np.diff(np.r_[starts, len(ids)])
    return starts, sizes


def transform(table, model):
    """Use training-only scaling and contrasts within each retrieved list."""
    x = columns(table, model["features"])
    x = np.where(np.isfinite(x), x, model["median"])
    tails = np.array(model["log_scale"], dtype=bool)
    x[:, tails] = np.sign(x[:, tails]) * np.log1p(np.abs(x[:, tails]))
    x = np.clip((x - np.array(model["center"])) / np.array(model["scale"]), -6, 6)
    starts, counts = group_offsets(table)
    relative = x - np.repeat(np.maximum.reduceat(x, starts, axis=0), counts, axis=0) if len(x) else x.copy()
    return np.column_stack([x, relative])


def train_scale(table, features):
    x = columns(table, features)
    median = np.array([np.median(c[np.isfinite(c)]) if np.isfinite(c).any() else 0 for c in x.T])
    x = np.where(np.isfinite(x), x, median)
    tails = np.quantile(np.abs(x), .99, axis=0) > 5
    x[:, tails] = np.sign(x[:, tails]) * np.log1p(np.abs(x[:, tails]))
    return {"features": list(features), "median": median.tolist(), "log_scale": tails.tolist(),
            "center": np.mean(x, axis=0).tolist(), "scale": np.maximum(np.std(x, axis=0), .03).tolist()}


def tree_scores(x, trees):
    scores = np.zeros(len(x), dtype=float)
    for tree in trees:
        at = np.zeros(len(x), dtype=np.int32)
        feature = np.array(tree["feature"])
        left, right = np.array(tree["left"]), np.array(tree["right"])
        threshold = np.array(tree["threshold"])
        active = np.flatnonzero(left[at] != 0)
        while len(active):
            nodes = at[active]
            at[active] = np.where(x[active, feature[nodes]] <= threshold[nodes], left[nodes], right[nodes])
            active = active[left[at[active]] != 0]
        scores += np.array(tree["value"])[at]
    return scores


def fit_models(table, features, methods):
    from scipy.optimize import minimize
    from sklearn.ensemble import HistGradientBoostingClassifier

    start, count = group_offsets(table)
    y = np.array([a == b for a, b in paired_keys(table)])
    group_valid = (np.add.reduceat(y.astype(int), start) == 1) & (count >= 2)
    valid = np.repeat(group_valid, count)
    if np.count_nonzero(group_valid) < 2:
        raise ValueError("Too few covered auxiliary molecules with competing candidates")
    model = train_scale(table, features)
    x = transform(table, model)[valid]
    y = y[valid]
    count = count[group_valid]
    start = np.r_[0, np.cumsum(count[:-1])]
    if "conditional_logit" in methods:
        linear_x = x[:, :len(features)]
        def loss(coef):
            score = linear_x @ coef
            e = np.exp(score - np.repeat(np.maximum.reduceat(score, start), count))
            probs = e / np.repeat(np.add.reduceat(e, start), count)
            error = -np.log(np.maximum(probs[y], 1e-300)).mean()
            gradient = linear_x.T @ (probs - y) / len(count)
            return error + .025 * np.dot(coef, coef) / 2, gradient + .025 * coef
        result = minimize(loss, np.zeros(linear_x.shape[1]), method="L-BFGS-B", jac=True,
                          options={"maxiter": 300, "ftol": 1e-10})
        if not result.success:
            raise RuntimeError(f"Conditional-logit fit failed: {result.message}")
        model["coefficients"] = result.x.tolist()
    if "histogram_boosting" in methods:
        weights = np.where(y, 1., 1. / np.repeat(count - 1, count))
        weights *= len(weights) / weights.sum()
        gb = HistGradientBoostingClassifier(learning_rate=.07, max_iter=100, max_leaf_nodes=7,
            min_samples_leaf=24, l2_regularization=2., early_stopping=False, random_state=20261119)
        gb.fit(x, y, sample_weight=weights)
        trees = []
        for stage, in gb._predictors:
            nodes = stage.nodes
            trees.append({key: nodes[src].tolist() for key, src in
                          (("feature", "feature_idx"), ("left", "left"), ("right", "right"),
                           ("threshold", "num_threshold"), ("value", "value"))})
        model["trees"] = trees
        model["boosting_intercept"] = float(gb._baseline_prediction.ravel()[0])
        portable = tree_scores(x, trees) + model["boosting_intercept"]
        if not np.allclose(portable, gb.decision_function(x), rtol=1e-12, atol=1e-12):
            raise ValueError("Portable tree predictions differ from training runtime")
    return model


def scores(table, model, method):
    if method == "baseline":
        return table["cosine_max"].to_numpy() * 10.
    x = transform(table, model)
    parts = []
    if method in ("conditional_logit", "ensemble"):
        parts.append(x[:, :len(model["features"])] @ np.asarray(model["coefficients"]))
    if method in ("histogram_boosting", "ensemble"):
        parts.append(tree_scores(x, model["trees"]) + model["boosting_intercept"])
    return np.mean(parts, axis=0)


def make_ranks(table, score):
    starts, counts = group_offsets(table)
    rank = np.empty(len(table), dtype=int)
    for start, count in zip(starts, counts):
        rows = slice(start, start+count)
        order = np.argsort(-score[rows], kind="stable")
        rank[start + order] = np.arange(1, count+1)
    return rank


def predict(features, model, chemistry=None, mi=None):
    table = arrange(features, model["features"], chemistry, mi)
    base = scores(table, model, "baseline")
    alpha = model["alpha"]
    score = (1.-alpha)*base + alpha*scores(table, model, model["method"])
    ranking = table.select(KEYS).append_column("rank", pa.array(make_ranks(table, score)))
    return ranking.append_column("score", pa.array(score)).sort_by([("query_id","ascending"),("rank","ascending")])


def truth_ranks(table, ranks, all_ids):
    result = dict.fromkeys(all_ids, 0)
    for (qid, candidate), rank in zip(paired_keys(table), ranks):
        if qid not in result:
            raise ValueError("Unexpected candidate query")
        if qid == candidate:
            result[qid] = int(rank)
    return np.array(list(result.values()), dtype=int)


def metrics(rank):
    rr = np.divide(1., rank, out=np.zeros(len(rank)), where=rank>0)
    return {"molecules":len(rank), "top1_count":int((rank==1).sum()), "top1":float((rank==1).mean()),
            "top25_count":int((rank>0).sum()), "recall25":float((rank>0).mean()), "mrr25":float(rr.mean())}


def source_panel(dirs, features, chemistry, mi):
    tables, all_ids = [], set()
    for d in dirs:
        table = pq.read_table(d/"features.parquet")
        label_file = pq.read_table(d/"features_queries.parquet", columns=["query_id"])
        ids = label_file["query_id"].to_pylist()
        if len(set(ids)) != len(ids) or set(ids) & all_ids:
            raise ValueError("Overlapping query groups in training shards")
        all_ids.update(ids)
        chem = pq.read_table(d/"chemistry.parquet") if chemistry else None
        extra = pq.read_table(d/"mi.parquet") if mi else None
        tables.append(arrange(table, features, chem, extra))
    return pa.concat_tables(tables).sort_by([("query_id","ascending"),("baseline_rank","ascending")]), sorted(all_ids)
