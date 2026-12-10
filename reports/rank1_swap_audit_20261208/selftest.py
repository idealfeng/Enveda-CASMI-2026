"""Mechanical verification for the rank-1 swap reimplementation and experiments.

Logic/mechanism test only: it does NOT produce a real MRR gain and is not an evaluation.
Run with `.venv-network-win/Scripts/python.exe`.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np

import rank1_swap as rs
import evaluate as ev

NAMES = ("_v10_out", "_v9_out", "_cp_out", "_v11_out", "_ice_out", "_gl_out")


def mk(*maps):
    """Build the six-model state; each arg is a per-mid {smiles: score} dict or {}."""
    return dict(zip(NAMES, maps))


def check(name, cond, detail=""):
    if not cond:
        raise AssertionError(f"FAIL {name}: {detail}")
    print(f"  ok  {name}")


lead = "CCc1ccccc1"     # ethylbenzene C8H10
chal = "Cc1ccccc1C"     # o-xylene C8H10
o = ["CCO", "CCCO", "CCN", "CCCOC"]


def main():
    print("== rank1_swap selftest ==")

    # 1. metric parity
    t = ev.identity("Cc1ccccc1C")
    from validation import metric as m
    rr_ref = m.reciprocal_rank(t, ";".join(["invalid_zzz", "CCO", "CCc1ccccc1"]))
    check("metric parity", abs(ev.reciprocal_rank(t, ["invalid_zzz", "CCO", "CCc1ccccc1"]) - rr_ref) < 1e-12)

    # 2. _c2_z
    z = rs._c2_z(["a", "b", "c", "d"], {"a": 1.0, "b": 3.0, "c": 5.0, "d": 7.0})
    arr = np.array([1.0, 3.0, 5.0, 7.0])
    mu, sd = arr.mean(), arr.std()
    check("_c2_z", abs(z["a"] - (1.0 - mu) / sd) < 1e-12)

    final = {"m1": [lead, chal] + o}
    S = mk(
        {"m1": {lead: 0.1, chal: 0.9, o[0]: 0.05, o[1]: 0.03, o[2]: 0.02, o[3]: 0.01}},
        {"m1": {lead: 0.2, chal: 0.8, o[0]: 0.1, o[1]: 0.05, o[2]: 0.03, o[3]: 0.01}},
        {"m1": {lead: 0.3, chal: 0.7, o[0]: 0.2, o[1]: 0.1, o[2]: 0.05, o[3]: 0.01}},
        {"m1": {lead: 0.4, chal: 0.6, o[0]: 0.3, o[1]: 0.2, o[2]: 0.1, o[3]: 0.01}},
        {}, {},
    )
    new, audit = rs.run_swap(final, S, {"m1": 0.0}, arm="a", guard=0.825)
    check("arm-a fired", audit["written"] == 1, str(audit["stats"]["a"]))
    check("swap result", new["m1"][0] == chal and new["m1"][1] == lead)
    check("multiset preserved", sorted(new["m1"]) == sorted(final["m1"]))

    # 3. library guard blocks
    _, a2 = rs.run_swap(final, S, {"m1": 0.9}, arm="a", guard=0.825)
    check("library guard blocks", a2["written"] == 0 and a2["stats"]["a"]["lib_guarded"] == 1)

    # 4. no consensus -> no fire (model 1 votes leader above challenger)
    S_nc = mk(
        {"m1": {lead: 0.9, chal: 0.1, o[0]: 0.05, o[1]: 0.03, o[2]: 0.02, o[3]: 0.01}},
        {"m1": {lead: 0.2, chal: 0.8, o[0]: 0.1, o[1]: 0.05, o[2]: 0.03, o[3]: 0.01}},
        {"m1": {lead: 0.3, chal: 0.7, o[0]: 0.2, o[1]: 0.1, o[2]: 0.05, o[3]: 0.01}},
        {"m1": {lead: 0.4, chal: 0.6, o[0]: 0.3, o[1]: 0.2, o[2]: 0.1, o[3]: 0.01}},
        {}, {},
    )
    _, a3 = rs.run_swap(final, S_nc, {"m1": 0.0}, arm="a", guard=0.825)
    check("no consensus -> no fire", a3["written"] == 0 and a3["stats"]["a"]["no_agreement"] == 1)

    # 5. arm split: ICE-covered list skipped by arm 'a', seen by arm 'b'
    S_ice = mk(
        {"m1": {lead: 0.1, chal: 0.9, o[0]: 0.05, o[1]: 0.03, o[2]: 0.02, o[3]: 0.01}},
        {"m1": {lead: 0.2, chal: 0.8, o[0]: 0.1, o[1]: 0.05, o[2]: 0.03, o[3]: 0.01}},
        {"m1": {lead: 0.3, chal: 0.7, o[0]: 0.2, o[1]: 0.1, o[2]: 0.05, o[3]: 0.01}},
        {"m1": {lead: 0.4, chal: 0.6, o[0]: 0.3, o[1]: 0.2, o[2]: 0.1, o[3]: 0.01}},
        {"m1": {lead: 0.5, chal: 0.6}},
        {"m1": {lead: 0.5, chal: 0.6}},
    )
    _, a4 = rs.run_swap(final, S_ice, {"m1": 0.0}, arm="a", guard=0.825)
    check("arm split", a4["stats"]["a"].get("lists", 0) == 0 and a4["stats"]["b"]["lists"] == 1, str(a4["stats"]))

    # 6. Experiment A: identity-level guard
    idg = rs._identity_lib_guard(final, {"m1": {rs.key(lead): 0.9, rs.key(chal): 0.1}}, 0.825)
    check("A1 identity guard", idg["m1"] == 0.9, str(idg))

    # 7. Experiment C
    snap = {"m1": lead + ";" + ";".join(o[:3]), "m2": "X;Y"}
    f2 = {"m1": [chal] + o[:4], "m2": ["A", "B"]}
    c0, _ = rs.strat(f2, snap, {"m1"}, group="weak", rank1_only=False)
    c1, _ = rs.strat(f2, snap, {"m1"}, group="weak", rank1_only=True)
    check("C0 full snapshot", c0["m1"][0] == lead and c0["m1"][1] == o[0])
    check("C1 rank1-only", c1["m1"][0] == lead and c1["m1"][1] == chal)

    # 8. Experiment B
    rows = [dict(mid="m1", lead=lead, chal=chal, rank=2, agreed=1.0, fused=2.0),
            dict(mid="m1", lead=lead, chal=o[0], rank=3, agreed=0.5, fused=3.0)]
    check("B0 min-margin", rs.select_margin(rows, "min_margin")[0]["chal"] == chal)
    check("B1 threshold", rs.select_margin(rows, "threshold", margin_min=0.6)[0]["chal"] == chal)
    check("B2 fused", rs.select_margin(rows, "fused")[0]["chal"] == o[0])

    # 9. evaluation harness
    s = ev.summarize({"m1": [chal, lead] + o[:3]}, {"m1": rs.key(chal)})
    check("eval MRR=1.0", abs(s["mrr"] - 1.0) < 1e-12 and s["top1_acc"] == 1.0)

    print("== all selftests passed ==")


if __name__ == "__main__":
    main()
