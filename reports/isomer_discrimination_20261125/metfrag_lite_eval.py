"""MetFrag-Lite 在 189 题非锁定 C2 面板的独立评估。

复用 Ozertuu 提取的无训练 frag_rescore.py。对每题候选打分，评估：
  1. MetFrag-Lite 纯排序的 MRR@25 / Top-1 / Recall；
  2. 在同分异构体错误题上能否把正确结构（尤其 rank 2）提到更前；
  3. 与基线（0.498 衍生 FR->P5->APRIOR）的逐题纠错/误伤。
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import frag_rescore as frag
from validation.metric import assert_official_rdkit, identity

QUERIES = ROOT / "runs/network_followup_20261118/panel/queries.parquet"
CANDS = ROOT / "reports/npx_fr_20261123/npx_v7_gate_deny/taey_c2_npx.csv"
TRUTH = ROOT / "runs/network_followup_20261118/panel/truth.csv"
RANKS = ROOT / "reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv"
OUT = Path(__file__).resolve().parent
SENTINEL = 26


def load_cands():
    out = {}
    with open(CANDS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            out[r["molecule_id"]] = r["smiles"].split(";")
    return out


def load_truth():
    out = {}
    with open(TRUTH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            out[r["molecule_id"]] = r
    return out


def load_base_rank():
    out = {}
    with open(RANKS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            out[r["molecule_id"]] = int(r["base"])
    return out


def main():
    assert_official_rdkit()
    frag.warmup()

    cands = load_cands()
    truth = load_truth()
    base_rank = load_base_rank()

    qdf = pq.read_table(QUERIES).to_pandas()
    cache = {}

    rows = []
    for mid, group in qdf.groupby("molecule_id", sort=False):
        spectra = []
        for r in group.itertuples(index=False):
            spectra.append(dict(
                mz=np.asarray(r.ms2_mzs, float),
                it=np.asarray(r.ms2_normalized_intensities, float),
                adduct=str(r.adduct),
                prec=float(r.precursor_mz),
                mode=1 if str(r.ionization_mode).lower() == "positive" else -1,
            ))
        smi_list = cands.get(mid, [])
        scores = frag.score_molecule(spectra, smi_list, cfg=None, cache=cache)
        # MetFrag-Lite 名次：分数降序，None 放最后
        order = sorted(range(len(smi_list)),
                       key=lambda i: (scores[i] is None, -(scores[i] if scores[i] is not None else -1)))
        mf_rank = {smi_list[i]: k + 1 for k, i in enumerate(order)}
        t = truth.get(mid)
        truth_smi = t["smiles"] if t else None
        correct_rank = None
        if truth_smi:
            for k, i in enumerate(order, 1):
                if identity(smi_list[i]) == identity(truth_smi):
                    correct_rank = k
                    break
        rows.append(dict(
            molecule_id=mid, base_rank=base_rank.get(mid, SENTINEL),
            metfrag_rank=correct_rank or SENTINEL,
            truth_formula=None, top1=None,
        ))

    # 指标
    def mrr(ranks):
        return sum(1.0 / r if 1 <= r <= 25 else 0.0 for r in ranks) / len(ranks)

    base_r = [r["base_rank"] for r in rows]
    mf_r = [r["metfrag_rank"] for r in rows]
    metrics = dict(
        n=len(rows),
        base=dict(mrr=round(mrr(base_r), 6), top1=sum(1 for x in base_r if x == 1),
                  recall=sum(1 for x in base_r if 1 <= x <= 25)),
        metfrag_lite=dict(mrr=round(mrr(mf_r), 6), top1=sum(1 for x in mf_r if x == 1),
                          recall=sum(1 for x in mf_r if 1 <= x <= 25)),
        improved=[r["molecule_id"] for r in rows if r["metfrag_rank"] < r["base_rank"] and r["base_rank"] > 1],
        harmed=[r["molecule_id"] for r in rows if r["metfrag_rank"] > r["base_rank"] and r["base_rank"] == 1],
        corrected_rank2_to_1=[r["molecule_id"] for r in rows if r["base_rank"] == 2 and r["metfrag_rank"] == 1],
    )
    metrics["improved_count"] = len(metrics["improved"])
    metrics["harmed_count"] = len(metrics["harmed"])
    metrics["corrected_rank2_to_1_count"] = len(metrics["corrected_rank2_to_1"])

    with open(OUT / "metfrag_lite_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)

    fields = ["molecule_id", "base_rank", "metfrag_rank"]
    with open(OUT / "metfrag_lite_per_query.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
