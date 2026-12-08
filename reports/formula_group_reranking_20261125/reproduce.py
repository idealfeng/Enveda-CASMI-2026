"""Build a rollback-off frozen V7 copy or score a genuinely bound A/B/C tape."""

import argparse
from collections import Counter
import csv
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from shutil import copyfile
import sys

import numpy as np


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from formula_group import collect_evidence, lookup, reorder
from terminal import apply_terminal, prepare_rank_inputs, read_answer, write_answer
from validation.metric import assert_official_rdkit, identity, molecular_formula


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def config():
    return load(HERE / "production_config.json")


def build(output):
    cfg = config()
    source = ROOT / cfg["parent"]["notebook"]
    if sha(source) != cfg["parent"]["notebook_sha256"]:
        raise ValueError("Official V7 parent changed")
    book = load(source)
    originals = list(book["cells"])
    metric = (ROOT / "validation/metric.py").read_text(encoding="utf-8")
    implementation = "\n\n".join((metric, (HERE / "formula_group.py").read_text(encoding="utf-8"),
                                 (HERE / "terminal.py").read_text(encoding="utf-8")))
    appended = f'''# Formula-group terminal policy. Default off preserves exact parent bytes.
import hashlib as _fg_hashlib
import json as _fg_json
import os as _fg_os
import sys as _fg_sys
import types as _fg_types

_fg_mode = _fg_os.getenv("CASMI_FORMULA_GROUP_MODE", "off")
if _fg_mode not in ("off", "main_rank", "protected_main_rank"):
    raise ValueError("Unknown formula-group configuration")
if _fg_mode != "off":
    if not (IS_RERUN and PIPELINE_DONE):
        raise RuntimeError("Formula Group requires the real full V7 parent output")
    _fg_module = _fg_types.ModuleType("_casmi_formula_group")
    _fg_sys.modules[_fg_module.__name__] = _fg_module
    exec(compile({implementation!r}, "<formula-group-terminal>", "exec"), _fg_module.__dict__)
    _fg_result = _fg_module.apply_terminal(
        ROOT / "submission.csv", ROOT / "frozen_candidate_evidence.parquet", _fg_mode,
        _fg_module.identity, _fg_module.molecular_formula, _fg_module.collect_evidence,
        _fg_module.lookup, _fg_module.reorder, {cfg["head_guard"]["library_threshold"]!r})
    _fg_result["code_sha256"] = _fg_hashlib.sha256({implementation!r}.encode()).hexdigest()
    _fg_result["submission_sha256"] = _fg_hashlib.sha256((ROOT / "submission.csv").read_bytes()).hexdigest()
    (ROOT / "formula_group_audit.json").write_text(_fg_json.dumps(_fg_result, indent=2), encoding="utf-8")
'''
    compile(implementation, "<formula-group-module>", "exec")
    compile(appended, "<formula-group-appendix>", "exec")
    book["cells"].append(dict(cell_type="code", source=appended, execution_count=None,
                              outputs=[], metadata={}))
    if book["cells"][:-1] != originals:
        raise ValueError("Frozen parent cells changed")
    output = output.resolve()
    if not output.is_relative_to(HERE) or output == source:
        raise ValueError("Write only an isolated notebook under the report directory")
    with output.open("x", encoding="utf-8") as handle:
        json.dump(book, handle, ensure_ascii=False, separators=(",", ":"))
    dump(output.with_suffix(".receipt.json"), {
        "scope": "compiled production extension, not an end-to-end V7 execution",
        "baseline_sha256": sha(source), "new_notebook_sha256": sha(output),
        "original_cells_identical": True, "default_mode": cfg["default_mode"],
        "production_config_sha256": sha(HERE / "production_config.json"),
        "implementation_sha256": hashlib.sha256(implementation.encode()).hexdigest(),
        "builder_sha256": sha(Path(__file__)),
    })


def verify_parent(receipt, answer, evidence, cohort):
    cfg = config()["parent"]
    expected = {
        "scope": "frozen_v7_505_full_nonlocked",
        "kaggle_submission": cfg["kaggle_submission"],
        "parent_notebook_sha256": cfg["notebook_sha256"],
        "predictions_sha256": sha(answer), "inner_evidence_sha256": sha(evidence),
        "cohort_sha256": sha(cohort), "complete_pipeline": True,
        "used_locked_validation": False, "used_truth_in_inference": False,
        "used_new_fit": False,
    }
    for name, value in expected.items():
        if receipt.get(name) != value:
            raise ValueError(f"Unbound frozen A evidence: {name}")
    files = receipt.get("source_model_data_sha256")
    if not isinstance(files, dict) or not files:
        raise ValueError("Frozen production inputs are unbound")
    for file, pin in files.items():
        path = (ROOT / file).resolve()
        if not path.is_relative_to(ROOT) or sha(path) != pin:
            raise ValueError(f"Frozen production input changed: {file}")


