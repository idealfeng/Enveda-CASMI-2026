"""补交付项：40 道异构体错误按数据来源、离子模式、错误类型分组，
并统计每组里 main_rank（同分子式 G 内）能否纠正正确结构。
"""
import csv
import json
import sys
from collections import Counter, defaultdict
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
QUERIES = ROOT / "runs/network_followup_20261118/panel/queries.parquet"


def main():
    assert_official_rdkit()
    df = pq.read_table(EVID).to_pandas()

    truth, base_rank, query_source = {}, {}, {}
    with open(TRUTH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            truth[r["molecule_id"]] = r
    with open(RANKS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            base_rank[r["molecule_id"]] = int(r["base"])
            query_source[r["molecule_id"]] = r["query_source"]

    # 离子模式（每题的主要 adduct/极性）
    qdf = pq.read_table(QUERIES).to_pandas()
    polarity = {}
    for mid, g in qdf.groupby("molecule_id", sort=False):
        modes = Counter(str(m) for m in g.ionization_mode)
        polarity[mid] = modes.most_common(1)[0][0]

    rows = []
    for mid, t in truth.items():
        b = base_rank.get(mid)
        if not (2 <= b <= 25):
            continue
        truth_ident = identity(t["smiles"])
        g = df[df.molecule_id == mid]
        leader_rows = g[g.baseline_rank == 1]
        if not len(leader_rows):
            continue
        leader_formula = molecular_formula(leader_rows.iloc[0]["smiles"])
        g_same = g[g["smiles"].apply(lambda s: molecular_formula(s) == leader_formula)]
        if len(g_same) < 2:
            continue
        g_sorted = g_same.assign(ms=g_same["main_rank"].replace(0, 999)).sort_values("ms")
        truth_in_g = next((k for k, (_, r) in enumerate(g_sorted.iterrows(), 1)
                           if identity(r["smiles"]) == truth_ident), None)
        rows.append(dict(
            molecule_id=mid,
            base_rank=b,
            error_type="rank2" if b == 2 else "rank3_plus",
            query_source=query_source.get(mid),
            polarity=polarity.get(mid),
            correctable=bool(truth_in_g == 1),
            truth_in_g=truth_in_g,
        ))

    fields = ["molecule_id", "base_rank", "error_type", "query_source", "polarity",
              "correctable", "truth_in_g"]
    with open(OUT / "isomer_error_classification.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    def group(key):
        d = defaultdict(list)
        for r in rows:
            d[r[key]].append(r)
        out = {}
        for k, sub in sorted(d.items(), key=lambda x: -len(x[1])):
            out[str(k)] = dict(
                n=len(sub),
                correctable=sum(1 for r in sub if r["correctable"]),
                correctable_rate=round(sum(1 for r in sub if r["correctable"]) / len(sub), 3),
            )
        return out

    metrics = dict(
        n_isomer_errors=len(rows),
        by_source=group("query_source"),
        by_polarity=group("polarity"),
        by_error_type=group("error_type"),
    )
    with open(OUT / "isomer_error_classification_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
