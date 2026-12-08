"""MetFrag-Lite 作为同分异构体判别信号的评估（正确用法）。

不把 MetFrag-Lite 当纯排序器（它会破坏召回），而是评估：
在"与 leader 同分子式"的候选子集 G 内，MetFrag-Lite 分数能否选出正确异构体。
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
from validation.metric import assert_official_rdkit, identity, molecular_formula

QUERIES = ROOT / "runs/network_followup_20261118/panel/queries.parquet"
CANDS = ROOT / "reports/npx_fr_20261123/npx_v7_gate_deny/taey_c2_npx.csv"
TRUTH = ROOT / "runs/network_followup_20261118/panel/truth.csv"
RANKS = ROOT / "reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv"
OUT = Path(__file__).resolve().parent


def main():
    assert_official_rdkit()
    frag.warmup()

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

    qdf = pq.read_table(QUERIES).to_pandas()
    cache = {}

    rows = []
    for mid, group in qdf.groupby("molecule_id", sort=False):
        spectra = []
        for r in group.itertuples(index=False):
            spectra.append(dict(
                mz=np.asarray(r.ms2_mzs, float),
                it=np.asarray(r.ms2_normalized_intensities, float),
                adduct=str(r.adduct), prec=float(r.precursor_mz),
                mode=1 if str(r.ionization_mode).lower() == "positive" else -1,
            ))
        smi_list = cands.get(mid, [])
        t = truth.get(mid)
        if not t or not smi_list:
            continue
        truth_smi = t["smiles"]
        truth_ident = identity(truth_smi)
        leader = smi_list[0]
        leader_formula = molecular_formula(leader)
        # G = 与 leader 同分子式的候选
        g_idx = [i for i, s in enumerate(smi_list) if molecular_formula(s) == leader_formula]
        g_smi = [smi_list[i] for i in g_idx]
        if len(g_smi) < 2:
            continue
        scores = frag.score_molecule(spectra, g_smi, cache=cache)
        order = sorted(range(len(g_smi)), key=lambda i: (scores[i] is None, -(scores[i] if scores[i] is not None else -1)))
        truth_in_g_rank = None
        for k, i in enumerate(order, 1):
            if identity(g_smi[i]) == truth_ident:
                truth_in_g_rank = k
                break
        truth_score = scores[g_smi.index(truth_smi)] if truth_smi in g_smi else None
        leader_score = scores[0] if g_smi and g_smi[0] == leader else None
        rows.append(dict(
            molecule_id=mid, base_rank=base_rank.get(mid, 26),
            g_size=len(g_smi), truth_in_g_rank=truth_in_g_rank,
            truth_score=round(truth_score, 5) if truth_score is not None else None,
            leader_score=round(leader_score, 5) if leader_score is not None else None,
            truth_beats_leader=bool(truth_score is not None and leader_score is not None and truth_score > leader_score),
        ))

    fields = ["molecule_id", "base_rank", "g_size", "truth_in_g_rank",
              "truth_score", "leader_score", "truth_beats_leader"]
    with open(OUT / "metfrag_lite_isomer.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    # 分层统计：异构体错误题（base 2-25 且 truth 与 leader 同分子式）
    isomer_err = [r for r in rows if 2 <= r["base_rank"] <= 25]
    correct = [r for r in rows if r["base_rank"] == 1]
    def beat_rate(sub):
        if not sub:
            return None
        return round(sum(1 for r in sub if r["truth_beats_leader"]) / len(sub), 4)
    metrics = dict(
        n_queries_with_g=len(rows),
        isomer_error_queries=len(isomer_err),
        correct_queries=len(correct),
        # 关键：异构体错误题里 MetFrag-Lite 给正确结构更高分的比例
        isomer_error_truth_beats_leader_rate=beat_rate(isomer_err),
        correct_queries_truth_beats_leader_rate=beat_rate(correct),
        # 正确结构在 G 内排第 1 的比例
        isomer_error_truth_top_in_g=sum(1 for r in isomer_err if r["truth_in_g_rank"] == 1),
        correct_truth_top_in_g=sum(1 for r in correct if r["truth_in_g_rank"] == 1),
        corrected_isomer_queries=[r["molecule_id"] for r in isomer_err if r["truth_beats_leader"]],
        corrected_isomer_count=sum(1 for r in isomer_err if r["truth_beats_leader"]),
    )
    with open(OUT / "metfrag_lite_isomer_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