def contrast(prior, after):
    n = len(prior)
    a, b = np.asarray(prior), np.asarray(after)
    pa = np.where(a <= 25, 1 / a, 0.)
    pb = np.where(b <= 25, 1 / b, 0.)
    delta = pb - pa
    gen = np.random.default_rng(20261125)
    boot = np.concatenate([delta[gen.integers(n, size=(500, n))].mean(axis=1) for _ in range(20)])
    return {
        "delta_mrr_at_25": float(delta.mean()),
        "paired_query_ci95": [float(x) for x in np.quantile(boot, (.025, .975))],
        "fix_top1": int(((a != 1) & (b == 1)).sum()),
        "harm_top1": int(((a == 1) & (b != 1)).sum()),
        "better_rank": int((b < a).sum()), "worse_rank": int((b > a).sum()),
        "same_rank": int((b == a).sum()),
    }


def summarize(rows):
    values = {arm: np.asarray([row[arm] for row in rows]) for arm in "ABC"}
    n = len(rows)
    metrics = {
        arm: {"n": n, "mrr_at_25": float(np.where(rank <= 25, 1 / rank, 0.).mean()),
              "top1_count": int((rank == 1).sum()), "top1_accuracy": float((rank == 1).mean()),
              "recall25_count": int((rank <= 25).sum()), "recall_at_25": float((rank <= 25).mean())}
        for arm, rank in values.items()
    }
    return {"arms": metrics, "paired": {
        f"{b}_vs_{a}": contrast(values[a], values[b]) for a, b in (("A", "B"), ("A", "C"), ("B", "C"))
    }}


def evaluate(args):
    assert_official_rdkit()
    receipt = load(args.parent_receipt)
    verify_parent(receipt, args.answer, args.evidence, args.cohort)
    cohort = load(args.cohort)
    expected_ids = [str(mid) for mid in cohort["active_ids"]]
    a = read_answer(args.answer)
    if list(a) != expected_ids or not expected_ids:
        raise ValueError("Prediction order or full nonlocked cohort differs")
    keys = lru_cache(maxsize=40000)(identity)
    inputs = prepare_rank_inputs(a, args.evidence, keys, molecular_formula, collect_evidence, lookup)
    threshold = config()["head_guard"]["library_threshold"]
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    variants = {"A": a, "B": {}, "C": {}}
    rt = {}
    for mid, candidates in a.items():
        variants["B"][mid], b_ev = reorder(candidates, inputs[mid], molecular_formula, "main_rank", threshold)
        variants["C"][mid], c_ev = reorder(candidates, inputs[mid], molecular_formula, "protected_main_rank", threshold)
        rt[mid] = dict(n_candidates=b_ev["candidate_count"], scored_candidates=b_ev["scored_candidates"],
                       sortable_groups=b_ev["sortable_formula_groups"],
                       c_protected=c_ev["protected_leader"], b_head_changed=b_ev["head_changed"],
                       c_head_changed=c_ev["head_changed"], b_list_changed=b_ev["changed"],
                       c_list_changed=c_ev["changed"])

    copyfile(args.answer, out / "A.csv")
    for name in ("B", "C"):
        write_answer(out / f"{name}.csv", variants[name])
    pins = {name: sha(out / f"{name}.csv") for name in variants}
    dump(out / "prediction_seal.json", {
        "arms": pins, "parent_receipt_sha256": sha(args.parent_receipt), "cohort_sha256": sha(args.cohort),
        "formula_group_sha256": sha(HERE / "formula_group.py"), "adapter_sha256": sha(HERE / "terminal.py"),
        "config_sha256": sha(HERE / "production_config.json"), "read_labels": False,
    })
    if sha(args.truth) != cohort.get("truth_sha256"):
        raise ValueError("Truth file is not bound to the nonlocked cohort")
    with args.truth.open(encoding="utf-8-sig", newline="") as handle:
        truth = {r["molecule_id"]: r for r in csv.DictReader(handle)}
    if set(truth) != set(a):
        raise ValueError("Truth cohort does not match frozen predictions")
    rows = []
    for mid in a:
        label = truth[mid]["official_identity"]
        r = {arm: next((k for k, s in enumerate(values[mid], 1) if keys(s) == label), 26)
             for arm, values in variants.items()}
        if len({v <= 25 for v in r.values()}) != 1:
            raise ValueError("Recall changed despite candidate preservation")
        rows.append(dict(molecule_id=mid, source=truth[mid]["query_source"], **r,
                         delta_B=r["B"] - r["A"], delta_C=r["C"] - r["A"], **rt[mid]))
    with (out / "per_query.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    sources = sorted({row["source"] for row in rows})
    dump(out / "metrics.json", {
        "status": "complete", "scope": receipt["scope"], "cohort": cohort["scope"],
        "paired_bootstrap_seed": 20261125, "bootstrap_reps": 10000,
        "truth_sha256": sha(args.truth), "prediction_seal_sha256": sha(out / "prediction_seal.json"),
        "all": summarize(rows), "source_counts": dict(Counter(row["source"] for row in rows)),
        "by_source": {s: summarize([row for row in rows if row["source"] == s]) for s in sources},
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("build")
    freeze.add_argument("--output", type=Path, required=True)
    score = sub.add_parser("evaluate")
    for flag in ("answer", "evidence", "cohort", "parent-receipt", "truth", "output"):
        score.add_argument(f"--{flag}", required=True, type=Path)
    opts = parser.parse_args()
    if opts.command == "build":
        build(opts.output)
    else:
        evaluate(opts)
