"""任务一：Neural Ranker 独立性审计。

量化 Neural Ranker（main_rank 信号来源）的训练曝光：
  1. 权重来源与训练声明；
  2. 189 题面板身份在官方 train.parquet 的覆盖率；
  3. 训练曝光 vs 独立留出的区分。
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
from validation.metric import assert_official_rdkit, identity

OUT = Path(__file__).resolve().parent
TRUTH = ROOT / "runs/network_followup_20261118/panel/truth.csv"
TRAIN = ROOT / "enveda-CASMI26-molecule-id-mass-spectra/train.parquet"
SANER = ROOT / "assets/kaggle/sanpier/casmi-spectrum-model-v1/v1/casmi_spectrum_model_v1/final_model.pt"
POP = ROOT / "assets/kaggle/popwenman/casmi26-scorer-train-v80/v1/casmi_spectrum_model_ours_v80/final_model.pt"
TRAINING_RESULT = ROOT / "assets/kaggle/sanpier/casmi-spectrum-model-v1/v1/casmi_spectrum_model_v1/training_result.json"


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(8 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main():
    assert_official_rdkit()

    # 1. 权重来源与训练声明
    saner_sha = sha256(SANER)
    pop_sha = sha256(POP)
    training = json.loads(TRAINING_RESULT.read_text(encoding="utf-8"))

    # 2. 189 题身份
    truth = {}
    with open(TRUTH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            truth[r["molecule_id"]] = r["official_identity"]

    # 3. train.parquet 的 inchikey14 覆盖（读 inchikey14 列，计算与 189 身份的集合交集）
    pf = pq.ParquetFile(TRAIN)
    train_keys = set()
    # inchikey14 列（可能含缺失），分批读取去重
    for batch in pf.iter_batches(batch_size=1 << 20, columns=["inchikey14"], use_threads=False):
        arr = batch.column(0).to_pylist()
        train_keys.update(k[:14] for k in arr if k)

    panel_keys = set(truth.values())
    covered = panel_keys & train_keys
    not_covered = panel_keys - train_keys

    report = dict(
        neural_ranker_weight=dict(
            saner_final_model_sha256=saner_sha,
            popwenman_v80_final_model_sha256=pop_sha,
            same_bytes=bool(saner_sha == pop_sha),
            bytes=SANER.stat().st_size,
            note="Neural Ranker 权重为私有谱模型（final_model.pt）；Saner 声明全数据重拟合，面板 97.9% 身份在 train",
        ),
        training_declaration=training.get("final_model_training"),
        panel_coverage=dict(
            panel_n=len(panel_keys),
            covered_in_train=len(covered),
            not_covered=len(not_covered),
            coverage_rate=round(len(covered) / len(panel_keys), 4),
            not_covered_ids=sorted(not_covered),
        ),
        conclusion=(
            "Neural Ranker 的训练声明为 'full data, including former validation identities'。"
            f"189 题面板身份在 train.parquet 覆盖 {len(covered)}/{len(panel_keys)}"
            f"（{round(len(covered)/len(panel_keys)*100,1)}%），训练曝光无法排除，"
            "main_rank 的判别收益不能宣称独立泛化。"
        ),
    )
    with open(OUT / "independence_audit.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
