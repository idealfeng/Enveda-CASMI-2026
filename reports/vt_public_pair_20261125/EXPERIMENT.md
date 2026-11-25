# 20261125 · 公开 VT 原版与 Top‑2 保护的正式对照

本轮按用户要求提交两条固定配方。父配方为 Ishan 的 0.509 公开版，作者提交 58766113。缓存 V3 和计分对应的 V1 有相同的 24 个可执行单元。团队正式对照为 58783014，Public 0.505。[公开成绩和源码绑定](../public_high_audit_20261125/official_binding.json) · [团队对照](../public_high_repro_20261123/goodpjw505_v7_gnps_filter/score.json)

| 分支 | VT 最早插入位置 | 固定配方 |
| --- | ---: | --- |
| `vt_original` | 1 | [公开原配方](../../submission/vt_public_pair_20261125/vt_original/recipe.json) |
| `vt_top2` | 3 | [保护前两名](../../submission/vt_public_pair_20261125/vt_top2/recipe.json) |

两条路线共用公开基座、模型、附件、图网络、排序参数及原作者 AB 的 NIST 排除。附加同一套运行校验，VT 候选生成、评分和其它合并参数均沿用公开实现。两个私有、禁网的 T4 Notebook 均为 V1。原方案和保护版在最近的 189 题 C2 回放中分别为 0.832591 与 0.845628，旧基线为 0.855671，三者 Recall@25 均为 187/189。这个离线面板与 Kaggle 隐藏评测使用不同数据和基座。[离线逐题](../public_high_audit_20261125/EXPERIMENT.md)

可见阶段保留公开版的快速基座，真实执行 12 题 VT 推理。输出校验核查提交 CSV、输入文件、实际的 VT 神经排序和保护条件。正式提交使用冻结版 Notebook，完整基座由服务器在隐藏输入上启动。两条分支首次发起运行前，官方接口返回 5 次余额和今日 0 次提交。

命令从仓库根目录执行。每个分支的云端写请求最多调用一次，未知结果按绑定源码与唯一描述做只读对账。

```powershell
$vtManifest = 'submission/vt_public_pair_20261125/manifest.json'
.venv/Scripts/python.exe -B -X utf8 scripts/kaggle_batch.py --manifest $vtManifest --status
.venv/Scripts/python.exe -B -X utf8 scripts/kaggle_batch.py --manifest $vtManifest --poll
```

[冻结清单](../../submission/vt_public_pair_20261125/manifest.json) · [本地核验](local_preflight.json) · [创建与验证脚本](../../scripts/build_vt_pair_20261125.py)

## 执行记录

11 月 25 日 16:49（北京时间），两份私有 V1 均被接收，云端源码与本地文件 SHA256 完全一致。16:58，Top‑2 版通过可见小试及 400 行官方格式检查。12 题 VT 均使用两份神经模型评分，合并零失败，保护条件通过。Kaggle 随后接受正式提交 58878001，首次读回为 PENDING。原版 V1 仍在等待云端运行槽位。[Top‑2 可见回执](vt_top2/output_audit.json) · [正式受理](vt_top2/submission.json) · [正式状态](vt_top2/score.json)

17:01 启动已接收版本的后台续跑。它每 45 秒读取两条分支状态，原版可见通过后使用该 V1 正式提交。已有请求回执只做查询与对账。正式受理和分数都写入各分支的回执目录，接受或终态变更时刷新提交索引。[实时回执](dispatch_status.json) · [续跑脚本](../../scripts/finish_vt_pair_20261125.py)

## 正式结果

11 月 25 日 23:53（北京时间）两笔均已 COMPLETE、无错误。原版 58879146 为 **0.509**，Top‑2 保护版 58878001 为 **0.511**，成为团队新冠军。复核两份冻结 Notebook，合并输出的唯一区别是 `pmin=1` 改为 `pmin=3`，其余差异仅在分支审计信息。该单项变更对应 Public 显示差 **+0.002**。相对 0.505 的 **+0.006** 包含整套配方差异，暂无独立泛化或 Private 结论。[原版正式成绩](vt_original/score.json) · [保护版正式成绩](vt_top2/score.json) · [冻结清单](../../submission/vt_public_pair_20261125/manifest.json)
