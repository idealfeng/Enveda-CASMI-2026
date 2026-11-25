"""Replay the public VT stage on the pinned nonlocked C2 prediction tape."""

import argparse
import ast
import base64
import csv
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import numpy as np
import pandas as pd

from replay_taey_aprior_20261123 import environment, read_lists, write_lists
from replay_taey_heads_20261123 import digest, save
from score_npx_fr_ablation_20261123 import MISSING, contrast, estimates, load_truth


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "runs/vt_preflight_20261125"
REPORT = ROOT / "reports/public_high_audit_20261125"
PARENT = ROOT / "reports/npx_fr_20261123"
HEAD = ROOT / "runs/npx_fr_20261123/taey_head/working"
SPECTRA = (ROOT / "runs/network_followup_20261117/panel_189_class2_r2/kaggle/input"
           / "enveda-CASMI26-molecule-id-mass-spectra/test.parquet")
NOTEBOOK = REPORT / "notebooks/ishan509/casmi26-lb-0-509-47-7m-virtual-natural-products.ipynb"
NOTEBOOK_SHA = "5f2557c2ddd8a134f272ae06f52bc32b9751dfbc4510ebf708950e9cd9814f0e"
ASSETS = ROOT / "assets/kaggle"
BUNDLE = ASSETS / "dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/v9"
V3 = BUNDLE / "casmi26-v3-models"
POOL = BUNDLE / "casmi26-v2-pool"
FOLD0 = ASSETS / "dmitriigluzdov/casmi26-fold-safe-fpnet/v5/fpnet_fold0.pt"
V2 = ASSETS / "bgunshui/casmi26-scorer-v2-model/v1/final_model.pt"
X1 = WORK / "assets/x1full/final_model.pt"
TIER = WORK / "assets/vt0"
PRIOR = WORK / "assets/vtlp/vt_lp_e1.npy"
BASE = PARENT / "factorial/base.csv"
PRE_AB = HEAD / "after_26.csv"
POST_AB = PARENT / "taey_head/pre_fr.csv"
EVIDENCE = HEAD / "frozen_candidate_evidence.parquet"
PINS = {
    SPECTRA: "10ec9f3abb1e52b676cedc256d66e24859743c9cc6cb15de81c1165f2f1b1639",
    BASE: "705a9d958ad9e277924711f92daf317f4b924af36dca196f107d98abcf7589dc",
    PRE_AB: "a8acf836b6aef37c9362ec871ed6e288579ef0070df84fc94a1759bdcd388966",
    POST_AB: "9eb347d26b29540a8e3da0add1d04ac308c76788b6474c3426b4fc5bbe9d506c",
    EVIDENCE: "2c8570e849230db62c03cee2421553053b604f4e89ab2639b5b5623e89736a0c",
    NOTEBOOK: NOTEBOOK_SHA,
}


def source():
    if digest(NOTEBOOK) != NOTEBOOK_SHA:
        raise ValueError("Public source SHA-256 changed")
    cells = json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
    tree = ast.parse("".join(cells[49]["source"]))
    names = {"VT_CFG", "VT_RULE", "_VT_FILES"}
    return {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in names
    }


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_gate(spectra, base):
    pre, post = read_lists(PRE_AB), read_lists(POST_AB)
    if set(base) != set(pre) or set(base) != set(post):
        raise ValueError("AB tapes do not align with C2")
    evidence = pd.read_parquet(EVIDENCE, columns=["molecule_id", "library_max"])
    library = evidence.groupby("molecule_id").library_max.max().to_dict()
    positive_only = (spectra.ionization_mode.astype(str).str.lower().str.startswith("pos")
                     .groupby(spectra.molecule_id).all().to_dict())
    return {
        mid: (bool(library.get(mid, 0) >= .825), pre[mid][:1] != post[mid][:1], not positive_only[mid])
        for mid in base
    }


