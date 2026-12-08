# AS355 0.521 · Analog 第 2 名插入的首轮验证

**115 题 Analog 组件全部跑完。** 按 GLI 隐藏分支的固定规则，7 题符合门槛，选中 4 题，其中 1 个插入候选本身是正确结构。该结构在已查的 v2 结构池及 PubChemLite 标注表里均未命中。它是否已被 AS355 的其他来源召回，仍需同题的完整冠军名单确认。[全量指标](analog_component/full115_evaluation/metrics.json) · [逐题结果](analog_component/full115_evaluation/per_query.csv) · [候选库核对](analog_component/catalog_membership.json)

正式对照的 A 为 **AS355 V2，59325918，Public 0.521**。完整非锁定 A/B 的 MRR@25、Top‑1 和净 Recall@25 暂无结果。现有冠军 `fast_static` 输出、作者公开可见结果和本地独立组件输出的适用边界已逐项核对。[冻结冠军](../public_high_submit_20261203/official_final_readback.json) · [执行设计](../fusion_design_20261204/REPORT.md)

## 1. P0 面板和资产核验

| 对照资产 | 115 题、1,365 谱的审计结果 |
| --- | --- |
| 固定官方 train | 按实际全文件 SHA256 绑定已有全量训练快照审计，重叠结构为 0，精确及量化谱指纹命中均为 0。训练参考使用同一版的模块包括内层谱库、D‑L1、Analog 和 VT 母体谱。 |
| 当前 GNPS-A 与 MassBank-B | 对照 AS355 的 GNPS NIST 过滤与 MassBank 竞赛子集排除。两个库的规范结构和精确／量化谱指纹均无重叠。MassBank 有 **2 张近重复谱，对应 1 题**，已将该查询排除出候选正式面板，保留 114 题清单。 |
| v10 天然产物表 | 0 个规范结构匹配。表成员审计与实际拟合名单分别处理。Analog Ranker、VT 先验、FPNet 和模拟器的全部预训练谱及身份名单仍不可得，现阶段只认证明确审计的范围。 |
| VT 母体索引 | 已取回 `ishankarnick/casmi26-vtpid/1`，官方数字版本 `22924944`，本地记录 SHA256。47,702,392 行与现有 VT0 质量数组长度一致。 |

近重复判定固定同极性、前体绝对差 ≤0.02 Da、峰差 ≤0.01 Da、至少 8 个匹配峰、平方根强度 cosine ≥0.98，并要求各自匹配峰强度覆盖 ≥90%。官方 train 仍沿用已核验的精确／量化签名口径。备用 114 题不含本轮发现的 MassBank 近重复查询，后续仍需固定新的完整预测输入。锁定集未参与本轮扫描或推理。[AS355 参考隔离核验](isolation/audit_with_exclusions.json) · [114 题清单](isolation/cohort114_candidate.json) · [VT 文件指纹](vt_parent_asset.json)

## 2. P1 回放与真实组件结果

从 GLI V1 单元 36 提取隐藏分支行为，固定 `direct < 0.80`、最高 Analog 分 `>= −0.5`，按原逆序键选择全体合格查询的 `round(0.5 × n)`，插在第 2 位。A/B 保留原始键的行为，A0/B0 以官方规范身份校验去重，避免把同一互变异构体误作新增结构。15 条机械样例逐条匹配原代码，覆盖平分、首位保护、已有候选提位和第 25 位挤出。排序预测先封存，评分独立执行。[AN2 实现](an2.py) · [对照核验](an2_mechanical_receipt.json)

**作者可见同跑数据。** AS355 V2 发布了 290 题 Analog 分数，未出候选 SMILES。GLI V1 同次可见结果中的 285 题具有完全相同的直接匹配值和整份候选分数，故只连接这部分 GLI 的结构文本，剔除另外 5 题。400 行混合样例中 47 题过门槛，24 行产生插入。24 行全部在主链小测之外，原先候选短，未遇到满 25 位时的实际挤出。经 VT 和 ICE 输入共同绑定的 12 道真正主链小测仍为 **0 触发**。这个回放验证数据接口和固定规则，实际增益由独立面板衡量。[公开输出读回](author_tapes/as355/receipt.json) · [可见 A/B/A0/B0](author_an2_concordant/results.json)

