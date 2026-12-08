"""分析 rank-2 分数矩阵：各模块（AB/ICEBERG/GLACIER/Neural）支持正确结构还是错误首选。"""
import csv
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
rows = list(csv.DictReader(open(OUT / "rank2_score_matrix.csv", encoding="utf-8")))


def fnum(x):
    if x in ("", None):
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def cmp(t, l):
    if t is None or l is None:
        return "NA"
    if t > l:
        return "truth"
    if t < l:
        return "leader"
    return "tie"


print("n rank2 queries:", len(rows))
print("leader_main_rank distribution:")
from collections import Counter
print(" ", dict(Counter(r["leader_main_rank"] for r in rows)))
print()

cols = ["library_max", "ice", "gl", "neural_score", "neural_cos"]
report = {}
for col in cols:
    t = [fnum(r["truth_" + col]) for r in rows]
    l = [fnum(r["leader_" + col]) for r in rows]
    c = Counter(cmp(a, b) for a, b in zip(t, l))
    report[col] = dict(c)
    print(f"{col}: truth={c.get('truth',0)} leader={c.get('leader',0)} "
          f"tie={c.get('tie',0)} NA={c.get('NA',0)}")

# main_rank 支持方向
mr_truth = [int(r["truth_main_rank"]) for r in rows]
mr_leader = [int(r["leader_main_rank"]) for r in rows]
c = Counter(cmp(a, b) for a, b in zip(mr_truth, mr_leader))
report["main_rank"] = dict(c)
print(f"main_rank(lower=better): truth={c.get('truth',0)} leader={c.get('leader',0)} tie={c.get('tie',0)}")
print(f"truth_main_rank==1: {sum(1 for x in mr_truth if x == 1)}/{len(rows)}")

json.dump(report, open(OUT / "rank2_module_support.json", "w"), indent=2, ensure_ascii=False)
