# 11 月 22 日 Taey APRIOR 单因素实验

以 Taey 私有 V1 正式提交 58652294 的 Public MRR@25 0.495 为对照。冻结 Notebook 的 39 个单元全部保留，包括模型、库、117 条 GNPS 来源过滤、上游排序、P5 和原输出审计。APRIOR 在 P5 后重排第 2–25 位。原首位字符串和候选多重集合逐题校验。[Taey 官方回执](../public_repro_20261121/taey0495_gnps_filter/score.json) · [实验配方](../../submission/aprior_repro_20261122/taey0495_aprior/recipe.json)

新增信号来自观测加合物组合的对数似然。使用 goodpjw2008 V3 公布的训练、似然和稳定排序函数，固定种子 0、60,000 个 enveda-180 分子、四个 LightGBM 分类器、每个 300 棵树、位置系数 1.5 和先验系数 0.5。作者正式 0.498 的版本也包含 UNIQ。本次提交只追加 APRIOR，首位守卫固定启用。[原始对照](../apex_repro_20261121/public_priority/aprior_v3_cell_44.md) · [作者分数核对](../apex_repro_20261121/public_priority/official_readback.json)

隐藏审计绑定官方训练文件 SHA256、对应隐藏模式的父流水线审计和逐题候选顺序。校验实际训练的四个模型、每个模型的树数和序列化指纹，以及所有支持加合物查询的打分覆盖。支持原函数对无法解析结构使用中位数的行为。最终文件逐题对照固定 APRIOR 函数的输出，隐藏路径若未完成会中止评分。

## 本地证据

本地冻结包通过现有调度器预检。小规模合成 canary 以 LightGBM 4.6.0 对 96 个结构实际训练四个模型，核验四个有限候选似然和固定尾部排序例。可见模拟父 CSV 的输入与输出指纹相同。另读官方训练表核对固定抽样，60,000 条训练结构都可解析，四类正例分别为 55,890、22,011、3,423、2,941。此处仅检查输入覆盖和运行行为。[预检回执](local_preflight.json) · [合成 canary](local_canary.json) · [训练输入检查](training_input_check.json)

在 Windows 用官方指标 RDKit 2026.03.3 和 LightGBM 4.6.0 直接运行冻结 Notebook 的新增隐藏组件。实际训练 60,000 个分子的四个分类器，各保留 300 棵树，总训练耗时 55.1 秒。使用既有 189 题非锁定 B 排序缓存，189 题均获分，共 4,682 个有限似然，184 题尾序改变，逐题候选多重集合与首位保持。组件检查全程不读取真值，所用候选来自既有网络 B 缓存，正式 Taey 隐藏全链及榜分由 Kaggle 运行给出。[组件回执](local_hidden_component/component_receipt.json) · [复核命令入口](probe_hidden_component.py)

预测先行封存，之后对照历史真值与官方指标。189 题的 MRR@25 从 0.854601 降至 0.852895，差值 −0.001706。5 题改善，4 题下降，180 题的正确结构名次一致。Top-1 保持 146/189，Recall@25 保持 187/189。该面板与 APRIOR 入训样本有 4 个按原始 InChIKey14 直接重合的分子，均来自跨源组。此重合检查未统一枚举互变异构，仅用于标记可能更多的训练暴露。该历史 B 缓存结果用于诊断，提交流程采用此前封存的固定配置。[配对指标](local_hidden_component/paired_score.json) · [逐题名次](local_hidden_component/paired_ranks.csv) · [训练重合](local_hidden_component/training_overlap.json)

## 执行记录

提交清单包含两份必须通过的可见审计，分别对应原 Taey 路径和合成 APRIOR canary。正式试验的隐藏用时仍沿用作者 APRIOR 1,500 秒上限及 Notebook 会话余量守卫。官方状态与榜分随正式回执更新。[提交清单](../../submission/aprior_repro_20261122/manifest.json)

```powershell
.venv\Scripts\python.exe scripts/kaggle_batch.py --manifest submission/aprior_repro_20261122/manifest.json
python -B scripts/build_aprior_repro_20261122.py --canary
```
