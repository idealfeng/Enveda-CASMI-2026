# CASMI 2026 · 0.531 公开方案复现与提分归因

## 2026-12-08 公开更新

已通过 Kaggle API 重查公开代码排序、最近运行、团队提交和剩余名额。启动前团队最高 **0.521**，对应 AS355 V2（59325918）和 GLI V1（59325709），当天剩余 5 次。当前查到最高可复现公开配方是 **0.531 Neural Rank‑1 Swap**。公开总榜同期第一 0.578，本轮没有找到绑定该分数的完整公开源码。最终提交截止为北京时间 **12 月 15 日 07:59**。[API 初始读回](official_discovery.json) · [公开代码追踪](https://alexchilton.github.io/ml-competitions/board.html) · [官方赛程](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/overview)

| 拉取的来源 | 核对结果 |
| --- | --- |
| Ozertuu V237 与 Mizeroluckygall V2 | 两份 Notebook 整体 SHA256 一致。选 Ozertuu V237 做一次正式复现，避免同源码占两次名额 |
| Sanpier V2 | V1 与 V2 执行单元一致。与 Ozertuu 对应的 40 个执行单元中，39 个逐字一致，唯一差异为最终检查。两者原镜像不同 |
| Dennis V12 与 Alex 79 Arms V21 | 两份执行源码一致，.527 配方，保留为解释 .531 的上游对照。Alex 公布复现编号 59460879 |
| Banany 0.522 explained V26 | 最新源已把换首扩到有模拟器覆盖的名单，标题无法代表此版本的真实评分，暂不重复提交 |
| Banany 0.531 small experiments V2 | V1 将触发上限从 15 放到 20，作者记录 Public 同为 .531。V2 恢复上限 15 并将谱库门槛从 .825 降至 .70，作者记录评分待定 |
| E1 多谱仲裁 V1 | 逐谱比较 Top‑2，再按加合物和碰撞能量分组投票。精确可见回执有 12 题、14 条可配对谱比较、0 次触发。公开文件未绑定 .541，当前保留为技术来源 |

[公开源码下载回执](sources/receipt.json) · [Dennis 归档](dennis/receipt.json) · [外部团队官方评分及绑定边界](dennis/public_score_readback.json) · [E1 运行回执](e1/receipt.json) · [Sanpier 原版](https://www.kaggle.com/code/sanpier/casmi26-lb-0-531-neural-rank-1-swap) · [Ozertuu 复现来源](https://www.kaggle.com/code/ozertuu/casmi26-public-lb-0-531-neural-rank-1-swap-on) · [Alex 79 Arms](https://www.kaggle.com/code/alexchilton/casmi26-0-527-what-moved-the-board-79-arms)

### 冻结与提交

Ozertuu V237 原始 SHA256 为 `ed0d878bcf4f12b2ccbfa11e9a2bbc65116acbc89b4c63ea9e0e93a2166745aa`。23 个数据集、V80 输出、比赛输入数字版本已核对。团队冻结副本固定原 T4 镜像和离线配置，隐评保留作者的执行顺序及排名代码。可见版本走原配方已定义的快速入口并校验官方 CSV，隐评另由正式提交触发。0.521 历史冠军文件继续保留。[版本映射](ozertuu_mount_pins.json) · [冻结清单](../../submission/public_high_submit_20261208/manifest.json) · [运行状态](../public_high_submit_20261208/batch_dispatcher_status.json)

发起与评分分开记账。调度器只在可见运行及 CSV 审计通过后发起一次正式提交，评分观察器只读已接受的提交编号。工作区入口为 `stage_notebook.py`、`scripts/dispatch_subset_batch_20261112.py` 和 `scripts/watch_kaggle_batch_20261107.py`，使用冻结 manifest。当前批次运行回执和已受理后的评分读回分别保存。[打包脚本](stage_notebook.py) · [运行回执](../public_high_submit_20261208/ozertuu_v237/cloud.json) · [只读评分观察](../public_high_submit_20261208/latest_status.json)

北京时间 21:26 的官方状态仍为 `QUEUED`。已创建匹配冻结源码的 Notebook V1，尚无正式提交编号或团队得分。调度器与只读观察器均已启动。[当前调度](../public_high_submit_20261208/batch_dispatcher_status.json) · [云端源码对账](../public_high_submit_20261208/ozertuu_v237/binding.json)

## 团队历史的提分来源

从团队已复现的 0.479 到已评分的 0.521，按**团队最佳 Public 阶梯**统计，显示增量 +0.042。**其中 +0.039（约 93%）来自公开整版或公开组件**，以公开整版为主。以下仅比较 Kaggle 显示到三位的 Public MRR@25。[提升账本](../improvement_ledger.json) · [正式提交索引](../../docs/SUBMISSIONS.md)

| 最佳阶梯 | 增量 | 归类及实际机制 |
| --- | ---: | --- |
| .479 → .480 | +.001 | 公开信号受控移植。Flex 固定，接入公开/v2 双神经 |
| .480 → .481 | +.001 | 公开 MASS 整版 |
| .481 → .482 | +.001 | 团队自训双头与同式尾部接入的组合。尚未拆出自训和接入位置各自贡献 |
| .482 → .484 | +.002 | Alex V12 公开整版，两外部谱库和原神经路径 |
| .484 → .488 | +.004 | 团队把 Alex 双谱库保护接入 .482。阶梯记 +.004，真实父版同配方对照差为 +.006 |
| .488 → .492 | +.004 | 在 .488 上移植公开谱网络。同批 Rogers 公开整版也为 .492 |
| .492 → .495 | +.003 | Taey V2 公开整版并保留团队 GNPS NIST 过滤 |
| .495 → .498 | +.003 | Taey 固定父版上独立接入公开 APRIOR，锁首且仅重排 2–25 |
| .498 → .505 | +.007 | goodpjw V7 公开整版。多处改动一致上线，不分配给单一模块 |
| .505 → .509 | +.004 | Ishan VT 公开整版 |
| .509 → .511 | +.002 | 团队将 VT 最早插入位从 1 移至 3。固定父版的两个提交均已完成 |
| .511 → .521 | +.010 | AS355 V2／GLI V1 公开整版。AS355 对 H1N1 V6 的 +.001 为谱输入策略对照，已含在增量中 |

合计公开整版 **+.027**、公开模块受控接入 **+.012**、团队特有改动或组合 **+.003**。受控移植证明团队整合与保护策略能建立正向 Public 对照。最干净的团队自有正例是 VT 保前二 **+.002**。FR after P5、NPX、Formula‑Group、AN2 的已有本地证据不足以归账，不能拿旧面板或缺 A 的候选命中代替完整配方的因果结果。Private 与严格独立面的重复性仍待验证。[VT 同批对照](../vt_public_pair_20261125/EXPERIMENT.md) · [FR/NPX 消融](../npx_fr_20261123/REPORT.md) · [AN2 恢复审计](../fusion_an2_20261204/ab114/recovery_20261205/REPORT.md)

未兑现提分的实验仍提供了停止信号。189 题 FR after P5 只有 +0.000309、1 改善和 1 误伤，95% 配对区间跨零。隔离版 NPX 改动 62 题排序，真值名次均保持。旧 Formula‑Group 的 35/40 受样本筛选、模型曝光和跨阶段名次口径限制。虽然都产生了排序差别，仍缺足以替换配方的独立正向证据。[FR/NPX 逐题实验](../npx_fr_20261123/factorial_v7_gate_deny/metrics.json) · [Formula‑Group 归因审计](../formula_group_reranking_20261125/REPORT.md)

## 0.521 到 0.531 公开链条的技术差异

作者公开谱系的阶段分数为 **0.521 → 0.522 → 0.524 → 0.526 → 0.527 → 0.531**。这些属于上游报告与源码对照，只有团队在同批运行的正式读回才能写入团队账本。

1. **0.522 首位锁。** 同式正向融合只更新原来的 2–25 位候选。公开记录同时有 H1N1 策略变更，无法把分差全归于首位锁。其后 0.524 加入 STRAT，依查询特征让弱证据的纯正模式组恢复到 Overlay 前榜单。
2. **0.526 扩大分数覆盖。** e160 用 ICEBERG、GLACIER、V10、V9、CrossPhys、V11 给已有候选打分。正负模式和缺模拟器模型时分别用原配方的评分路径。负模式可用四个神经正向碎裂评分，补上旧 ICE/GL 的覆盖缺口。不同 seed 是同系列评分，不应当成独立候选源。
3. **0.527 增加候选模板覆盖。** Analog 的实测近邻上限 8→12。作者报告 16 与 12 同分，先保留 12。
4. **0.531 在特定覆盖缺口中释放首位。** 末端复用 e160 输出。在 ICE、GL 均无可用分的名单里，现有前 25 中与首位同公式、官方身份不同且四模型都给出正向差的候选才能挑战首位。按四个方向中最小的标准化分差取高，保护 `library_max ≥ 0.825` 的名单，最多 15 题。原首位降至第二，候选多重集保持。0.527→0.531 是作者的 Public 显示差，目前不能替代同题独立对照。

解包后，Dennis V12 和 Sanpier 的 e160 执行单元仅有一处差异，后者将已计算的分数和运行状态传给最后的换首单元。原第 3–25 位的挑战者若升首，前置的尾部候选也可能后移，逐题评价应统计这些损益。

[Sanpier 谱系与源码](https://www.kaggle.com/code/sanpier/casmi26-lb-0-531-neural-rank-1-swap) · [e160 精确公开版本](https://www.kaggle.com/code/jnliang/casmi-e160-0524-strat-keep1-6p-h1n1?scriptVersionId=378627924) · [79 Arms 对照](https://www.kaggle.com/code/alexchilton/casmi26-0-527-what-moved-the-board-79-arms)

作者 Sanpier V1 的可见运行在 400 行样例中仅为 12 题生成六模型输出。其中 11 题获 ICE/GL 覆盖，余下一题无同式挑战者，真实 arm a 命中 0。换首 dry-run 和其最终可见 CSV 字节相同。这个回执确认版本确实接通六模型及判定入口，也明确了可见输出无法说明隐评实际换首数。诊断分支探测到的 5 个已覆盖题不属于发布配方执行动作。[Sanpier V1 可见运行](sanpier_visible/receipt.json) · [换首回执](sanpier_visible/c2a_real_audit.json)

## 下一阶段优先级

1. **一次保存真 A 与同跑分数，再做便宜的配对消融。** 在合法非锁定面板保存 e160／STRAT 后榜单、交换前后 CSV、四评分、ICE/GL 覆盖和退出状态、各候选的实测谱证据。这能避免再次卡在 AN2 缺同跑 A。先测同一份预测缓存中的原 0.531 门控开／关，观察真实改首、误伤、Top‑25 守恒和配对 MRR@25。把真实负模式、不可模拟加合物、超时／失败分开，缺分不可直接视作负模式证据。全量放入分母，另列实际触发子集。
2. **验证候选级光谱保护。** 固定四模型共识与原阈值，单独核对查询级 `library_max` 所代表的强参考是否真属于当前榜首。只用同题同身份的高置信直接谱匹配提供首位保护，并设置原门控的配对控制，记录错保和误伤。若改善集中在一题、配对区间跨零，保留机制证据并暂停正式上榜。作者已观察到 15→20 同分，暂不以累计触发次数优化。
3. **拆解 STRAT 弱阳性组的整榜回退。** 同跑保存公式 Overlay、AN2、6P、STRAT 各阶段榜单。在弱组先单测“恢复原首位、保留后续尾部”，逐题分解提位、新召回和挤出。对完整 A 及 Analog、VT 的真实候选表计算 Union Recall@25、独有命中及挤出，再决定要不要加候选。AN2 已在新谱系内，旧 114 题的单个候选命中尚不能支持再叠一层 AN2。

E1 提供一个值得独立验证的证据来源，同一候选对在不同实测谱上的方向一致性。先复用现有逐谱分数，在有两个可配对谱组且两边分数齐全的非锁定名单中测试，保留无覆盖查询并单列弃权。它与“四个模型对同一聚合谱给一致结果”提供的证据互补，目前可见零触发，先验证有效覆盖和实际纠错再考虑集成。[E1 冻结源码](e1/source.ipynb) · [逐谱可见回执](e1/e1_diag.json)

Alex 的 79 个单因素中，作者记录 9 涨、28 平、42 降，只有 5 项超过 +0.002。近期讨论也提出公开 CV 与 LB 偏差及训练集暴露。应先核对结构身份、谱图 ID、近重复谱及各模型的训练来源。公开挂载 ICE/GL 的数据说明声明使用 MassSpecGym 权重，主办方确认允许用受许可的对应检查点。12 月 8 日具体权重许可提问发出时尚未得到主办方回复。[Alex 的 79 Arms](https://www.kaggle.com/code/alexchilton/casmi26-0-527-what-moved-the-board-79-arms) · [CV 讨论](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/765703) · [主办方权重来源说明](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/742991) · [新许可讨论](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/765989)
