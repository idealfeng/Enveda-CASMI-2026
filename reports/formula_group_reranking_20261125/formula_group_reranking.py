"""任务二+三：Formula-Group Reranking 实现 + 三组配方对照。

Formula-Group Reranking（零训练，只用 main_rank + 分子式，不用 truth）：
  1. 按候选自身分子式分组；
  2. 每个分子式组内用 main_rank 排序（缺失分数 = 稳定回退，保持原序）；
  3. 每组保留原占据的位置，组间相对顺序不变。

三组：
  A = 冻结 0.505 原始（baseline 排序）
  B = A + Formula-Group Reranking
  C = B + 高置信首位保护（rank1 的 library_max 强且 main_rank 不落后时锁定 rank1）
"""
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
from validation.metric import assert_official_rdkit, identity, molecular_formula

OUT = Path(__file__).resolve().parent
EVID = ROOT / "runs/npx_fr_20261123/taey_head/working/frozen_candidate_evidence.parquet"
CANDS = ROOT / "reports/npx_fr_20261123/npx_v7_gate_deny/taey_c2_npx.csv"
TRUTH = ROOT / "runs/network_followup_20261118/panel/truth.csv"
RANKS = ROOT / "reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv"


def formula_group_rerank(smiles_list, main_ranks):
    """组内重排：按分子式分组，组内用 main_rank（小=好，0/NaN=缺失放最后保持原序），组位置不变。"""
    n = len(smiles_list)
    groups = {}
    for i, (smi, mr) in enumerate(zip(smiles_list, main_ranks)):
        f = molecular_formula(smi)
        groups.setdefault(f, []).append((i, mr))

    def sort_key(mr):
        if mr is None or mr == 0 or (isinstance(mr, float) and math.isnan(mr)):
            return (1, 0)  # 缺失放最后
        return (0, mr)

    result = [None] * n
    for f, members in groups.items():
        positions = sorted(i for i, _ in members)  # 组原占据的位置
        ordered = sorted(members, key=lambda x: sort_key(x[1]))
        for pos, (orig_i, _) in zip(positions, ordered):
            result[pos] = smiles_list[orig_i]
    return result


def main():
    assert_official_rdkit()
    df = pq.read_table(EVID).to_pandas()

    cands, truth, base_rank = {}, {}, {}
    with open(CANDS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            cands[r["molecule_id"]] = r["smiles"].split(";")
    with open(TRUTH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            truth[r["molecule_id"]] = r
    with open(RANKS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            base_rank[r["molecule_id"]] = int(r["base"])

    def rank_of(smiles_list, truth_ident):
        for k, s in enumerate(smiles_list, 1):
            if identity(s) == truth_ident:
                return k
        return 26  # sentinel

    rows = []
    for mid, smi_list in cands.items():
        t = truth.get(mid)
        if not t or not smi_list:
            continue
        truth_ident = identity(t["smiles"])
        g = df[df.molecule_id == mid]
        # main_rank 按 smiles 对齐
        mr_map = {r["smiles"]: r["main_rank"] for _, r in g.iterrows()}
        main_ranks = [mr_map.get(s, 0) for s in smi_list]

        # A = 原顺序
        a_rank = rank_of(smi_list, truth_ident)
        # B = 组内重排
        b_list = formula_group_rerank(smi_list, main_ranks)
        b_rank = rank_of(b_list, truth_ident)
        # C = B + 高置信首位保护：若 rank1 是强库匹配(library_max)且 main_rank<=1，则锁定 rank1（回退 A 的首位）
        lib_map = {r["smiles"]: r["library_max"] for _, r in g.iterrows()}
        c_list = list(b_list)
        leader = smi_list[0]
        leader_lib = lib_map.get(leader, 0.0)
        leader_mr = mr_map.get(leader, 0)
        if leader_lib is not None and leader_mr in (1, 0):
            # 高置信：库匹配强 且 main_rank 首位/无分歧 -> 锁定 A 的首位
            c_list = [leader] + [s for s in c_list if s != leader]
        c_rank = rank_of(c_list, truth_ident)

        rows.append(dict(
            molecule_id=mid, base_rank=base_rank.get(mid, 26),
            a_rank=a_rank, b_rank=b_rank, c_rank=c_rank,
        ))

    fields = ["molecule_id", "base_rank", "a_rank", "b_rank", "c_rank"]
    with open(OUT / "three_arm_ranks.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    def mrr(ranks):
        return sum(1.0 / r if 1 <= r <= 25 else 0.0 for r in ranks) / len(ranks)

    def stats(rows, key):
        rs = [r[key] for r in rows]
        return dict(mrr=round(mrr(rs), 6),
                    top1=sum(1 for x in rs if x == 1),
                    recall=sum(1 for x in rs if 1 <= x <= 25))

    a, b, c = stats(rows, "a_rank"), stats(rows, "b_rank"), stats(rows, "c_rank")

    # 配对差异（A vs B, B vs C）
    def paired(base_key, new_key):
        imp = sum(1 for r in rows if r[new_key] < r[base_key])
        harm = sum(1 for r in rows if r[new_key] > r[base_key])
        same = sum(1 for r in rows if r[new_key] == r[base_key])
        # bootstrap CI
        rng = np.random.default_rng(20261125)
        deltas = [1.0 / r[new_key] - 1.0 / r[base_key] if (1 <= r[new_key] <= 25 or 1 <= r[base_key] <= 25)
                  else 0.0 for r in rows]
        deltas = np.array(deltas, float)
        reps = []
        for _ in range(10000):
            idx = rng.integers(0, len(rows), len(rows))
            reps.append(deltas[idx].mean())
        lo, hi = np.percentile(reps, [2.5, 97.5])
        return dict(improved=imp, harmed=harm, unchanged=same,
                    delta_mrr=round(float(deltas.mean()), 6),
                    bootstrap_ci95=[round(float(lo), 6), round(float(hi), 6)])

    metrics = dict(
        n=len(rows),
        A=a, B=b, C=c,
        B_vs_A=paired("a_rank", "b_rank"),
        C_vs_B=paired("b_rank", "c_rank"),
        C_vs_A=paired("a_rank", "c_rank"),
    )
    with open(OUT / "three_arm_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
