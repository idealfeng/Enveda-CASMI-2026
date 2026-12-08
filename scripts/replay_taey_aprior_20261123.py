"""Use frozen .498 APRIOR code with a shared, identity-excluded offline fit."""

import argparse
from functools import lru_cache
import csv
import hashlib
from pathlib import Path
import sys
import time

from replay_taey_heads_20261123 import COMPETITION, NOTEBOOK, PANEL, PIN, REPO, REPORT, digest, save

import json
import pandas as pd

RESULT = REPORT / "aprior"
ORIGINAL_RECEIPT = REPO / "reports/aprior_repro_20261122/local_hidden_component/component_receipt.json"
EXCLUSIONS = REPORT / "cohort_verified/aprior_exclusion_keys.json"
TRAIN = REPO / COMPETITION / "train.parquet"


def environment():
    import lightgbm

    path = str(REPO / ".venv-network-win/Lib/site-packages")
    sys.path.insert(0, path)
    try:
        import rdkit
        from rdkit import Chem
    finally:
        sys.path.remove(path)
    if rdkit.__version__ != "2026.03.3" or lightgbm.__version__ != "4.6.0" or Chem.MolFromSmiles("CCO") is None:
        raise ValueError("Model or official-metric environment differs from the historical component")
    return lightgbm


def frozen_scope():
    if digest(NOTEBOOK) != PIN:
        raise ValueError("Wrong .498 notebook")
    book = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    scope = {}
    source = "".join(book["cells"][40]["source"])
    exec(compile(source, "frozen .498 APRIOR source", "exec"), scope)
    return scope, hashlib.sha256(source.encode()).hexdigest()


def training():
    environment()
    scope, source = frozen_scope()
    receipt = json.loads(ORIGINAL_RECEIPT.read_text(encoding="utf-8"))
    exclusions = json.loads(EXCLUSIONS.read_text(encoding="utf-8"))
    if digest(TRAIN) != receipt["train_sha256"] or exclusions["train_sha256"] != receipt["train_sha256"]:
        raise ValueError("Wrong APRIOR training snapshot")
    book = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    original = "".join(book["cells"][40]["source"])
    marker = "    keys = keys[rng.permutation(len(keys))[:n_train]]"
    if original.count(marker) != 1:
        raise ValueError("Unexpected APRIOR sample selector")
    modified = original.replace(marker, marker + "\n    keys = _exclude_sample_positions(keys)")
    denied = set(exclusions["excluded_positions"])

    def exclude_sample_positions(keys):
        sample_sha = hashlib.sha256("\n".join(keys).encode()).hexdigest()
        if (len(keys) != exclusions["sampled_keys"] or sample_sha != exclusions["sampled_order_sha256"] or
                exclusions["index_origin"] != 0 or not denied or min(denied) < 0 or max(denied) >= len(keys)):
            raise ValueError("APRIOR training sample changed")
        kept = [key for index, key in enumerate(keys) if index not in denied]
        if hashlib.sha256("\n".join(kept).encode()).hexdigest() != exclusions["retained_order_sha256"]:
            raise ValueError("APRIOR identity exclusion receipt differs")
        return kept

    scope["_exclude_sample_positions"] = exclude_sample_positions
    exec(compile(modified, "frozen .498 APRIOR with identity-disjoint sample", "exec"), scope)
    RESULT.mkdir(parents=True, exist_ok=True)
    (RESULT / "executed_cell40.py").write_text(modified, encoding="utf-8", newline="\n")
    started = time.monotonic()
    models, info = scope["ap_train"](TRAIN, n_train=60000, trees=300, seed=0,
                                    deadline=started + 1500)
    pins = []
    if info["train_molecules"] != 60000 - len(denied) or info["engine"] != "lightgbm":
        raise ValueError("APRIOR retained a denied position or dropped an eligible structure")
    for label, estimator, expected in zip(scope["_AP_OBS"], models, receipt["train"]["models"], strict=True):
        path = RESULT / f"model_{len(pins)}.txt"
        raw = estimator.booster_.model_to_string().encode()
        path.write_bytes(raw)
        pin = digest(path)
        if label != expected["adduct"]:
            raise ValueError(f"Wrong APRIOR adduct label {label}")
        pins.append(dict(adduct=label, file=path.name, sha256=pin))
    save(RESULT / "fit_receipt.json", dict(
        status="passed", seed=0, original_n_train=60000, trained_n=info["train_molecules"], trees=300,
        excluded_count=len(denied), exclusions_sha256=digest(EXCLUSIONS), models=pins,
        notebook_sha256=PIN, cell40_sha256=source, train_sha256=receipt["train_sha256"],
        executed_cell40_sha256=digest(RESULT / "executed_cell40.py"),
        historical_model_receipt_sha256=digest(ORIGINAL_RECEIPT), training=info,
        source_sha256=digest(Path(__file__)), fit_seconds=time.monotonic() - started))


