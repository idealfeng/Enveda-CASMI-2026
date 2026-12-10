# CASMI 2026 · 12 月 9 日公开复现与下一轮计划

**12 月 10 日正式读回为 0.531，团队最佳已提升 +0.010。** 本文下方保留 12 月 9 日提交时的记录。新高归因与同期三笔降分见[正式结果与审计](../public_repro_results_20261210/REPORT.md)。

**0.531 原版的团队复现已正式提交，编号 59598298。** 使用已完成可见检查的 Ozertuu V237 团队 Notebook V1，23 个数据集和 V80 输出仍按原配方固定。北京时间 19:16 首次正式读回为 PENDING，团队已完成的最高分仍为 0.521。可见检查验证 400 行官方格式与挂载，正式评分由隐藏执行给出。[正式受理](../public_high_submit_20261208/ozertuu_v237/submission.json) · [评分读回](../public_high_submit_20261208/ozertuu_v237/score.json) · [冻结配方](../../submission/public_high_submit_20261208/ozertuu_v237/recipe.json)

## 新公开源码核对

拉取了 6 份新近发布或更新的公开 Notebook 并按执行单元比较。最新已核实的公开方案仍为 0.531。总榜第一 0.578，本轮没有找到绑定的可复现公开源码。[下载与版本回执](sources/receipt.json) · [源码差分与 SHA256](source_comparison.json) · [公开分数追踪](https://alexchilton.github.io/ml-competitions/board.html)

| 源码 | 相对 V237 的实质差异 | 处理 |
| --- | --- | --- |
| Ozertuu V238 | 40 个代码单元完全一致，运行镜像更新 | 保留 V237 正式复现 |
| Sachchidanandadaki V38 | 40 个代码单元完全一致，镜像和挂载排列不同 | 归入同源版本 |
| Banany 小实验 V3 | ICE/GL 都无分时，换首条件从四票降为三票，并用第三大的标准化分差排序，仍最多 15 题 | 作者报告待评分，保留作离线对照 |
| Banany Rank‑1 Lock V30 | 当前有效门槛为谱库保护 .95，较原版 .825 放宽换首。已停用的 VT 回退分支仍留在代码里 | 该活跃改动尚无版本绑定分数 |
| Abhirup V9 | 主链 `w_top` 从 .25 改为 .05，另有产物证明单元 | 标题 .531 尚不能归于这处变化 |
| Full-submit-selfcontained V3 | 源码结构不同，下载快照无数字输入挂载清单 | 无可核实的高分及依赖绑定 |

[Ozertuu](https://www.kaggle.com/code/ozertuu/casmi26-public-lb-0-531-neural-rank-1-swap-on) · [Sachchidanandadaki](https://www.kaggle.com/code/sachchidanandadaki/casmi26) · [Banany 小实验](https://www.kaggle.com/code/banany338/casmi26-0-531-explained-small-experiments)

## 哪些改动有可追溯的作用

公开谱系先扩充证据覆盖，e160 在 ICE/GL 无分时仍可从 V10、V9、CrossPhys、V11 获得候选分；Analog 近邻 8→12 扩充结构生成模板，作者记录 .526→.527。继承 .527 的 0.531 换首单元只处理无 ICE/GL 分、无强实测谱库保护、且四模型一致支持同式挑战者的查询。原首位保留在第二，候选集合保持。解包确认 Dennis V12 与 Ozertuu 的 e160 执行单元只有传出已计算状态的一行差异。作者 Public 的 .527→.531 支持这个机制值得复验，约 130 个 Public 查询中一例净从第二升第一就可产生约 +.004，实际纠错数量及独立泛化仍未知。[公开谱系](../public_high_repro_20261208/REPORT.md) · [e160 源码差分](source_comparison.json)

过去的反例说明要先识别可纠正的样本。E180X 在旧面板 21 次换首只纠正 1 题、误伤 20 题；FR after P5 的 +0.000309 有 1 改善和 1 误伤，配对区间跨零；AN2 只确认四个提名中一个正确，缺完整 A，无法判断净召回。团队更干净的正例是 VT 保前二的正式配对 **.509→.511**。最新公开消融也显示，换首上限 15→20、查询谱库门槛 .825→.70、放开 ICE 覆盖组、撤销 VT 换首，作者均报告 .531 持平。下一轮沿用这些反例收紧研究问题。[历史结果与经验](../../docs/LESSONS.md) · [VT 正式对照](../vt_public_pair_20261125/EXPERIMENT.md) · [Banany 消融](https://www.kaggle.com/code/banany338/casmi26-0-522-explained-ice-gl-rank-1-lock)

### 修正原审计的谱库字段解释

V237 实际嵌入的 `export_evidence.py` 解包后 SHA256 为 `d4ec36a9f6216d2607fff4f481bc465dbc8fbc616ec4b24f12932e4c5e546e19`。它从 `BASE[mid][2]` 取得查询级标量，再写到每个候选行。表按候选逐行存储，`library_max` 本身仍是查询级值。当前无法据这个字段推断“高分属于另一候选”。身份级保护需要实际参考匹配的结构键及置信度，缺证据时沿用原保护。[解包证据](source_comparison.json) · [导出源码](../../third_party/romanrozen_peaks_to_structures/embedded/export_evidence.py)

## 下一轮只做有可观测机会的对照

1. **先建立同次运行的 A0。** 在非锁定面板保存 e160、STRAT 和 C2 各阶段名单、六路分数、覆盖原因与原版逐题候选。A0 是执行原 C2 后的 .531 配方，C2 前名单单独作为无换首对照。先计“真实无覆盖、存在同式异身份候选、四模型有分”的交集和实际触发数。把超时、模型故障、确实不支持分开，全量查询保留在分母。
2. **只验三票与四票产生分歧的动作。** 保持同一 A0、候选、谱库保护和 15 题上限。在同跑分数上比较原四票与公开三票，逐题看三票新增项、被挤出 15 题预算的旧动作和异议评分器。只在两臂预测封存后读真值，报告 MRR@25、Top‑1 纠错与误伤、Recall@25 和配对区间。该改动原则上不改变各题 Top‑25 候选集合。
3. **有可比逐谱分数时才验证更独立的证据。** 复用 E1 的按加合物和碰撞能量成组比较。在两候选都有可靠分数的谱组核对方向是否一致，以此检验三票新增动作，而非把第四个相关模型的异议直接忽略。旧 E1 可见样例零触发，覆盖须先实测。若回头比较 STRAT 局部回退，从 STRAT 前分支，两臂都重放原 C2，避免混进换首差异。[E1 可见回执](../public_high_repro_20261208/e1/receipt.json)

以无标签方式清点固定 114 题，共 1,356 张谱，其中纯负模式 11 题、纯正 47 题、混合 56 题。纯负是原换首机制可能适用的一个小分层。混合组有机会验证跨加合物证据，但两候选分数是否都存在，仍须同次 e160 记录。面板目前缺完整 A0 和六路分数。[覆盖清点和数据指纹](cohort_coverage.json)

正式复现未改冠军配方，也未提交轮内优化。旧 watcher 停止后使用已审核过的云端 V1 恢复发起。首次恢复在提交请求前遇到连接错误，核对团队历史和一次性提交回执确认尚未发起，再进行正式请求。现有扣额和评分以正式回执为准。[可见 CSV 核验](../public_high_submit_20261208/ozertuu_v237/output_audit.json) · [评分监视](../public_high_submit_20261208/latest_status.json)
