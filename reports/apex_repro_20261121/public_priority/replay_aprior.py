"""Score a frozen Taey candidate list before and after the published APRIOR tail reorder."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from validation.metric import assert_official_rdkit, identity

GAMMA = 1.5
WEIGHT = 0.5


def reorder(candidates, likelihoods):
    known = sorted(value for value in likelihoods if value is not None)
    if not known:
        return list(candidates)
    median = known[len(known) // 2]
    scores = [
        -GAMMA * math.log(index + 1) + WEIGHT * (median if value is None else value)
        for index, value in enumerate(likelihoods)
    ]
    tail = sorted(range(1, len(candidates)), key=lambda index: (-scores[index], index))
    return [candidates[0], *(candidates[index] for index in tail)]


def read_smiles(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["molecule_id", "smiles"]:
            raise ValueError(f"Expected molecule_id and smiles columns in {path}")
        result = {}
        for row in reader:
            query = row["molecule_id"]
            smiles = row["smiles"]
            if not query or not smiles or query in result:
                raise ValueError(f"Invalid or repeated molecule in {path}: {query!r}")
            result[query] = smiles
    if not result:
        raise ValueError(f"No molecules in {path}")
    return result


def rank(candidates, expected):
    return next((index for index, smiles in enumerate(candidates, 1) if identity(smiles) == expected), 0)


def metrics(ranks):
    count = len(ranks)
    return {
        "mrr_at_25": sum(1 / value for value in ranks if value) / count,
        "top1_accuracy": ranks.count(1) / count,
        "recall_at_25": (count - ranks.count(0)) / count,
    }


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--log-likelihoods", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert_official_rdkit()
    candidate_hash = sha256(args.candidates.read_bytes()).hexdigest()
    score_input = json.loads(args.log_likelihoods.read_text(encoding="utf-8-sig"))
    candidates = {query: smiles.split(";") for query, smiles in read_smiles(args.candidates).items()}
    if score_input["candidate_csv_sha256"] != candidate_hash or score_input["by_id"].keys() != candidates.keys():
        raise ValueError("Likelihoods must refer to the exact candidate CSV and query set")
    reranked = {}
    for query, items in candidates.items():
        values = score_input["by_id"][query]
        if len(values) != len(items) or not 1 <= len(items) <= 25 or not all(items):
            raise ValueError(f"Invalid candidate or likelihood count for {query}")
        if any(value is not None and (type(value) not in (int, float) or not math.isfinite(value)) for value in values):
            raise ValueError(f"Invalid likelihood for {query}")
        reranked[query] = reorder(items, values)
        if reranked[query][0] != items[0] or Counter(reranked[query]) != Counter(items):
            raise RuntimeError(f"Candidate or leader integrity failure for {query}")

    args.output.mkdir(parents=True, exist_ok=False)
    prediction_path = args.output / "aprior_2to25.csv"
    write_csv(prediction_path, ("molecule_id", "smiles"), ((query, ";".join(items)) for query, items in reranked.items()))
    truth = {query: identity(smiles) for query, smiles in read_smiles(args.truth).items()}
    if truth.keys() != candidates.keys() or not all(truth.values()):
        raise ValueError("Truth must cover exactly the candidate queries with valid structures")
    paired = [(query, rank(items, truth[query]), rank(reranked[query], truth[query])) for query, items in candidates.items()]
    write_csv(args.output / "per_query.csv", ("molecule_id", "baseline_rank", "aprior_rank"), paired)
    baseline = metrics([base for _, base, _ in paired])
    aprior = metrics([new for _, _, new in paired])
    summary = {
        "queries": len(paired),
        "changed_lists": sum(items != reranked[query] for query, items in candidates.items()),
        "settings": {"gamma": GAMMA, "lambda": WEIGHT, "keep_rank_1": True},
        "baseline": baseline,
        "aprior_2to25": aprior,
        "paired_difference": {name: aprior[name] - baseline[name] for name in baseline},
        "sha256": {
            "candidates": candidate_hash,
            "log_likelihoods": sha256(args.log_likelihoods.read_bytes()).hexdigest(),
            "truth": sha256(args.truth.read_bytes()).hexdigest(),
            "prediction": sha256(prediction_path.read_bytes()).hexdigest(),
            "replay_source": sha256(Path(__file__).read_bytes()).hexdigest(),
        },
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
