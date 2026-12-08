"""任务三：Pairwise Reranker 可行性验证。

核心问题：神经 ranker 的 main_rank 信号（36/41 道把正确结构排第 1）如果被"正确使用"，
能否纠正异构体错误而不破坏正确题？

评估：以 main_rank 作为同分子式异构体对内的判别，统计对 baseline 的净收益。
只做可行性，不训练、不调参。
"""
import csv
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
from validation.metric import assert_official_rdkit, identity, molecular_formula

OUT = Path(__file__).resolve().parent
EVID = ROOT / "runs/npx_fr_20261123/taey_head/working/frozen_candidate_evidence.parquet"
RANKS = ROOT / "reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv"
TRUTH = ROOT / "runs/network_followup_20261118/panel/truth.csv"


def main():
    assert_official_rdkit()
    df = pq.read_table(EVID).to_pandas()

    truth, base_rank = {}, {}
    with open(TRUTH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            truth[r["molecule_id"]] = r
    with open(RANKS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            base_rank[r["molecule_id"]] = int(r["base"])

    # 对每题：正确结构在 main_rank 里的名次（用同分子式候选 G 内的 main_rank 排序）
    rows = []
    for mid, t in truth.items():
        b = base_rank.get(mid)
        truth_smi = t["smiles"]
        truth_ident = identity(truth_smi)
        g = df[df.molecule_id == mid]
        if g.empty:
            continue
        # G = 与 leader（baseline_rank==1）同分子式的候选
        leader_rows = g[g.baseline_rank == 1]
        if not len(leader_rows):
            continue
        leader_formula = molecular_formula(leader_rows.iloc[0]["smiles"])
        g_same = g[g["smiles"].apply(lambda s: molecular_formula(s) == leader_formula)]
        if len(g_same) < 2:
            continue
        # 用 main_rank 排序 G（越小越好；0 = 未排名放最后）
        g_sorted = g_same.assign(main_sorted=g_same["main_rank"].replace(0, 999)).sort_values("main_sorted")
        truth_in_g_rank = None
        for k, (_, r) in enumerate(g_sorted.iterrows(), 1):
            if identity(r["smiles"]) == truth_ident:
                truth_in_g_rank = k
                break
        rows.append(dict(
            molecule_id=mid, base_rank=b,
            truth_in_g_main_rank=truth_in_g_rank,
            g_size=len(g_same),
        ))

    fields = ["molecule_id", "base_rank", "truth_in_g_main_rank", "g_size"]
    with open(OUT / "pairwise_feasibility.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    # 统计
    isomer_err = [r for r in rows if 2 <= r["base_rank"] <= 25]
    correct = [r for r in rows if r["base_rank"] == 1]
    def top1_in_g(sub):
        return sum(1 for r in sub if r["truth_in_g_main_rank"] == 1)
    metrics = dict(
        n_queries_with_g=len(rows),
        isomer_error_queries=len(isomer_err),
        correct_queries=len(correct),
        # 关键：异构体错误题里，main_rank 在 G 内把正确结构排第 1 的比例（= 可纠正）
        isomer_error_correctable=top1_in_g(isomer_err),
        isomer_error_correctable_rate=round(top1_in_g(isomer_err) / len(isomer_err), 4) if isomer_err else None,
        # 正确题里，main_rank 在 G 内是否保持正确结构第 1（= 不破坏）
        correct_preserved=top1_in_g(correct),
        correct_preserved_rate=round(top1_in_g(correct) / len(correct), 4) if correct else None,
        correct_harmed=len(correct) - top1_in_g(correct),
    )
    with open(OUT / "pairwise_feasibility_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
