# AS355 V2 × AN2 · 114 题对照续验

**AN2 的真实净收益仍未证实，本轮不进入生产。** 冻结的 AS355 V2（59325918，Public 0.521）在这 114 道查询上没有可核验的完整 A。对已封存的 Analog 组件重新应用原门控后，114 题中 7 题合格、4 题入选（3.51%），其中 1 个候选与真值匹配。四个候选是否真的改变 AS355 榜单，目前无法判定。[指标](result/metrics.json) · [逐题表](result/per_query.csv) · [冻结提交](../../public_high_submit_20261203/as355_v2/score.json)

## 1. 对照资产与缺口

面板按冻结顺序，从原 115 道非锁定查询中去掉两张谱与 MassBank 参考近重复的那一道。已检查的参考资产及规则详见隔离审计。Analog、FPNet、VT 和模拟器的完整预训练曝光名单仍有缺口。此次组件复核筛选原 115 题运行的封存输出，固定只用 114 题重新计算门控配额。原组件使用质量窗口并排除了两个训练参考角色，结果的适用范围限于该组件运行。[冻结 114 题清单](../isolation/cohort114_candidate.json) · [隔离审计](../isolation/audit_with_exclusions.json) · [模型与数据 SHA256](../../../runs/fusion_an2_20261204/analog/full115/inputs.json) · [预测封存](result/predictions_seal.json)

| 找到的资产 | 对照覆盖与判定 |
| --- | --- |
| 团队 AS355 V2 冻结 Notebook、recipe、metadata | 三个 SHA256 与冻结记录一致。正式回执为 COMPLETE，Public 0.521 |
| 团队可见 `submission.csv` | 400 行 `fast_static`，覆盖 0/114，隐藏链路未运行 |
| 作者 V2 最终表、ICE+GL 前表、VT 前表 | 各 400 行，均覆盖 0/114。此前 285 题 Analog 分数与结构绑定属于该可见输出 |
| 本地钠谱组件输出 | 6 行，覆盖 0/114 |
| 非锁定面板的 `sample_submission.csv` | 输入脚手架，所有行的候选串相同 |
| 作者 V2 拟合输出 | 1,985 项输出清单未发布可复用拟合态。APRIOR／NPX／NPF 有应用审计，缺模型序列化、门控状态及拟合身份凭据 |
| 旧 APRIOR 和 NPX 拟合文件 | 已分别绑定 0.498 衍生源码与 V7 离线隔离配方。源码、训练样本或门控口径与这条冠军不同 |

[候选文件覆盖与 SHA256](result/asset_inventory.json) · [作者输出清单](../author_tapes/as355/receipt.json) · [旧 APRIOR 回执](../../npx_fr_20261123/aprior/fit_receipt.json) · [旧 NPX 回执](../../npx_fr_20261123/npx_v7_gate_deny/training_receipt.json)

取得精确 A 有两条证据路径。一条是同次 114 题的完整回放记录，包括冻结冠军的 Overlay 后候选、最终 A、同跑 Analog 的原始键到 SMILES 与分数的绑定。另一条是复用冠军拟合态和同版输入，从原链路生成上述记录。冻结源码的第 20、22、23 单元在运行时拟合 APRIOR、NPX、NPF，NPX／NPF 还使用公开 NP 示例角色派生的门控或家族先验。需要保留这些运行状态及来源审计。按其他数据口径重拟合只能建立另一个基线。[冠军依赖审计](../../fusion_design_20261204/REPORT.md) · [冻结源码](../../../submission/public_high_submit_20261203/as355_v2/notebook.ipynb)

## 2. 四个入选候选

沿用 GLI 隐藏分支，要求 `direct < 0.80` 且最高 Analog 分 `>= -0.5`，按原键逆序选 `round(0.5 × n)` 道。按比赛规范去除立体信息、规范互变异构体并截取 InChIKey14。四个候选的 SMILES 均匹配各自记录的原始键，标签在候选及门控结果封存后才读取。[门控源码](../an2.py) · [四题明细](result/selected_nominees.csv)

| 查询 | Direct | Analog 分 | 所选候选等于真值 | 真值在独立 Analog 榜 |
| --- | ---: | ---: | --- | --- |
| `extlib2_21474b86f74bdde80695638e` | 0.00000 | 2.22174 | 是，`FIMQVXNJBFDOAA` | 第 1 |
| `extlib2_47aa344b7ea0e380af9359b7` | 0.00000 | 0.91241 | 否 | 未命中 |
| `extlib2_64d55b4863371a7c5b9d029b` | 0.00000 | 0.84646 | 否 | 未命中 |
| `extlib2_aa802e8b298bbc950fe23c54` | 0.70277 | 0.49055 | 否 | 未命中 |

