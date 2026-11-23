# 11 月 21 日 Taey 公开方案复现

团队提交 **58652294** 已正式 **COMPLETE**，Public MRR@25 为 **0.495**，相对原团队最高 0.492 显示 **+0.003**。本次提交为 Taeyang V2 整版复现加 GNPS 来源过滤。2026-11-21 北京时间 18:52 首次确认，21:51 再次只读核验，官方原始分数均为 `0.495`，无错误字段。两次核验均未提交新版本。[首次读回](latest_status.json) · [官方复核](taey0495_gnps_filter/score.json)

使用 Taeyang V2 的公开 0.495 路线。Alex V3 的 19 个执行单元与它逐单元一致，Alex 公布复现提交 58517542 为 0.495。团队对照为 58455510 与同分的 58455482，Public 均为 0.492。标题为 0.498 的两个同源码分支增加了 LOTUS 和两类提首，尚缺绑定到相应源码及附件版本的成绩。Helios 0.496 的公开附件使用演示参数。[公开证据与附件来源](SOURCES.md)

完整保留原版 D-L1 网络、AB 匹配、FR 3–25 和 P5 尾部增强。工作副本只在 AB Source A 加载时跳过 117 条 NIST14 匹配注释的 GNPS 记录，保留谱峰数组行索引，再追加校验单元。原 198,581 条中保留 198,464 条。此处对原配方作了可审计的数据过滤，归因时对照整版配方。原公开源、冠版和原权重保持独立快照。[源码与版本清单](../../submission/public_repro_20261121/manifest.json) · [模型与库 SHA](../../submission/public_repro_20261121/taey0495_gnps_filter/recipe.json) · [公开附件下载回执](assets/download_receipt.json)

北京时间 13:28，Kaggle 接受私有 T4 V1 可见运行，13:29 回查为 RUNNING。可见模式通过占位数据做 FR 短测、AB 匹配及 P5 干跑，隐藏重跑才执行整条链。正式提交另取代码版本受理回执。[云端受理](taey0495_gnps_filter/cloud.json) · [当前源码绑定](taey0495_gnps_filter/binding.json)

门控验证使用 .492 的冻结 A/B/C 排序，保持先前提出的低置信 AB 实际改首与原首位恢复条件。它评估该门控在原候选链上的行为，Taey 的锚节点、参考库和排序头仍是另一个版本。[固定门控协议](../network_gate_20261121/PROTOCOL.md)

13:35 可见运行正式 COMPLETE，400 行合法输出及挂载的两路神经权重、FR 权重、GNPS 和 MassBank 指纹均通过校验。原 D-L1 在可见模式按设计跳过。13:35:59，Kaggle 受理正式 V1 代码提交 **58652294**。首轮官方读回为 PENDING，Public 分数留空，由只读监视器后续读回。[可见输出审计](taey0495_gnps_filter/output_audit.json) · [正式受理](taey0495_gnps_filter/submission.json) · [最新正式结果](taey0495_gnps_filter/score.json) · [持续读回](latest_status.json)

固定门控缓存回放已经生成封存预测和结果。189 题为提出假设的面板，MRR@25 相比 B 增加 .005291，正确首位 146→148。旧 200 题 C2 复盘增量 .002500，C1 触发为 0。旧 40 题保留部分两种条件均未触发。该证据来自 .492 的本地冻结配方。[逐题及配对回放](../network_gate_20261121/replay/REPORT.md)

AB 专项压力测试在相同 189 题 C2 共享头上放开 AB 同身份外部参考，并沿用重复查询谱排除。B 和门控均为 MRR@25 .877528、正确首位 154/189。全量后置 C 为 .871261、152/189。22 道高置信正确 AB 命中中，B／门控保留 22 题正确首位，C 保留 21 题。该损失来自这组唯一一次高置信正确 AB 改首。门控在该条件下实际切换 0 次。这项测试验证固定上游时的 AB 引用条件，泛化需要再测未使用的分量。[专项协议](../network_gate_20261121/AB_ONLY_PROTOCOL.md) · [压力测试结果](../network_gate_20261121/ab_only_stress/REPORT.md)

## 成绩归因与复现记录

| 项目 | 核验结果 |
| --- | --- |
| 显示分对照 | 原团队最高 58455510／58455482 均为 .492，本次 58652294 为 .495。原 .492 冻结排序链仍为门控研究基座。 |
| 源码 | 复现采用 Taeyang V2，原 Notebook SHA256 `82a14431a2b4c59d9fe0f3d1423519747f9a77d8f8e2d5eb010aab7a6610152a`。正式私有 V1 Notebook SHA256 `7564c1339257b266d39557b47c8a7b875495b70d287622940c4c6a5fbc238495`。 |
| 模型与参考 | 保留 Taeyang 的双神经、D-L1、AB、FR 3–25 和 P5。两个核心神经权重为现用 `44436b…` 和 `c08d21…`，FR 使用 Taeyang 发布的 `488812…`，本次复现没有训练。GNPS 参考过滤后 198,464 条，MassBank 保持 recipe 版本。准确附件版本、代码和权重 SHA 见配方。 |
| 三步证据 | 13:35 可见检查确认 400 行合法输出及数据、权重指纹。13:35:59 正式受理 code V1。18:52 第一次官方 COMPLETE 确认隐藏重跑得到最终榜分。各阶段的隐藏输出及逐题变化尚无可用证据。 |

**+0.003 是两个正式配方的显示差值。** Taeyang 的排序链、D-L1 网络、参考库、FR 和 P5 随整版切换，提交另过滤了 117 条带 NIST14 匹配注释的 GNPS 记录。发布方逐步加入实验使用其父配方，团队没有在固定 .492 父版上完成这些组件的单因素对照。当前分数支持保留两套冻结配方，并将 P5 的净新增召回作为下一项独立验证。FR 可在同候选、固定前两名的条件下做辅助对照。逐题贡献、单组件分差及 Private 收益仍未知。[冻结清单](../../submission/public_repro_20261121/manifest.json) · [完整配方与 SHA256](../../submission/public_repro_20261121/taey0495_gnps_filter/recipe.json) · [原 .492 回执](../public_network_20261117/champion_network/score.json) · [公开方案与候选技术](../network_gate_validation_20261121/PUBLIC_REVIEW.md)

同一冻结清单可用于只读核验。该命令只查已受理编号并更新本地回执。

```powershell
.venv\Scripts\python.exe scripts/kaggle_batch.py --manifest submission/public_repro_20261121/manifest.json --branch taey0495_gnps_filter --poll
```