def run(out, limit, workers):
    environment()
    import torch
    from rdkit import rdBase

    out.mkdir(parents=True, exist_ok=False)
    data = source()
    code = out / "upstream"
    code.mkdir()
    for name, content in data["_VT_FILES"].items():
        if name not in {"vt_runner.py", "vt_core.py", "vt_kit_features.py", "vt_kit_model.py"}:
            raise ValueError(f"Unexpected source module {name}")
        (code / name).write_bytes(base64.b64decode(content, validate=True))
    paths = [*PINS, PRIOR, FOLD0, V2, X1, V2.with_name("config_used.json"),
             X1.with_name("config_used.json"), *TIER.glob("vt_*"),
             *V3.glob("fpnet_*.pt"), *(V3 / "code/casmi").glob("*.py"),
             *(POOL / name for name in ("fp_bits.npy", "pool_fp.npy", "pool_meta.parquet"))]
    fingerprints = {p: digest(p) for p in paths}
    if any(fingerprints[p] != sha for p, sha in PINS.items()):
        raise ValueError("Pinned parent or query input changed")
    base = read_lists(BASE)
    fields = ["molecule_id", "precursor_mz", "adduct", "ionization_mode", "collision_energy_ev",
              "ms2_mzs", "ms2_normalized_intensities"]
    spectra = pd.read_parquet(SPECTRA, columns=fields)
    ids = spectra.molecule_id.drop_duplicates().tolist()
    if len(ids) != 189 or set(ids) != set(base):
        raise ValueError("Expected 189 nonlocked C2 IDs")
    ids = ids[:limit] if limit else ids
    gate = load_gate(spectra, base)
    test = out / "query_spectra.parquet"
    spectra.loc[spectra.molecule_id.isin(ids)].to_parquet(test, index=False)
    cfg = dict(data["VT_CFG"])
    cfg["NEURAL"] = [[str(p), pair[1]] for p, pair in zip((V2, X1), cfg["NEURAL"], strict=True)]
    cfg.pop("LP")
    cfg["LP_PATH"] = str(PRIOR)
    runner_output = out / "vt_candidates.json"
    cmd = [sys.executable, str(code / "vt_runner.py"), str(V3 / "code"), str(V3), str(POOL),
           str(TIER), str(FOLD0), str(test), str(runner_output), str(workers),
           json.dumps(cfg), str(BASE), str(len(ids))]
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1",
               OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2",
               NUMBA_CACHE_DIR=str(out / "numba_cache"))
    save(out / "configuration.json", dict(
        source_sha256=NOTEBOOK_SHA, wrapper_sha256=digest(Path(__file__)),
        source_modules_sha256={p.name: digest(p) for p in sorted(code.glob("*.py"))},
        input_sha256={str(p.relative_to(ROOT)): sha for p, sha in fingerprints.items()},
        query_sha256=digest(test), selected_queries=ids, vt_rule=data["VT_RULE"],
        protected_rule=dict(data["VT_RULE"], pmin=3), workers=workers, seed=0,
        dependencies=dict(torch=torch.__version__, rdkit=rdBase.rdkitVersion,
                          numpy=np.__version__, pandas=pd.__version__, python=sys.version),
        gate_binding="post-AB and pre-AB rank 1 on C2 parent, no UNIQ in parent", command=cmd))
    with (out / "runner.log").open("w", encoding="utf-8") as log:
        proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, check=False)
    log = (out / "runner.log").read_text(encoding="utf-8", errors="replace")
    if proc.returncode or not runner_output.exists():
        raise RuntimeError(f"VT runner exit {proc.returncode}. See {out / 'runner.log'}")
    match = re.search(r"neural rerank (\d+)/(\d+) molecules, top-1 changed \d+, 2 scorers", log)
    candidates = json.loads(runner_output.read_text(encoding="utf-8"))
    if not match or set(candidates) != set(ids) or int(match[2]) != len(ids):
        raise RuntimeError("VT incomplete or two neural scorers not confirmed")
    sys.path.insert(0, str(code))
    sys.path.insert(0, str(V3 / "code"))
    import vt_core

    outputs = {}
    for label, rule in [("vt_public", data["VT_RULE"]), ("vt_keep_top2", dict(data["VT_RULE"], pmin=3))]:
        outputs[label] = {}
        for mid in ids:
            original = base[mid]
            changed = vt_core.merge(original, candidates[mid], rule) if any(gate[mid]) else original
            if not 1 <= len(changed) <= 25 or any(not smi for smi in changed):
                raise ValueError(f"Invalid answer list for {label}/{mid}")
            if label == "vt_keep_top2" and original[:2] != changed[:2]:
                raise ValueError(f"Top-2 guard changed head for {mid}")
            outputs[label][mid] = changed
        write_lists(out / f"{label}.csv", outputs[label])
    write_rows(out / "query_gate.csv", [
        dict(molecule_id=mid, eligible=any(gate[mid]), strong_library=gate[mid][0],
             ab_changed_head=gate[mid][1], any_nonpositive=gate[mid][2],
             n_window=candidates[mid]["n_window"], n_vt=len(candidates[mid]["smiles"]))
        for mid in ids
    ])
    save(out / "predictions_seal.json", dict(
        candidate_tape_sha256=digest(runner_output),
        lists_sha256={label: digest(out / f"{label}.csv") for label in outputs},
        gate_sha256=digest(out / "query_gate.csv"), neural_scored=int(match[1]),
        query_count=len(ids), eligible=sum(any(gate[mid]) for mid in ids),
        queries_with_vt_candidates=sum(bool(candidates[mid]["smiles"]) for mid in ids),
        head_changes={label: sum(rows[mid][:1] != base[mid][:1] for mid in ids)
                      for label, rows in outputs.items()},
        read_evaluation_truth=False))
    if limit:
        return
    score(out, ids, base, candidates, gate, outputs, vt_core)