def read_lists(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.DictReader(handle)
        if rows.fieldnames != ["molecule_id", "smiles"]:
            raise ValueError(f"Unexpected CSV schema in {path}")
        lists = {}
        for row in rows:
            mid, cands = row["molecule_id"], row["smiles"].split(";")
            if mid in lists or not (1 <= len(cands) <= 25) or not all(cands):
                raise ValueError(f"Malformed candidate list {mid} in {path}")
            lists[mid] = cands
        return lists


def write_lists(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["molecule_id", "smiles"])
        writer.writerows((mid, ";".join(values)) for mid, values in rows.items())


def apply(inputs, output, test):
    lightgbm = environment()
    scope, source = frozen_scope()
    fit = json.loads((RESULT / "fit_receipt.json").read_text(encoding="utf-8"))
    if fit["cell40_sha256"] != source:
        raise ValueError("APRIOR source changed")

    class BoosterProbability:
        def __init__(self, path):
            self.model = lightgbm.Booster(model_file=str(path))

        def predict_proba(self, features):
            import numpy as np
            probabilities = self.model.predict(features, num_threads=4)
            return np.column_stack((1 - probabilities, probabilities))

    models = []
    for entry in fit["models"]:
        path = RESULT / entry["file"]
        if digest(path) != entry["sha256"]:
            raise ValueError("APRIOR weight digest changed")
        models.append(BoosterProbability(path))
    feats = lru_cache(maxsize=20000)(scope["_ap_featurizer"]())
    query = pd.read_parquet(test, columns=["molecule_id", "adduct"])
    seen = query.groupby(query.molecule_id.astype(str)).adduct.agg(lambda values: set(map(str, values)))
    eligible = set(scope["_AP_TA"])
    receipt = {}
    for tag, path in inputs:
        initial = read_lists(path)
        if set(initial) != set(seen.index):
            raise ValueError(f"Wrong query cohort for {tag}")
        final = {}
        for mid, cands in initial.items():
            final[mid] = cands
            if seen[mid] & eligible:
                observed = {a: a in seen[mid] for a in scope["_AP_OBS"]}
                values = scope["ap_loglik"](models, feats, cands, observed)
                final[mid] = scope["ap_rerank"](cands, values)
        if any(sorted(v) != sorted(final[m]) or v[0] != final[m][0] for m, v in initial.items()):
            raise ValueError("APRIOR modified candidate support or rank 1")
        destination = output / f"{tag}.csv"
        write_lists(destination, final)
        receipt[tag] = dict(input=str(path), input_sha256=digest(path),
                            output_sha256=digest(destination),
                            changed_lists=sum(initial[m] != final[m] for m in initial))
    save(output / "aprior_application_receipt.json", dict(
        status="passed", source_sha256=digest(Path(__file__)), query_sha256=digest(test),
        fit_receipt_sha256=digest(RESULT / "fit_receipt.json"), arms=receipt))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("train")
    application = commands.add_parser("apply")
    application.add_argument("--input", type=Path, nargs=2, action="append", metavar=("TAG", "CSV"), required=True)
    application.add_argument("--output", type=Path, required=True)
    application.add_argument("--test", type=Path, default=PANEL / "test.parquet")
    args = parser.parse_args()
    if args.command == "train":
        training()
    else:
        apply([(str(tag), path) for tag, path in args.input], args.output, args.test)
