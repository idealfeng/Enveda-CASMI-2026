# 经验与失败路线

更新：2026-12-10。这里记录可复用的判断和适用边界；原始日志保留在原处。负向结论针对具体配方，不能扩大成整个方法无效。新证据出现时修订状态，并保留旧证据链接。

| 路线/问题 | 实测或发现 | 当前判断与再次尝试条件 | 证据 |
| --- | --- | --- | --- |
| 12/10 三笔标题版有效降分 | E1 0.456、Neutral Loss RRF 0.453、DreaMS 0.451。使用同一封装方式的 Ozertuu V237 复现 0.531 | 公开标题只作检索线索。正式复现优先选择可核对原提交版本与成绩的方案，模块改进先做同基线的配对验证 | [正式成绩与归因边界](../reports/public_repro_results_20261210/REPORT.md) |
| 标题高分与依赖复用许可 | E1 的原输入版本可精确绑定。Neutral Loss RRF 与 DreaMS 为兼容挂载。DreaMS 的公开候选向量仍标为 REF，用户确认许可后提交 59612149 | 分开记录版本复现、隐藏评分、许可证据。公开元数据与单独许可各保留来源 | [三版复现回执](../reports/public_high_repro_claims_20261209/REPORT.md) |
| E1 逐谱共识与 Neutral Loss 参考票 | 12 道可见题的 E1 裁决与原作者一致，9 道无有效组、3 道票数不足。RRF 的 115 条正票均来自查询级强谱库覆盖的 12 题 | E1 与 C2 从同一 post‑STRAT 阶段对照。RRF 配对切换两处用票点，依参考强度分层衡量新增排序收益 | [源码与逐题复核](../reports/public_high_repro_claims_20261209/REPORT.md) |
| 0.531 Neural Rank‑1 Swap 与历史归因 | 团队 .479→.521 的显示增量约 93% 关联公开整版和已公开模块。新公开尾部在 ICE/GL 均无覆盖时由四模型共同提名，同式换首且保持候选集合 | 优先保存真实覆盖及失败原因、逐候选直接参考和分阶段名单。以配对纠错与误伤为依据，先检验原门控和候选级保护 | [本轮归因](../reports/public_high_repro_20261208/REPORT.md) |
| Rank‑1 Swap 谱库证据的粒度 | 冻结导出器把 `BASE[mid][2]` 写到同一查询的每个候选行。先前把重复列当榜首自身分的判断已被源码推翻 | 从匹配模块取得候选身份与分数，再评估仅保护同身份参考。A0 用原 C2 之后的名单，STRAT 对照从该阶段前分支 | [12 月 9 日源码纠正](../reports/public_high_repro_20261209/REPORT.md) |
| Analog 分数导出、结构绑定与新召回 | AS355 当时只发布 Analog 分数，原样接 AN2 会因缺 SMILES 弃权。独立 115 题的已封存组件命中 5 题，原门槛所选四题中一例对应真值 | 从同次生成记录导出结构，按官方键保留原始代表。候选首选正确是潜在增量，需完整 A 排除已召回再统计净贡献 | [本轮实验](../reports/fusion_an2_20261204/REPORT.md) |
| AN2 首位保护与 ICE+GL 尾部 | 114 题组件回放选出 4 个候选，其中 1 个正确。原 AN2 保住插入时的首位，冻结尾部的同分子式合成检查复现了最终换首 | 获取 59325918 配方在同一面板上的插入前、最终榜单及评分覆盖。按 A/B 各自的同式组取分并测最终换首和挤出 | [114 题复核](../reports/fusion_an2_20261204/ab114/REPORT.md) |
| AS355 运行时拟合与原生 Analog 候选恢复 | APRIOR、NPX、NPF 的聚合审计未保存拟合态。同次 `analog_audit.csv` 中的 `top_smiles` 在作者可见输出 290/290 题匹配 `analog_cands.json` 的最高分键及分数 | 优先取得完整同跑 Overlay 后回放记录，直接使用两份原生 Analog 输出绑定首选，按同一分数回放尾部 | [恢复审计](../reports/fusion_an2_20261204/ab114/recovery_20261205/REPORT.md) |
| 用源码和权重去重公开融合来源 | IONWRAITH V27、78 Arms V16 与 AS355 V2 共享全部 36 个主执行单元。Dual‑Neural V221 的独立挂载清单也复用同源模拟器和 Analog 内容 | 同族主要用于复现，也可拆出单项尾部差异。只有经证据验证的新增候选或排序信号进入下一轮融合 | [六方案审计](../reports/fusion_design_20261204/REPORT.md) |
| 两份 0.521 的证据信号 | AS355 与 H1N1 V6 的单因素公开显示差为 +0.001，涵盖真实钠谱与代理谱选择。GLI 加入 Analog 第 2 位插入，并改了加合物策略及运行条件。两份 0.521 都已启用 VT 母体谱和公式共识 | 冻结 AS355 为主对照。优先单测 Analog 独有候选进榜，逐题区分新召回、纯提位和挤出风险 | [正式结果](../reports/public_high_submit_20261203/EXPERIMENT.md#正式结果) |
| Kaggle fork 标题与目标 slug | GLI 私有 V1 的云端实际 slug 依标题生成。通过账号内列表和完整源码比对找回已创建版本，正式提交仅发起一次 | 新批次让元数据 `id` 与标题生成的 slug 一致。若服务器改名，先按源码和版本做只读对账 | [批次记录](../reports/public_high_submit_20261203/EXPERIMENT.md) |
| AS355 与 H1N1 的加合物覆盖 | 作者可见输出两版一致。本地 189 题有 48 题输入不同，已有 115 题外部集的策略输入完全一致。6 道纯钠谱小试增加分数覆盖，首位持平 | 评价钠谱效应需要独立的 H+Na 和纯 Na 分层。公式共识 Overlay 和钠谱融合分别评估，优先取得完整 0.511 固定候选名单 | [公开复现与边界](../reports/public_high_repro_20261203/REPORT.md) |
| VT 首位保护的正式对照 | 同一公开 VT 配方仅推迟最早插入位置，正式 Public 0.509→0.511 | 以 58878001 为冠军对照。在新面板验证 VT 逐题召回和改首影响，保留旧 C2 作为曝光诊断 | [正式结果](../reports/vt_public_pair_20261125/EXPERIMENT.md#正式结果) |
| Formula-Group 的跨阶段排名与训练曝光 | 旧 35/40 和估计 +0.08 混用 .498 衍生最终名次与早期内层名单，且 189 题的 872 张谱来自官方训练快照 | 新版固定 58783014 最终 Top‑25 和同次内层 `main_rank`，全量成对评估前须取得冻结完整 A。115 题外部集与官方 train 及 AB 隔离，实际模型训练名单仍有缺口 | [口径审计](../reports/formula_group_reranking_20261125/REPORT.md) |
| 公开高分标题、可见运行与真实隐藏评分 | 官方公开队伍接口确认 Ishan 的 58766113＝.509，公开说明绑定 V1，当前下载版本与 V1 的 24 个可执行单元一致。榜首 .554 尚未找到对应公开配方。 | 公开配方可排入复现。沿用提交编号与源码版本绑定，明确 `fast` 可见路径和真实推理证据。 | [审计](../reports/public_high_audit_20261125/REPORT.md) |
| VT 在高召回 C2 面板的排序代价 | 189 题中原基线召回 187，两个漏题均在公开门控之外。原规则 18 题正确名次下降、丢 2 个正确首位；保护前两名后仍有 13 题下降。公开模型在官方 train 上全量重拟合，面板 189/189 可匹配训练来源 | 当前保留 VT 作为候选源。独立再试要在训练身份之外量化质量窗口召回、短名单召回和实际 Top-25 代价。 | [VT 实验](../reports/public_high_audit_20261125/EXPERIMENT.md) |
| FR after P5 与严格隔离 NPX 的独立效应 | 189 题固定候选中，FR 净 MRR +.000309，1 改善、1 误伤，95% CI [−.001190, .002116]。排除评估、锁定角色和公开 NP 门控身份的修正版 NPX 改了 62 道候选顺序，正确名次均保持。 | FR 可在更有区分度的新增候选面板上按固定顺序再验证。NPX 的尾部截断让 40/41 个可移动正确候选饱和，适合先查新数据分布。 | [四臂指标](../reports/npx_fr_20261123/factorial_v7_gate_deny/metrics.json) |
| 官方训练快照内的身份重叠 | 复核 0.498 的 APRIOR seed-0 样本，60,000 个结构中有 4 个非锁定分析题身份和 6 个锁定角色身份。公开 FR 权重的声明留出分区只覆盖本轮 189 题中的 3 题 | 新拟合前核对实际采样身份及官方互变异构别名。相同 APRIOR 种子下排除命中的 10 个结构，冻结权重逐臂共用。FR 候选重排回放只作组件诊断，预训练曝光必须独立报告 | [身份审计](../reports/npx_fr_20261123/cohort_verified/cohort_audit.json) · [排除位置与 SHA](../reports/npx_fr_20261123/cohort_verified/aprior_exclusion_keys.json) |
| E180X 结构来源降权的适用边界 | 原 E180X 1.1 在固定旧 .492 B＋APRIOR 的 189 题上改变 21 个首位，修正 1、误伤 20。误伤全部来自 Enveda-180 或 Pluskal | 不将数据库来源当成错误标签。独立对照先锁定直接实测 AB 高置信证据，再观察先验改动覆盖及风险。旧混合面板不代替目标分布 | [完整结果与下一项](../reports/public_high_repro_20261123/NEXT.md) |
| APRIOR／P5 位点单因素正式结果 | 保首位与候选集的 APRIOR 使 Taey 0.495 变为 0.498。相同协议的历史 B 组件为 −0.001706，且有四个训练身份键重合。P5 位点公开分持平，真实谱小测多次弃权 | 冻结正式 .498。后续验证先查来源代表性和触发率，榜面持平不代替逐题观察，历史组件分不直接淘汰新生产顺序 | [本地与正式对照](../reports/independent_modules_20261122/EXPERIMENT.md) |
| Apex 标题分与 APRIOR 确认分 | Apex 两个公开版同源码，可见合并均为快速提交跳过。本地工作副本完成真实合并 82 题并观察 2 次谱库标志升首，团队正式 58676384 读回 .495，与 Taey 打平。另由官方接口核实 APRIOR 作者 58655983=.498 | 公开标题和可见输出各自提供有限证据。APRIOR 优先固定首位和候选表做配对验证，放开首位的作者对照为 .459。已启动同基座独立试验 | [Apex 回执](../reports/apex_repro_20261121/EXPERIMENT.md) · [APRIOR 作者原记录](../reports/apex_repro_20261121/public_priority/aprior_v3_cell_44.md) · [团队试验](../reports/independent_modules_20261122/EXPERIMENT.md) |
| 82 题新分量复验与 AB 机会覆盖 | 新 Enveda-180 面板与原门控题隔离。27 个连边分量中有 16 个与历史联合图无连通。两组 AB 均真实运行，64 题评估、18 题内库保护跳过、0 题达标。内层 Main 已 82/82 首位正确，B／C／D 在全部 82 题的完整 CSV 一致 | 完整分量与旧样本隔离依然可能没有可测的 AB 干预机会。先做无标签的达标命中和实际改首覆盖审计，再选择新整分量。训练源复用的满分仅作本组诊断，门控暂不进生产 | [本轮结果](../reports/network_gate_validation_20261121/REPORT.md) · [机会审计](../reports/network_gate_validation_20261121/opportunity_audit.json) |
| 82 题内层成功导出后退出 1 | WSL 封装器打印返回对象遇到元组键序列化异常，原内层已产出一致的 82 行和 2,050 候选。新运行逐名次核对并复用已完成的内层输出，重复执行冻结原外层，守卫审计通过 | 遇到此类退出先定位产物和失败边界，保留退出回执。用原候选、谱和进程观察的指纹恢复，再核真正的外层排序头 | [恢复与复现](../reports/network_gate_validation_20261121/REPRODUCE.md) |
| 公开 0.495、0.496、0.498 证据核对 | Taey V2 与 Alex V3 的 19 个代码单元同序同字节，Alex 公布 58517542=.495。团队排除 117 条带 NIST14 匹配注释的 GNPS 参考后复现，58652294 正式 COMPLETE=.495。Helios .496 的公开附件为演示权重，两个 .498 标题版本仍缺对应分数回执 | 复现评估同时绑定源码、附件与正式成绩。.492 到 .495 是更换整版配方的显示增量。FR、P5、参考库及过滤的独立收益需要同基座逐项对照 | [源码与附件核验](../reports/public_repro_20261121/SOURCES.md) · [本轮归因](../reports/public_repro_20261121/EXPERIMENT.md) · [官方读回](../reports/public_repro_20261121/taey0495_gnps_filter/score.json) |
| 低置信 AB 门控回放 | 189 题规则来源面板切 C 两次并恢复两题正确首位，MRR@25 .854601→.859892。历史 C2 切换一次并纠正首位，历史 C1 零切换。两套旧 40 题保留集均无实际切换 | 保留固定门控。需要新非锁定分量的可触发样本判断推广；这些回放来自原 .492 排序链，不能代表 Taey 配方收益 | [门控回放](../reports/network_gate_20261121/replay/REPORT.md) |
| 固定共享头的 AB 同身份参考压力测试 | 在原 189 题，B／G 首位 154，C 首位 152。22 道高置信正确命中中，唯一真实正确改首在全量 C 掉首，B／G 保留 | 固定门控保留 B 保护了这道已观测的强 AB 首位。这组使用原 C2 上游和发现题，只改变 AB 参考条件，待新分量及完整 C1 复验 | [专项结果](../reports/network_gate_20261121/ab_only_stress/REPORT.md) |
| 189题独立 C2 后置网络 | 19 个分量中，C−B 净 MRR 有 2 正、1 负、16 同分。两题首位修复均属真实低置信 AB 改首。C 比置换均值高 .025392（51 连边题），整分量 C−B 95% 区间 [−.007576,+.041295] | 逐题纠错已跨两个分量出现，稳定净收益仍需复验。高置信样本为零，C2 屏蔽目标 AB 参考。优先验证低置信实际改首且网络恢复头首位的固定门控，并另测真实强 AB 命中的保护 | [完整结果](../reports/network_followup_20261118/REPORT.md) · [逐题名次](../reports/network_followup_20261118/evaluation/per_query.csv) |
| 189题 C2 GLACIER 内存保护与恢复 | 首轮在 GLACIER 加载时可用内存 10,620 KiB、交换剩余 0，保护退出。完整 ICE 12,681 分数和独立 GLACIER 12,137 分数经原输入匹配后复用，N1、共享头和 AB 后续通过 | 相同 WSL 资源下优先使用分进程 GLACIER。复用前核对实际候选、权重、评分和退出回执，再从继续成功的真实共享头评分 | [资源与恢复回执](../reports/network_followup_20261118/PROGRESS.md) |
| 真邻居与置换 donor 对照 | 固定图边、候选和 AB 守卫。真 B 与置换 B 近似，真 C 的本地净差仅来自一个分量。C2 的 AB 改写个案在真 C 排第 1，置换 C 排第 3 | 保留逐题机制证据。先在新非锁定图的 19 个非孤立分量中估 AB 命中机会，再验证可复现的首位净收益。一个固定置换只作机制对照 | [置换与新构图](../reports/network_followup_20261117/NEIGHBOR_SHUFFLE_20261118.md) |
| 200题断点恢复与ICE GPU故障 | C1 r2 在 108 题后遇 CUDA 非法访问。r3 保留这 108 题，54 个待算支持查询分三组成功补算，随后完成 A/B/C 本地诊断 | 逐项核对输入、原进程回执和来源 SHA 后可复用已完成阶段。此次独立进程和批大小 12 成功通过 C1。原批大小逐项等价与其他面板成功仍待验证 | [续跑结果](../reports/network_followup_20261117/RESUME_20261118.md) |
| 本地后台任务与主机更新重启 | r4单题全链/ABC完成，200题建池及E2/PC成功，随后ICE阶段日志停更；Windows事件1074确认凌晨TrustedInstaller计划重启，原进程已不存在 | detached进程不能跨系统重启；读取running必须结合日志新鲜度、进程及主机事件。保留检查点与完整回执，没有最终CSV不评价整批，不把中断直接倒填为OOM | [本轮读回与原始重启证据](../reports/network_followup_20261117/STATUS_RESULT_20261118.md) |
| public/v2双神经 | Flex .479→.480 | 有一次正向Public实测；不是所有基座上都保证提升 | [归因](../reports/ROUND2_ATTRIBUTION_2026-11-07.md) |
| 原v4三模型组合 | .5public/.25v2/.25v4得到.475，低于dual .480 | 暂停原v4比例。新checkpoint须先查SHA；V80 final实为现用v2重复，验证阶段best才是不同权重 | [归因](../reports/ROUND2_ATTRIBUTION_2026-11-07.md)、[SHA核对](../reports/optimization_20261112/v80_identity_discovery.json) |
| 公开V80 final被误当新权重 | 11/12发现其SHA与现用v2完全相同；两条原计划都是重复配方 | 已取消，未浪费提交；验证阶段best checkpoint才是实际不同候选。模型先按SHA确认独立性，再讨论互补 | [实际文件核对](../reports/optimization_20261112/v80_identity_discovery.json) |
| 强学习RR | 激进版本.436 | 停止原强度直接叠加；先验证特征、分布与可动名次 | [归因](../reports/ROUND2_ATTRIBUTION_2026-11-07.md) |
| V35整版及其调整 | baseline .469、弱先验 .476、v2强调 .458；均低于MASS .481 | 不继续围绕该差基座扫参数；不能把一项混杂改动说成根因 | [正式分数索引](SUBMISSIONS.md)、[当轮设计](../reports/ROUND2_ATTRIBUTION_2026-11-07.md) |
| 新多谱head全面接入 | 两seed .465/.470 | 当前全量接入负向；不等于同一head晚接入也无效 | [训练与处置](../reports/OPTIMIZATION_BATCH_2026-11-08.md) |
| head晚接入、保护前7 | .481→.482 | 有整套晚接入增益；后续old mean同位置也.482，尚不能证明新训练目标单独贡献 | [提升账本](../reports/IMPROVEMENT_LEDGER.md)、[11/10计划](../reports/SUBMISSION_PLAN_2026-11-10.md) |
| 仅尾部新同式残差 | .482 | 当前未见超过旧最佳；保留权重与训练记录，避免重复训练同一配方 | [训练记录](../reports/ISOMER_HEAD_TRAINING_2026-11-09.md) |
| 外部实测谱AB及来源归因 | 固定.482追加AB得.488；本轮B-only .488、A-only .482 | 优先B；同分不证明A在每条查询或Private上贡献严格为零 | [本轮结果](../reports/ROUND_RESULT_2026-11-11.md)、[冠军配方](../submission/optimization_20261109/mass_guarded_extlib/recipe.json) |
| Enveda直接升首 | 补缺和竞争各.484，均低于.488 | 暂停这两种接法及其阈值扫描；保留数据，别把数据无用和接法负向混为一谈 | [本轮结果](../reports/ROUND_RESULT_2026-11-11.md) |
| AB已有结构别名提升 | .488，与冠军同分 | 暂不继续同修复单独提交；不能据此断言预测完全相同 | [本轮结果](../reports/ROUND_RESULT_2026-11-11.md) |
| 部署检查目录未模拟实际CODE | 生成r2本地使用code夹具通过，云端实际p2s_code导致最终audit找不到文件；未正式提交 | 模块自检以__file__定位，runner核实际路径；测试使用真实目录布局，不能因多项检查通过就推定布局一致 | [r3修复](../reports/optimization_20261112/generation_r3_recovery.md) |
| 两题组件小试未走完整生产初始化 | 生成r3正式隐藏重跑异常；排查确认FROZEN先修改engine，而runtime仍锁原始SHA，组件小试直接导入原assets漏掉 | 修复仅解除特定缺陷，不等于可部署；必须从真实FROZEN初始化到最终CSV检查，fast/fixture项数不能代替端到端 | [本轮复核](../reports/ROUND_REVIEW_2026-11-12.md) |
| 生成实际生产路径修复复核 | 11/13锁定FROZEN修改后的engine，20个外层代码cell到最终CSV真实两题2327秒通过；原排序/head/AB全保留 | 足以支持一次正式评测，不证明隐藏全集预算或榜分。输入误留标签元数据，源码审查未发现消费，不能称无标签验证；308个候选/14入最终名单不是增量召回 | [独立放行与边界](../reports/optimization_20261113/evidence_generation_release.md) |
| 11/13生成扩展与单因素 | 11/14官方最终：12/300/noiso .473；仅noiso .488、仅budget300 .488 | 停止当前整体扩展，不将下降单归某开关；小面板候选多不等于Public收益 | [五次最终结果](../reports/ROUND_RESULT_2026-11-13.md) |
| 11/13尾部评分/谱网络 | mean＋AB .488、固定N1c .488，无确认新高 | 保留前7的改动可能只影响低权重名次，不能据同分证明预测一致；下一轮直接检验早位规则，不重复同配方 | [官方原值](../reports/optimization_20261114/prior_batch_final.json) |
| 11/14早位固定分数干预 | 最终全部COMPLETE：trained/mean prefix1各.470、GL early .481、dual .449、旧AB共识.488，无新高 | 停止当前配方及扫同权重；转向新信息/新能力，不能据此说全部GL或排序学习无用 | [最终读回](../reports/execution_20261115/prior_batch_bound_reverification.json) |
| 新库规模与内容未重叠 | C49万谱中存在已知重叠；115官方新身份为已核子集下界 | 不把记录数当独立采集谱，raw键新增须核官方tautomer身份 | [结构与谱审计](../reports/execution_20261115/PROGRESS.md) |
| C固定强升首 | 旧48参考存在+.013889，无真参考-.041667；错命中多为同式 | 暂停直接升首，不单摘正臂当收益；先证明可靠拒绝与冠军增益 | [真实匹配](../reports/extlib2_matching_20261114/verification.json) |
| C学习可信度pilot | 500步开发错误4→2，正确81→74；留出无参考 .833085→.812252仍负向 | 已减少危害但未获生产准入；不在旧48挑阈值，分类精度不是候选MRR | [固定留出](../reports/extlib_gate_holdout48_20261115/verification.json) |
| MIST冻结release输入无关 | CASMI和原生MSG均近恒定FP；张量/425FP核验通过，末两层差异约1e-9 | 暂停此权重＋源码接入；准入增加输入敏感性，finite和forward不证明有用，不扩大为所有MIST无效 | [层审计](../reports/mist_contract_audit_20261115/verification.json)、[FP审计](../reports/mist_fingerprint_audit_20261115/verification.json) |
| 精确冠军本地canary静默降级 | E2未产出eng_lists，原代码catch后继续；同期内核OOM/swap耗尽，FileNotFound是后果 | 不报告全链成功；停止首轮保留现场。r2单worker/释放空闲分配器，保存原stdout/stderr/真实returncode，失败即停 | [实际OOM诊断](../reports/champion_error_decomposition_20261115/canary_class2_oom_diagnosis.md) |
| FIORA-OS原生前向与域限制 | 67/67严格加载、同式异构体输出不同；旧48无明确HCD条件 | 仅组件准入，不能当CASMI收益；同仪器迁移需显式新类别，勿把tims/Orbitrap改名成HCD，先查真实碎片标签覆盖 | [小试与边界](../reports/new_paradigm_20261115/README.md) |
| FIORA tims500真实迁移 | 100谱cos+.0202；8题候选MRR+.0721，但主92仅+.0100、CI[−.0289,+.0498]、9改善13下降 | 谱拟合改善不等于稳定识别收益；不单摘8题、不盲加步数、不直接替冠军。先区分碎片表示覆盖与判别目标，再固定新实验。首选纠错不自动沿用旧head的prefix7 | [完整100结果](../reports/new_paradigm_20261116/RESULTS_AND_NEXT.md) |
| FIORA退化与coverage归因 | 主92的5个正确掉首全是同式，coverage中位.6637；13个RR退化整体中位约.0615 | 不能用整体低覆盖解释全部早位损害；困难负例判别与碎片表示缺失分开检验，不能从事后相关性选择oracle gate或把验证错误回灌训练 | [下一轮契约](../reports/new_paradigm_20261116/NEXT_EXPERIMENT.md) |
| FIORA离线导出与真实部署证明 | 67tensor与父checkpoint完全相等；同模型连续CUDA前向也有约6e-8 raw微差，本地50候选谱分差<8.6e-9且重排一致。目标镜像50次真实forward通过，58435031已接受PENDING | 跨CUDA进程不以raw输出SHA相等作为数值等价标准；权重/源码必须严格SHA，前向另查张量容差、谱分差与实际排序。可见组件成功不等于父版完整推理、隐藏成功或新高；本次是用户明确授权的探索，不是已证稳定提升 | [包验证](../reports/optimization_20261116/fiora_payload/VERIFICATION.md)、[正式探索](../reports/new_paradigm_20261116/SUBMISSION_PLAN.md) |
| FIORA AB后全位置同式排序 | 58435031正式COMPLETE=.285，无error，低于父版.488；本地谱拟合/小候选排序与生产后接法收益明显不一致 | 停止当前接法，不扩大同数据步数或扫权重。不把整版−.203单归某子条件，不扩大成所有正向谱模型无效；重启需新目标/表示或精确冠军候选上的修复损害证据 | [官方结果与边界](../reports/optimization_20261116_fiora/ROUND_RESULT_20261117.md) |
| 新公开0.500+标题 | 11/14源码V45实际写Target0.500+，VerifiedBaseline=.487；旧slug404且新slug已找到 | 目标标题不算已达榜分；源代码、实际资产、正式分数分别核对，不再据标题直接认定更强 | [六份源码复核](../reports/discussion_review_20261114/notebooks/NOVELTY_REVIEW.md) |
| 同分更细小数的猜测 | 11/14读回public_score原始字符串也仅0.488或0.473 | 未暴露更多精度，不能说小数位提高，也不能推测Private；记账按官方可验证分值 | [精度与结果](../reports/ROUND_RESULT_2026-11-13.md) |
| Saner best-validation集成 | 11/12实际.478，低于冠军.488 | 暂停当前配方；不同SHA/finite分数不是互补收益证据，不继续同系checkpoint混合扫参 | [官方读回](../reports/optimization_20261112/review_live_results.json) |
| popwenman best及其匹配组合 | 11/12最终各.481，低于.488 | 暂停这份验证阶段checkpoint配方及组合，保留最终full-refit原v2 | [最终读回](../reports/optimization_20261113/prior_batch_reverified.json) |
| 谱网络固定配方 | 11/13旧48诊断 .838914→.836136，未在精确.488评估；后正式探索58310918最终.488 | 旧面板负向与正式同分均保留，固定策略未扫阈值；该AB后.25及保护策略的结果不能外推到不同顺序/权重的网络方案 | [固定策略结果](../reports/optimization_20261113/network_fixed_policy_diagnostic.json)、[探索回执](../reports/optimization_20261113/formal_acceptance_summary.json)、[正式最终读回](../reports/optimization_20261114/prior_batch_final.json) |
| 旧网络无提升被过度推广 | 原11/13实验为AB后.25且保护高置信/AB命中；11/17公开原版58455482及AB前.35移植58455510均正式COMPLETE=.492、无error | 据旧实验断言公开网络收益已吃完的推论已被本轮反证推翻。必须对齐父版、执行顺序、权重与保护规则后再判断；负向组件/旧配方不能否定未实际检验的完整路线 | [本轮对照及来源](../reports/public_network_20261117/EXPERIMENT.md)、[正式结果](../reports/public_network_20261117/ROUND_RESULT_20261117.md) |
| 200题网络顺序对照 | C1 MRR@25 .904917 / .906583 / .906583，B/C 最终 CSV 字节一致。C2 .854396 / .855836 / .858336，C 对 B 修正一题被 AB 顶到首位的错误候选 | 两种条件都出现小幅本地网络增量。C2 后置收益集中在开发集一题，保留部分同分，仍需更多连边样本验证顺序。GLACIER 独立执行并复用核验过的 ICE 分数后，C2 续算完成 | [最终读回](../reports/network_followup_20261117/RESUME_20261118.md) · [C2 逐题](../reports/network_followup_20261117/panel_class2_evaluation/per_query.csv) |
| 公开网络复现与冠军移植新高 | 11/17北京时间23:22官方读回58455482/58455510均.492；冠军移植由固定58156482/.488父版仅新增head后/AB前LAM=.35/TAU=.6网络，Public+.004，无新权重/训练 | 已确认整套网络接入的一次Public收益；Rogers整版也.492，但两版priors/head/ABguard等不同，同分不能证明预测一致、head无效、这些差异组件的独立贡献或Private增益。下一步先做逐查询纠错/掉首、邻居贡献和AB互补审计，再制定受控实验，不凭最终同分替代贡献分析 | [官方结果及归因边界](../reports/public_network_20261117/ROUND_RESULT_20261117.md)、[冻结清单](../submission/public_network_20261117/manifest.json) |
| 新高分标题与公开演示权重 | Helios.494/.495包可下载但明确原训练参数不包含，多个学习包initialized demo、MEGx合成fixture | 不据标题、可列文件或较早榜分认当前包可复现；也不据单个status403/404认全包不可访问。分开核真实推理版本、资产用途、参数来源与作者正式成绩 | [Helios逐包证据](../reports/public_review_20261116/helios_audit/REPORT.md) |
| GL跨CE支持率 protected-top1臂 | 11/13真实融合回放45/45对照重现，9行尾部变，MRR零增量 | 当前保护范围中合格难例少，不能推断所有跨谱信息无用；不以接口通过安排正式名额 | [回放报告](../reports/optimization_20261113/evidence_review.md) |
| Na分路GL | 正式重跑出现异常，无有效分 | 本地单query可运行不代表整管线已修复；未知CE NaN、部分有效输出兼容需继续查 | [故障与限制](../reports/OPTIMIZATION_BATCH_2026-11-08.md) |
| produre1来源归因 | 旧Flex基座且缺官方身份guard，若干提议有重复身份 | 不能据原表断言B库是.488主增益；必须在精确父版本重做 | [独立复核](../reports/produre_review_20261110/PRODURE1_REVIEW.md) |
| 旧生成Q4代理/oracle | 使用truth升首，不是实际ranker收益 | 旧代理数值不当作可部署改进；勿与后续真实Q4混用 | [旧复核](../reports/produre_review_20261110/PRODURE2_REVIEW.md) |
| 新Q345真实160特征 | 19/48恢复、12首选、MRR@25 .295833；恢复子集19/19进25 | 真实生成排序证据；但有一例残留同结构参考，且生产已有6父体。12父体仍待严格成对实排 | [新复核](../reports/produre_review_20261111/Q345_NEW_REVIEW.md) |
| 新公开ozertuu V18 | 同一底层生成器；新集成/外库过滤/先验规则 | 源码已拉；第三权重403。不能少一个模型仍声称完整复现 | [比较](../reports/public_update_20261111/ensemble_comparison.md)、[资产](../reports/public_update_20261111/public_asset_audit.md) |
| 官方训练数据更新与 NPX 饱和 | 2026-11-24 官方最新 train.parquet 与冻结版 SHA256 完全相同（`9423F90E…`，3,033,286,496 字节），无实际更新。NPX 尾部公式 `-1.5 ln(rank)+0.35 clip(logit,-4,4)`，41 个可移动正确候选里 40 个 logit 被 clip 到 +4 饱和（97.6%） | 数据无更新则停止 NPX；NPX 零收益的根因是 logit clip 上限 + 天然产物高置信预测，不是数据分布。不继续在 train 依赖模块上堆参数 | [审计](../reports/train_update_npx_audit_20261125/REPORT.md) · [逐候选 logit](../reports/train_update_npx_audit_20261125/npx_saturation.csv) |
| 同分异构体判别物理信号审计 | 0.505 在 189 题的错误 93%（40/43）是同分子式异构体，其中 23 个正确结构排第 2。逐一审计：MetFrag-Lite 碎片质量判别率 25%（碎片质量对位置异构体重叠），FSA 官能团丢失判别率 22%（66% 异构体官能团类型相同），0.55 mDa 质量校准对 10ppm 窗口无影响 | 简单物理规则（碎片质量/官能团类型/质量校准）都到不了"官能团位置/连接拓扑"粒度，无法判别位置异构体。下一步需连接拓扑级信号，不再堆物理规则 | [错误分解](../reports/isomer_discrimination_20261125/REPORT.md) · [Ozertuu 审计](../reports/isomer_discrimination_20261125/OZERTUU_AUDIT.md) · [MetFrag-Lite](../reports/isomer_discrimination_20261125/METFRAG_LITE_REPORT.md) · [FSA/校准](../reports/isomer_discrimination_20261125/FSA_QUALITY_REPORT.md) |
| 现有模型拓扑信息审计（推翻上一条"缺信号"） | 神经 ranker 的 `main_rank` 在 23/23 道 rank-2 错题、36/41 道异构体错误题把正确结构排第 1，但最终 baseline 融合把它压到第 2。ICEBERG/GLACIER 是谱相似度传导，不含拓扑（ice 弱 11v9、gl 有害 5v16）。在 G（同分子式候选）内用 main_rank 重排可纠正 87.5% 异构体错误、只破坏 2.1% 正确题，净收益约 +0.08 MRR | 上一轮"缺拓扑信号"结论被推翻：神经 ranker **已掌握**拓扑信息，真正问题是**融合排序压制了正确信号**。下一步做零训练 Pairwise Reranker（G 内用 main_rank 重排），不是补新证据、不是新模型 | [分数矩阵](../reports/topology_isomer_audit_20261125/REPORT.md) · [ICEBERG/GLACIER](../reports/topology_isomer_audit_20261125/ICEBERG_GLACIER_REPORT.md) · [Pairwise 可行性](../reports/topology_isomer_audit_20261125/PAIRWISE_FEASIBILITY.md) |

## 防止重复踩坑的规则

1. Public分、完整管线验证、组件诊断、接口检查分别标注。fast commit的占位输出不证明真实推理成功。
2. 对照写明父版本、候选集合、实际模型SHA、改动位置。不能把多组件净增全算到某一个参数。
3. 使用官方结构身份检查重复、目标排除和泄漏；raw SMILES、14/27位InChIKey不能混用。
4. 生成器的“造出来后100%进25”是条件结果；总体召回分母仍是全部查询。
5. 新head划分Train/Eval不能消除预训练encoder的曝光；参考排除要按全部同结构身份处理。
6. 自动扫描所有final_model.pt会混入重复或不兼容模型；部署明确固定名单、顺序和SHA。
7. 未知提交结果先对账，不能自动重提；PENDING不算零分，有error的COMPLETE不算有效分。
8. “某天不占名额”不能变成用户永久约束。用户已明确允许生成路线按证据参与选题。
9. Kaggle接受提交请求、可见Save&Run通过、隐藏评测成功、榜分提升分开报告。异常无有效分不是零分，正式接受后异常仍会占额度。默认不为凑数重复配方；用户明确要求本轮用完探索额度时按其授权执行，保留预筛负向及无新完整运行的边界，不预报涨分。

更新时补充反证和适用范围，不删除旧失败记录；模型仍按 [模型索引](MODELS.md) 查找。

produre1/2定位：已完成的诊断基础、排错及探索空间收缩，不是待照搬的优化任务。复用validation/q345_lib等入口及既有结论，不重做两组实验。质量容差无增量、Class2生成冗余、代理不可靠等都有各自实验范围；小样本+1/48不能直接证明方法对隐藏测试有害。母体数是候选杠杆，不是已证明的唯一瓶颈。后续名额按可部署新策略选择。[用户澄清及下一轮取舍](../reports/ROUND_RESULT_2026-11-11.md)。

11/13追加探索的组件排错：mean＋AB小试误优先加载ICE旧RDKit，改为已有官方2026.03.3依赖；第二次遗漏生产library_max上下文，造成与原生产不同的AB命中，补齐上下文重放后恢复一致。两次均未涉及云端正式阶段，原证据保留。局部组件也要带齐生产保护输入，不能把缺上下文的变化当收益。[排错与最终证据](../reports/optimization_20261113/head_mean_ab_review.md)。