第一题的正确结构在已查的 v2 池及 PubChemLite 标注内未命中。表查询存在规范化和公式范围边界，AS355 也有其他召回来源。满足新召回还需核对其在 A 的候选池和最终 Top‑25 是否已存在，以及在 B 的最终 Top‑25 是否保留。后三题的新候选自身均为错误结构，仍需实际 A/B 检查已有正确结构会升位、降位或被挤出。[库成员核对](../analog_component/catalog_membership.json)

114 题中 74 题有 Analog 候选，3,716 条导出候选按每题官方身份去重后为 3,661 条，4 题的真值在 Analog Top‑25。四个入选候选在 A 中是否存在、实际插入或提位、真值名次、真值挤出、实际 ΔMRR@25 和 ΔRecall@25 均标为缺证据。逐题表的配对字段留空，机器指标以 `null` 保存。[组件计数](result/metrics.json)

| 完整 114 题 | A | B | B − A |
| --- | --- | --- | --- |
| MRR@25 | 未观测 | 未观测 | 未观测 |
| Top‑1 Accuracy | 未观测 | 未观测 | 未观测 |
| Recall@25 | 未观测 | 未观测 | 未观测 |

Unique Wins（A 的 Top‑25 漏掉而 B 命中）和 Harmful Insertions（出手后真值降位或掉出 Top‑25）均未观测。正式对照也应单列首位损失、召回损失和有效插入次数。没有成对排名时无法估计净变化或配对区间。[逐题字段](result/per_query.csv) · [机器指标](result/metrics.json)

## 3. 首位、去重和第 25 名

- **Top‑1 保护。** 原 AN2 在 Overlay 后、ICE+GL 前保留榜首。冻结 ICE+GL 会按分子式在原位置集合内重新排序。本轮合成测试在同一分子式组复现了插入后首位保持、ICE+GL 后首位更换。尾部保持各臂传入的候选集。B 还可能让 A 中的单成员公式组首次进入打分范围，或因挤出末位拆散原有分组，需按各臂的组重新生成打分输入。[尾部实测回执](tail_mechanics.json)
- **InChIKey14 去重。** 既有 15 条机械样例逐条匹配 GLI 原始插入规则，也验证了互变异构别名在官方键下应视为已在榜、使用原代表 SMILES 稳定提位。同一规范身份已在第 1 或 2 名时保持榜单。若规范去重会改动冠军的原始名次，冻结 A 仍按官方位置评分，规范去重的 A0/B0 单独核对。官方指标会计入重复猜测所占的排序位置。[15 条机械样例回执](../an2_mechanical_receipt.json) · [本地官方指标实现](../../../validation/metric.py)
- **第 25 名。** 前 25 位均已占用时，新身份插第 2 会挤出原第 25；已存在身份仅移动时保留集合。短榜插入可以增加一位，但最多 25 位。机械样例确认了满榜挤出。实际被挤出的规范身份及是否等于真值须从同次 A 获取。[机械样例源码](../check_an2.py)

## 4. 决策与复现

维持 0.521 冻结配方。拿到 114 题同跑记录后，先回放 A 尾部并逐题核对其真实最终榜单，再给 B 的新打分组补齐已冻结 ICE／GL 评分。保留明确完成或确实无覆盖的模拟器状态，超时缺分应记录为缺失。最后从两份已封存的预测计算配对指标、净召回及四题损益。当前证据只支持保留 AN2 为候选实验。

本轮复用现有 Windows RDKit 2026.03.3 和模型输出，未调整门槛、训练模型、扩大候选库、读取锁定面板或提交 Kaggle。以下由仓库根目录执行，输出路径需为新路径。组件审计重新规范化封存候选，无需运行模型推理。

```powershell
$env:PYTHONPATH = (Resolve-Path '.venv-network-win/Lib/site-packages').Path
$env:PYTHONHASHSEED = '0'
$round = 'reports/fusion_an2_20261204/ab114'
python -B -X utf8 "$round/audit_114.py" --out "$round/recheck114"
python -B -X utf8 "$round/check_tail.py" --out "$round/tail_mechanics_recheck.json"
```

2026-12-04 运行记录（北京时间）。114 题组件审计于 23:28:09 启动、23:29:42 写出结果，退出码 0。冻结尾部检查于 23:29:01 写出结果，退出码 0。随后核对了 114 行的 ID 顺序、四条入选记录、未观测的配对字段、封存和复现代码的 SHA256，以及报告链接。[组件运行产物](result/metrics.json) · [尾部检查产物](tail_mechanics.json)
