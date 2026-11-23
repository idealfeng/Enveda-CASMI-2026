# 11 月 21 日公开讨论与技术候选

北京时间 2026-11-21 13:50 前后的 Kaggle SDK 只读快照。讨论区取官方 New、Hot、Recent、Top 四种排序，归档 25 篇相关正文和回帖。Notebook 按最近运行和分数排序各取前 60 条，并复核 18 份源码。列表接口的 public_score 和 best_score 均为空。榜分证据来自作者公开记录和本账号的独立 API 回执。[讨论回执](public_evidence/discussion_fetch_receipt.json) · [Hot](public_evidence/discussion_hot_1.json) · [Top](public_evidence/discussion_top_1.json) · [Recent](public_evidence/discussion_recent_1.json) · [Notebook 排序](public_evidence/notebooks_scoreDescending.json) · [源码版本与 SHA](public_evidence/notebook_sources_receipt.json)

此前提交的 Taey V2 工作副本 58652294 已由官方读回 COMPLETE，Public MRR@25 为 0.495。相对原团队最高 0.492 的显示差为 +0.003，归因范围是整版复现。固定门控实验仍以冻结的 0.492 排序链为对照。[正式读回](../public_repro_20261121/taey0495_gnps_filter/score.json) · [复现与归因](../public_repro_20261121/EXPERIMENT.md)

## 近期讨论与高票技术帖

