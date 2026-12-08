# AS355 V2 × AN2 · 精确 A 恢复审计

**精确 A 未恢复，正式 A/B 停止。** 本轮复核了 114 道非锁定查询、1,356 张谱的冻结清单。新增查过的作者直取及公开输出缓存、本地两次尾部回放和 189 题 Overlay 组件均覆盖 **0/114**。团队 59325918 的 Public 0.521 已有正式回执，团队归档的可见运行只保存了 `fast_static` CSV 及其审计。当前没有这批查询的真实 Overlay 后候选或最终 A。[恢复回执及 SHA256](recovery_receipt.json) · [冻结面板](../../isolation/cohort114_candidate.json) · [团队官方回执](../../../public_high_submit_20261203/as355_v2/score.json)

## 冻结执行链与拟合状态

固定父版本为 `59325918`，Notebook SHA256 为 `36cd7e4185c3fa9ec666857b3eda3685cac04d9f4728d2f2d8b137a25a1a751d`。真实路径依次经过候选与双神经评分、谱库及 P5/FR、运行时先验、Analog/VT 及一致性、公式 Overlay、ICE+GL。本轮仅静态解码和阅读源码，回执保留下面各单元的解码 SHA256 和行号。团队快路径运行记录的 `hidden_pipeline_done=false` 与 `forward_pass=null` 符合该路径的作用范围。[冻结 Notebook](../../../../submission/public_high_submit_20261203/as355_v2/notebook.ipynb) · [依赖与执行链](../../../fusion_design_20261204/REPORT.md) · [可见路径回执](../../../public_high_submit_20261203/as355_v2/outputs/casmi_as355_pair_audit.json)

| 阶段（零基单元号） | 源码确认的训练与门控输入 | 从归档可恢复的内容 |
| --- | --- | --- |
| APRIOR（20） | 官方训练表中的 `enveda-180`。用 seed 0 对排序后的结构键抽样，训练四个加合物分类器。正常用 LightGBM，缺包时有 sklearn 回退 | 作者可见审计确认 60,000 个训练结构与 12 个改榜，无可绑定的四头权重、训练样本清单或隐藏运行状态 |
| NPX（22） | v10 天然产物表作正例，取表外的 `enveda-180` 作负例。公开训练表的 `enveda-np-examples` 被排除出正例拟合，用于门控，并参与构造排名用身份表。后者也包含候选池的来源标记 | 作者可见审计显示拟合 50,000 行且门控通过，无该次分类器及完整排名身份表 |
| NPF（23） | v10 天然产物表提供家族标签及拟合样本，公开 NP 示例身份用于排除样本和估计平滑家族比例。分类器及门控都在运行时生成 | 作者可见审计显示拟合 27,000 行且门控通过，仅有摘要及舍入后的对数比例，无分类器及推理所用完整精度先验 |

三段源码的拟合结果只保留在该次运行变量中，条件允许时另写候选备份和聚合审计。所查 1,985 项作者输出中没有序列化拟合态，冻结 Notebook 也没有执行输出或附件。时间预算及异常回退会影响实际生效路径。即使同一随机种子、相同数据版本，公开审计也只能说明其可见运行发生过什么。旧 0.498／V7 权重均有其他源码与隔离绑定，未用于恢复。[作者 APRIOR 审计](../../author_tapes/as355/aprior_audit.json) · [作者 NPX 审计](../../author_tapes/as355/npx_audit.json) · [作者 NPF 审计](../../author_tapes/as355/npf_audit.json) · [作者输出清单](../../author_tapes/as355/receipt.json)

## 最小恢复包

若存在冻结配方在同一 114 题上的真实归档，有以下记录即可从 Overlay 后分支，复用排名与模拟器代码，不需要重跑三个运行时拟合单元。

1. **A 的锚点和最终榜单。** 同次同序的 Overlay 后 CSV、最终 `submission.csv` 或其已绑定的校验值，以及运行、数据、模型、代码版本。单元 35 原地写回 Overlay，单元 36 成功写最终 CSV 时才保存 `submission_pre_icegl2.csv`。若合法跳过尾部，需明确的跳过回执和同次 Overlay 记录。
2. **AN2 所需候选。** 单元 32 的原生 `analog_cands.json` 与 `analog_audit.csv` 已足以绑定最高分候选。前者给出原始键、分数和 `direct`，后者给出 `top_smiles`。本轮在作者可见文件上核对 **290/290**，原始 InChIKey14、最高分和 `direct` 均能绑定。恢复时对同次 114 题重新做相同核验，缺绑定或平分时查同次生成表。该作者样本与目标面板重合 0 题。[原生 Analog 审计](../../author_tapes/as355/analog_audit.csv) · [绑定核验](recovery_receipt.json)
3. **尾部输入与覆盖。** 同次的 1,356 张谱指纹、A 的 ICE 和 GL 输入、分数、完成或跳过状态。先回放 A 并核对最终榜单，再给 B 中因第 2 位插入或第 25 位挤出而变化的同式组按原 AS355 策略生成输入、用冻结模型补评分。锁定模拟器与指标各自的环境。作者可见尾部使用 RDKit 2025.03.6，本地指标使用 2026.03.3。[作者 ICE 回执](../../author_tapes/as355/ice_work/ice_out.json.meta.json) · [作者 GL 回执](../../author_tapes/as355/gl_work/gl_out.json.meta.json) · [尾部机械检查](../tail_mechanics.json)

如果没有上述归档，另一项必要依赖是原 AS355 可序列化的 APRIOR 四头、NPX 模型及查表／门控状态、NPF 模型及完整家族先验、三段实际执行或回退记录和数据来源。在这些状态可证实后，才可用冻结候选源在 114 题上做无重拟合推理。

## 结果与决策

| 114 题配对结果 | 状态 |
| --- | --- |
| A／B 的 MRR@25、Top‑1、Recall@25 | 未观测 |
| Unique Wins、Harmful Insertions | 未观测 |
| 四个入选候选的实际移动、净增召回、首位变化、挤出 | 未观测 |

上一轮组件门控的四个入选候选中有一个与真值匹配。现有逐题表保留该证据，配对字段继续留空。**AN2 净收益未证实，暂不进入生产 Pipeline。** 此次恢复未运行冠军 Notebook，未使用锁定面板、拟合模型、改动冻结资产或提交 Kaggle。[114 题逐题表](../result/per_query.csv) · [四个入选候选](../result/selected_nominees.csv)

## 复现与运行记录

在仓库根目录执行。首次审计的源码检索表达式解析失败，改用字面匹配后成功退出。本轮成功运行耗时约 1.4 秒。命令复现恢复审计和停止点，输出路径需为新文件。

```powershell
$env:PYTHONPATH = (Resolve-Path '.venv-network-win/Lib/site-packages').Path
$env:PYTHONHASHSEED = '0'
$round = 'reports/fusion_an2_20261204/ab114/recovery_20261205'
python -B -X utf8 "$round/audit_recovery.py" --out "$round/recovery_recheck.json"
```
