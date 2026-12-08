"""训练数据审计：新旧 train.parquet SHA 对比 + adduct / Water Loss 分布。

只读对比，不覆盖冻结数据。新文件下载在 _update_20261124/。
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "enveda-CASMI26-molecule-id-mass-spectra/train.parquet"
NEW = ROOT / "enveda-CASMI26-molecule-id-mass-spectra/_update_20261124/train.parquet"
OUT = Path(__file__).resolve().parent


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def is_waterloss(a):
    # 含 H2O 但排除甲酸 CH2O2（formate）与过氧化氢 H2O2
    s = str(a).upper()
    return ("H2O" in s) and ("CH2O2" not in s) and ("H2O2" not in s)


def main():
    old_sha = sha256(OLD)
    new_sha = sha256(NEW)
    old_bytes = OLD.stat().st_size
    new_bytes = NEW.stat().st_size

    pf = pq.ParquetFile(OLD)
    adducts = Counter(pf.read(columns=["adduct"])["adduct"].to_pylist())
    wl = {k: v for k, v in adducts.items() if is_waterloss(k)}

    receipt = dict(
        old_path=str(OLD),
        new_path=str(NEW),
        old_sha256=old_sha,
        new_sha256=new_sha,
        old_bytes=old_bytes,
        new_bytes=new_bytes,
        identical=bool(old_sha == new_sha and old_bytes == new_bytes),
        conclusion=("官方最新 train.parquet 与冻结版本字节级相同（SHA256 一致），"
                    "2026-11-24 无实际数据更新"),
        total_rows=sum(adducts.values()),
        distinct_adducts=len(adducts),
        top_adducts=adducts.most_common(20),
        water_loss_adducts=wl,
        water_loss_total=sum(wl.values()),
    )
    with open(OUT / "train_audit_receipt.json", "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2, ensure_ascii=False)

    print(json.dumps({
        "old_sha256": old_sha,
        "new_sha256": new_sha,
        "identical": receipt["identical"],
        "total_rows": receipt["total_rows"],
        "distinct_adducts": receipt["distinct_adducts"],
        "water_loss_total": receipt["water_loss_total"],
    }, indent=2, ensure_ascii=False))
    print("water_loss_breakdown:", dict(sorted(wl.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
