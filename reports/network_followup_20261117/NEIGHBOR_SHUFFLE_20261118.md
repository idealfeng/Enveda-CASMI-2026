# 20261118 邻居候选置换与新面板构图

状态为完成。本地依次完成固定置换和非锁定候选面板构图。两步分别用时 58.4 秒和 32.8 秒，使用 Windows `.venv-network-win`、RDKit 2026.03.3 和 CPU。仅复用原来的预测与 AB 匹配，未运行 WSL、GPU 或新模型。

## 输入与执行

正式父版为 58156482（Public 0.488），正式前置网络版为 58455510（Public 0.492）。本地比较以 C1 `panel_class1_r3`、C2 `panel_class2_r2` 的原 A/B/C 作父级证据。C1 允许独立同身份参考谱，C2 排除同身份参考谱并保留结构候选。两条件共用同一批 200 题及谱图，预训练曝光条件沿用旧面板。模型、参考库、查询、共享排序头和原始生产源码指纹见父级回执，原网络规范化 SHA256 为 `33153de76fccebe4ed2325bea7649573219e4cfb964483cd5c335ac7dc7e93b8`，查询 SHA256 为 `5ea486c7d039d16a3c4bd55fbd6cdcb2194f77d7e8ff8d0c335136c2c16d362a`。[C1 生产回执](../../runs/network_followup_20261117/panel_class1_r3/verification.json) · [C2 生产回执](../../runs/network_followup_20261117/panel_class2_r2/verification.json) · [配方清单](../../submission/public_network_20261117/manifest.json)

A 只做原 AB，B 在 AB 前应用网络，C 在 AB 后应用网络。先按真实 donor 逐题复现 B/C 的原网络输出、三分支的原 AB 提议与放行结果，以及 A/B/C 的全部正确名次。置换时固定受体候选、先验、80 条边及其权重、LAM 0.35、TAU 0.6。使用 seed `20261118`，对 44 个连边节点的 top5 列表作一对一置换，排除原 donor 和受体自身证据。第 60 次随机排列首先满足这两个约束，同一映射用于两条件和两执行顺序。使用各参考条件冻结的 AB 匹配重做提首、截断与合法性校验。新映射和预测均在本次读取真值前写入指纹。真值 SHA256 为 `08c239b4fd8d5dd87bc1175a65c511073da01a4e2df0474080f7e1727dd7b26d`。[置换映射](../../runs/network_followup_20261117/neighbor_shuffle_20261118/donor_map.csv) · [预测指纹](../../runs/network_followup_20261117/neighbor_shuffle_20261118/prediction_bindings_before_labels.json)

```powershell
.venv-network-win/Scripts/python.exe scripts/replay_network_neighbor_shuffle_20261118.py --out runs/network_followup_20261117/neighbor_shuffle_20261118
.venv-network-win/Scripts/python.exe scripts/preview_independent_network_graph_20261118.py --out runs/network_followup_20261117/independent_graph_preview_20261118_r2
```

## 本地 MRR@25 和首位

| 条件 | 分母 | A | B 真实 | B 置换 | C 真实 | C 置换 | Top1 A / B / B 置换 / C / C 置换 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| C1 | 200 | 0.904917 | 0.906583 | 0.906833 | 0.906583 | 0.904333 | 171 / 172 / 172 / 172 / 171 |
| C2 | 200 | 0.854396 | 0.855836 | 0.855211 | 0.858336 | 0.854627 | 153 / 154 / 154 / 155 / 154 |

| 条件 | 真实 B − 置换 B，200 / 44 连边题 | 真实 C − 置换 C，200 / 44 连边题 | C − B，真实 / 置换，全 200 题 |
| --- | ---: | ---: | ---: |
| C1 | −0.000250 / −0.001136 | +0.002250 / +0.010227 | +0.000000 / −0.002500 |
| C2 | +0.000625 / +0.002841 | +0.003708 / +0.016856 | +0.002500 / −0.000583 |

