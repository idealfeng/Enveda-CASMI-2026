# 任务二：ICEBERG / GLACIER 异构体判别能力

复用已有缓存（`frozen_candidate_evidence.parquet` / `neural_candidate_features.parquet`），对 41 道异构体错误做配对判别，未重跑模型。

## 机制定位

ICEBERG/GLACIER 是 **N-1c 邻居网络（谱相似度传导）**（notebook cell 25/26，arm D-L1，λ=0.35）：
- 构建测试分子之间的**谱相似度图**；
- 可选开关：lib（已知结构节点）、mass（质量差编辑权重）、steps（两步传播）；
- `ice`/`gl` 是候选的**谱相似度传导分数**（0–1），不是候选谱 vs 真实谱的直接匹配，更不是分子拓扑建模。

## 41 道异构体错误的配对判别

| 模块 | 支持正确 | 支持错误 | tie | 缺失 | 判断 |
|---|---:|---:|---:|---:|---|
| ICEBERG（ice） | 11 | 9 | 11 | 10 | 接近随机，无判别力 |
| **GLACIER（gl）** | 5 | **16** | 12 | 8 | **3:1 倾向错误，有害** |
| proxy_gl | 0 | 0 | 41 | 0 | 恒 tie（代理无效） |
| Neural（neural_score/cos） | 16 | 10 | 15 | 0 | 正向（1.6:1） |
| **Neural（main_rank）** | **19** | 8 | 14 | 0 | **最强（2.4:1），36/41 道把正确结构排第 1** |

## 核心结论

1. **ICEBERG/GLACIER 不包含连接拓扑信息**。它们是谱相似度传导，只判断"谱像不像邻居"，不建模分子的官能团/连接关系。同分子式异构体碎片谱高度相似，所以谱相似度传导无法区分它们。
2. **GLACIER 反而有害**（16 支持错误 vs 5 支持正确）：质量差编辑权重 + 两步传播引入了噪声，使它在异构体上系统性偏向错误候选。
3. **神经 ranker（main_rank）才包含拓扑信息**：它是 spectrum-candidate 模型，输入候选分子图/指纹，36/41（88%）道把正确结构排第 1——但最终融合把这份正确信号压制了。

## 对任务二问题的回答

- **模型是否真正包含连接拓扑信息？** → ICEBERG/GLACIER **否**（谱相似度传导）；神经 ranker **是**（36/41 识别正确结构）。
- **能被模型稳定区分的异构体类型？** → 神经 ranker 能区分（88% 识别正确），但 ICEBERG/GLACIER 不能。

## 产物

- `ice_glacier_discrimination.csv` / `ice_glacier_discrimination_metrics.json`
- `ice_glacier_discrimination.py`（复现脚本）
