# CASMI 2026 · 公开 AS355 复现与优化方向

2026-12-03 北京时间核查。团队正式最高仍为 **58878001，Public 0.511**。Kaggle 实时公开榜首为 **0.573**，本轮未找到对应公开源码。排行榜和公开 Notebook 排序均使用 Kaggle 官方读回。[团队回执](inventory.json) · [榜首快照](discovery_sources/official_leaderboard.json)

## 公开方案与版本

| 方案 | 分数来源 | 本轮证据 |
| --- | --- | --- |
| Kozykappa Isomer Fusion AS355 V2 | 标题 0.521，官方公开 Notebook 分数排序第一 | V2 COMPLETE，源码、发布输出和模拟器分数已固定；API 未给出正式成绩与 V2 的对应关系。[AS355 Notebook](https://www.kaggle.com/code/kozykappa/casmi26-lb-0-521-isomer-fusion-as355) |
| Koushik Rudra Overlay + GLI V1 | 标题 0.521，官方公开 Notebook 分数排序第二 | V1 COMPLETE，已固定源码，本轮未运行。[GLI Notebook](https://www.kaggle.com/code/koushikrudra/lb-0-521-casmi-overlay-gli) |
| 同作者 V66AG + Overlay + ICE+GL V6 | 标题 0.520，公开追踪交叉记录 | V6 COMPLETE。相对 V2 的 36 个执行单元仅差最后一处 `ICEGL_GL_POLICY`，`H1N1` 改为 `AS355`。V1 的 0.65／0.65 权重与 V2 的 0.5／0.5 不同。[V6 Notebook](https://www.kaggle.com/code/kozykappa/casmi26-lb-0-520-v66ag-overlay-ice-gl) |
| José Pedro Solano V66AG V1 | 作者及公开追踪记录 0.517 | V1 COMPLETE。公开源码提供实测谱近邻驱动的分子类似物生成与 VT×Analog 一致性模块。[V66AG Notebook](https://www.kaggle.com/code/josepedrosolano/casmi26-v66ag?scriptVersionId=376615142) |

[查询范围](discovery_inventory.json) · [版本状态](discovery_sources/kernel_status_by_version.json) · [公开方案追踪](https://alexchilton.github.io/ml-competitions/board.html)

## 已执行的复现

**作者可见输出。** 用两版各自发布的 ICEBERG／GLACIER 分数和对应排序前名单，在本地执行原末端融合。两份 400 行最终 CSV 均逐字节与 Kaggle 发布文件一致。两版都改动 11 个候选列表，首位无变化。作者日志显示模拟器各有 11 题获得实际分数，每个模拟器有 271 个候选得到分值。可见样本中两种策略输入相同，因此两份输出也相同。[可见末端复现](public_visible_replay/result.json)

**本地公式共识 Overlay。** 在旧 0.498 衍生 VT Top‑2 缓存上执行作者原 Overlay。189 题 MRR@25 从 **0.845628 升至 0.875796**，Top‑1 从 **146 升至 154**，Recall@25 均为 **187**。23 题正确名次改善，3 题下降。9 个首位纠错、1 个首位误伤。配对 bootstrap 95% 区间为 **[+0.01352, +0.04835]**。面板全部来自官方训练快照，基础候选来自历史回放。这些指标用于定位排序机会，0.511 和独立面板上的净增益仍待实测。[逐题结果](component_replay/per_query.csv) · [指标](component_replay/results.json)

**本地真实 GLACIER 小试。** 189 道历史题有 48 道策略输入不同，其中 40 道涉及真实钠谱。固定 Overlay 后候选、融合权重和缓存 ICEBERG 分数，从这 40 题中按推理工作量选取 6 题。它们在 AS355 侧都为纯钠谱，H1N1 侧 3 题有代理谱、3 题无覆盖。冻结 v9 GLACIER CPU 推理 44 秒，AS355 产生 139 个有限候选分值，H1N1 产生 75 个。AS355 与 H1N1 的 6 题对照改变了 5 份列表，首位均为 3/6。唯一正确名次变化为 4→5，MRR@25 为 **0.6250→0.6167**，Recall@25 都是 5/6。这个小试证明钠谱进入了打分和实际排序，效应方向需要更大的独立钠谱面板。旧 ICEBERG 缓存在两臂各有 89 个精确 SMILES 分数匹配。Windows GLACIER 使用 RDKit 2026.03.3，作者模拟器使用 2025.03.6。[输入覆盖](component_replay/preflight.json) · [模型回执](component_replay/model_run.json) · [指标](component_replay/results.json)

本轮未启动团队隐藏整链，也未新增 Kaggle 提交。0.521 为已下载方案的公开标称成绩，团队正式最高维持 0.511。所有回放使用非锁定数据，无新训练。公开复现和本地指标分别保留源码、模型、输入和输出指纹。

12 月 4 日正式批次确认 AS355 和 GLI 同为 0.521，H1N1 为 0.520，V66AG 为 0.517。下文为当时基于 0.511 的设想，新一轮以 0.521 为主对照。[正式提交批次](../public_high_submit_20261203/EXPERIMENT.md)

## 下一步

1. **先测 Overlay 单因素。** 在完整 0.511 最终候选名单上固定 Top‑25，独立比较原样与公开公式共识 Overlay。报告按公式组、AB 高置信度和改首分层的纠错及误伤。该步骤可以检验历史面板上的 +0.0302 是否在新数据上复现，也可与 Formula-Group 的组内排序分开归因。[公式组路线](../formula_group_reranking_20261125/REPORT.md)
2. **独立提分模块优先测 VT 实测母体谱。** V66AG 用 VT 候选对应母体的真实 MS/MS 做前体移位匹配，在质量窗口内的全量候选进入短名单前提供额外证据。固定 VT 候选库、现有神经分、合并策略和 Top‑2 保护，只比较关闭与启用原母体谱打分。分别测原始质量窗口、短名单及最终 Top‑25 召回，并排除查询身份直接进入参考的情形。[AS355 V2 源码](sources/kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2/source.ipynb)
3. **AS355 留到有钠谱的独立面板。** 已冻结的 115 题 ExtLib2 没有真实钠谱或符合条件的代理谱，两种策略输入完全一样。新面板应包含真实 H+Na、纯 Na、仅代理谱三个分层。固定同一候选名单、ICEBERG 和融合参数，比较 H1N1、AS355，并用 N1 观察纯代理谱的贡献。对恰有两个候选的分子式组单独报告覆盖，原 0.5／0.5 融合的稳定平局会限制能否互换首位。

## 复现入口

以下从仓库根目录执行，每次用新的回放输出目录。CPU GLACIER 使用 `casmi26-iceberg/wheels/` 中四个 `*-py3-none-any.whl.ice` 的包文件，解包到 D 盘 `.cache/glacier_windows_20261203`。Windows 环境提供 CPU PyTorch 2.9.1 和 RDKit 2026.03.3。

```powershell
$env:PYTHONPATH = (Resolve-Path '.venv-network-win/Lib/site-packages').Path
$env:PYTHONHASHSEED = '0'
$fg = 'reports/public_high_repro_20261203'
python -B -X utf8 "$fg/replay_public_visible.py" --output "$fg/public_visible_repeat"
$out = "$fg/component_replay_repeat"
python -B -X utf8 "$fg/replay.py" prepare $out
python -B -X utf8 "$fg/run_gl_canary.py" $out
python -B -X utf8 "$fg/replay.py" finalize $out
```
