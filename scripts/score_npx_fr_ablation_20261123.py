"""Score sealed fixed-candidate FR/NPX prediction tapes with official identities."""

import argparse
from collections import Counter
import csv
from functools import lru_cache
import json
import math
from pathlib import Path

import numpy as np

from replay_taey_aprior_20261123 import environment, read_lists, write_lists
from replay_taey_heads_20261123 import PANEL, REPORT, digest, save
from network_component_statistics_20261118 import summarize_paired

ARMS = ("base", "fr", "npx", "combo")
MISSING = 26


def load_truth(expected_ids):
    path = PANEL / "truth.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        truth = {row["molecule_id"]: row["official_identity"] for row in csv.DictReader(handle)}
    if len(truth) != 189 or set(truth) != set(expected_ids):
        raise ValueError("Wrong nonlocked panel")
    result = {}
    if (REPORT / "cohort_per_query.csv").exists():
        with (REPORT / "cohort_per_query.csv").open(encoding="utf-8-sig", newline="") as handle:
            result = {row["molecule_id"]: row for row in csv.DictReader(handle)}
        if set(result) != set(truth):
            raise ValueError("Exposure audit coverage differs")
    return path, truth, result


def prepare(baseline, shifted, output):
    """Retain the final baseline Top-2 while using the shifted remaining order."""
    base, fr = read_lists(baseline), read_lists(shifted)
    if list(base) != list(fr):
        raise ValueError("FR query coverage differs")
    if any(Counter(base[m]) != Counter(fr[m]) or base[m][:1] != fr[m][:1] for m in base):
        raise ValueError("Fixed FR ran on different candidates or changed rank 1")
    protected = {}
    for mid, cands in base.items():
        head, tail = cands[:2], list(fr[mid])
        for smiles in head:
            tail.remove(smiles)
        protected[mid] = head + tail
    if any(Counter(base[m]) != Counter(protected[m]) for m in base):
        raise ValueError("Top-2 guard changed candidate support")
    write_lists(output, protected)
    save(output.with_suffix(".receipt.json"), dict(
        baseline_sha256=digest(baseline), input_sha256=digest(shifted), output_sha256=digest(output),
        top2_guards=sum(base[m][:2] != fr[m][:2] for m in base),
        code_sha256=digest(Path(__file__))))


def estimates(ranks):
    return dict(mrr_at_25=float(np.where(ranks < MISSING, 1 / ranks, 0).mean()),
                top1_accuracy=float((ranks == 1).mean()), top1_count=int((ranks == 1).sum()),
                recall_at_25=float((ranks < MISSING).mean()), recall_count=int((ranks < MISSING).sum()),
                n=len(ranks))


def contrast(before, after, seed):
    delta = reciprocal(after) - reciprocal(before)
    rng = np.random.default_rng(seed)
    samples = rng.integers(0, len(delta), size=(10000, len(delta)))
    lo, hi = np.quantile(delta[samples].mean(axis=1), (0.025, 0.975))
    return dict(delta_mrr_at_25=float(delta.mean()), paired_query_bootstrap_ci95=[float(lo), float(hi)],
                improved=int((after < before).sum()), harmed=int((after > before).sum()),
                unchanged=int((after == before).sum()), recovered_top1=int(((after == 1) & (before != 1)).sum()),
                lost_top1=int(((after != 1) & (before == 1)).sum()),
                gained_recall=int(((after < MISSING) & (before == MISSING)).sum()),
                lost_recall=int(((after == MISSING) & (before < MISSING)).sum()))


def reciprocal(values):
    return np.where(values < MISSING, 1 / values, 0)


def component_intervals(contrasts, ranks, base):
    graph = PANEL / "graph/components.csv"
    with graph.open(encoding="utf-8-sig", newline="") as handle:
        groups = {mid: row["component_id"] for row in csv.DictReader(handle)
                  for mid in json.loads(row["molecule_ids"])}
    if set(groups) != set(base):
        raise ValueError("Historical graph does not bind the whole panel")
    group_order = [groups[mid] for mid in base]
    intervals = {}
    for name, (left, right) in contrasts.items():
        intervals[name] = summarize_paired(reciprocal(ranks[right]), reciprocal(ranks[left]),
                                            group_order, seed=20261123)
    return dict(graph_sha256=digest(graph), implementation_sha256=digest(Path(
        __file__).with_name("network_component_statistics_20261118.py")), contrasts=intervals)


