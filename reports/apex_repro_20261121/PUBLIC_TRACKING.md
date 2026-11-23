# CASMI26 公开高分追踪与 APRIOR 对照

11 月 21 日北京时间 23:37–23:42 的只读核验找到一条新的正式 **0.498**。Kaggle 公开榜队伍 `goodpjw2008` 的公开提交接口回传 **58655983，`publicScore="0.498"`**。作者的公开 V3 把这个编号绑定到 Taey 基座、外库校验、UNIQ 和 APRIOR。两条早期 Apex 标题仍缺对应的正式分数。 [官方回执快照](public_priority/official_readback.json) · [APRIOR V3](https://www.kaggle.com/code/goodpjw2008/enveda-casmi-stack-aprior-uniq-lb-0-498)

## 分数和代码版本

| 方案 | 核验 | 可复用信息 |
| --- | --- | --- |
| goodpjw2008 Stack＋APRIOR＋UNIQ V3 | 官方公开提交接口确认 58655983 为 .498。作者消融记录中，58638441 在同配方去掉 APRIOR 后为 .495，58656134 允许 APRIOR-G 改首后为 .459。后两条是作者公开记录 | APRIOR 在已有候选上使用加合物出现模式。作者报告 APRIOR 后的 UNIQ 能间接把新第 2 提首。独立实验固定首位并只比较 APRIOR 尾部能力。 [成绩表](public_priority/aprior_v3_cell_44.md) |
| jnliang E063 V1 | 官方取回源码与 APRIOR V3 字节一致，文中引用相同提交编号 | 同一来源的代码镜像。 [源码回执](public_priority/source_receipt.json) |
| jtheyogi Apex V1／k3rn3l V606 V2／hananfish Lotus Verify V1 | 早期 Apex 两份可见 `merge_report.json` 为 `skipped_fast_commit`。Lotus Verify 继承 Taey .495 说明，未写对应 .498 成绩 | LOTUS 候选和 MSI、NP 证据升首仍适合受控小试。 [早期证据](../public_repro_20261121/SOURCES.md) · [Lotus Verify 源码回执](public_tracking_sources.json) |
| Ozertuu 0.500+ V5／Exp326 V1 | Ozertuu 的实际正文自述 .492+，Exp326 把 .498+／.502+ 写成目标。已核公开源无对应新 .500 正式编号 | 两者加重网络和外库策略，与当前 AB／Network 重叠。 [Ozertuu V5](https://www.kaggle.com/code/ozertuu/0-500-casmi26-dual-neural-physical-isomer) · [Exp326 V1](https://www.kaggle.com/code/adityaraj0612/casmi26-exp326-calibrated-sovereign-zenith) |
| g496-receipt V2／Anchored Network V4 | g496 的源码主报告绑定 57722897＝.477，标题缺 .496 证据。Anchored 报作者的历史 TAU 调整为 .495，V4 可见只覆盖 12 道样例 | 前者可参考头尾分开融合，后者可参考可见路径校验。 [源码回执](public_priority/source_receipt.json) · [额外源码抽查](public_tracking_sources.json) |

APRIOR 公共源码 SHA256 为 `d368b1829f339d6d371698fa8057a9758ddd619401483f26e5802c67d7d004d8`。作者在索引 1 说明，计分的是其私有 V1，公开版改过可见自检，并增加只在 `_AP_KEEP1=False` 执行的谱库保护。按作者说明，KEEP1=True 的隐藏排序路径等价。私有 V1 的字节和挂载锁无法独立读回，公开 V3 的 `aprior_audit.json` 和 `uniq_audit.json` 文件接口返回 404。算法位于索引 41，后续 UNIQ 位于索引 43，成绩表位于索引 44。 [冻结源码](public_priority/aprior_v3.ipynb) · [版本说明](public_priority/aprior_v3_cell_1.md) · [官方回执快照](public_priority/official_readback.json)

分数和运行时间各取 60 条 Notebook，并补查五个关键词列表和多页公开榜。榜单的队伍记录可验证分数和提交编号，无法直接提供隐藏源码。论坛 New、Hot、Recent 枚举此次返回 403，改为按 ID 核对 5 篇已归档重点帖并沿用上一轮 25 篇的正文和回复。 [官方清单](public_tracking_snapshot.json) · [重点帖回查](public_priority/official_readback.json) · [上一轮讨论综述](../network_gate_validation_20261121/PUBLIC_REVIEW.md)

## APRIOR 的新增证据

每道题只取谱表中的 `molecule_id` 和 `adduct`，聚合四种曾出现的加合物 `[M+H]+`、`[M-H]-`、`[M+CH2O2-H]-`、`[M+Na]+`。训练从官方 `train.parquet` 选 `ingest_lib=enveda-180`，取 `inchikey14`、`normalized_smiles` 和加合物记录，以 seed 0 抽 60,000 个分子。四个 LightGBM 分类器分别预测每个加合物的出现概率，各 300 棵树，输入为 1,024 维 Morgan 计数、22 个 SMARTS 个数及 11 个 RDKit 描述符。每个概率截到 `[0.001,0.999]` 后求四项 Bernoulli 对数似然，使用 `−1.5 ln(原名次) + 0.5×loglik` 稳定排序。首名固定，作用范围**第 2–25 名**，与 FR 的第 3–25 名不同。未观察到的加合物也参与软似然，采集删减会影响校准。 [算法](public_priority/aprior_v3_cell_41.py) · [作者留出评估](public_priority/aprior_v3_cell_44.md)

该信号不读取谱峰、真实标签或新增库。训练监督是官方训练谱的加合物是否出现。项目已有固定 `train.parquet` 和 RDKit 2026.03.3，作者在评分时即时拟合，未提供独立 APRIOR 权重。当前公开 V3 挂载名称与原 Taey 组一致。官方数据集元数据公开返回 MassBank／Saner／GNPS／FR／Saner Catalogue／RDKit 各 V1，FPNet V5，NP Knowledge／NP Benchmark V10，PubChem Popularity V13，v4g Assets V9。原 Taey 配方还固定 V80 kernel `/1`，当前 V3 外层仅回传其名字。完整挂载及许可字段保留在逐项回执，私有计分版本可能使用的精确附件字节仍无法验证。 [公开数据集版本](public_priority/public_dataset_versions.json) · [原 Taey 配方](../../submission/public_repro_20261121/taey0495_gnps_filter/recipe.json)

## 已准备的固定配对回放

`replay_aprior.py` 以同一 Taey 候选 CSV 构造原始组和 APRIOR 第 2–25 名组。输入似然以原 CSV 的 SHA256 与各题原位置绑定，JSON 须含 `candidate_csv_sha256` 和 `by_id`，后者将查询 ID 映射到该列表的似然数组。输出固定首位的预测 CSV、逐题原始及重排名次和配对 MRR@25、Top-1、Recall@25，使用项目官方身份校验模块。脚本固定权重和范围。用 500 个 seed 0 随机输入逐列表对照公开 V3 排序函数，并用 3 条合成结构完成了读入、配对计分和写出。真实验证需从独立的非锁定查询生成 Taey 候选和似然，然后读标签，排除训练采样同身份并审计各加合物覆盖。本轮保留该实验的输入契约及测试结果，未新拟合分类器。 [回放脚本](public_priority/replay_aprior.py) · [验证回执](public_priority/replay_smoke.json)

## 下一项增量对照

1. **优先验证 APRIOR 尾部。** 它利用加合物和结构间的关系，候选覆盖、已有谱峰打分和关系图均可保持固定。作者报告的 .003 差值来自一次公开板对照，且整版的 APRIOR 后面还有 UNIQ。直接测同候选上 2–25 名的收益，按仅质子化、含负离子、含钠和多加合物分层，可分离这条证据。 [源码与消融](public_priority/aprior_v3_cell_44.md)
2. **独立的候选分子式对照。** 在现有候选表达式集合里，用高精度碎片的可解释子分子式支持度排序。只在候选跨分子式且缺高置信实测首选的查询评估，并区分真分子式恢复和同式异构体排序。Mass 先验提供前体质量，FR 依赖具体结构碎裂，FSA 的母离子与子分子式一致性可以直接作为跨分子式对照。公开论文测的是分子式排名，CASMI 独立收益未知。 [FSA 原始论文](https://doi.org/10.1007/s11306-025-02379-0)
3. **外库优先量化新增谱覆盖。** 本轮未看到绑定高于 .495 评分且提供新许可清晰的实测谱全集。先对比现有 GNPS/MassBank 的谱峰指纹、采集来源和身份，针对未匹配题计可用新谱，统计同身份新谱和图谱重叠。该路线的直接对象是 AB 覆盖。 [Taey GNPS 来源说明](../public_repro_20261121/SOURCES.md) · [主办方外库政策](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/750330)
