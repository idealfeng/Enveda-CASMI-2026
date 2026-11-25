# 20261125 · 公开 VT 候选源回放

在固定的 0.498 衍生 C2 名单上测量 VT 候选覆盖和实际排序变化。父版为 58715019，冻结 Notebook SHA256 为 `d2f882201f5213e64ac8f56228c74bfd12cafdb091d591a9b7e774ca800fb62a`。189 道非锁定题使用同一 C2 候选和参考掩码，四臂 FR／NPX 报告记录了原基座的缓存与 APRIOR 训练隔离边界。[父版回放](../npx_fr_20261123/REPORT.md)

从公开 Ishan V3 的最后一个单元提取四份原始 Python 模块及配置。模块与榜分对应的 V1 可执行代码相同。使用 VT0 v1、VTLP v2 的 e1 先验、共享 V3 FPNet 两份权重、fold0、v2 与 x1full v1。保留原打分和 merge 逻辑，文件名解析显式绑定到本地快照。新增部分是一份 Windows 回放脚本，对每个输入文件和上游模块记录 SHA256。[榜分与版本绑定](official_binding.json) · [回放脚本](../../scripts/replay_vt_20261125.py)

公开门控允许在高内库置信、AB 改首或任何非正离子谱的题目上合并。公开栈用 UNIQ 前的榜首与 AB 前比较。本地父版无 UNIQ，使用同一回放的 AB 前后首位。AB 后首位与最终父版 189 题首位逐题一致。另设一条事先固定的 Top-2 保护臂，使用相同评分结果、相同题目，把最早插入位置设为第 3。预测使用去标签谱图，封存后读取非锁定真值。

主比较考察实际 Top-25，附加诊断考察前 50 个 VT 候选与父版的并集。对父版漏题分别核查原始质量窗口、VT 前 50 和最终合并，以定位候选漏在何处。缺失名次记作 26，区间采用 10,000 次配对 bootstrap，种子 20261125。

C2 的 189 个结构与 872 张谱均来自项目的官方训练快照。按非锁定真值的精确 SMILES 与谱库来源联合键回查，189/189 能在该训练快照中定位。v2 和 x1full 均声明在各自的官方训练快照上全量重拟合，具体采样日志与历史训练快照尚未完全绑定。VTLP 学习候选池成员资格。C2 在引用谱层屏蔽评估身份，本报告将整体定位为组件诊断。[C2 构建清单](../../runs/network_followup_20261118/panel/manifest.json) · [C2 构建源码](../../scripts/prepare_independent_network_panel_20261118.py) · [x1full 数据卡](https://www.kaggle.com/datasets/ishankarnick/casmi-scorer-x1full) · [VTLP 数据卡](https://www.kaggle.com/datasets/ishankarnick/casmi26-vtlp)

## 运行

从 D 盘仓库根目录执行。每次指定新的独立输出目录。使用本地 CPU PyTorch 2.9.1 与官方 RDKit 2026.03.3。

```powershell
$env:PYTHONPATH = (Resolve-Path .venv-network-win\Lib\site-packages).Path
$env:PYTHONHASHSEED = '0'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -B -X utf8 scripts/replay_vt_20261125.py --out runs/vt_preflight_20261125/canary12 --limit 12
python -B -X utf8 scripts/replay_vt_20261125.py --out runs/vt_preflight_20261125/c2_full --workers 4
```

12 题小试在 CPU 上用时 57 秒。12/12 均生成 VT 候选，两个神经模型均打分，零失败。规则应用于门控通过的 7 题，最终无首位变化。样本按谱图文件顺序取前 12，全程不读标签。[配置及指纹](../../runs/vt_preflight_20261125/canary12/configuration.json) · [日志](../../runs/vt_preflight_20261125/canary12/runner.log) · [预测封存](../../runs/vt_preflight_20261125/canary12/predictions_seal.json)

189 题回放使用 4 个 Windows worker。原 VT 进程用时 757 秒，189/189 返回、零失败。质量窗口中位数为 1,442，最大为 10,779，3 题无窗口候选。两个神经模型对有候选的 186 题重排，VT 短名单共 8,965 个候选。小试与全量重叠的 12 个候选列表按身份逐名次一致。

118/189 题通过本地门控，其中 1 题没有候选。两条规则各改变 117 份名单。公开规则改动 6 个首位，Top-2 保护臂保持首位。输入、日志、候选、封存预测与逐题评分保存于同一运行目录。[全量参数及 SHA256](../../runs/vt_preflight_20261125/c2_full/configuration.json) · [运行日志](../../runs/vt_preflight_20261125/c2_full/runner.log) · [预测封存](../../runs/vt_preflight_20261125/c2_full/predictions_seal.json)

## 配对结果

| 配方 | MRR@25 | Top-1 | Recall@25 | 正确名次改善／下降 |
|---|---:|---:|---:|---:|
| .498 衍生 C2 对照 | 0.855671 | 146/189 | 187/189 | — |
| 公开 VT 合并规则 | 0.832591 | 144/189 | 187/189 | 0／18 |
| VT 保护 Top-2 | 0.845628 | 146/189 | 187/189 | 0／13 |

两个合并臂均没有新增的 Top-25 正确结构。基线漏掉的两题都没有触发 VT 门控。公开规则丢失两个正确首位，保护前两名后仍有 13 个正确答案被新候选压低。此轮 Kaggle 新提交数为 0。

公开合并的配对 ΔMRR 为 −0.023079，95% CI 为 [−0.039290, −0.010641]。保护 Top-2 的 ΔMRR 为 −0.010042，95% CI 为 [−0.016563, −0.004628]。公开规则将 `np_73e3ba4b8ca33cf37019df87` 的正确答案从第 1 推到第 10，将 `np_b63315ddf19a14728c5acb17` 从第 1 推到第 6。保护前两名保住这两题，但 `cross_93076cebfe7419bd38c44fcc` 仍由第 3 降到第 11。

候选源方面，8,965 个短名单候选对各自查询的正确身份命中为 0。两个基线漏题的原始 VT 质量窗口分别有 2 和 75 个结构，窗口内也没有正确身份。即使允许这两题进入合并，本轮仍没有可恢复的正确结构。这组结果量化了在已知结构覆盖很高的 C2 上插入新候选的代价。公开 0.509 完整栈的表现仍以其官方得分为准，独立效应应在训练身份之外且有更多基线漏题的面板检验。

用同一封存预测重新评分，先按守恒的重原子组成排除不可能的匹配。所得指标和逐题 CSV 与全标准化评分的 SHA256 分别完全相同。

```powershell
python -B -X utf8 scripts/score_vt_sealed_20261125.py --source runs/vt_preflight_20261125/c2_full --out reports/public_high_audit_20261125/c2_recheck
```

[完整指标与区间](c2_verified/metrics.json) · [逐题名次及候选覆盖](c2_verified/paired_ranks.csv) · [复核回执](c2_verified/evaluation_receipt.json)
