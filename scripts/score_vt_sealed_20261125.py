"""Score a sealed VT tape with the metric's safe heavy-atom prefilter."""

import argparse
import csv
from functools import lru_cache
import json
from pathlib import Path
from shutil import copyfile
import sys

from replay_vt_20261125 import BASE, PINS, digest, environment, load_truth, read_lists, save, score


def evaluate(source, output):
    environment()
    import validation.metric as metric

    seal_path = source / "predictions_seal.json"
    seal = json.loads(seal_path.read_text(encoding="utf-8"))
    tape = source / "vt_candidates.json"
    gate_path = source / "query_gate.csv"
    if digest(BASE) != PINS[BASE]:
        raise ValueError("Baseline tape differs from the frozen parent")
    base = read_lists(BASE)
    if seal["query_count"] != len(base) or digest(tape) != seal["candidate_tape_sha256"]:
        raise ValueError("Wrong candidate tape or query scope")
    if digest(gate_path) != seal["gate_sha256"]:
        raise ValueError("Gate tape differs from seal")
    arms = {}
    for name, expected in seal["lists_sha256"].items():
        path = source / f"{name}.csv"
        if digest(path) != expected:
            raise ValueError(f"Prediction seal failed for {name}")
        arms[name] = read_lists(path)
    with gate_path.open(encoding="utf-8", newline="") as handle:
        gate = {row["molecule_id"]: (row["eligible"].lower() == "true",)
                for row in csv.DictReader(handle)}
    candidates = json.loads(tape.read_text(encoding="utf-8"))
    if any(set(group) != set(base) for group in [gate, candidates, *arms.values()]):
        raise ValueError("Sealed artifact IDs differ")
    sys.path.insert(0, str(source / "upstream"))
    import vt_core

    config = json.loads((source / "configuration.json").read_text(encoding="utf-8"))
    if digest(Path(vt_core.__file__)) != config["source_modules_sha256"]["vt_core.py"]:
        raise ValueError("Unexpected window function code")
    truth_path, _, _ = load_truth(base)
    output.mkdir(parents=True, exist_ok=False)
    copyfile(seal_path, output / "predictions_seal.json")
    with truth_path.open(encoding="utf-8-sig", newline="") as handle:
        compositions = {metric.heavy_atom_composition(row["smiles"]) for row in csv.DictReader(handle)}
    if None in compositions:
        raise ValueError("Unresolvable truth composition")
    identity = metric.identity

    @lru_cache(maxsize=100000)
    def filtered_identity(smiles):
        if metric.heavy_atom_composition(smiles) in compositions:
            return identity(smiles)
        return None

    metric.identity = filtered_identity
    try:
        score(output, config["selected_queries"], base, candidates, gate, arms, vt_core)
    finally:
        metric.identity = identity
    save(output / "evaluation_receipt.json", {
        "method": "Safe heavy-atom composition prefilter across all nonlocked truths",
        "source_configuration_sha256": digest(source / "configuration.json"),
        "source_seal_sha256": digest(seal_path),
        "baseline_sha256": digest(BASE),
        "metric_source_sha256": digest(Path(metric.__file__)),
        "evaluator_sha256": digest(Path(__file__)),
        "metrics_sha256": digest(output / "metrics.json"),
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    evaluate(args.source.resolve(), args.out.resolve())