def npx_saturation(path, rows, ranks):
    input_path = path.with_name(path.stem + "_candidate_probs.csv")
    if not input_path.exists():
        return None
    limits = (1 / (1 + math.exp(4)), 1 / (1 + math.exp(-4)))
    categories = {}
    with input_path.open(encoding="utf-8-sig", newline="") as handle:
        probabilities = iter(csv.DictReader(handle))
        for mid, candidates in rows.items():
            for place, smiles in enumerate(candidates, 1):
                row = next(probabilities)
                if (row["molecule_id"], int(row["original_rank"]), row["smiles"]) != (mid, place, smiles):
                    raise ValueError(f"NPX probabilities differ from input prediction order in {mid}")
                value = row["npx_probability"]
                if place > 1:
                    side = "unknown" if not value else "minus4" if float(value) <= limits[0] else (
                        "plus4" if float(value) >= limits[1] else "interior")
                    categories.setdefault(mid, {})[place] = side
        if next(probabilities, None) is not None:
            raise ValueError("Unexpected extra NPX probability row")
    correct = [categories[mid][rank] for mid, rank in zip(rows, ranks) if 1 < rank < MISSING]
    return dict(probability_csv_sha256=digest(input_path),
                tail_candidate_logit_bins=dict(Counter(side for row in categories.values() for side in row.values())),
                all_tail_clipped_high_queries=sum(set(row.values()) == {"plus4"} for row in categories.values()),
                correct_movable_candidate_logit_bins=dict(Counter(correct)))


