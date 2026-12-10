# CASMI 2026 · 三份标题高分 Notebook 的复现

**12 月 10 日最终读回**。E1 59599743 为 0.456，Neutral Loss RRF 59599826 为 0.453，DreaMS 59612149 为 0.451，均已 COMPLETE。同期 Ozertuu V237 59598298 复现到 0.531。下方保留提交和候选证据历史。[正式结果与降分审计](../public_repro_results_20261210/REPORT.md)

本轮拉取三份公开 V1，E1、Neutral Loss RRF 和 DreaMS 均已获 Kaggle 正式受理。12 月 10 日用户确认 DreaMS 所用资产获准参赛后，使用已完成可见快检的团队 V1 提交了一次。标题里的分数保留为来源标识，实际分数只取正式回执。

| 标题标识 | 冻结 V1 与实际机制 | 本轮执行 |
| --- | --- | --- |
| 0.541 E1 | `e9e44375…`。输出逐谱候选分数，按加合物和碰撞能量分组裁决前两名。已绑定所有原始数字挂载 | **59599743，PENDING**。可见快检通过，正式隐评已受理 |
| 0.535 Neutral Loss RRF | `73d46a3d…`。中性丢失 RRF 额外投票权重 .5，另有 Omni-Adduct 网络与公式保护。原 Notebook 未暴露数字挂载，已按作者运行时间固定 17 个公开数据集和 V80 | **59599826，PENDING**。保留原执行代码的兼容挂载复现，可见快检通过 |
| 0.536 DreaMS | `50436d15…`。候选向量余弦结合 RRF，并在质量窗引入额外结构。原 16 个数字挂载保留，另核对 4 个缺少原数字绑定的公开接口挂载 | **59612149，PENDING**。保留原执行代码的兼容挂载复现，可见快检通过 |

[E1 冻结配方](../../submission/public_e1_submit_20261209/manifest.json) · [E1 正式评分](../public_e1_submit_20261209/e1541/score.json) · [RRF 冻结配方](../../submission/public_compat_claims_submit_20261209/rrf535_manifest.json) · [RRF 正式评分](../public_compat_claims_submit_20261209/rrf535/score.json) · [DreaMS 正式受理](../public_compat_claims_submit_20261209/dreams536/submission.json) · [DreaMS 正式评分](../public_compat_claims_submit_20261209/dreams536/score.json)

