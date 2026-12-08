"""FSA 可行性：候选用官能团（SMARTS）解释观测中性丢失，评估对同分异构体的区分力。

核心：官能团丢失是官能团特异的（不是纯碎片质量），理论上能区分同分子式异构体。
用 v8 的 LOSSES 映射（无训练 SMARTS），对每题候选打分，看正确结构 vs 错误首选。
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
from rdkit import Chem, rdBase
from validation.metric import assert_official_rdkit, identity

OUT = Path(__file__).resolve().parent

# v8 的官能团丢失映射：name -> (中性丢失质量, SMARTS)
LOSSES = {
    "h2o": (18.010565, "[OX2H1]"),
    "co2": (43.989829, "[CX3](=O)[OX2H1,OX1-]"),
    "hcooh": (46.005479, "[CX3](=O)[OX2H1,OX1-]"),
    "nh3": (17.026549, "[NX3;H2,H1;!$(NC=O)]"),
    "ch3": (15.023475, "[CH3][OX2,NX3]"),
    "ch3oh": (32.026215, "[CH3][OX2]"),
    "c2h2o": (42.010565, "[CH3]C(=O)[O,N]"),
    "so3": (79.956815, "S(=O)(=O)[OX2H1,OX1-,OX2]"),
    "co": (27.994915, "[CX3]=O"),
}
TOL = 0.01  # Da，中性丢失匹配容差


def main():
    assert_official_rdkit()
    rdBase.DisableLog("rdApp.*")
    pats = {k: Chem.MolFromSmarts(v[1]) for k, v in LOSSES.items()}

    cands, truth, base_rank = {}, {}, {}
    with open(ROOT / "reports/npx_fr_20261123/npx_v7_gate_deny/taey_c2_npx.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            cands[r["molecule_id"]] = r["smiles"].split(";")
    with open(ROOT / "runs/network_followup_20261118/panel/truth.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            truth[r["molecule_id"]] = r
    with open(ROOT / "reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            base_rank[r["molecule_id"]] = int(r["base"])

    qdf = pq.read_table(ROOT / "runs/network_followup_20261118/panel/queries.parquet").to_pandas()

    rows = []
    for mid, group in qdf.groupby("molecule_id", sort=False):
        # 观测中性丢失 = precursor_mz - 峰 m/z（取所有谱的所有峰）
        losses = set()
        for r in group.itertuples(index=False):
            mz = np.asarray(r.ms2_mzs, float).ravel()
            prec = float(r.precursor_mz)
            for pk in mz:
                if np.isfinite(pk) and prec > pk:
                    losses.add(round(prec - pk, 4))
        smi_list = cands.get(mid, [])
        t = truth.get(mid)
        if not t or not smi_list:
            continue
        truth_smi = t["smiles"]
        truth_ident = identity(truth_smi)

        def func_loss_score(smi):
            m = Chem.MolFromSmiles(smi)
            if m is None:
                return 0.0
            explained = 0
            total_avail = 0
            for name, (mass, _) in LOSSES.items():
                if m.HasSubstructMatch(pats[name]):
                    total_avail += 1
                    if any(abs(l - mass) <= TOL for l in losses):
                        explained += 1
            return explained

        leader = smi_list[0]
        truth_score = func_loss_score(truth_smi)
        leader_score = func_loss_score(leader)
        rows.append(dict(
            molecule_id=mid, base_rank=base_rank.get(mid, 26),
            truth_func_score=truth_score, leader_func_score=leader_score,
            truth_beats=bool(truth_score > leader_score),
            same_score=bool(truth_score == leader_score),
        ))

    fields = ["molecule_id", "base_rank", "truth_func_score", "leader_func_score",
              "truth_beats", "same_score"]
    with open(OUT / "fsa_eval.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    isomer_err = [r for r in rows if 2 <= r["base_rank"] <= 25]
    correct = [r for r in rows if r["base_rank"] == 1]
    def rate(sub):
        return round(sum(1 for r in sub if r["truth_beats"]) / len(sub), 4) if sub else None
    metrics = dict(
        n=len(rows),
        isomer_error_queries=len(isomer_err),
        correct_queries=len(correct),
        isomer_error_fsa_beats_rate=rate(isomer_err),
        correct_fsa_beats_rate=rate(correct),
        isomer_error_fsa_same_score=sum(1 for r in isomer_err if r["same_score"]),
        corrected=[r["molecule_id"] for r in isomer_err if r["truth_beats"]],
        corrected_count=sum(1 for r in isomer_err if r["truth_beats"]),
    )
    with open(OUT / "fsa_eval_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
