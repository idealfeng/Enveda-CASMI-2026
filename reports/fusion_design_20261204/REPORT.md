# Enveda CASMI 2026 · 0.521 后的候选融合设计

**状态为待确认。** 本轮完成公开源码、讨论区和冠军产物审计。建议用 **AS355 V2（59325918，0.521）** 做固定主对照，先单测 GLI 的 Analog 第 2 位插入，再根据候选来源的独有召回决定是否做候选级 RRF。两条 0.521 的预测差异暂无非锁定逐题证据。IONWRAITH 和 78 Arms 的所查版本复用了 AS355 核心，合并时应视为同一证据家族。[本轮只读回执](evidence/champion_binding.json) · [团队正式成绩](../public_high_submit_20261203/official_final_readback.json)

## 1. 接手状态与实际 0.521 配方

工作区 `main` 与本地追踪的 `origin/main` 同指向 `8ea60ae`，该提交标题为 `0.511`。0.521 冻结 Notebook 和正式回执已在工作区，尚未成为这个 Git 提交的一部分。已保留现有未提交修改，并用官方评分读回以及 Notebook、metadata、recipe 和 manifest 的 SHA256 确认实际配方。[Git 与源码指纹](evidence/champion_binding.json) · [冻结清单](../../submission/public_high_submit_20261203/manifest.json)

| 方案 | 团队正式 Public MRR@25 | 实际代码定位 |
| --- | ---: | --- |
| AS355 V2，59325918 | **0.521** | 主对照。Kozykappa V2 本地工作副本的改动限定于可见快速路径和核验。隐藏执行保留原始单元及顺序。[配方](../../submission/public_high_submit_20261203/as355_v2/recipe.json) |
| GLI V1，59325709 | **0.521** | 同分参照。使用 H1N1，增加 Analog 第 2 位插入，带 Analog 和 Overlay 的运行保护。[配方](../../submission/public_high_submit_20261203/gli_v1/recipe.json) |
| H1N1 V6，59325931 | 0.520 | 与 AS355 源码的唯一区别是最后一个执行单元中的 GLACIER 输入策略。两版排序权重、原模型和挂载对齐。[配方](../../submission/public_high_submit_20261203/h1n1_v6/recipe.json) |
| V66AG V1，59325819 | 0.517 | 提供 VT、Analog 和二者一致性层。团队版本从作者公开 V1 输出重建五个 Analog 文件并逐字节核对。[依赖核验](../public_high_submit_20261203/v66ag_provenance/receipt.json) |

以下单元号从 0 开始，引用**上游 AS355 V2**。部分公共源码经过无损压缩，本轮只解码和静态阅读。选用 AS355 为主对照，是因为它和 H1N1 有可解释的受控对照。GLI 保留作同分参照，避免把并列名次当成逐题一致性。[AS355 上游源码](../public_high_repro_20261203/sources/kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2/source.ipynb)

| 环节 | 从实际代码确认的行为 |
| --- | --- |
| 候选和主评分 | 单元 6–13 从冻结 Engine 生成候选、证据与外部候选。单元 9 对公版和 V80 的各题神经分分别做 z 标准化，再各取 0.5。`CUSTOM` 用神经权重 0.25 处理首位、0.75 处理中后位，内部 `RRF_OFFSET=3`。保留质量先验、物理检查、DocPrior、身份去重和补位。 |
| 实测谱与候选扩展 | 单元 14–19 包含 N‑1c 与 D‑L1、双离子模式质量共识、双档实测谱匹配、P5 Tail，再执行 FR 3–25。AB 强直接匹配档 0.80，0.72–0.80 的较弱匹配可升到第 2 位并保留原首位。公开来源 A+B 已启用，额外 Source C 的 `ENABLE_EXTLIB2=False`。将 `library_max` 用作内库保护时记录为查询级字段。 |
| 先验与全批规则 | 单元 20–24 依次运行 APRIOR、UNIQ、NPX、NPF、E180X。可见和隐藏分支有预算保护及回退。APRIOR、NPX、NPF 源码存在运行时拟合，且 NPX 门控、NPF 家族比例读取官方训练表中的 `enveda-np-examples` 角色。模型是否真正执行、在哪些题回退，需要同次运行证据。 |
| VT 与 Analog | 单元 32 用质量移位的实测近邻生成变体，结合 FPNet 和 `analog_ranker3.txt` 评分，以 `dump` 保留前 200。单元 33 用 VT0 质量窗口、冻结神经模型、路线先验和 `vt_pid.npy` 对应的母体实测谱评分。`PS` 已启用，`pmin=1, kmax=1`。单元 34 对 VT 和 Analog 同时提名的结构给分，再运行原 VT 合并。现有 `SUPPORT_ON=False`。 |
| 末端排序 | 单元 35 用约 5 ppm 质量证据、前 10 公式共识、PubMed／LOTUS／PubChem 文献或来源字段重排已有名单，挑战首位只考虑原第 2–4 位。单元 36 对可评分的同式组使用 `z(1/rank) + .5·z(ICE) + .5·z(GL)`，在原位置集合内排序。AS355 保留输入中符合条件的真实 H／Na 谱，H1N1 有实测 H 优先及无 H 时的代理分支。 |

