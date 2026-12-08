"""任务二：ICEBERG / GLACIER 对 40 道异构体错误的配对判别能力。

ice/gl 是 N-1c 谱相似度传导分数（0-1），非拓扑信号。统计其区分正确结构 vs 错误首选的能力，
并与神经 ranker（main_rank，含拓扑信息）对比。
"""
import csv
import json
import sys
from collections import Counter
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
    neural = pq.read_table(NEURAL).to_pandas()[["molecule_id", "smiles", "neural_score", "neural_cos"]]
    df = evid.merge(neural, on=["molecule_id", "smiles"], how="left")

    truth, base_rank = {}, {}
    with open(TRUTH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            truth[r["molecule_id"]] = r
    with open(RANKS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            base_rank[r["molecule_id"]] = int(r["base"])

    # 40 道异构体错误 = base rank 2-25（正确结构在 top-25 但非 rank1）
    isomer_err = [m for m, b in base_rank.items() if 2 <= b <= 25]
    print("isomer error queries:", len(isomer_err))

    def support(t, l):
        """t/l 是分数，分数越高越好。返回支持方向。"""
        if t is None or l is None:
            return "NA"
        if t > l:
            return "truth"
        if t < l:
            return "leader"
        return "tie"

    stats = {k: Counter() for k in ["ice", "gl", "proxy_gl", "neural_score", "neural_cos"]}
    main_rank_stat = Counter()
    rows = []
    for mid in isomer_err:
        t = truth.get(mid)
        if not t:
            continue
        truth_ident = identity(t["smiles"])
        g = df[df.molecule_id == mid]
        truth_row = next((r for _, r in g.iterrows() if identity(r["smiles"]) == truth_ident), None)
        leader_rows = g[g.baseline_rank == 1]
        leader_row = leader_rows.iloc[0] if len(leader_rows) else None
        if truth_row is None or leader_row is None:
            continue

        def fnum(x):
            try:
                v = float(x)
                return v if v == v else None  # NaN -> None
            except (TypeError, ValueError):
                return None

        rec = dict(molecule_id=mid, base_rank=base_rank[mid])
        for col in ["ice", "gl", "neural_score", "neural_cos"]:
            tv = fnum(truth_row[col])
            lv = fnum(leader_row[col])
            rec["truth_" + col] = tv
            rec["leader_" + col] = lv
            stats[col][support(tv, lv)] += 1
        # proxy_gl 是 bool
        tv = bool(truth_row["proxy_gl"]); lv = bool(leader_row["proxy_gl"])
        stats["proxy_gl"]["truth" if tv and not lv else "leader" if lv and not tv else "tie"] += 1
        # main_rank（越小越好）
        tmr, lmr = int(truth_row["main_rank"]), int(leader_row["main_rank"])
        rec["truth_main_rank"] = tmr; rec["leader_main_rank"] = lmr
        main_rank_stat["truth" if tmr < lmr else "leader" if tmr > lmr else "tie"] += 1
        rows.append(rec)

    fields = ["molecule_id", "base_rank", "truth_ice", "leader_ice", "truth_gl", "leader_gl",
              "truth_neural_score", "leader_neural_score", "truth_neural_cos", "leader_neural_cos",
              "truth_main_rank", "leader_main_rank"]
    with open(OUT / "ice_glacier_discrimination.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in fields})

    metrics = dict(
        n_isomer_errors=len(rows),
        support={k: dict(v) for k, v in stats.items()},
        main_rank_support=dict(main_rank_stat),
        truth_main_rank_eq_1=sum(1 for r in rows if r["truth_main_rank"] == 1),
    )
    with open(OUT / "ice_glacier_discrimination_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