| 讨论 | 证据 | 对本轮的启发 |
| --- | --- | --- |
| 外部数据许可与可重建权重 | 置顶帖 31 票，最近回复 11 月 20 日。主办方允许符合规则的开放非商业数据，要求依赖的公开权重和中间产物具备可重建的代码与合规数据 | 逐个资产核对训练脚本、输入来源和实际 checkpoint，尤其是公开方案共用的 ranker 表和 FPNet 版本。[置顶来源](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/750330) · [主办方可重建要求](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/756893) · [回帖快照](public_evidence/756893.json) |
| 三套外库的来源与 GNPS 标注 | 11 月 19 日的三套外库问题暂无回复。较早的 757307 主办方分别认可 MassSpecGym／MIST，又回复 GNPS 中的 NIST14-MATCHES 可使用，但原回帖在 “as” 结束，语句未完。商用 NIST 数据与其衍生权重的禁用仍见 750330 | 分开记录商业 NIST、开放 GNPS 的匹配注释和具体库的可重建性。已有 Taey 工作副本继续按其历史 117 条排除回执解释。[三套外库问题](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/760376) · [原始回帖](public_evidence/757307.json) · [Taey 溯源](../public_repro_20261121/SOURCES.md) |
| Congener 网络与多库合成 | 11 月 19 日作者分享双神经、MASS、N-1c、FR、P5，再扩展多库提首并将被替换首位保留在第 2。源码中的 0.500 标签缺少提交与版本绑定 | 大部分是已知组件，值得拆看质量与谱证据冲突的个案。[公开讨论](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/760347) · [V5 源码](public_evidence/new_sources/rishabhbafnaiiitd__multimodal-ms-ms-congener-networks-synthesis/source.ipynb) · [另一版 V3 源码](public_evidence/new_sources/rishabhbafnaiiitd__multimodal-ms-ms-joint-gating-synthesis/source.ipynb) |
| 公开 fork 的隐藏重跑分支 | 11 月 19 日帖子报告某些 fork 静默跳过真实路径，状态仍被标作 COMPLETE | 复现要核对 IS_RERUN、失败回退和输出指纹。团队 58652294 的可见检查覆盖 AB、FR 短测与 P5 干跑，隐藏轮次以正式回执为准。[原贴](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/760172) · [本账号回执](../public_repro_20261121/taey0495_gnps_filter/score.json) |
| 按可用参考与来源做验证 | 排名靠前的验证帖 21 票。Majyles 有跨仪器 Class 1 和全同身份剔除 Class 2 的对照，作者公开成绩 0.313，源码讨论累计 6 条回复 | 先按官方身份和来源切开，再做固定配对评价，同时报告候选召回。推进 C1 时另审重复谱、采集来源和整分量聚类。[技术讨论](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/748524) · [开放实现](https://github.com/Majyles/kaggle-casmi-2026) · [实现作者原贴](public_evidence/756504.json) |
| 同式异构体排序 | 11 月 17 日有人报告本地 LLM 重排改善但榜分下降，特别是糖苷。旧排序帖 27 票，作者将已有真结构与库外真结构作为两类问题 | 首位变化要看净正确首位。候选生成也要统计旧真结构被挤出，按同式难例和库外来源分层。[新帖](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/759873) · [高票排序帖](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/743974) |

## 较强 Notebook 的成绩与技术差异

| 方案 | 当前版本及成绩依据 | 与现有 MASS、AB、Network 的关系 |
| --- | --- | --- |
| Taeyang Network＋FR＋P5、Alex 60 Arms | V2／V3 的 19 个执行单元同序逐字相等，Alex 公布独立复现 58517542＝0.495。Taey 梯级为原 0.487，换 GNPS 库 0.487，加 FR 0.488，加 P5 0.490，加基础网络 0.494，D-L1 0.495 | FR 锁定前两位并重排尾部。P5 扩大候选结构覆盖。训练谱锚和质量差权重扩展现有 Network。梯级增量取决于添加顺序。[Taeyang V2](https://www.kaggle.com/code/taeyangg4/casmi26-lb-0-495-network-fr-p5-tail) · [Alex V3](https://www.kaggle.com/code/alexchilton/casmi26-0-495-what-moved-the-board-60-arms) · [同源码核验](../public_repro_20261121/SOURCES.md) |
| Mathlete 10／20 anchors | V10／V11 将 Taey 的每题 5 个训练锚上限改成 10／20。标题沿用父版 0.495，正文缺对应增益回执 | 属于现有 Network 扩容。新增锚候选应先做同身份排除及分量覆盖核查。[10 anchors](https://www.kaggle.com/code/mathleteutd/casmi26-0-495-network-10-train-anchors) · [20 anchors](https://www.kaggle.com/code/mathleteutd/casmi26-0-495-network-20-train-anchors) |
| Kozykappa Evidence-gated、Sachchidanand C | 前者 V12 中，Taey 原版分支为 0.495，增加质量审查与清理的实验为 pending。后者 V21 记载父 F（片段辅助 AB）与父 M 同为 0.495，当前 C 缺绑定成绩 | 水损失加合物和中性质量一致性可做 AB 冲突诊断。C 给无主加合物查询接入同加合物单向边，扩展 Network 覆盖。[质量审查](https://www.kaggle.com/code/kozykappa/enveda-casmi-2026-evidence-gated-reranking) · [范围扩展](https://www.kaggle.com/code/sachchidanandadaki/casmi26) |
| Arsen 熵相似度门控、UNIQ | Arsen V3 报告 58595647＝0.495，与其父版同分。UNIQ V2 报告 58529158 与同父版 58528646 均为 0.495 | 熵相似度可作为 AB 错误提首诊断。UNIQ 约束跨题同首位，当前作者对照同分。[熵相似度说明](public_evidence/new_sources/arsen123__casmi26-v4-trainret-public/cells/00.md) · [UNIQ 实验记录](public_evidence/new_sources/goodpjw2008__enveda-casmi-stack-uniq-probes-lb-0-495/cells/42.md) |
| Fox Analog Propagation、Helios 0.496 demo | Fox V2 报告 0.488，V3 公开说明只完成 12 题 smoke 和 189 题代码核对，0.495 属于参考路线。Helios V3 公开附件中若干关键权重是演示版 | Fox 的阶段一致性和候选填充可借鉴。Helios 的生成与物理打分可以读思路，对应高分的训练权重仍缺。[Fox V3](https://www.kaggle.com/code/prvsiyan/casmi-fox-analog-propagation) · [Helios 附件核验](../public_repro_20261121/SOURCES.md) |
| Apex 0498、Ozertuu V49 | Apex 两个 fork 具有同一源码 SHA，0.498 仅见标题。Ozertuu V49 明确把 0.505+ 写为目标 | LOTUS／MSI 提首、同式首位提升、第二名保险同时变化，无法据这份记录归因收益。[Apex](https://www.kaggle.com/code/jtheyogi/enveda-casmi26-apex-0498-sovereign) · [Ozertuu](https://www.kaggle.com/code/ozertuu/0-492-casmi26-dual-neural-physical-isomer) · [版本核验](../public_repro_20261121/SOURCES.md) |

新公开的 Class 1 教程提供一个便宜的外库准入对照。先用身份哈希抽取每个查询来源的分母，再排除整个查询库及重复谱内容，保留其他来源的同身份参考。该实现的历史标题未声称高分，值得借鉴的是可审计切分与报告方法。迁移到本研究时，身份比较采用官方 RDKit 互变异构标准化键，且门控面板继续按整分量保留。[Class 1 V1](https://www.kaggle.com/code/nkforwork/casmi26-class-1-from-scratch) · [验证设计原文](public_evidence/new_sources/nkforwork__casmi26-class-1-from-scratch/cells/22.md)

## 后续独立提分模块

**首选 P5 可转换母体优先。** 在同一候选链上复用现有 Engine 1 生成器，固定 6 母体、150 候选。只将新增母体生成且生产候选表未覆盖的官方身份插入第 3–25 位，锁住前两名并保持原候选相对顺序。它直接检验缺失结构的召回，和此前 12 母体、300 预算及关闭同式门控的组合试验有明确区别。新的评价面板应有候选召回空间，并逐题统计新生成、原候选覆盖、实际入前 25 与挤出正确候选。报告配对 Recall@25、MRR@25 和首位完整性。当前证据来自公开作者的逐步加入实验，本项目收益仍需实测。[P5 设计](../public_repro_20261121/sources/taeyangg4__casmi26-lb-0-495-network-fr-p5-tail/cells/36.md) · [P5 实现](../public_repro_20261121/sources/taeyangg4__casmi26-lb-0-495-network-fr-p5-tail/cells/37.py) · [旧生成试验](../ROUND_RESULT_2026-11-13.md)

**低成本辅助对照是 FR 3–25。** 使用已下载、核验的 FR 权重及其源码，在同一候选表固定前两位，只重排第 3–25 位。这样可直接测碎片排序信号对 MRR 的贡献，候选召回保持固定。FR 训谱来自比赛训练集，若用同源验证谱，须保留权重训练曝光边界。[FR 原设计](../public_repro_20261121/sources/taeyangg4__casmi26-lb-0-495-network-fr-p5-tail/cells/34.md) · [FR 训练权重来源](../public_repro_20261121/SOURCES.md)

AB 的质量／片段审查和非主加合物扩图适合作为现有管线诊断。先按水损失、无主加合物谱、同式及真实匹配正确性统计机会。若调整固定门控决策，需要另开配方和独立验证。[质量审查源](https://www.kaggle.com/code/kozykappa/enveda-casmi-2026-evidence-gated-reranking) · [扩图源](https://www.kaggle.com/code/sachchidanandadaki/casmi26)
