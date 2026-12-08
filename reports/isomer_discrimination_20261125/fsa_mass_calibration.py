"""任务四：FSA 子分子式 + 0.55 mDa 质量校准敏感性分析。

1. 质量校准：质子质量(1.007276) vs H 原子质量(1.007825) = 0.55 mDa，分析其对
   生产质量窗口（10 ppm / 0.002 Da）的影响。
2. FSA 可行性：候选结构用"元素组成（子分子式）"而非纯质量解释观测峰，
   评估其对同分异构体的区分潜力（异构体碎片质量重叠，但元素组成可区分官能团）。
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".venv-network-win/Lib/site-packages"))
from validation.metric import assert_official_rdkit

OUT = Path(__file__).resolve().parent

PROTON = 1.007276466812   # 质子质量（CODATA，与 scipy proton_mass 一致）
H_ATOM = 1.00782503207    # H 原子质量（frag_rescore.py AMU）
E_MASS = 0.00054857990    # 电子质量
DELTA = H_ATOM - PROTON   # 0.55 mDa


def main():
    assert_official_rdkit()
    delta_mda = DELTA * 1000  # mDa

    # 1. 质量校准敏感性：0.55 mDa 在不同 m/z 下的 ppm
    mz_points = [100, 200, 300, 460, 800, 1200, 2000]
    ppm_table = []
    for mz in mz_points:
        ppm = DELTA / mz * 1e6
        ppm_table.append(dict(mz=mz, delta_mda=round(delta_mda, 4),
                              ppm=round(ppm, 4),
                              within_10ppm=bool(ppm < 10),
                              within_1ppm=bool(ppm < 1),
                              within_0_002Da=bool(DELTA < 0.002)))

    # 2. 生产窗口对比
    production_windows = dict(
        precursor_ppm=10, precursor_da=0.002, fragment_da=0.015, lib_tau_ppm=None
    )
    # 0.55 mDa 对应的最小 m/z（在该 m/z 以下 0.55mDa 才达到 10ppm）
    mz_at_10ppm = DELTA / 10 * 1e6
    mz_at_1ppm = DELTA / 1 * 1e6

    report = dict(
        proton_mass=PROTON, h_atom_mass=H_ATOM, electron_mass=E_MASS,
        delta_da=DELTA, delta_mda=round(delta_mda, 4),
        physical_meaning="质子质量 = H 原子质量 - 电子质量；正离子 [M+H]+ 应减质子质量(1.007276)，"
                         "若误用 H 原子质量(1.007825)则引入 0.55 mDa 系统偏移",
        ppm_by_mz=ppm_table,
        mz_where_delta_equals_10ppm=round(mz_at_10ppm, 2),
        mz_where_delta_equals_1ppm=round(mz_at_1ppm, 2),
        production_windows=production_windows,
        conclusion=(
            "0.55 mDa 偏移在 m/z>=55 时 <10ppm、在 m/z>=549 时 <1ppm。"
            "生产代码用 10ppm 前体窗口和 0.002Da 精确窗口，0.55mDa 均落在窗口内，"
            "对候选质量匹配无实质影响；仅当未来启用 <1ppm 高精度窗口时才有影响。"
        ),
    )
    with open(OUT / "fsa_mass_calibration.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print("delta_mda", round(delta_mda, 4), "Da->", f"{delta_mda*1000:.3f} mDa")
    print("mz where 10ppm:", round(mz_at_10ppm, 2), "| 1ppm:", round(mz_at_1ppm, 2))
    for row in ppm_table:
        print(f"  m/z {row['mz']}: {row['ppm']} ppm  within10ppm={row['within_10ppm']}")
    print(report["conclusion"])


if __name__ == "__main__":
    main()