0.511 的 VT Top‑2 配方设置 `pmin=3, kmax=10`，与 AS355 当前 VT 规则有实质差异。**0.511 到 0.521 的 +0.010 是整套配方差异。** AS355 对 H1N1 的 +0.001 对应整项 GLACIER 输入策略，覆盖真实钠谱和代理谱取舍。团队本地四版提交 CSV 属 `fast_static`，作者的可见末端回放 400 行逐字节一致，只证明通过发布分数可重现该尾部，独立面板的 0.521 完整候选与逐阶段证据仍待取得。[0.511 配方](../../submission/vt_public_pair_20261125/vt_top2/recipe.json) · [可见回放](../public_high_repro_20261203/public_visible_replay/result.json) · [团队运行回执](../public_high_submit_20261203/EXPERIMENT.md#正式结果)

## 2. 公开方案对照

| 公开方案与版本 | 候选生成、评分、排序 | 相对 AS355 的增量 |
| --- | --- | --- |
| **V66AG V1**，José Pedro Solano，团队复现 0.517 | 共享多引擎和双神经主链。质量移位谱近邻作 Analog 模板，多位点衍生物经 FPNet 和 LightGBM 评分。VT 通过质量窗口搜索约 4,770 万一阶虚拟衍生物，再结合母体谱及路线先验。最后按同身份 VT × Analog 加分合并。关键单元 30–32。 | AS355 已继承这套候选和评分。原样增加一个 V66AG 榜单会重复其大部分证据，`dump` 中位于当前候选集外的合格 Analog 是可测的增量。[V66AG V1](https://www.kaggle.com/code/josepedrosolano/casmi26-v66ag?scriptVersionId=376615142) · [本地源码](../public_high_repro_20261203/sources/josepedrosolano__casmi26-v66ag_v1/source.ipynb) |
| **AS355 V2**，Kozykappa，团队复现 0.521 | 保持 V66AG 主线，加入公式共识和同式正向 MS/MS 融合。相对 H1N1 V6 的源码差集中在单元 36 `ICEGL_GL_POLICY`。 | 主对照。保留钠谱和母体谱。两成员同式组是明确的残余排序机会，见 §4。[上游 V2](https://www.kaggle.com/code/kozykappa/casmi26-lb-0-521-isomer-fusion-as355?scriptVersionId=377460644) |
| **Dual-Neural V221**，Ozertuu | 单元 8 共享公版和 V80 同题 50/50 z 分，单元 31 的四个 VT 模块解码后与 AS355 一致，单元 30、32、33 保留 Analog、VT 一致性及 Overlay。单元 34 接入与 GLI 一致的 Analog 插入，单元 35 实际选 AS355，并处理不同 Python 镜像的 RDKit 预装。 | 最接近 AS355＋AN2 的公开实现。独立挂载的 ICEBERG／GLACIER 模型清单与 AS355 相同。四份 Analog 代码字节相同，活跃 ranker 的大小和服务器内容 MD5 与已冻结文件一致。已有证据支持移植 AN2，暂无已证明独立的新候选生成器或学习分数。V221 已完成，公开追踪页的 0.521 与精确 V221 的正式评分绑定仍未取得。[V221 源码页](https://www.kaggle.com/code/ozertuu/0-509-casmi26-dual-neural-physical-isomer?scriptVersionId=377824759) · [本地快照](evidence/dual_neural/source.ipynb) · [挂载核对](evidence/dual_neural/metadata.json) · [公开追踪](https://alexchilton.github.io/ml-competitions/board.html) |
| **IONWRAITH V27**，Lucifer19 | 主体 36 个 AS355 V2 可执行单元逐字一致且顺序相同，附加单元为介绍、图表和产物审计。作者文档还记录旧 V26 的 0.515。 | 作为源码复现旁证使用。来源标注的 0.521 不代表加入了另一个网络或候选库。V27 完成的回执与历史分数分开。[IONWRAITH V27](https://www.kaggle.com/code/lucifer19/ionwraith-v11-evidence-guided-molecule-id?scriptVersionId=377759534) · [本地快照](evidence/ionwraith/source.ipynb) |
| **CASMI+ Overlay + GLI V1**，Koushik Rudra，团队复现 0.521 | 共享公式共识和 VT 系统。单元 36 在 `direct < .80`、最佳 Analog `pred >= -.5` 的合格查询中，取排名分最高的一半，将最佳候选提到第 2 或作为新结构插入。单元 37 仍为 H1N1。另改了 Analog 时间限制和 Overlay 保护。 | AN2 直接利用已有候选和分数，优先单项验证。其他差异一起引入会混淆归因。原 AN2 用 raw InChIKey14 判断重合，需要官方身份审计。[GLI V1](https://www.kaggle.com/code/koushikrudra/lb-0-521-casmi-overlay-gli) · [本地源码](../public_high_repro_20261203/sources/koushikrudra__lb-0-521-casmi-overlay-gli_v1/source.ipynb) |
| **78 Arms V16**，Alex Chilton，作者公开编号 59305127 为 0.521 | 36 个代码单元与 AS355 V2 完整一致。V15→V16 只切换 H1N1→AS355。额外 Markdown 记录作者此前 78 次单因素实验，9 次升、27 次同分、42 次降，5 次高于 +0.002。 | 用于选择控制组和估计风险。过往 Morgan 尾部 union、加 V80 VT 权重及放大网络权重的结果分别为降分、持平、降分，均发生在各自旧配方上，适合提醒新实验严控改变范围。[V16](https://www.kaggle.com/code/alexchilton/casmi26-0-521-what-moved-the-board-78-arms?scriptVersionId=377831193) · [V16 源码](evidence/arms/source_v16.ipynb) · [作者正式编号](evidence/arms/alex_team_public_submissions.json) |

当前可审计的互补方向有三条。**第一是 Analog 已生成但仅参与重叠加分的候选**，优先验证其独有结构能进入 Top‑25。**第二是来源独立的谱库增量**，主链 Source C 已明确关闭，先核对现有 ExtLib2 资产和来源合规，再查看其是否真有冠军漏掉的合法匹配。**第三是两成员同式组的补充排序信号**，使用同次 `main_rank` 的残余机会。公开 VT 母体谱、公式 Overlay、通用 ICE+GL 和同源模型重复计票的优先级低。V80 final 与现用 v2 有同 SHA 记录，其他 checkpoint 在比较前也按 SHA 去重。[模型注册表](../../docs/model_registry.json) · [主链及补充模块](../public_high_submit_20261203/EXPERIMENT.md#正式结果)

## 3. Discussion 对实验的约束

- 主办方澄清可见 `test.parquet` 是输入样例，Public 评分使用隐藏集的公开部分。样例适合检查格式、执行及候选身份。作者公开预测的 400 行不能直接用于测分或选择融合规则。[主办方回复](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/741404)
- Kozykappa 报告 Overlay 后接 ICE+GL 在其 V66AG 源线有效。在另一条 0.515 基座上类似接法得到 0.513，NLC 两版均为 0.520。该帖子也区分隐藏依赖安装和可见运行。这里把顺序与运行覆盖当作应记录的因素。此前 C2 Overlay 显示 +0.03017，但全部 189 题来自训练快照。6 道纯 Na 小试增加候选分数覆盖，首位持平，唯一正确名次变动为 4→5。[作者技术帖](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/764460) · [本地逐题实验](../public_high_repro_20261203/component_replay/results.json)
- 来源泄漏帖报告了局部验证与 Public 反向变化。用于验证的数据要按结构和参考来源隔离，按来源、仪器和离子模式观察稳定性。互变异构审计也记录了 raw InChIKey14 与比赛规范键的差异，直接影响 union、去重和 Unique Wins 的分母。[来源泄漏讨论](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/764763) · [互变异构身份讨论](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/762746)
- 任何新参考库或权重在纳入前需核对来历、开放性及重现条件。主办方已明确 NIST 与其衍生权重的限制，且要求预训练模型具备允许使用的数据和训练代码。Enveda‑180 发布数据能用于竞赛，与它能否作为本项目独立验证身份是两回事。[外部数据与模型说明](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/750330) · [Enveda‑180 回复](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/745148)

## 4. 确认后实施的实验设计

### P0 · 建立可评分的 0.521 固定对照

在独立工作目录读取冠军原始配方，选同一批**非锁定**查询，固定查询顺序、候选资产、镜像、RDKit、预处理、训练和参考快照以及随机种子。先封存无标签谱输入、来源映射和评分清单。候选表至少保存 `molecule_id`、`evidence_family`、`stage`、`raw_smiles`、`metric_key`、`formula`、`raw_rank`、`raw_score`、`availability`、`asset_sha256`。同时保留 `frozen_candidate_evidence.parquet`、`analog_cands.json`、VT 原始窗口和短名单、AB 直接命中及身份、`submission_pre_icegl2.csv`、最终 CSV、每段覆盖率和回退原因。导出需核对观测开关关闭时输出字节一致。[现有末端适配器](../formula_group_reranking_20261125/terminal.py) · [可见末端回放脚本](../public_high_repro_20261203/replay_public_visible.py)

现有 115 题 ExtLib2 包含 1,365 张谱，主要是 MassBank／QFT，审计范围为旧官方训练快照与当时参考资产，且无 Na 谱。可复用原批次和输入整理，但需对 0.521 和每个 donor 重查训练、参考和 accession。检查规范 InChIKey14、原始谱图 ID 和可核对的采集批次、精确及预先定义容差的近重复谱。结构标识和近重复连接形成同组，整组分配开发与留出。未有逐身份记录的预训练权重标注“曝光未知”。Source C 如果含该面板的谱图，必须换来源隔离的留出或整组屏蔽同身份与重复参考，不能用同一批数据既供匹配又测增益。[外部面板审计](../formula_group_reranking_20261125/holdout/audit.json) · [旧 C2 训练曝光](../formula_group_reranking_20261125/independence_audit.json)

APRIOR、NPX、NPF 的拟合或门控涉及官方 train 及公开 NP 角色。先查是否已有与 0.521、输入和训练名单完整绑定且隔离的可复用状态。仓库现有 `.498`／`.505` 拟合缓存与 `.521` 不互换，旧 `reproduce.py` 的准入锁在 0.505。若无法取得可复用状态，后续确认时在“仅完成现有缓存的组件诊断”和“另运行一次共享、训练隔离的基座”之间定范围，后者也须如实标记为参考屏蔽或改动训练产物的配方。项目锁定 250 的身份和标签不进入评估、拟合或门控。若原公开运行需要重合角色，保留冻结生产资产，在评估副本处理后再声明范围。[旧正式实验阻塞回执](../formula_group_reranking_20261125/metrics.json) · [AS355 源码单元 20、22、23](../public_high_repro_20261203/sources/kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2/source.ipynb)

### P1 · Analog 直接插入的 A/B

- **A** 为冻结 AS355。**B** 共用 A 的一次上游推理、Analog 分数、VT 和 Overlay，只有 GLI 单元 36 的 AN2 插入位点。使用原隐藏策略的 `direct < .80`、`pred >= -.5` 和全合格查询的 `round(0.5 × n)`，用第 2 位插入。全量队列和并列规则预先固定，缺失推理计为弃权。A 与 B 后续使用同一 AS355 ICE+GL 策略。候选变化时独立核对新增候选的模拟器覆盖，并复用已绑定原有分数。
- GLI 原判断使用 `analog_core.ik14` 原始键。按官方身份检查别名，记录原规则与规范键安全版产生差异的行。若 A 含重复身份，另用固定的规范键顺序建立 A0，与同样去重语义的 B0 比较，保存 A0−A 的独立影响。已在榜的身份只按规则提位并保留原代表 SMILES，新身份入榜最多一个，最多 25 条，并记录被挤出身份。比较最终排名，后续 ICE+GL 可能把第 2 位候选移上首位。
- 主评估为候选净收益和带符号的配对 MRR@25。把基线漏召回后新进入、基线已召回的纯提位、原有真值被挤出与最终首位误伤逐题记录。高置信 AB 正确／错误的分层只在封存后依真值评估。[GLI AN2 单元 36](../public_high_repro_20261203/sources/koushikrudra__lb-0-521-casmi-overlay-gli_v1/source.ipynb) · [原身份辅助函数](../public_high_submit_20261203/v66ag_provenance/analog_core.py:187)

### P2 · 先验证候选互补，再做候选级 RRF

对同一批 `N` 题先看冻结的 champion、Analog、VT 和通过审计的备用来源。设 `S_i(q,K)` 为来源家族 `i` 的前 `K` 个候选身份集合，第一次统一用 `K=25`，预截断原始候选池单独报告。空结果保留在全量分母。逐题依据以下定义计算，真值仅在封存后加入。

| 指标 | 固定定义与用途 |
| --- | --- |
| Union Recall@K | `mean( truth(q) in union_i S_i(q,K) )`。同时记录合并池大小和来源间 Jaccard。多个深度为 K 的列表可形成大于 K 的并集，表示检索覆盖上限。 |
| Unique Recall / 对 A 的新增召回 | 来源 `i` 独有命中是 `truth ∈ S_i` 且其他家族都未取到。`truth ∈ S_i` 且不在冠军 Top‑25 另外记作对 A 的新增召回，两者含义不同。 |
| Unique Wins | 采用严格正确 reciprocal rank 胜出，`RR_i > max RR_j`，并标记是否为其他各家族漏召回、还是同样命中但 `i` 排得更高。平局单列，Top‑1 独有也单列。 |
| 最终净召回 | 用实际截断后的 `Recall@25` 和 `recovered − evicted` 核算，不以 union 上限代替。还需记录留在原集合但位序下降的题。 |

Unique Wins 是事后评估统计。冠军的 UNIQ 1.1 属于无真值的跨查询排序组件，二者各自保留。

按候选身份计算 `sum_family 1/(k + rank_family)`，缺席贡献 0，**首轮固定 `k=3`**，理由是当前主链已用该偏移，便于与现有排序尺度对照。各家族首轮一票，重复 checkpoint 或同源码克隆用一个来源代表，取预先固定的版本与来源优先级。身份别名在同来源只用最早的原始 rank。平分先沿用 A 的顺序，A 中都缺席时用确定性的规范键次序。禁止把 raw score 直接相加，禁止同一来源因 fork、阶段快照或多个等价 SMILES 获得额外票数。已有 `rrf_order` 可借用算式与稳定排序风格，稀疏 union 所缺名次通过总表显式处理。[RRF 原论文](https://doi.org/10.1145/1571941.1572114) · [已有稠密 RRF](../../scripts/run_component_neural_pilot.py:75)

冻结候选名单后跑一个“官方身份去重、保持原顺序”的控制，单独解释去重引起的名次变化。然后比较固定冠军候选集合的 RRF 与只允许一条已证明有新增召回的 donor 身份加入的 RRF，维护 Top‑25 容量。首轮保护 A 首位，重点检查尾部挤出。若 RRF 的 union 臂有改善，再与同一 donor 的固定单槽插入对照，分清收益来自候选多样性还是排名融合。缺少正规候选表的方案或无新增召回的克隆留作对照证据。[官方评价实现](../../validation/metric.py)

### P3 · 同分子式异构体排序

沿用现有 `formula_group.py` 的组槽位保留、缺分稳定、身份别名按同公式唯一映射。冻结 AS355 最终 Top‑25 的候选多重集。同式仅在可绑定到同次运行的 `main_rank` 时重排该组，分别分析两成员组、三成员以上及新候选缺分。`main_rank` 是内层 Engine‑1 混合排序，和外层 Neural KIT 分数有不同含义。比较 A、同式重排、同式重排加直接实测谱首位保护。保护条件需绑定到**当前首位候选的同查询直接 AB 证据**；如果只拿到查询级 `library_max`，将代理保护单独标注，保留基线首位作为保守对照。[既有组内实现](../formula_group_reranking_20261125/formula_group.py) · [内层分数与旧分母审计](../formula_group_reranking_20261125/REPORT.md)

重点验证两成员组。当前融合的基准 `1/rank` 两值不等，经组内 z 标准化后，两个模拟器即使都反向，两个 0.5 权重也只会抵消基准差，稳定平局保持原序。拟测的新信号是当前冻结 `main_rank` 对这些仍有错排的组能否提供方向。旧曝光面板的 `35/40` 属跨阶段筛选诊断，因此这里只看完整非锁定面板的新增配对结果。固定候选臂必须保持 Recall@25，若 Recall 变了则先核对身份、截断和候选多重集。[公开实现与作者解释](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/764460) · [本地正向融合代码](../../assets/kaggle/dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/v9/casmi26-glacier/gl_fuse.py:94)

## 5. 优先级、判定和风险

| 优先级 | 开销 | 判定与主要风险 |
| --- | --- | --- |
| P0 基座和 115 题审计 | 先做静态清单与少量无标签检查，随后一份精确基座或清晰声明的隔离副本 | .521 的团队可见 CSV 无真实推理。需记录共享基座、VT `vt_pid.npy` 及后段实际触发。现有本地未找到可直接复用的同跑 .521 完整独立面板结果。作者运行预算跳过某层是可观测失败，不能由榜分推断所有模块都执行。 |
| P1 Analog 第 2 位单项 | 一次基座，分支复用同一 dump 和稳定的候选分数 | 有净新增召回且配对 MRR 正向才考虑进一步复验。若收益集中于一题、以挤出换召回，或高置信AB首位受损，报告逐题代价及区间，保留为诊断。 |
| P2 Union 与候选级 RRF | 优先只重放已导出的名单，审核通过的外源有独有命中再补推理 | 同族重复投票会虚增共识。未经审计的 Source C 会污染 ExtLib2 面板。列表越多易挤掉正确尾部，候选级 RRF 的净收益必须按最终 Top‑25 验证。 |
| P3 同式重排 | 有同次完整分数后，仅做 CPU 名单重排 | 旧 AS355 模拟器和 `main_rank` 可能有共用信号。按两成员组、其他组、候选缺分、高低置信 AB 分层。模型阶段不齐时维持原序。若 P1 无可观测净新增候选，P3 提前。 |

所有正式对照报告 MRR@25、Top‑1 Accuracy、Recall@25、Union Recall、Unique Wins、逐题原／新正确名次和头部损害。事先声明固定主比较为 P1 B−A，其余结果标成诊断或后续复验。置信区间使用配对 bootstrap，种子 `20261204`，10,000 次。独立身份为基本单位，存在同家族、近重复或谱图连通依赖时按预先冻结的组整组重采样。附覆盖、弃权、推理耗时与模型特征不变核验。生成候选及分支 CSV 上 SHA256 封存后再读标签，使用公开榜分做历史归因和基准登记。旧 189 题与作者可见 400 行只测流程一致性，不参与独立效应结论。[现有封存与配对评估](../../scripts/score_npx_fr_ablation_20261123.py) · [按组统计](../../scripts/network_component_statistics_20261118.py:47) · [比赛指标](https://www.kaggle.com/code/metric/casmi-mean-reciprocal-rank)

**待确认的首轮范围**为 P0 的资产与隔离核对，加一组固定规则的 P1。P2 先产出候选互补表，再决定是否值得实现稀疏 RRF。分析产物和后续实验均使用独立目录。当前 0.521 冻结文件、Kaggle 提交和最终选项在本轮审计期间没有改动。