def score(out, ids, base, candidates, gate, outputs, vt_core):
    from validation.metric import identity

    identify = lru_cache(maxsize=100000)(identity)
    truth_path, truth, _ = load_truth(base)
    arms = dict(base=base, **outputs)
    ranks = {name: np.asarray([next((rank for rank, smi in enumerate(rows[mid], 1)
                                   if identify(smi) == truth[mid]), MISSING) for mid in ids])
             for name, rows in arms.items()}
    arrays = {name: np.load(TIER / f"vt_{name}.npy", mmap_mode="r")
              for name in ("mass", "off", "smiles")}
    raw_hits = {}
    for mid, rank in zip(ids, ranks["base"]):
        if rank < MISSING:
            continue
        target = candidates[mid]["target"]
        mass = arrays["mass"]
        lo = int(np.searchsorted(mass, target / (1 + vt_core.ERR_HI * 1e-6), "left"))
        hi = int(np.searchsorted(mass, target / (1 + vt_core.ERR_LO * 1e-6), "right"))
        off = arrays["off"][lo:hi + 1]
        buf = arrays["smiles"]
        raw_hits[mid] = any(
            identify(bytes(buf[a:b]).decode("ascii")) == truth[mid] for a, b in zip(off[:-1], off[1:]))
    vt_hits = {mid: any(identify(smi) == truth[mid] for smi in candidates[mid]["smiles"])
               for mid in ids}
    write_rows(out / "paired_ranks.csv", [
        dict(molecule_id=mid, eligible=any(gate[mid]), n_window=candidates[mid]["n_window"],
             n_scored_candidates=len(candidates[mid]["smiles"]), truth_in_scored_vt=vt_hits[mid],
             truth_in_raw_vt_window_if_base_miss=raw_hits.get(mid, ""),
             **{name: int(values[i]) for name, values in ranks.items()})
        for i, mid in enumerate(ids)
    ])
    save(out / "metrics.json", dict(
        scope="C2 component replay on 0.498-derived parent with its pinned caches",
        truth_sha256=digest(truth_path), predictions_seal_sha256=digest(out / "predictions_seal.json"),
        official_metric_rdkit="2026.03.3", n=len(ids), paired_bootstrap_seed=20261125,
        arms={name: estimates(values) for name, values in ranks.items()},
        paired={name: contrast(ranks["base"], ranks[name], seed=20261125) for name in outputs},
        raw_vt_window_recovered_base_misses=raw_hits,
        base_misses_in_vt_shortlist=[mid for mid in raw_hits if vt_hits[mid]],
        base_misses_in_eligible_vt_shortlist=[mid for mid in raw_hits if vt_hits[mid] and any(gate[mid])],
        vt_shortlist_recall_count=sum(vt_hits.values()), scored_candidate_count=sum(
            len(d["smiles"]) for d in candidates.values()),
        paired_ranks_sha256=digest(out / "paired_ranks.csv")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if not 0 <= args.limit <= 189 or args.workers < 1:
        parser.error("Expected 0–189 queries and at least one worker")
    run(args.out.resolve(), args.limit, args.workers)
