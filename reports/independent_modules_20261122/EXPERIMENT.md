# 11 月 22 日两项独立提分模块

两版已正式完成。APRIOR **58715019＝0.498**，相对冻结 Taey 0.495 的 Public 显示差 **+0.003**。P5 位点 **58715304＝0.495**，榜面打平。两组均无错误。23 日再以官方提交接口读回一致。APRIOR 保留全部父单元且只增加末端重排，因此这次显示差可归因于独立尾部模块。等分结果仍允许逐题得失，P5 隐藏触发数和两版 Private 收益待证据。[APRIOR 正式状态](../aprior_repro_20261122/taey0495_aprior/score.json) · [P5 位点正式状态](../p5_site_repro_20261122/taey0495_p5_site/score.json) · [首次正式完成](dispatch_status.json)

两条路线分别以已正式得分的 Taey 0.495、提交 58652294 为对照。复用双神经、MASS、AB、D-L1、FR、P5、冻结权重和 117 条 GNPS 排除口径。从原 P5 的最终候选输出分别接入独立重排。每版保留原候选多重集合。两项各占一次正式提交，分别读回。[父版配方](../public_repro_20261121/EXPERIMENT.md) · [前轮证据和选择](../apex_repro_20261121/NEXT_RESEARCH.md)

## APRIOR

固定作者公开算法、4 个四类加合物出现分类器、60,000 个训练分子、每个模型 300 棵树、种子 0。使用 `-1.5 ln(rank) + 0.5 loglik`，原第 1 名保持字节一致，其余第 2–25 名重排。作者 0.498 提交同时含 UNIQ；本轮添加 APRIOR 单项。[公开公式与对照](../apex_repro_20261121/public_priority/aprior_v3_cell_44.md) · [作者真实榜分读回](../apex_repro_20261121/public_priority/official_readback.json)

## P5 修饰位点

使用原 P5 已生成候选和母体谱。在同母体、同式且编辑位置可判定的候选间，检查实测母体碎片对应的质量偏移和质量保留能否在两种兼容观测条件下重复出现。只在第 3–25 名的同组原槽位重排。采用确定性证据与弃权规则。单一模块对照保留上游候选与排序的冻结版本。[候选与母体记录来源](../public_repro_20261121/sources/taeyangg4__casmi26-lb-0-495-network-fr-p5-tail/cells/37.py:29) · [位点定位研究](https://pubmed.ncbi.nlm.nih.gov/38830143/)

## 运行状态

11 月 22 日北京时间 15:57，正式只读核实 Taey **58652294** 和 Apex **58676384** 均为 **COMPLETE 0.495**。这个同分不改变两项试验的共同对照。正式核验时当日剩余 5 次提交。[Taey 正式成绩](../public_repro_20261121/taey0495_gnps_filter/score.json) · [Apex 正式成绩](../apex_repro_20261121/apex0498_gnps_filter/score.json)

15:58，APRIOR 私有 V1 可见运行已受理。Kaggle 实际地址由 Notebook 标题生成，15:59 已按实际地址绑定源码、挂载和离线设置，状态 QUEUED。本地同一冻结 cell 已真实训练 4 个小型 LightGBM 分类器，保护和候选检查通过，有效样本为合成 canary。[APRIOR 冻结清单](../../submission/aprior_repro_20261122/manifest.json) · [本地实跑](../aprior_repro_20261122/local_canary.json) · [Kaggle V1 绑定](../aprior_repro_20261122/taey0495_aprior/binding.json)

APRIOR 固定配置的本地完整组件在 Windows 训练了 60,000 个分子、4 个各 300 棵树的分类器，训练耗时 55.1 秒。对 189 道旧非锁定查询算出 4,682 个有限似然，改变 184 道题的尾部顺序。首位和候选多重集合逐题一致。该组件运行未从输入谱重跑 Taey 上游。[完整组件运行回执](../aprior_repro_20261122/local_hidden_component/component_receipt.json)

16:02，P5 位点一致性私有 V1 可见请求已受理。16:03，官方两份源码绑定均通过，状态 QUEUED。P5 本地 9 项核心检查通过，隔离的原生侧车与最终单元小测保留前两位和候选集合，确认两档证据支持时可将目标候选由第 5 移到第 3。两项真实 MassBank QTOF 样例均因证据不足弃权，隐藏 timsTOF 候选组的覆盖待实测。[P5 冻结清单](../../submission/p5_site_repro_20261122/manifest.json) · [本地完整组件小测](../p5_site_repro_20261122/local_frozen_integration_probe.json) · [真实谱证据](p5_site_component_checks.json)

16:06 已启动统一接续。每个固定版本的可见运行完成并通过审计后，自动按顺序各提交一次，之后持续保存只读成绩。正式受理和分数分别保留。 [接续状态](dispatch_status.json) · [接续源码](../../scripts/finish_independent_modules_20261122.py)

16:31，官方仍返回两版可见运行均为 QUEUED。16:16 的官方 GPU 检查显示 30 小时配额中已用约 0.2 小时，预留为 0。正式代码提交等待可见运行和输出核验。接续进程仍在写入最新状态。[官方额度诊断](gpu_quota_check.json) · [实时状态](dispatch_status.json)

## APRIOR 历史组件诊断

在预测封存后按官方 RDKit 对历史 .492 的 B 排序加 APRIOR 做一次对照评分。MRR@25 从 0.854601 到 0.852895，差值 −0.001706。5 题改善、4 题下降、180 题名次相同。Top-1 均 146/189，Recall@25 均 187/189。该面板有 4 个原始结构键直接出现在 APRIOR 的训练抽样中，且上游版本是历史 B，指标仅供组件诊断。提交候选保持既定配置。[封存后配对评分](../aprior_repro_20261122/local_hidden_component/paired_score.json) · [直接训练键重合](../aprior_repro_20261122/local_hidden_component/training_overlap.json)