def score(arm_paths, output, scope, p5_csv):
    environment()
    from validation.metric import identity
    identify = lru_cache(maxsize=40000)(identity)
    if not set(ARMS).issubset(arm_paths):
        raise ValueError("Four fixed candidate arms are required")
    arms = {tag: read_lists(path) for tag, path in arm_paths.items()}
    base = arms["base"]
    if any(list(rows) != list(base) for rows in arms.values()):
        raise ValueError("Arm query coverage or row order differs")
    for mid, cands in base.items():
        for tag in ARMS[1:]:
            if Counter(arms[tag][mid]) != Counter(cands) or arms[tag][mid][0] != cands[0]:
                raise ValueError(f"Changed fixed candidate set or Top-1 in {tag}/{mid}")
        if arms["fr"][mid][:2] != cands[:2]:
            raise ValueError(f"FR changed Top-2 in {mid}")
    if any(arms["combo"][mid][:1] != arms["fr"][mid][:1] for mid in base):
        raise ValueError("NPX changed FR's top candidate")
    pins = {tag: digest(path) for tag, path in arm_paths.items()}
    output.mkdir(parents=True, exist_ok=True)
    save(output / "predictions_seal.json", dict(
        scope=scope, arm_sha256=pins, arm_paths={k: str(v) for k, v in arm_paths.items()},
        evaluator_sha256=digest(Path(__file__))))
    truth_path, truth, exposure = load_truth(base)
    p5 = {}
    if p5_csv:
        with p5_csv.open(encoding="utf-8-sig", newline="") as handle:
            p5 = {row["molecule_id"]: row for row in csv.DictReader(handle)}
        if set(p5) != set(base):
            raise ValueError("P5 cohort does not align with scores")

    ranks = {tag: np.asarray([
        next((idx for idx, smi in enumerate(rows[mid], 1) if identify(smi) == truth[mid]), MISSING)
        for mid in base]) for tag, rows in arms.items()}
    contrasts = {"fr_vs_base": ("base", "fr"), "npx_vs_base": ("base", "npx"),
                 "combo_vs_base": ("base", "combo"), "npx_given_fr": ("fr", "combo"),
                 "fr_given_npx": ("npx", "combo")}
    contrasts.update({f"{tag}_vs_base": ("base", tag) for tag in arms if tag not in ARMS})
    subsets = {"all": np.ones(len(base), dtype=bool), "correct_in_movable_tail": (ranks["base"] > 2) &
               (ranks["base"] < MISSING), "incorrect_top1": ranks["base"] > 1}
    if p5:
        p5_used = np.asarray([int(p5[mid]["p5_inserted"]) > 0 for mid in base])
        p5_scored = np.asarray([int(p5[mid]["p5_inserted_fr_scored"]) > 0 for mid in base])
        subsets.update(with_p5_insertion=p5_used, without_p5_insertion=~p5_used,
                       with_fr_scored_p5_insertion=p5_scored)
    if exposure:
        aprior_unseen = np.array([exposure[mid]["aprior_training_official_match"].lower() == "false" for mid in base])
        fr_declared_validation = np.asarray([exposure[mid]["fr_declared_hash_partition"] == "validation" for mid in base])
        subsets.update(no_exact_aprior_training_identity=aprior_unseen,
                       declared_fr_validation_partition=fr_declared_validation,
                       both_declared_holds=aprior_unseen & fr_declared_validation)
        if "panel" in next(iter(exposure.values())):
            split = np.asarray([exposure[mid]["panel"] for mid in base])
            subsets.update({f"split_{v}": split == v for v in sorted(set(split))})
    summary = {}
    for name, mask in subsets.items():
        if mask.any():
            summary[name] = dict(
                arms={tag: estimates(values[mask]) for tag, values in ranks.items()},
                paired={tag: contrast(ranks[left][mask], ranks[right][mask], seed=20261123)
                        for tag, (left, right) in contrasts.items()})
    top_cases = {}
    with (output / "paired_ranks.csv").open("w", encoding="utf-8", newline="") as handle:
        context_columns = ("panel", "query_source", "aprior_training_official_match", "fr_declared_hash_partition")
        p5_columns = ("p5_inserted", "p5_inserted_fr_scored")
        fields = ["molecule_id", "official_identity"] + list(ranks) + list(contrasts)
        if exposure:
            fields.extend(context_columns)
        if p5:
            fields.extend(p5_columns)
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for idx, mid in enumerate(base):
            row = {"molecule_id": mid, "official_identity": truth[mid]}
            if exposure:
                row.update({field: exposure[mid].get(field) for field in context_columns})
            if p5:
                row.update({field: p5[mid].get(field) for field in p5_columns})
            row.update({tag: int(values[idx]) for tag, values in ranks.items()})
            for tag, (left, right) in contrasts.items():
                a, b = row[left], row[right]
                row[tag] = (1 / b if b < MISSING else 0) - (1 / a if a < MISSING else 0)
            writer.writerow(row)
    for tag, (left, right) in contrasts.items():
        changes = [(mid, int(ranks[left][i]), int(ranks[right][i])) for i, mid in enumerate(base)
                   if ranks[left][i] != ranks[right][i]]
        rr = lambda q: 1 / q if q < MISSING else 0
        changes.sort(key=lambda row: (rr(row[2]) - rr(row[1]), row[0]))
        top_cases[tag] = dict(
            improvements=[v for v in reversed(changes) if v[2] < v[1]][:5],
            harms=[v for v in changes if v[2] > v[1]][:5])
    interaction = reciprocal(ranks["combo"]) - reciprocal(ranks["fr"])
    interaction -= reciprocal(ranks["npx"]) - reciprocal(ranks["base"])
    component_file = output / "component_uncertainty.json"
    save(component_file, component_intervals(contrasts, ranks, base))
    save(output / "metrics.json", dict(
        status="passed", scope=scope, truth_sha256=digest(truth_path), predictions_sha256=pins,
        missing_rank_sentinel=MISSING, seed=20261123, paired_bootstrap_replicates=10000,
        fixed_candidate_arms=ARMS, total_candidates=sum(map(len, base.values())),
        p5_metadata_sha256=digest(p5_csv) if p5_csv else None,
        candidate_membership_differences={tag: sum(Counter(rows[m]) != Counter(base[m]) for m in base)
                                          for tag, rows in arms.items()},
        ordered_row_changes={tag: sum(rows[m] != base[m] for m in base) for tag, rows in arms.items()},
        fr_npx_mrr_interaction=float(interaction.mean()), cohorts=summary, top_cases=top_cases,
        component_uncertainty_sha256=digest(component_file),
        npx_saturation=dict(npx=npx_saturation(arm_paths["npx"], base, ranks["base"]),
                            combo=npx_saturation(arm_paths["combo"], arms["fr"], ranks["fr"])),
        paired_rank_csv_sha256=digest(output / "paired_ranks.csv")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    guard = sub.add_parser("protect-top2")
    guard.add_argument("--baseline", type=Path, required=True)
    guard.add_argument("--fr", type=Path, required=True)
    guard.add_argument("--output", type=Path, required=True)
    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--input", type=Path, nargs=2, action="append", metavar=("TAG", "CSV"), required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--scope", required=True)
    evaluate.add_argument("--p5-metadata", type=Path)
    args = parser.parse_args()
    if args.command == "protect-top2":
        prepare(args.baseline, args.fr, args.output)
    else:
        score({str(tag): path for tag, path in args.input}, args.output, args.scope, args.p5_metadata)
