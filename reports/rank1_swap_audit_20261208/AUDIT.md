# Neural Rank-1 Swap 深度审计

**基线**：Ozertuu V237（`ed0d878b…`）复现，作者报告 Public MRR@25 = 0.531，团队副本已冻结（`submission/public_high_submit_20261208/ozertuu_v237/`），截至 2026-12-08 官方状态为 `QUEUED`，尚无团队正式读回。本审计只依据源码与作者可见运行回执，**不**使用隐藏测试标签或隐藏集真值。

## 1. 机制还原（源码级）

换首逻辑位于源码 cell 59（`_c2_*` 函数），由 cell 56（弱证据组）与 cell 57（STRAT）输出最终榜单，再由 cell 59 在最终榜单上做换首。忠实复现见本目录 `rank1_swap.py`（机械自测通过）。

### 1.1 触发范围（arm split）

对每条查询（最终 top-25 榜单 `final`）按 ICEBERG/GLACIER 是否可评分分成两组：

- **arm 'a'（ICE-blind，实际生效）**：`not (has_i or has_g)`，即 ICEBERG 与 GLACIER 都**没有任何一个候选有非 None 分数**（负模式、不可模拟加合物、超预算回退等）。
- **arm 'b'（ICE-covered，仅审计，不换首）**：`has_i or has_g` 为真。

`C2_ARM = 'a'`，因此**只有 ICE-blind 榜单会真正换首**；arm 'b'、'c' 只计算 overlap/audit，不写入 submission.csv。

### 1.2 四个正向碎裂评分器与权重

`_C2_NEURAL = ('_v10_out', '_v9_out', '_cp_out', '_v11_out')`，即 V10、V9、CrossPhys（V7）、V11。权重：

- arm 'a'（无 ICE/GL）：`_C2_LAMS_A = (0.48, 0.22, 0.16, 0.14)`（V10/V9/CP/V11）。
- arm 'b' 双覆盖：`_C2_LAMS_6 = (0.25, 0.25, 0.22, 0.10, 0.10, 0.08)`（ICE/GL/V10/V9/CP/V11）。
- arm 'b' 单覆盖：`_C2_LAMS_5 = (0.34, 0.26, 0.14, 0.14, 0.12)`（ICE 或 GL/V10/V9/CP/V11）。

### 1.3 标准化分数

`_c2_z(L, d)`：在**整条最终 top-25 榜单**上，只对有限分数做 z 标准化（`ddof=0`，即总体标准差；不足 2 个有限分数返回全 NaN；标准差 <1e-9 时有限者记 0）。未打分的候选 → NaN（与 e160 里把缺失当 0 参与排名不同）。

### 1.4 同分子式、不同身份筛选

- `lead = L[0]`；`fl = formula(lead)`（RDKit 分子式，含 H）。
- 挑战者候选 `same = [s in L[1:] if formula(s) == fl 且 s 不在 BAD]`，其中 `_C2_BAD = {'', 'C', 'CC', 'CCC'}`。
- 最终 `key(lead) != key(challenger)`（互变异构规范 InChIKey14 不同，`key() = TautomerEnumerator.Canonicalize + MolToInchiKey[:14]`）。

### 1.5 四模型共识

对每个挑战者 c：四个模型必须**全部**给出有限分数，且 `rc[k] > rl[k]`（原始分数逐模型高于 leader）。任一模型不满足即淘汰。这即是"四模型共识"。

### 1.6 min-margin 挑战者选择

- 逐模型 z 差 `z_k(c) - z_k(leader)`；`agreed = min_k(该差)`（四个正向模型里最弱的那个标准化差）。
- `fused = sum_k lam_k * (z_k(c) - z_k(leader))`（融合 margin，arm 'a' 用 LAMS_A）。
- arm 'a' 的排序键 = `(-agreed, -fused, L.index(c))`：**优先 agreed（min-margin）最大**，其次 fused，再次原榜单位次。
- 每榜选一个挑战者（同榜内不同挑战者按上述排序取第一，且 `key(c) != key(lead)`）。
- 跨榜排序 `(-metric, -second, mid)`，arm 'a' 的 `metric` = agreed（min-margin），`second` = fused。

### 1.7 library_max >= 0.825 保护（查询级）