五种排序的 Top25 分别保持 C1 196/200、C2 194/200。真实 B 相对 A 在 C1 纠正 2 题首位、丢失 1 题，C2 纠正 1 题、丢失 0 题。置换 B 首位纠正和丢失计数相同，200 题上与真实 B 的差异不足 0.001。真实 C 在两条件各比置换 C 多纠正 1 题首位。真实 C 相对置换 C 的净 RR 差全部来自同一个 32 题分量，C1 为 +0.450000、C2 为 +0.741667。另一 4 题分量对真实 B 和 C 都有负贡献。两条件共享题集，40 题保留部分仅一个分量有连边。本单次置换用于机制诊断和暴露弱信号，无法估计显著性或验证跨分量泛化。[全体和子组机器结果](../../runs/network_followup_20261117/neighbor_shuffle_20261118/result.json) · [C1 逐题](../../runs/network_followup_20261117/neighbor_shuffle_20261118/C1_per_query.csv) · [C2 逐题](../../runs/network_followup_20261117/neighbor_shuffle_20261118/C2_per_query.csv)

C2 开发题 `np_OIGNJSKKLXVSLS` 在共享头排第 1，A/B 最终均排第 2，真实 C 恢复至第 1，置换 C 跌至第 3。原网络追踪的正确候选相对 AB 错误首位的支持差为 +0.072943，其中同一真实邻居提供约 96%。这支持后置网络在该题通过真实邻居纠正 AB 改写的解释。两种条件的保留题 `np_KTZNZCYTXQYEHT` 在真实和置换的 B/C 都从第 2 升到第 1，说明其原始修复可由此次随机 donor 重现。[原 C2 逐邻居证据](../../runs/network_followup_20261117/panel_class2_r2/network_contributions/C/neighbor_contributions.csv) · [C2 逐题对照](../../runs/network_followup_20261117/neighbor_shuffle_20261118/C2_per_query.csv)

C1 的 `np_QAIPRVGONGVQAS` 展示相反的交互。原共享头、A/B/C 都排第 1。置换在 AB 前把正确名次降到第 2，AB 随后恢复首位（匹配余弦约 0.956436、6 峰）。置换在 AB 后仍排第 2。这一题贡献了 C1 置换 C 相对置换 B 的全部 −0.002500。[C1 逐题对照](../../runs/network_followup_20261117/neighbor_shuffle_20261118/C1_per_query.csv) · [C1 AB 回执](../../runs/network_followup_20261117/panel_class1_r3/tails/B/external_overlay_runtime.json)

## 新面板可行性和决定

从此前已经排除旧 48 题和锁定 final250 的选择计划中，再排除旧 200 题和已确认无支持谱的 8 题。余下 194 个非锁定身份全部尝试，无评分筛选。按原来源和同一套最多 12 条谱的多样性取样规则，189 题（126 NP、63 cross-dev）有可用谱，共 872 条。这些谱的源行与旧 200 题零重叠。查询输出只包含匿名 ID 与构图所需列，未导出锁定集谱或评价其标签。初次启动因复用的 Python 辅助脚本把 Linux RDKit 路径插入 Windows 搜索路径，在读取数据前退出。改用先加载 Windows 固定 RDKit，r2 正常完成。

新图有 51 道连边题（48 NP、3 cross-dev）、35 条边、19 个非孤立分量，最大分量 11 题。其中 15 个分量各有 2 题。新图较旧图的 4 个非孤立分量更分散，可作为按完整分量检验的候选面板，仍需测量 AB 改写机会。当前找到的固定共享排序头仅涵盖旧面板及旧 canary，暂不立即重跑生产头。后续先用固定 C2 掩码估计新图的 AB 命中机会，再根据足够多分量中的实际 AB 改写及首位净收益决定是否扩大推理。正式 58455510 的 Public 0.492 继续作为部署依据，没有新提交。新查询 SHA256 为 `6e0dda86d44dc06d6e57217182529dd2d095d180d6151ff12b2c6c7d290cd81c`。[新构图结果](../../runs/network_followup_20261117/independent_graph_preview_20261118_r2/result.json) · [选择回执](../../runs/network_followup_20261117/independent_graph_preview_20261118_r2/frozen_selection.json) · [连通分量](../../runs/network_followup_20261117/independent_graph_preview_20261118_r2/graph/components.csv)

保留运行目录内的映射、预测、AB 校验指纹、评分、源行清单和图证据。

189 题后续 C2 已完成。两题低置信 AB 改首在后置网络中恢复正确首位，分别来自两个分量。正式顺序的比较区间仍跨零。[后续完整报告](../network_followup_20261118/REPORT.md)
