# 训练数据更新审计与 NPX 分布分析

日期：2026-11-25。父版：58783014（Public 0.505，COMPLETE）。只读审计，未训练、未提交、未使用锁定身份。

## 结论速览（三个问题的直接回答）

| 问题 | 回答 |
|---|---|
| 新数据是否值得更新 APRIOR？ | **不需要**。官方最新 train.parquet 与冻结版本 SHA256 完全相同，字节级无差异 |
| 是否给 NPX 带来新的有效区分信息？ | **没有**。数据无更新；NPX 饱和是模型 logit clip 机制本身，不是数据分布问题 |
| 下一步最值得投入哪个模块？ | **停止 NPX 训练**（按约束），FR after P5 已止损，二者都不因"新数据"改变 |

## 任务一：官方训练数据更新审计

下载官方最新 `train.parquet`（Kaggle API，`competition download`）到 `enveda-CASMI26-molecule-id-mass-spectra/_update_20261124/`，与冻结版本对比：

| 项 | 冻结版 | 最新版 |
|---|---|---|
| 路径 | `enveda-CASMI26-molecule-id-mass-spectra/train.parquet` | `.../_update_20261124/train.parquet` |
| SHA256 | `9423F90EC08B941A9646B535BF0606183E86FF0C5A297978F5A70693D41BCD98` | **相同** |
| 字节数 | 3,033,286,496 | **相同** |
| 行数 | 2,539,608 | 相同 |

**结论：2026-11-24 官方训练数据无实际更新，文件字节级一致。** 逐行差异、molecule_id 变化、结构身份变化均为零，无需（也无法）生成差异 CSV。

### Water Loss Adduct 现状（数据未变，仅报告基线分布）

| Adduct | 条数 | 占比 |
|---|---:|---:|
| `[M-H2O+H]+`（失水+质子化） | 21,682 | 83.3% |
| `[M-2H2O+H]+`（失两水） | 3,439 | 13.2% |
| `[M-H2O]+` | 624 | 2.4% |
| `[M-H2O-H]-` | 285 | 1.1% |
| 其他 | 2 | <0.1% |
| **合计** | **26,032** | 总数据的 **1.03%** |

> 说明：`[M+CH2O2-H]-`（甲酸/甲酸盐，83,188 条）不含失水，已排除，不计入 Water Loss。

## 任务二：APRIOR 影响分析

APRIOR 的训练特征来自 `train.parquet`（60,000 训练分子采样）。由于新旧文件 SHA256 一致，重建 APRIOR 特征会得到**完全相同的输入**，模型输出不变。**结论：不需要更新 APRIOR。**

## 任务三：NPX 饱和原因分析

NPX 尾部公式（公开 V7 cell 42 冻结源码）：

```
score = -1.5·ln(rank) + 0.35·clip(logit(p_np), -4, +4)
logit(p_np) = ln(p_np / (1 - p_np))
```

从已封存的 `npx_probability` 反推原始 logit 与截断分数（未重跑模型）：

| 指标 | 值 |
|---|---:|
| 总候选数 | 4,682 |
| logit 截断到 +4 的候选 | 3,532（75.4%） |
| 可移动正确候选（base rank 2–25） | 41 |
| **其中 logit > +4 饱和** | **40（97.6%）** |

**饱和根因**：正确候选几乎都是天然产物（NP），NPX 模型对其 `p_np` 预测极接近 1，`logit(p_np)` 远超 +4，全部被 `clip` 到 +4，NPX 加分统一为 `0.35×4 = 1.4`（上限），因此 NPX 无法在这些正确候选之间产生任何区分度。这是 logit clip 上限 + 特征区分度不足导致的，**不是数据分布问题**。

逐候选明细（原始概率 / 原始 logit / 截断 logit / NPX 加分 / 是否饱和 / 是否正确尾部）：`npx_saturation.csv`。逐题正确名次与 NPX 变化沿用 `reports/npx_fr_20261123/factorial_v7_gate_deny/paired_ranks.csv`。

## 最终回答

1. **新数据不改变现有模型**：官方 train.parquet 未更新（SHA256 相同），APRIOR / AB / 其他依赖 train 的模块都不会改变。
2. **NPX 无新增区分信息**：饱和源于 `clip(logit, -4, +4)` 与天然产物高置信预测，与新数据无关；数据也未新增结构/标签。
3. **下一步**：
   - **停止 NPX 训练**（数据无更新 + 尾部饱和，符合"数据更新不影响 NPX 则停止"的约束）。
   - FR after P5 已止损（净 +0.000309 不显著）。
   - 不继续在 train.parquet 依赖的模块上堆参数；下一轮应转向**不依赖本次训练数据的独立判别信号**（如同分异构体区分、或新的外部证据源）。

## 产物

- `train_audit_receipt.json` —— 新旧 SHA/字节/Water Loss 分布
- `npx_saturation_metrics.json` —— NPX 饱和指标
- `npx_saturation.csv` —— 逐候选 logit/截断/排名
- `train_audit.py` / `npx_saturation_analysis.py` —— 复现脚本
