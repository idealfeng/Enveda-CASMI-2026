# CASMI 下一轮提分排序

## 1. 固定首位的 APRIOR

优先在已评分的 Taey 0.495 基座上验证。Kaggle 官方团队提交接口确认 goodpjw2008 的提交 **58655983** 为 **0.498**。作者列出邻近对照 **58638441 为 0.495**，并报告允许 APRIOR 变更首位的 **58656134 为 0.459**。公开 V3 与作者计分用私有 V1 的隐藏分支等价关系来自作者说明。其 0.498 配方同时含 UNIQ 和 overlay 检查，因此团队应在自己的固定输入上评估 APRIOR 单模块的贡献。[官方公开榜与提交读回](public_priority/official_readback.json) · [作者消融记录](public_priority/aprior_v3_cell_44.md) · [公开 Notebook](https://www.kaggle.com/code/goodpjw2008/enveda-casmi-stack-aprior-uniq-lb-0-498)

APRIOR 使用候选结构与正负极性下四类可见加合物的联合出现模式。原发布固定 `-1.5 ln(rank) + 0.5 ln P(观测模式 | 候选)`，锁住第 1 位，重排第 2–25 位。保留同一候选表、AB 和网络，把原始公式作为单因素。复核所有首位逐字一致，报告配对 MRR、按谱数和极性分组的改善及恶化。候选集合固定时 Recall@25 应严格一致。未观察加合物是采集与抽谱共同作用，只作软证据。训练数据切分按官方身份和采集来源隔离，发布方模型的 60,000 个训练分子和四个 LightGBM 分类器须明确写入配方。此次已核排序阶段 500 组随机输入逐列表一致和固定小样评分，实际候选概率及独立收益仍待验证。[原评分单元](public_priority/aprior_v3_cell_41.py) · [固定排序验证](public_priority/replay_smoke.json)

作为机会诊断，旧 189 题上已有 22 道真实结构排第 2、19 道排第 3–25。四类目标加合物至少有一个的题数为 185，至少两个为 95。这里使用既有 0.492 B 回放，指标只描述重排空间。新评估应选择有尾部错排机会且远离 FPNet 训练暴露的来源。[旧 189 题排名](../network_gate_20261121/replay/independent_189_c2_per_query.csv) · [旧面板来源](../../runs/network_followup_20261118/panel/manifest.json)

## 2. MassBank 2026.11 独立谱源

11 月 9 日的冻结发布记录列出 5,003 张新增谱，包括首次贡献的 Innsbruck 1,100 和 Empa 108。先做小批量 accession、官方结构键和精确峰数据去重，记录仪器、极性、能量、发布机构与单记录许可。与现用 GNPS、MassBank V1 和训练库比较后再报告实际增量。优先保留来源可追溯、同一结构具有多条件实测谱的题作为纯评估，检验 AB 的真实正确命中与误伤。来源隔离后剩余样本数决定可检验范围。[MassBank 冻结发布](https://zenodo.org/records/24082491) · [原记录接口](https://massbank.eu/MassBank-api/ui/)

## 3. 同分异构体需要结构证据

旧 189 题的 41 道错首且正确结构仍在前 25 的查询中，39 道是同分子式错首。BUDDY 式子分子式解释度适合作为低成本的不同分子式诊断。更直接的主假设是 P5 的修饰位点证据。同一母体、同式、不同位点的预生成候选，比较至少两张兼容实测谱中的修饰质量偏移及保留片段。只比较原候选，保护前两位，在第 3–25 位成对评价，并用置换母体谱衡量偶然偏移。使用可追溯的新实测谱作为留出，用现有 RDKit 和谱对齐实现候选证据。先计位点可分覆盖，再测 MRR 和误伤。[旧面板逐题结果](../network_gate_20261121/replay/independent_189_c2_per_query.csv) · [P5 母体及生成记录](../public_repro_20261121/sources/taeyangg4__casmi26-lb-0-495-network-fr-p5-tail/cells/37.py) · [ModiFinder 方法](https://doi.org/10.1021/jasms.4c00061) · [BUDDY 方法](https://pubmed.ncbi.nlm.nih.gov/37055660/)