`_c2_libmax`：读 `frozen_candidate_evidence.parquet` 的 `library_max` 列，**按 `molecule_id` 取 `max()`**（再与 `LIB_MAX` 全局合并），得到**查询级**最大值；`>= 0.825` 的榜单跳过换首。

**12 月 9 日源码更正。** `frozen_candidate_evidence.parquet` 按候选存行，导出器将同一查询的 `BASE[mid][2]` 写入每行的 `library_max`。因此不能从该列恢复候选自身分。A1 需要实际参考匹配的身份和置信度，缺该证据时沿用原查询级保护。[冻结源码核对](../public_high_repro_20261209/source_comparison.json)

### 1.8 数量上限与时间保护

- `C2_CAP = {'a': 15, 'b': 15, 'c': 25}`：arm 'a' 最多 15 个分子换首。
- `C2_START_MAX_H = 8.80`：会话小时 > 8.80 直接不启动。
- `C2_ABORT_H = 8.90`：会话小时 > 8.90 停止计算（`deadline = NB_T0 + 8.90*3600`）。
- 任何错误 / 无 fire / 时间保护：`submission.csv` 保持字节不变。

### 1.9 换首动作

挑战者→第 1，leader→第 2，其余成员保持相对顺序（`[chal, lead] + [L[1:] 去掉 chal]`）。候选多重集不变，仅重排。

## 2. 作者可见运行的唯一真实回执

`sanpier_visible/c2a_real_audit.json`（可见 400 行 smoke，`rerun=False`，`guard=None`）：

- 六模型仅对 12 题打分（`n_v10_scored=12`，`n_ice_scored=11`，`n_gl_scored=11`）。
- arm 'a'：`lists=1, no_isomer=1, eligible=0, fired=0` —— 唯一的 ICE-blind 榜单没有同分子式异构体，**实际换首 0**。
- arm 'b'：`lists=11, with_isomer=10, eligible=5, no_agreement=5, no_isomer=1, fired=5`（仅审计，不生效）。
- 结论：`changed=0`，dry-run CSV 与 submission.csv 字节相同（SHA `02d82175…`）。

**这只能证明可见 smoke 路径的换首 dry-run 逻辑，不能说明隐藏集实际换首数。**

## 3. 对六个审计问题的回答（按现有证据）

1. **实际触发多少次？** 未知。可见 smoke 为 0（且可见题全为 `library_max=1.0` 的谱库匹配题，arm 'a' 无同式挑战者）。隐藏集换首数只能在隐藏 rerun 后从 `c2a_real_audit.json`（隐藏版）读回；作者代码上限 15。
2. **正确/错误交换各多少次？** 未知。需要隐藏集真值，本仓库**没有也不应使用**。
3. **有多少原始首位本来就是正确答案？** 未知，同理。
4. **挑战者原本排第几名？** 挑战者来自最终 top-25 内、与 leader 同分子式、官方身份不同的候选（`L.index(c)+1` 记录在审计里）。可见 smoke 中 arm 'a' 无挑战者；arm 'b' 的 5 个 eligible 挑战者名次未在本仓库保存。
5. **四模型共识是否独立于原排序？** 机制上：共识条件是"四个正向模型原始分都高于 leader"，这是**独立于原排序的额外信号**；但 e160 的四个模型本身已参与原榜单的融合，故并非完全独立。要判定"独立增量"，需同一榜单上开/关换首的配对对照，目前无数据。
6. **哪类查询最容易错误交换？** 机制上，arm 'a' 只作用于 ICE/GL 均无法评分的榜单（负模式/不可模拟加合物/超预算）。这些榜单本就在四模型原始分上缺乏谱相似度校准，是最可能"四模型一致但都错"的区域——但没有真值无法量化。

## 4. 缺失数据（诚实声明）

本仓库**不存在**用于非锁定面板的六模型分数（V10/V9/CrossPhys/V11 的 jnliang 权重未下载，ICE/GL 权重在 `assets/kaggle/ahmedberatozer`）。作者可见 smoke 只有 12 题且全为谱库匹配题。因此**逐查询审计表与三个实验的 MRR 收益目前无法本地复算**。所需状态（`final`、六模型 `scores`、`lib`、`lib_by_id`、`truth`、`ionization`、STRAT/弱组中间 CSV）应由 e160 cell 的 `_C2_E160_STATE` 与 `frozen_candidate_evidence.parquet` 一次导出，接口见 `rank1_swap.py` 头部与 `run_experiments.py --state-dir`。
