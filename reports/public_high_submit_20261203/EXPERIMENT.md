# CASMI 2026 · 四份公开高分配方正式复现

按用户要求提交上一轮筛出的四份公开配方。Kaggle 启动前官方读回显示今日 0 次提交，剩余 5 次。团队比较基线为 58878001，Public MRR@25 0.511。四份发起各一次，按冻结源码和唯一描述对账。[启动前正式回执](initial_readback.json) · [上轮源码与输出审计](../public_high_repro_20261203/REPORT.md)

| 分支 | 公开目标 | 发起计划 |
| --- | --- | --- |
| `as355_v2` | Kozykappa AS355 V2，标称 0.521 | 保留 V2 的 AS355 谱输入和原融合。 |
| `gli_v1` | Koushik Rudra GLI V1，标称 0.521 | 保留 H1N1、原公式共识和 Analog Rank‑2 Insert。 |
| `h1n1_v6` | Kozykappa V66AG + Overlay + ICE+GL V6，标称 0.520 | 保留 H1N1，作为 AS355 的对照。 |
| `v66ag_v1` | José Pedro Solano V66AG V1，公开记录 0.517 | 保留 VT × Analog。作者未公开挂载中的模型和代码从同版公开输出按哈希重建。 |

原作者 Notebook 指定的依赖及 T4 镜像在各分支配方记录。为缩短可见启动，使用独立记录的 `fast_static` 路径检查官方 400 行 CSV 和隐藏入口契约。实际隐藏推理由正式提交启动，其成绩以独立正式读回为准。原作者可见模拟器和末端精确回放有独立证据。[公开末端回放](../public_high_repro_20261203/public_visible_replay/result.json)

批量发起使用 `scripts/dispatch_subset_batch_20261112.py`，同时保留最多两份运行名额，发起和正式提交按分支先写一次性回执。对不明确结果用正式记录和源码只读对账。用户本轮授权范围为这四版。运行状态和正式分数分别记录。

12 月 4 日 09:03（北京时间），GLI 快速可见产物检查通过。Kaggle 调整了目标 slug，已按返回版本和 Notebook 内容只读对账。正式提交 **59325709** 受理，首次读回 PENDING。[可见核验](gli_v1/output_audit.json) · [正式回执](gli_v1/submission.json) · [评分状态](gli_v1/score.json)

V66AG V1 快速可见检查通过，正式提交 **59325819** 受理，首次读回 PENDING。五个 Analog 文件均与作者 V1 发布文件逐字节匹配。[Analog 文件回执](v66ag_provenance/receipt.json) · [正式回执](v66ag_v1/submission.json) · [评分状态](v66ag_v1/score.json)

AS355 V2 和 H1N1 V6 的 16 个数据集版本及 V80 Notebook 版本均与公开原版的数字 ID 匹配。可见检查通过后，AS355 V2 正式提交 **59325918**，H1N1 V6 正式提交 **59325931**。四版均已独立读回为 PENDING，尚无 Public 分数。[版本核验](as355_mount_pins.json) · [批量发起回执](batch_dispatcher_status.json) · [AS355 评分](as355_v2/score.json) · [H1N1 评分](h1n1_v6/score.json)

## 正式结果

12 月 4 日 17:55（北京时间）复核，四笔均 COMPLETE、无错误。

| 分支 | 提交号 | Public MRR@25 |
| --- | ---: | ---: |
| AS355 V2 | 59325918 | **0.521** |
| GLI V1 | 59325709 | **0.521** |
| H1N1 V6 | 59325931 | 0.520 |
| V66AG V1 | 59325819 | 0.517 |

团队显示最佳提高 0.010。AS355 与 H1N1 V6 同模型、同数据、同排序权重，显示差 0.001 对应整项 GLACIER 输入策略。GLI 另有 Analog 第 2 位插入、覆盖与运行保护改动。其同分结果尚无法拆出这些改动各自的贡献。[四份官方读回](official_final_readback.json)