12 月 10 日北京时间 00:23，官方接口确认 E1、RRF 和同期 Ozertuu V237（59598298）均为 PENDING，团队已完成最高仍为 0.521。已能核实的公开 Notebook 最高档仍为 0.531，三个标题分数尚无正式结果绑定。当天新发布的 Zynpinku 源码包记录 V3 发布时待评分，已评分的回退配方为 0.520。[Ozertuu 正式读回](../public_high_submit_20261208/ozertuu_v237/score.json) · [Zynpinku 发布包](https://www.kaggle.com/datasets/zynpinku/casmi26-public-release)

## 源与回执

- E1 原作者 V1 的数字运行版本为 379518194。既有归档保存 12 题可见推理的回执，其中 14 条成对谱分，0 次换首。本轮保留作者隐藏执行链；团队可见运行只做格式和挂载快检。[源码与挂载](e1541/metadata.json) · [作者可见回执](e1541/receipt.json) · [团队可见回执](../public_e1_submit_20261209/e1541/output_audit.json)
- RRF 原作者 V1 的数字运行版本为 379236208。源码说明目标 0.515+，标题 535 尚未绑定正式分数。作者把 ExtLib2 Source C 关掉，GNPS 保留 NIST 过滤。兼容副本只附加核验过的数字输入绑定位，执行单元与归档源码一致。[原始源码](rrf535/source.ipynb) · [兼容挂载回执](rrf535/compatibility_mount_pins.json) · [兼容源码绑定](rrf535/compatibility_source/source_binding.json) · [作者可见运行](rrf535/visible_assets.json)
- DreaMS 需要的 `mol_vectors.npy` 和身份索引来自 `n10705013/casmi26-align-train-inputs-1014/1`。作者在数据页和数据内 README 把它标为 REF 私有内部参考，另一个被权重清单引用的候选向量资产接口返回 403。此前因公开元数据未提供这份向量的复用许可，暂停正式提交。可见快检路径不会运行向量评分。[DreaMS 源码](dreams536/source.ipynb) · [数据声明](dreams536/dataset_declarations.json) · [向量 README](dreams536/asset_INPUTS-README.md) · [主办方外部数据说明](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/750330)

原作者 V1（379381751）的日志记载 1,213 张可见谱完成编码，DreaMS 在 400 行中改动 398 行，其中包括占位行。主办方明确允许原版 DreaMS 权重，衍生 checkpoint 需可复现且使用获准数据。权重公开说明记录 E_* 四块评分范围，此 Notebook 用的六块还包含 S0、STAR。12 月 10 日复查的公开训练代码包缺候选向量、`D.pt` 和生成后的 `tt_targets`。此次正式请求依据用户确认已有适用于该版本的许可，仓库保留原公开资产声明。[原作者运行日志](dreams536/visible_dreams_log.json) · [团队可见快检](../public_compat_claims_submit_20261209/dreams536/output_audit.json) · [向量分块元数据](dreams536/asset_mol_vectors.meta.json) · [主办方答复](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/760397) · [公开训练代码包](https://www.kaggle.com/datasets/n10705013/casmi26-align-train-vendor-1015)

本轮正式请求各执行一次。因 DreaMS 数据声明是在云端可见请求后确认的，双分支调度在产生正式请求前停止，保留原收据后，仅恢复 RRF 原云端 V1 的输出校验与一次性提交。评分监控只读既有编号。尚无新分数可入账。

12 月 10 日北京时间 00:41，团队正式记录中尚无 DreaMS 提交。01:03，用户确认已核实许可后，沿用团队 Notebook V1 发出一次正式请求。Kaggle 接受编号 59612149，随后的官方读回为 PENDING。使用保存的兼容挂载，直接提交的对象是指定的云端代码版本，评估分数由隐藏重跑产生。[团队云端绑定](../public_compat_claims_submit_20261209/dreams536/binding.json) · [冻结配方](../../submission/public_compat_claims_submit_20261209/manifest.json) · [正式回执](../public_compat_claims_submit_20261209/dreams536/submission.json)

## 可见数据上的复核

- **E1 逐谱裁决**。从冻结 V1 提取原分组投票函数，重放作者记录的谱对分数及规范化谱组。12 题逐题一致。14 条有效配对谱集中在 3 题，三题票数均未达门槛，另 9 题没有有效组，换首 0 次。重放覆盖投票到 Top‑5 输出，逐谱分来自原作者运行。[脚本](e1541/replay_visible_adjudication.py) · [逐题回执](e1541/visible_adjudication_replay.json)
- **RRF 正票覆盖**。V1 的候选与中性丢失分数精确绑定 688 行。实际推理的 12 题有 300 条候选，其中 115 条有正票。12 题全部有正票，且查询级 `library_max` 全为 1。其余 388 题是占位，均无正票。当前只确认强参考查询上的票覆盖，缺弱参考组和开关对照来判定增量。[下载和哈希](rrf535/author_visible/receipt.json) · [脚本](rrf535/audit_visible_votes.py) · [逐题回执](rrf535/visible_vote_audit.json)

## 下一项配对验证

1. **优先检验 E1 的独有纠错。** E1 保留 e160、Analog 12 近邻和 STRAT，末端以逐谱裁决替代 V237 的 C2。按极性、加合物和碰撞能量分组，至少两个有效组且挑战者获胜组达到三分之二，才交换前两名。E1 原版没有 C2 的同式、ICE/GL 缺分与强谱库门槛。同次保存 post‑STRAT 名单、public‑v1 逐谱分及四碎裂模型分数，比较原名单、原 C2 和原 E1，单列 E1 独有纠错与强实测参考误伤。非锁定面板仍缺这套同跑记录。[E1 V1](e1541/source.ipynb) · [V237 主线](../public_high_repro_20261209/REPORT.md)
2. **单独验证 RRF 对弱参考查询的贡献。** V1 将峰映射到 `2×前体−碎片` 的 0.01 Da 分箱，对同候选身份、前体质量差 20 ppm 以内的参考谱取最大正余弦，再加 `0.5/(3+loss_rank)`。要测这项票的收益，在原 RRF 配方同时切换 CUSTOM 共识和后续合并两处用票点，保留 Omni‑Adduct、VT 和公式处理，按参考强度与实得票分层。旧 189 题缓存可用于实现排查，正式非锁定面板仍缺此配方的同跑缓存。两项正式消融均需配对 MRR@25、Top‑1 和 Recall@25。[RRF V1](rrf535/source.ipynb)

在仓库根目录执行以下命令可复现可见复核，两项均使用冻结证据，无标签和 Kaggle 请求。

```powershell
.venv/Scripts/python.exe -B -X utf8 reports/public_high_repro_claims_20261209/e1541/replay_visible_adjudication.py
.venv-network-win/Scripts/python.exe -B -X utf8 reports/public_high_repro_claims_20261209/rrf535/audit_visible_votes.py
```
