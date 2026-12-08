"""任务一：23 道 Rank-2 错题的逐模块分数矩阵。

对每道 rank-2 错题（正确结构排第 2），提取正确结构 vs 错误首选的各模块分数：
  AB=library_max, ICEBERG=ice, GLACIER=gl, proxy_gl, Neural(main_rank/prefusion_rank/neural_score/neural_cos/neural_fp)。
MASS / FR / APRIOR 的逐候选分数不在这两个缓存里，明确标记为缺失（不伪造）。
"""
import csv
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
from validation.metric import assert_official_rdkit, identity

OUT = Path(__file__).resolve().parent
EVID = ROOT / "runs/npx_fr_20261123/taey_head/working/frozen_candidate_evidence.parquet"
NEURAL = ROOT / "runs/npx_fr_20261123/taey_head/working/neural_candidate_features.parquet"
RANKS = ROOT / "reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv"
TRUTH = ROOT / "runs/network_followup_20261118/panel/truth.csv"


def main():
    assert_official_rdkit()
    evid = pq.read_table(EVID).to_pandas()
    neural = pq.read_table(NEURAL).to_pandas()
    # 合并 neural 的额外列
    extra = neural[["molecule_id", "smiles", "neural_score", "neural_cos", "neural_fp"]]
    df = evid.merge(extra, on=["molecule_id", "smiles"], how="left")

    truth, base_rank = {}, {}
    with open(TRUTH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            truth[r["molecule_id"]] = r
    with open(RANKS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            base_rank[r["molecule_id"]] = int(r["base"])

    rank2 = [m for m, b in base_rank.items() if b == 2]
    print("rank2 error queries:", len(rank2))

    rows = []
    for mid in rank2:
        t = truth.get(mid)
        if not t:
            continue
        truth_ident = identity(t["smiles"])
        g = df[df.molecule_id == mid]
        # 找到正确结构和错误首选的行（按 official identity）
        def find_row(ident):
            for _, r in g.iterrows():
                if identity(r["smiles"]) == ident:
                    return r
            return None
        truth_row = find_row(truth_ident)
        # 错误首选 = baseline_rank == 1
        leader_rows = g[g.baseline_rank == 1]
        leader_row = leader_rows.iloc[0] if len(leader_rows) else None
        if truth_row is None or leader_row is None:
            continue
        rows.append(dict(
            molecule_id=mid,
            # AB
            truth_library_max=round(truth_row["library_max"], 6) if truth_row["library_max"] == truth_row["library_max"] else None,
            leader_library_max=round(leader_row["library_max"], 6) if leader_row["library_max"] == leader_row["library_max"] else None,
            # ICEBERG / GLACIER（NaN = 无邻居，标记 None）
            truth_ice=round(truth_row["ice"], 6) if truth_row["ice"] == truth_row["ice"] else None,
            leader_ice=round(leader_row["ice"], 6) if leader_row["ice"] == leader_row["ice"] else None,
            truth_gl=round(truth_row["gl"], 6) if truth_row["gl"] == truth_row["gl"] else None,
            leader_gl=round(leader_row["gl"], 6) if leader_row["gl"] == leader_row["gl"] else None,
            truth_proxy_gl=truth_row["proxy_gl"],
            leader_proxy_gl=leader_row["proxy_gl"],
            # Neural Ranker
            truth_main_rank=int(truth_row["main_rank"]),
            leader_main_rank=int(leader_row["main_rank"]),
            truth_prefusion=int(truth_row["prefusion_rank"]),
            leader_prefusion=int(leader_row["prefusion_rank"]),
            truth_neural_score=round(truth_row["neural_score"], 6) if truth_row["neural_score"] == truth_row["neural_score"] else None,
            leader_neural_score=round(leader_row["neural_score"], 6) if leader_row["neural_score"] == leader_row["neural_score"] else None,
            truth_neural_cos=round(truth_row["neural_cos"], 6) if truth_row["neural_cos"] == truth_row["neural_cos"] else None,
            leader_neural_cos=round(leader_row["neural_cos"], 6) if leader_row["neural_cos"] == leader_row["neural_cos"] else None,
            # 模块支持方向：main_rank 更靠前 = 神经 ranker 支持正确
            neural_supports_truth=bool(truth_row["main_rank"] < leader_row["main_rank"]),
            neural_ties=bool(truth_row["main_rank"] == leader_row["main_rank"]),
        ))

    fields = list(rows[0].keys()) if rows else []
    with open(OUT / "rank2_score_matrix.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    n = len(rows)
    metrics = dict(
        n_rank2_queries=n,
        neural_supports_truth=sum(1 for r in rows if r["neural_supports_truth"]),
        neural_ties=sum(1 for r in rows if r["neural_ties"]),
        neural_supports_leader=sum(1 for r in rows if not r["neural_supports_truth"] and not r["neural_ties"]),
        truth_main_rank_eq_1=sum(1 for r in rows if r["truth_main_rank"] == 1),
        # 最终融合压制：神经 ranker 支持正确（main_rank 更靠前）但最终 baseline 仍把正确排第 2
        fusion_overrides_neural=sum(1 for r in rows if r["neural_supports_truth"]),
        ice_present=sum(1 for r in rows if r["truth_ice"] is not None),
        gl_present=sum(1 for r in rows if r["truth_gl"] is not None),
        missing_modules="MASS/FR/APRIOR 逐候选分数不在此缓存，标记缺失",
    )
    with open(OUT / "rank2_score_matrix_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)

    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
