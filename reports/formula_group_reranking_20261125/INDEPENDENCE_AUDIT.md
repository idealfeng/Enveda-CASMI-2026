# 任务一：Neural Ranker 独立性审计

## 结论：训练曝光 97.9%，无法排除，不能宣称独立泛化

### 1. 权重来源与训练声明

- Neural Ranker = 私有谱模型（`final_model.pt`，notebook `_swap_to_ours` 换入，"longer-trained spectrum model"）。
- Saner `final_model.pt` 训练声明：**"full data, including former validation identities; DO NOT evaluate this model on that holdout"**（全数据重拟合，含原验证身份）。

### 2. 面板身份覆盖

189 题非锁定面板身份在官方 train.parquet 的覆盖率：

| 项 | 值 |
|---|---:|
| 面板身份总数 | 189 |
| 在 train.parquet 中 | 185（**97.9%**） |
| 不在 train（独立留出） | 4（2.1%） |

独立留出 4 身份：`DOCFGTTWFAJWFD`、`UOZZDEYFDFKHQS`、`XHCBMIAGGHSGCM`、`ZWYQUVBAZLHTHP`。

### 3. 4 个独立留出题的 main_rank 表现

| molecule_id | base rank | 类别 | main_rank 组内名次 | 结果 |
|---|---|---|---:|---|
| cross_a6a6090d… | 1 | 正确 | 1 | 保持 ✓ |
| **cross_cebd71e…** | **4** | **异构体错误** | **1** | **可纠正 ✓** |
| np_6413ab99… | 1 | 正确 | 1 | 保持 ✓ |
| np_aa38787c… | 1 | 正确 | 1 | 保持 ✓ |

### 4. 结论

1. **训练曝光无法排除**：Neural Ranker 声明全数据重拟合，97.9% 面板身份在 train.parquet 中，main_rank 的判别收益**不能宣称独立泛化**。
2. **独立留出样本只有 4 道**（其中仅 1 道异构体错误），无法做统计推断。
3. **方向性证据（弱正面）**：4 个独立留出题的 main_rank 全部正确（3 保持 + 1 纠正），说明 main_rank 的判别能力**不完全**来自训练曝光，但样本太小，不能下结论。

**因此**：Formula-Group Reranking 的收益（+0.08 MRR）必须标注为"**在 97.9% 训练曝光的开发面板上测得，不是独立泛化证据**"。不能据此宣称能在隐藏测试或独立数据上复现。是否进入正式提交需独立评估这一风险。

## 产物

- `independence_audit.json` / `independence_audit.py`
