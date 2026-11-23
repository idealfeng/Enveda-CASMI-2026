# CASMI 2026 Apex Sovereign 公开方案复现

团队的 Apex 私有 V1 **58676384** 已正式 COMPLETE，Public MRR@25 **0.495**，与 Taey 对照同分。上游采用 jtheyogi 的 Sovereign V1 和原 NVIDIA T4 镜像。k3rn3l 的 V606 V2 与其 Notebook 字节完全一致，Kaggle 镜像指纹不同。Apex 上游标题标称 0.498。[执行读回](EXPERIMENT.md) · [正式分数](apex0498_gnps_filter/score.json) · [冻结清单](../../submission/apex_repro_20261121/manifest.json) · [本地预检](local_preflight.json) · [上游源码核验](../public_repro_20261121/SOURCES.md)

对照为已完成正式评分的 Taey V2 团队复现，编号 58652294，Public MRR@25 为 0.495。上游两版的 19 个可执行单元仅在第 22 号单元不同。Apex 增加 LOTUS 自然产物标志，以及基于谱库标志和自然产物分差的两条首位提升规则。本次还挂载 LOTUS v2，原有空位质量回填因此具备可用输入。这几项共同构成与 0.495 工作副本的差异。[Taey 正式回执](../public_repro_20261121/taey0495_gnps_filter/score.json) · [Apex 原合并单元](../public_repro_20261121/sources/jtheyogi__enveda-casmi26-apex-0498-sovereign/cells/22.py)

保留上游所有 19 个原执行单元。仅在原 AB 单元中加入与团队 Taey 工作副本完全相同的 GNPS 来源过滤，排除 117 条带 NIST 匹配注释的谱。另加入署名与只读观察。LOTUS v2 使用原始 149,983 行、6,992,756 字节 Parquet，SHA256 为 `7684b51f72a2d4c073a8d2435fff14cce0a0e7364ac7904101b8f93990f0ac2f`。官方 RDKit 2026.03.3、两个神经模型、FR 和外库的版本与指纹写入配方。Notebook 保留原署名，并补充 LOTUS CC BY 4.0 来源署名和独立候选文件的 CC0 说明。[固定依赖与指纹](../../submission/apex_repro_20261121/apex0498_gnps_filter/recipe.json) · [LOTUS 原下载回执](../../assets/kaggle/qwertykeypadapple/casmi26-lotus-candidates/v2/candidates_lotus.parquet.receipt.json)

## 本地实测

从已经冻结的 82 道非锁定查询中复用合并前的三份排序和候选证据，在 Windows 运行原 Apex 合并单元和两侧的新观察器。82 题全部完成合并，两次实际 LOTUS 读取均为 149,983 行，质量索引覆盖 72 题。观察到 2 次谱库标志升首、0 次自然产物分差升首和 0 次 LOTUS 空位补入。该组件试验未读取真值。另以小样验证可见快速路径保留跳过状态，隐藏分支静默恢复 CUSTOM 时审计失败。[本地合并结果与输入指纹](local_merge_probe.json)

## 运行核验口径

可见快速运行只核对提交格式、固定输入、AB 和后续轻量检查。回执明确标记 Apex 合并尚未执行。真实评分分支要求 Apex 合并为 `applied`，合并输出匹配当时 CSV 指纹，两次原 LOTUS 读取完整发生，并保留三个实际计数。守卫拒绝静默回退。正式结果以单独的 Kaggle 评分回执为准。[冻结 Notebook](../../submission/apex_repro_20261121/apex0498_gnps_filter/notebook.ipynb)