**非锁定真实 Analog。** Windows CPU 运行原 FPNet A/B＋fold0、Analog 生成、碎片特征和冻结 `analog_ranker3`，完成 1,365 张谱、115/115 个查询的 FPNet。使用冻结官方训练谱的质量窗口，去掉 `enveda-180`、`enveda-np-examples` 两个角色，只运行已隔离的组件。原图库整库构建与这里的窗口过滤在等质量并列及结构代表选择上可能不同。115 题耗时 **153 秒**。先导 12 题有 10 个非空候选表，在全量重跑中这 10 份分数完全相同。[组件脚本](analog_component/replay.py) · [全量计算回执](../../runs/fusion_an2_20261204/analog/full115/receipt.json)

| 全量组件指标 | 结果 |
| --- | ---: |
| 有可评分候选 | 75/115 |
| 原模型评分候选行 | 3,993 |
| 导出 / 每题按比赛身份去重 | 3,776 / 3,715 |
| 正确结构在 Analog Top‑25 / Top‑200 | 5/115 / 5/115 |
| 正确结构在 Analog 第 1 名 | 2/115 |
| AN2 合格 / 选中 / 所选首个 Analog 正确 | **7 / 4 / 1** |

五个正确结构的 Analog 名次分别为 1、1、5、6、8。被选中、且真实正确的候选出现在 `extlib2_21474b86f74bdde80695638e`。它的规范键在冻结 v2 池和 PubChemLite 标注中未见。该核对只覆盖两个本地表及 v2 池中同分子式的规范化查找。第二个 Analog 首位正确的查询未过门槛，本轮保持原规则。其余三个入选候选在 Analog 榜单中未命中该题真值，实际对 AS355 的挤出和首位影响待验证。近重复查询是五个 Analog 命中之一，且未过插入门槛。在其余 114 道查询的已封存输出中有 4 个 Analog 命中，4 题选中和其中 1 题正确的计数维持。114 题的数据隔离审计边界见上节。[逐题排序](analog_component/full115_evaluation/per_query.csv) · [候选库查证](analog_component/catalog_membership.json)

## 3. 正式 A/B 的依赖与决策

公开 AS355 V2 版本输出清单中的 1,985 项包含 APRIOR、NPX、NPF 已应用的审计结果。本轮未找到可绑定到 AS355 的三套序列化拟合态、完整训练身份记录以及非锁定同次完整 A 名单。Champion 源码会现场拟合，NPX／NPF 会读公开 NP 角色的门控数据。继续取得真 A 需要其原始可复用拟合态，或另行确认一次参考隔离、训练角色过滤的共享基座，并注明它与已评分冠军的差别。已有 AS355 可见表与旧 `.498`、`.505` 拟合文件保留其原始用途。[公开拟合输出清单](author_tapes/as355/receipt.json) · [冠军依赖来源](../fusion_design_20261204/REPORT.md#1-接手状态与实际-0521-配方)

保留 AN2 为一个有真实候选证据的验证项。单次插入只有 1 个明确正确候选，现有实验无法判断它是否给冠军增加一个净命中。后续拿到完整 A 时，优先核对这一个命中是否原本在榜，以及另三次动作的挤出，再计算完整 A/B 的配对 MRR、Recall@25 与头部损害。P1 暂无足够依据进入 RRF 或生产集成。0.521 冠军源码和历史结果保持冻结，本轮无新训练和新提交。

## 复现

以下命令从仓库根目录使用 Windows 本地 Python，引用现有 RDKit 2026.03.3。各输出目录需为新目录。公开缓存已按版本下载，与本地模型推理分别留存。

```powershell
$env:PYTHONPATH = (Resolve-Path '.venv-network-win/Lib/site-packages').Path
$env:PYTHONHASHSEED = '0'
$round = 'reports/fusion_an2_20261204'
python -B -X utf8 "$round/isolation/audit_panel.py" --output "$round/isolation/recheck.json"
python -B -X utf8 "$round/audit_author_an2.py" --output "$round/author_an2_repeat"
python -B -X utf8 "$round/analog_component/replay.py" --limit 115 --output runs/fusion_an2_20261204/analog/repeat115
python -B -X utf8 "$round/score_analog_component.py" --run runs/fusion_an2_20261204/analog/repeat115 --out "$round/analog_component/repeat115_evaluation"
```
