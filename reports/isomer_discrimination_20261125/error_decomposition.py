"""0.505 基线在 189 题非锁定 C2 面板的逐题错误分解。

基线 = 0.498 衍生 FR→P5→APRIOR（0.505 的父版，本地 C2 回放，MRR@25=0.855671）。
错误分类：
  recall_miss      —— 正确结构未进入 Top-25（base rank = 26 sentinel）
  correct          —— 正确结构在 rank 1
  isomer_error     —— 错误首选与正确结构同分子式（异构体判别问题）
  non_isomer_error —— 错误首选与正确结构不同分子式
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
from validation.metric import assert_official_rdkit, molecular_formula

TRUTH = ROOT / "runs/network_followup_20261118/panel/truth.csv"
RANKS = ROOT / "reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv"
CANDS = ROOT / "reports/npx_fr_20261123/npx_v7_gate_deny/taey_c2_npx.csv"
OUT = Path(__file__).resolve().parent
SENTINEL = 26


def mrr_at_25(ranks):
    return sum(1.0 / r if 1 <= r <= 25 else 0.0 for r in ranks) / len(ranks)


def main():
    assert_official_rdkit()

    truth = {}
    for r in csv.DictReader(open(TRUTH, encoding="utf-8-sig")):
        truth[r["molecule_id"]] = r

    base_rank, query_source = {}, {}
    for r in csv.DictReader(open(RANKS, encoding="utf-8-sig")):
        base_rank[r["molecule_id"]] = int(r["base"])
        query_source[r["molecule_id"]] = r["query_source"]

    cands = {}
    for r in csv.DictReader(open(CANDS, encoding="utf-8-sig")):
        cands[r["molecule_id"]] = r["smiles"].split(";")

    rows = []
    for mid, t in truth.items():
        b = base_rank.get(mid)
        src = query_source.get(mid)
        truth_smi = t["smiles"]
        truth_formula = molecular_formula(truth_smi)
        top1 = cands.get(mid, [""])[0] if cands.get(mid) else ""
        top1_formula = molecular_formula(top1) if top1 else None
        same_formula = bool(top1_formula and truth_formula and top1_formula == truth_formula)

        if b == SENTINEL or b is None:
            category = "recall_miss"
        elif b == 1:
            category = "correct"
        elif 2 <= b <= 25:
            category = "isomer_error" if same_formula else "non_isomer_error"
        else:
            category = "unknown"

        rows.append(dict(
            molecule_id=mid, query_source=src, base_rank=b, category=category,
            truth_formula=truth_formula, top1_formula=top1_formula,
            same_formula=same_formula,
        ))

    fields = ["molecule_id", "query_source", "base_rank", "category",
              "truth_formula", "top1_formula", "same_formula"]
    with open(OUT / "error_decomposition.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    cat_counter = Counter(r["category"] for r in rows)
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["base_rank"])

    metrics = dict(
        n=len(rows),
        counts=dict(cat_counter),
        mrr_by_category={k: round(mrr_at_25(v), 6) for k, v in by_cat.items()},
        top1_by_category={k: sum(1 for x in v if x == 1) for k, v in by_cat.items()},
        recall_by_category={k: sum(1 for x in v if 1 <= x <= 25) for k, v in by_cat.items()},
        source_distribution_by_category={
            k: dict(Counter(r["query_source"] for r in rows if r["category"] == k))
            for k in sorted(cat_counter)
        },
        isomer_error_rank_distribution=dict(Counter(r["base_rank"] for r in rows if r["category"] == "isomer_error")),
        overall=dict(
            mrr_at_25=round(mrr_at_25([r["base_rank"] for r in rows]), 6),
            top1=sum(1 for r in rows if r["base_rank"] == 1),
            recall=sum(1 for r in rows if 1 <= r["base_rank"] <= 25),
        ),
    )
    with open(OUT / "error_decomposition_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)

    print("=== counts ===")
    for k, v in sorted(cat_counter.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}")
    print("=== mrr by category ===")
    for k, v in metrics["mrr_by_category"].items():
        print(f"  {k}: {v}")
    print("=== isomer_error rank dist ===", metrics["isomer_error_rank_distribution"])
    print("=== source by category ===")
    for k, v in metrics["source_distribution_by_category"].items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
