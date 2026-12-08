"""NPX 饱和原因分析：从已封存的 npx_probability 反推原始 logit 与截断分数。

只读已有产物，不重新跑模型。NPX 尾部公式：
  score = -1.5 ln(rank) + 0.35 * clip(logit(p_np), -4, 4)
logit(p_np) = ln(p_np / (1 - p_np))，超出 [-4, +4] 即被截断。
"""
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "reports/npx_fr_20261123"
PROBS = RUN / "npx_v7_gate_deny/taey_c2_npx_candidate_probs.csv"
RANKS = RUN / "factorial_v7_gate_deny/paired_ranks.csv"
OUT = Path(__file__).resolve().parent


def logit(p):
    if p <= 0.0:
        return -20.0
    if p >= 1.0:
        return 20.0
    return math.log(p / (1.0 - p))


def clip(x, lo=-4.0, hi=4.0):
    return max(lo, min(hi, x))


def main():
    probs = {}
    with open(PROBS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            probs.setdefault(r["molecule_id"], []).append(
                (int(r["original_rank"]), r["smiles"], float(r["npx_probability"]))
            )

    base = {}
    with open(RANKS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            base[r["molecule_id"]] = int(r["base"])

    rows = []
    tot = sat = 0
    movable = movable_sat = 0
    for mid, cands in probs.items():
        b = base.get(mid)
        for rank, smi, p in cands:
            lg = logit(p)
            cl = clip(lg)
            is_sat = lg > 4.0
            tot += 1
            if is_sat:
                sat += 1
            is_correct_tail = bool(rank == b and 2 <= b <= 25)
            if is_correct_tail:
                movable += 1
                if is_sat:
                    movable_sat += 1
            rows.append(dict(
                molecule_id=mid, original_rank=rank, npx_probability=p,
                logit=round(lg, 6), clipped_logit=round(cl, 6),
                npx_bonus=round(0.35 * cl, 6), saturated_logit=is_sat,
                is_correct_tail=is_correct_tail, base_rank=b,
            ))

    fields = ["molecule_id", "original_rank", "npx_probability", "logit",
              "clipped_logit", "npx_bonus", "saturated_logit",
              "is_correct_tail", "base_rank"]
    with open(OUT / "npx_saturation.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    metrics = dict(
        total_candidates=tot,
        saturated_logit_gt_4=sat,
        saturated_rate=round(sat / tot, 6),
        movable_correct_tail=movable,
        movable_correct_saturated=movable_sat,
        movable_correct_saturated_rate=round(movable_sat / movable, 6) if movable else None,
        tail_formula="score = -1.5 ln(rank) + 0.35 clip(logit p_np, -4, 4)",
        lambda_=0.35, clip_bound=4.0,
    )
    with open(OUT / "npx_saturation_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
