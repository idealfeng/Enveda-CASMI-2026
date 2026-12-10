"""Experiment-matrix runner for the rank-1 swap audit (Baseline/A0/A1/B1/B2/C1).

HONEST-MISSING-DATA PATH: six-model scores + candidate lists for a non-locked panel are
not materialized in this repo. The runner checks for the required state first and, if
absent, writes `missing_data.json` and exits without fabricating any result.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import rank1_swap as rs
import evaluate as ev

REQUIRED = [
    "final.json", "scores.json", "lib.json", "lib_by_id.json", "truth.json",
    "ionization.json", "pre_apex_extlib.json", "pre_uniq.json", "before_vt.json",
    "pre_overlay.json",
]


def load_state(state_dir):
    missing = [f for f in REQUIRED if not (state_dir / f).is_file()]
    if missing:
        return None, missing
    return {f[:-5]: json.loads((state_dir / f).read_text(encoding="utf-8")) for f in REQUIRED}, []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    state, missing = load_state(args.state_dir)
    if missing:
        receipt = dict(status="missing_data", missing=missing,
                       note="six-model scores + candidate lists must be materialized from "
                            "the e160 cell (_C2_E160_STATE) and frozen_candidate_evidence.parquet")
        (args.out_dir / "missing_data.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print("MISSING DATA: no result produced ->", args.out_dir / "missing_data.json")
        for f in missing:
            print("  -", f)
        return 1

    final = state["final"]
    scores = state["scores"]
    lib = state["lib"]
    lib_by_id = state["lib_by_id"]
    truth = state["truth"]
    ionization = state["ionization"]
    weak = rs.weak_group(final, lib, ionization, state["pre_apex_extlib"],
                         state["pre_uniq"], state["before_vt"])

    arms = {"Baseline": final}
    arms["A0"], a0_audit = rs.run_swap(final, scores, lib, arm="a", guard=rs.C2_LIB_GUARD)
    idg = rs._identity_lib_guard(final, lib_by_id, rs.C2_LIB_GUARD)
    arms["A1"], a1_audit = rs.run_swap(final, scores, idg, arm="a", guard=rs.C2_LIB_GUARD)

    rows = rs._neural_candidates("a", final, scores, lib, rs.C2_LIB_GUARD)
    for name, mode, mmin in (("B1", "threshold", 0.0), ("B2", "fused", None)):
        sel = rs.select_margin(rows, mode, mmin)[: rs.C2_CAP["a"]]
        picks = {e["mid"]: (e["lead"], e["chal"]) for e in sel}
        arms[name] = {mid: (rs._swap_list(list(lst), *picks[mid]) if mid in picks else list(lst))
                      for mid, lst in final.items()}
    arms["C1"], c1_audit = rs.strat(final, state["pre_overlay"], weak, group="weak", rank1_only=True)

    rows_out, summaries, strata = [], {}, {}
    for name, lst_map in arms.items():
        s = ev.summarize(lst_map, truth)
        summaries[name] = s
        delta = ev.delta_per_query(final, lst_map, truth)
        ci = ev.paired_bootstrap_ci(delta) if delta else None
        rows_out.append(dict(arm=name, **{k: s[k] for k in ("mrr", "n", "top1_acc", "top5_acc", "top25_recall")},
                             delta_mean=(sum(delta.values()) / len(delta) if delta else None),
                             bootstrap_ci=ci))
    for name in ("Baseline", "A0"):
        pos = {m: arms[name][m] for m in arms[name] if str(ionization.get(m, "pos")).lower().startswith("pos")}
        neg = {m: arms[name][m] for m in arms[name] if not str(ionization.get(m, "pos")).lower().startswith("pos")}
        strata[name] = {"pos": ev.summarize(pos, truth), "neg": ev.summarize(neg, truth)}

    out = dict(results=rows_out, stratification=strata,
               audits={"A0": a0_audit, "A1": a1_audit, "C1": c1_audit}, weak_group_size=len(weak))
    (args.out_dir / "metrics.json").write_text(json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8")

    receipts = []
    for name, lst_map in arms.items():
        csv = "molecule_id,smiles\n" + "".join(f"{m},{';'.join(lst)}\n" for m, lst in lst_map.items())
        p = args.out_dir / f"submission_{name}.csv"
        p.write_text(csv, encoding="utf-8")
        receipts.append(dict(arm=name, file=p.name, sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    (args.out_dir / "receipts.json").write_text(json.dumps(receipts, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"arms": {n: round(s["mrr"], 6) for n, s in summaries.items()},
                      "weak_group_size": len(weak),
                      "A0_fired": a0_audit["written"], "A1_fired": a1_audit["written"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
