# 实验路线索引

2026-12-10 更新。最新状态以 [正式提交索引](SUBMISSIONS.md) 和各批次回执为准。

| 路线 | 状态 | 入口与产物 |
| --- | --- | --- |
| Cosmorin Iter17 0.532 复现 | 作者官方 59614013 为 0.532，团队配方已冻结。私有上传超时，待版本读回。新增八个权重的原训练代码未公开定位，未正式提交 | [复现与回执](../reports/public_cosmorin_repro_20261210/REPORT.md) |
| 0.535／0.536／0.541 标题版直接复现 | E1 59599743 为 0.456，RRF 59599826 为 0.453，DreaMS 59612149 为 0.451，均已 COMPLETE。停止原样重提。标题数字缺原版本的正式绑定 | [正式降分与源码审计](../reports/public_repro_results_20261210/REPORT.md) |
| 0.531 公开 Neural Rank‑1 Swap 复现 | Ozertuu V237 59598298 正式 COMPLETE 为 0.531，团队新高。下一项在非锁定面板导出同跑轨迹，保留 0.531 配方 | [正式读回](../reports/public_high_submit_20261208/ozertuu_v237/score.json) · [归因与下一轮](../reports/public_repro_results_20261210/REPORT.md) |
| 0.521 AS355 × GLI AN2 首轮 | 114 题组件门控选出 4 个候选，其中 1 个正确。补查归档仍覆盖 0/114，缺冻结 A 与同跑尾部记录，正式 A/B 停止 | [114 题续验](../reports/fusion_an2_20261204/ab114/REPORT.md) · [精确 A 恢复审计](../reports/fusion_an2_20261204/ab114/recovery_20261205/REPORT.md) |
| 0.521 候选融合设计 | 待用户确认。P0 绑定真实非锁定候选；P1 单测 AS355＋GLI Analog 第 2 位；P2 看 Unique Wins 与 Union Recall 再评估 RRF；P3 针对同式错排 | [技术报告](../reports/fusion_design_20261204/REPORT.md) |
| 12/04 四份高分公开配方正式复现 | 四笔 COMPLETE。AS355 V2 与 GLI V1 为 0.521，H1N1 V6 为 0.520，V66AG V1 为 0.517。拟在 AS355 基线上单测 GLI 的 Analog 插入 | [批次回执](../reports/public_high_submit_20261203/EXPERIMENT.md) · [冻结清单](../submission/public_high_submit_20261203/manifest.json) |
| 12/03 公开 AS355、公式共识与钠谱 | 公开终端 400 行逐字节复现。旧 C2 的 Overlay +0.03017；6 题真实 GLACIER 单因素未见首位改善。新冠军已含 Overlay 和 VT 母体谱 | [复现与指标](../reports/public_high_repro_20261203/REPORT.md) |
| Formula-Group Reranking | 0.505 编译扩展和 115 题外部面板已保存。新版需先取 0.521 最终名单与同跑 `main_rank`，核对与新冠军训练及参考资产的隔离，以及已有重排后仍需纠错的同式候选 | [审计与完整报告](../reports/formula_group_reranking_20261125/REPORT.md) · [复现](../reports/formula_group_reranking_20261125/REPRODUCE.md) |
| 公开 VT 原版／Top‑2 保护正式对照 | 两笔均 COMPLETE。原版 58879146 为 0.509，Top‑2 版 58878001 为 0.511。VT 最早插入从 1 改为 3，对应 +0.002 Public 显示差 | [本轮实验](../reports/vt_public_pair_20261125/EXPERIMENT.md) · [正式终态](../reports/vt_public_pair_20261125/dispatch_status.json) |
| 公开更高方案与 VT 候选源 | Ishan 公开 V1 对应的 58766113 已核实 0.509。Windows 189 题真实回放完成。公开规则 MRR 0.855671→0.832591，保护前两名为 0.845628，召回均持平。下一轮需要训练外且有候选缺口的实测谱 | [官方核验](../reports/public_high_audit_20261125/official_binding.json) · [逐题实验](../reports/public_high_audit_20261125/EXPERIMENT.md) |
| 0.498 衍生的 FR after P5 × NPX | 189 题固定候选四臂完成。FR +0.000309（1 升、1 降，95% CI 跨零）。严格隔离的 V7 NPX 重排 62 题，正确名次零变化。 | [完整报告](../reports/npx_fr_20261123/REPORT.md) · [最终指标](../reports/npx_fr_20261123/factorial_v7_gate_deny/metrics.json) |
| 公开 0.505 V7 整版复现 | 团队 58783014 已正式 COMPLETE，Public 0.505，无错误。相对 0.498 显示提升 0.007，归于保留团队 GNPS 过滤口径的 V7 整版复现 | [本轮实验](../reports/public_high_repro_20261123/EXPERIMENT.md) · [正式分数](../reports/public_high_repro_20261123/goodpjw505_v7_gnps_filter/score.json) |
| 0.505 后续拆解 | 旧 189 题 E180X 1.1 明确暴露来源偏移风险。优先在 .498 上仅移动 FR 至 P5 后，按 P5 实际插入分层 | [机制与下一项](../reports/public_high_repro_20261123/NEXT.md) |
| Taey 0.495 上的 APRIOR 与 P5 位点单因素 | 均已正式 COMPLETE。APRIOR 58715019 取得 0.498，显示 +0.003。P5 位点 58715304 为 0.495，榜面同分 | [两版配置及证据](../reports/independent_modules_20261122/EXPERIMENT.md) · [官方终态](../reports/independent_modules_20261122/dispatch_status.json) |
| Apex Sovereign 公开配方复现 | 正式提交 58676384 已 COMPLETE，Public 0.495。沿用 Taey 参考过滤口径，新增 LOTUS V2 与 Apex 合并排序。团队榜面与 Taey 打平 | [本轮实验](../reports/apex_repro_20261121/EXPERIMENT.md) · [正式读回](../reports/apex_repro_20261121/apex0498_gnps_filter/score.json) |
| APRIOR 加合物先验与新谱来源 | 已从官方公开提交接口核对作者 58655983 为 .498，固定尾部回放通过小样及 500 组原实现等价验证。独立验证优先锁首重排 2–25。另跟踪 MassBank 2026.11 的可追溯增量谱 | [公开追踪](../reports/apex_repro_20261121/PUBLIC_TRACKING.md) · [下一轮](../reports/apex_repro_20261121/NEXT_RESEARCH.md) |
| Network 固定门控独立验证 | 已完成。82 道新 Enveda-180 查询中 72 道连边、27 个分量，与旧图严格分离的连边组为 37 题、16 个分量。两条件均 0 道达标 AB 命中，B／C／D 预测一致。内层 Main 已有 82 道正确首位。当前冻结门控，等待有真实改首机会的独立再验 | [本轮报告](../reports/network_gate_validation_20261121/REPORT.md) · [公开方案与技术清单](../reports/network_gate_validation_20261121/PUBLIC_REVIEW.md) |
| Taey V2 公开配方复现 | 私有 V1 的 58652294 已 COMPLETE，Public .495，相对原最高 .492 显示 +.003。整版复现包含 D-L1、AB、FR 及 P5，并排除 117 条带 NIST14 匹配注释的 GNPS 参考 | [本轮归因](../reports/public_repro_20261121/EXPERIMENT.md) · [正式分数回执](../reports/public_repro_20261121/taey0495_gnps_filter/score.json) |
| 低置信 AB 改首门控 | .492 冻结缓存回放完成。189 题规则来源面板 G−B +.005291，旧 200 题 C2 +.002500。189 题 AB 放开同身份参考后，B／G 保留 154 道正确首位，C 保留 152 道 | [预设条件](../reports/network_gate_20261121/PROTOCOL.md) · [逐题与配对结果](../reports/network_gate_20261121/replay/REPORT.md) · [AB 专项压力测试](../reports/network_gate_20261121/ab_only_stress/REPORT.md) |
| 189 题独立 C2 网络与 AB | 已完成。A/B/C 全体 MRR@25 .855646/.854601/.858915，首位 145/146/148。C−B 两个分量各修复一题首位，连边组 95% 整分量区间跨零。499 次固定置换及 19 个分量已报告 | [完整报告](../reports/network_followup_20261118/REPORT.md) · [配置与复现](../reports/network_followup_20261118/REPRODUCE.md) |
| 网络邻居置换与新面板构图 | 已完成。旧面板真实 C 比单次置换 C 高 .002250/.003708，净差集中于同一个分量。新图 189 题与 19 个非孤立分量随后进入独立 C2 评价 | [置换与构图](../reports/network_followup_20261117/NEIGHBOR_SHUFFLE_20261118.md) |
| .492后网络贡献与AB互补 | C1/C2 均完成。C1 MRR@25 为 .904917 / .906583 / .906583。C2 为 .854396 / .855836 / .858336，后置网络的顺序收益来自开发集一题 | [最终读回](../reports/network_followup_20261117/RESUME_20261118.md) · [C1 本地诊断](../reports/network_followup_20261117/panel_class1_evaluation/REPORT.md) · [C2 本地诊断](../reports/network_followup_20261117/panel_class2_evaluation/REPORT.md) |
| 历史基线：MASS＋晚接入head＋AB外库 | 已确认Public .488，固定版本继续保留 | [固定版本](../submission/optimization_20261109/mass_guarded_extlib/notebook.ipynb)、[配方](../submission/optimization_20261109/mass_guarded_extlib/recipe.json) |
| 冻结对照 · 11/17 公开 .492 复现与机制移植 | Rogers 58455482 和 network-beforeAB 58455510 均正式 COMPLETE、Public .492。58455510 为固定门控研究的生产配方对照 | [正式结果与归因边界](../reports/public_network_20261117/ROUND_RESULT_20261117.md) · [本轮实验](../reports/public_network_20261117/EXPERIMENT.md) · [原版 Notebook](../submission/public_network_20261117/rogers_repro/notebook.ipynb) · [机制移植 Notebook](../submission/public_network_20261117/champion_network/notebook.ipynb) · [冻结清单](../submission/public_network_20261117/manifest.json) |
| 11/16 FIORA正式探索 | 58435031正式COMPLETE=.285，无error，有效低分；停止当前AB后全slots排序接法，权重与失败证据保留 | [结果与处置](../reports/optimization_20261116_fiora/ROUND_RESULT_20261117.md)、[固定计划](../reports/new_paradigm_20261116/SUBMISSION_PLAN.md)、[官方状态](../reports/optimization_20261116_fiora/fiora_tims500_fullslots/score.json) |
| 11/16 FIORA候选区分确认 | 已完成100/9402，主92 MRR .697335→.707332、CI[−.028883,+.049772]；9改善13下降，尚无稳定/冠军增益，不直接部署 | [结果与取舍](../reports/new_paradigm_20261116/RESULTS_AND_NEXT.md)、[逐题评价](../reports/new_paradigm_20261116/candidate_validation100/evaluation/evaluation.json) |
| 11/15冠军生产归因 | 首轮E2 OOM，r2恢复时Hangup且无进程，未完成；训练期间不并行大索引，无冠军分层指标 | [首败](../reports/champion_error_decomposition_20261115/canary_class2_oom_diagnosis.md)、[r2中断](../runs/champion_error_decomposition_20261115/canary_class2_r2/interruption_readback.json)、[定义](../reports/champion_error_decomposition_20261115/EXPERIMENT.md) |
| FIORA timsTOF正向谱迁移 | 固定500真实GPU更新已完成，100开发谱cos .484084→.504283；500最后权重固定，候选检验另列，无新榜分 | [结果](../reports/new_paradigm_20261115/TIMSTOF_500_RESULTS.md)、[执行](../runs/fiora_tims_model_20261115/pilot500/verification.json)、[数据](../runs/fiora_tims_pilot_20261115/index.json) |
| Extlib2增量/真实匹配 | 完成：至少115官方净新增；固定C无真参考负向，暂停强升首 | [执行总报告](../reports/execution_20261115/PROGRESS.md) |
| MIST MSG实际推理/审计 | 完成且暂停该release：17题负向，原生也近恒定FP，编码器末层收缩 | [准入](../reports/mist_contract_audit_20261115/verification.json)、[评价](../reports/mist_evaluation_20261114/fixed_policy_evaluation.json) |
| C正确性学习500步 | 已训练400/100结构；48留出无真参考仍负向，未部署 | [训练](../reports/extlib_gate_train_20261115/verification.json)、[留出](../reports/extlib_gate_holdout48_20261115/verification.json) |
| A-only/B-only来源归因 | 已出分：A .482、B .488 | [正式结果](../reports/ROUND_RESULT_2026-11-11.md) |
| AB＋Enveda补缺/竞争 | 已出分：各.484，暂停这两种直接升首接法 | [正式结果](../reports/ROUND_RESULT_2026-11-11.md)；[实现](../reports/ENVEDA_MATCHING_IMPLEMENTATION_2026-11-11.md) |
| AB身份别名修复 | 已出分58222489=.488，无新高分 | [结果](../reports/ROUND_RESULT_2026-11-11.md)、[说明](../reports/IDENTITY_ALIAS_PROMOTION_2026-11-11.md) |
| 可信B前体纠偏 | 11/13可见400题真实匹配无新增合法身份命中，暂不提交 | [实际差异](../reports/optimization_20261113/massbank_match_delta.json)、[旧草稿](../submission/optimization_20261110/extlib_ab_bprec_trusted/recipe.json) |
| ozertuu V18及V80组件 | 源码/资产审查完成，未推理；第三权重读取403 | [比较与下一步](../reports/public_update_20261111/ensemble_comparison.md)、[资产](../reports/public_update_20261111/public_asset_audit.md) |
| produre1/2诊断基础 | 用户明确已完成，不重做；作为排雷和收缩探索空间的参考 | [定位与边界](../reports/ROUND_RESULT_2026-11-11.md)、[既有Q345复核](../reports/produre_review_20261111/Q345_NEW_REVIEW.md) |
| 11/12独立checkpoint、新匹配、生成及组合 | 最终匹配.488、Sanerbest .478、popwenman best及组合各.481；生成r3隐藏异常，无新高分 | [最终官方复核](../reports/optimization_20261113/prior_batch_reverified.json) |
| 11/13生成生产修复及扩展 | 正式58309573最终.473，低于冠军.488；生产修复成功不等于算法提升，停止当前整体配方 | [最终结果](../reports/ROUND_RESULT_2026-11-13.md)、[原实验记录](../reports/optimization_20261113/generation_experiment.md) |
| 11/13新证据预筛 | CE固定支持率零增量未提交；谱网络旧诊断小幅负向，后按用户要求固定策略探索提交；FRNet仅保留研究资产 | [筛选与边界](../reports/SUBMISSION_PLAN_2026-11-13.md) |
| 11/13用户指定追加四次探索 | noiso 58310788、budget 58310627、谱网络58310918、mean＋AB 58310818最终均.488，无确认新高。覆盖此前暂留四次建议 | [最终结果](../reports/ROUND_RESULT_2026-11-13.md)、[原实验说明](../reports/optimization_20261113/exploration_batch.md) |
| 11/13最终官方复核 | 生成扩展.473，其余四版.488，无新高；API未暴露更多小数 | [最终结果与下一轮取舍](../reports/ROUND_RESULT_2026-11-13.md)、[原值与指纹](../reports/optimization_20261114/prior_batch_final.json) |
| 11/14五次早位排序探索 | 最终COMPLETE：head/mean各.470、GL .481、dual .449、library .488，无新高 | [最终绑定读回](../reports/execution_20261115/prior_batch_bound_reverification.json) |
| 11/14讨论与新信号路线 | 调查完成，实际执行以11/15结果为准，勿重复旧准备 | [论坛调查](../reports/discussion_review_20261114/RECOMMENDATIONS.md)、[后续执行](../reports/execution_20261115/PROGRESS.md) |
| 冠军错误驱动的候选证据融合 | 新主线待执行，先确认信息能纠正当前错误，再训练/提交；不重做produre | [路线依据](../reports/ROUND_REVIEW_2026-11-12.md) |
| 同仪器/跨库验证 | 已有诊断面板，曝光边界仍需保留 | [验证说明](../VALIDATION.md)、[48面板](../reports/VALIDATION_FLEX_48_2026-11-05.md)、[曝光审计](../reports/pretrained_exposure_audit.md) |
| EXP003逐谱GL证据 | 全量导出/核验与特征定义已有，非正式榜增益 | [设计](../experiments/EXP003_FORWARD_SPECTRUM_CONSISTENCY.md)、[全量证据](../reports/EXP003_GL_TRACE_FULL_2026-11-06.md) |
| EXP004公共神经固定候选 | 组件诊断已完成，tri实榜曾负向 | [报告](../reports/EXP004_PUBLIC_NEURAL_2026-11-06.md) |
| 原全量head、旧v4 tri、激进RR、V35 | 暂停原配方；保留负向结果 | [失败与再启动条件](LESSONS.md)、[全部正式分数](SUBMISSIONS.md) |
| Na GL异常 | 保留独立故障支线，未认定整管线修复 | [说明](../reports/OPTIMIZATION_BATCH_2026-11-08.md) |

## 模型和脚本怎么接起来

- 自训练多谱head：`runs/candidate_head_20261108/`；[训练说明](../reports/CANDIDATE_HEAD_TRAINING_2026-11-08.md)。`head_features.pt`是特征缓存，不是部署模型。
- 自训练同式残差head：`runs/isomer_head_20261109/`；[训练说明](../reports/ISOMER_HEAD_TRAINING_2026-11-09.md)。
- 公共Saner/v2/V80和E006组件：[逐文件模型表](MODELS.md)。嵌入Notebook的部署payload要以该版本recipe/observer为准。
- 提交工具：[说明](../reports/KAGGLE_BATCH_TOOL_2026-11-07.md)、`scripts/kaggle_batch.py`；旧批次脚本保持原名和原路径。

新实验使用 [模板](EXPERIMENT_TEMPLATE.md)，先登记父版本、假设和预期证据，再运行。失败也补结论，不只记录成功实验。
