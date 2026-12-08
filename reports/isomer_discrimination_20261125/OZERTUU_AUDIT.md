# Ozertuu "Dual-Neural & Physical Isomer" 方案审计（任务二）

源码：`reports/public_high_repro_20261123/sources/ozertuu__0-498-casmi26-dual-neural-physical-isomer/source.ipynb`（作者 Ertuğrul Özer，版本 58，41 cell，SHA256 `0d4e5962…`）。

## 方案概览

管线链：`Consensus Base → P5 Tail → FR 3-25 → APRIOR → UNIQ 1.1 → NPX → E180X`。
标题里的 "Dual-Neural & Physical Isomer" 对应**两个真正新增的组件**（其余 FR/APRIOR/UNIQ/NPX/E180X 是已知公开模块）：

| 组件 | cell | 机制 | 是否训练 |
|---|---|---|---|
| **MetFrag-Lite Physical Fragment Re-Scorer** | 3.3 | ≤2 键断裂碎片解释评分 | **无训练（纯物理）** |
| Spectral Parallax Physical Fragment Stage | 3.5 | 应用上述碎片重评分 | 无训练 |
| timsTOF Mass Accuracy Prior | 4.1 | ppm 质量误差惩罚表 | 无训练 |
| **Learned Isomer Reranker (v8, romanrozen)** | 4.3 | 同分子式候选内 LightGBM 重排序 | **训练（库谱）** |

## 真正新增的物理异构体判别机制

### 1. MetFrag-Lite（无训练碎片解释评分）

`frag_rescore.py`，docstring 明确"untrained MetFrag-lite re-scorer"：

- 枚举重原子图去掉 1 或 2 个键后留下的连通片段（中性质量），隐式 H 留在原子上。
- 每个峰匹配 `中性碎片 + dh·H + 电荷载体`（dh = −2..+3，载体由前体 adduct 决定）。
- 峰信度 = 最便宜解释的权重（0/1 键断裂 = 1，2 键 = w2=0.6，3 键 = w3）。
- 谱分数 = 被解释的加权强度份额。
- **默认参数来自论坛 241 结构同分子式异构体面板消融：+0.065 MRR**（w2=0.6、线性强度、tol 0.005 Da、H 位移 −2..+3、≤2 键断裂）。

**这正是任务三要研究的 MetFrag-lite**——Ozertuu 已把它作为独立物理模块集成。

### 2. Learned Isomer Reranker (v8)

`rr_features.py` + `rr_overlay.py` + LightGBM 模型（base64+zlib，SHA256 `3b80e1c9…`）：

- 特征基于 MetFrag-lite 枚举：候选解释谱的份额、最少断裂数、质量误差、top-k 高质荷比峰、**中性丢失 vs 官能团一致性**（`h2o`/`co2`/`hcooh`/`nh3`/`ch3`/`hexose`/`dhex`/`pentose`/`glcA` 等，带 SMARTS）。
- 特征在候选列表内 center（比较的正是同分子式异构体）。
- 对每个分子：G = 最终列表里与 leader **同分子式**的候选。
- **FREEZE 保护**：有库谱证据的训练集结构保留原槽位（"a model trained on library spectra must not demote the structures that do have library spectra"），其余 G 成员按 `fused = z(−log position) + α·z(model score)` 重排。
- 强库匹配（`library_max ≥ lib_tau`）的列表整体不动；候选集不变。

## 与现有组件的逐项比较

| 机制 | 性质 | 输入 | 判别目标 |
|---|---|---|---|
| **FR（FRNet）** | 学习碎片图网络 | 谱 + 候选 | rank 3–25 通用重排（锁 1–2） |
| **ICEBERG/GLACIER** | 谱相似度图（N-1c 传导） | 谱间相似度 | 跨分子图传播共识 |
| **MetFrag-Lite** | **无训练物理碎片解释** | 谱 + 候选碎片枚举 | 碎片解释简约性（普适） |
| **Learned Isomer Reranker v8** | 学习（库谱） | 碎片解释特征 + 官能团丢失 | **仅同分子式异构体** |

**关键区别**：FR/网络都是"学习"或"谱相似度"，MetFrag-Lite 是**独立的物理化学证据（碎片解释简约性）**，且 v8 把它专门导向同分子式异构体——正好对应任务一发现的 40 个异构体错误。

## 数据泄漏 / 训练曝光 / 许可

| 项 | 结论 |
|---|---|
| MetFrag-Lite | **无训练，无泄漏**。纯 RDKit 碎片枚举 + 峰匹配，参数来自公开论坛消融 |
| Learned Isomer Reranker v8 | **有库谱训练曝光**（"trained on library spectra"）。FREEZE 防止降级有库谱结构，但训练身份 vs 评估身份的隔离未在源码中显式核验 |
| Spectral Parallax / Mass Prior | 无训练，无泄漏 |
| 许可 | notebook 未显式声明，按 Kaggle 默认 Apache 2.0；数据源（MassBank Harmonized、fr3to25-clean、fold-safe-fpnet 等）license 需逐个核对 |

## 结论

1. **真正新增的物理异构体机制 = MetFrag-Lite（无训练）+ Learned Isomer Reranker v8（学习化）**，二者共享同一碎片枚举基础。
2. **MetFrag-Lite 是独立、无训练的物理化学证据**，241 面板 +0.065 MRR 直接针对同分子式异构体，与任务一的 40 个异构体错误高度吻合，值得独立复现。
3. Learned Isomer Reranker v8 有库谱训练曝光，需先做身份隔离才能评估，不能直接搬运。
4. **不搬运整套方案**；下一步应独立复现 MetFrag-Lite（对应任务三），在 189 题非锁定面板上验证其同分子式异构体判别收益。
