# 11 月 23 日公开 0.505 V7 复现

11 月 25 日 16:17（北京时间）官方读回 **58783014＝0.505，COMPLETE，无错误**。相对团队原最佳 0.498 显示提升 0.007，归于整套 V7 复现。各组件的独立贡献和 Private 收益待验证。[终态回执](goodpjw505_v7_gnps_filter/score.json)

Kaggle 公开队伍提交接口确认原作者 goodpjw2008 的 **58749432＝0.505**。公开 V7 的 SHA256 为 `a7e9b7f609ed56a24e67d90eea23ed522e5fe9ec21da9de4fb04f73e1d45eddb`，作者说明其私有计分版使用相同执行单元。Kaggle 公开接口可独立确认提交编号、分数和 V7 源码。私有提交源码的等价关系来自作者说明。团队作对照的是 APRIOR 单项 **58715019＝0.498**。[官方公开回执](sources/official_binding.json) · [原始 Notebook](https://www.kaggle.com/code/goodpjw2008/enveda-casmi-stack-npx-e180x-1-1-lb-0-505) · [团队 .498](../aprior_repro_20261122/taey0495_aprior/score.json)

V7 将 FR 放在 P5 后面，对 P5 新插入的候选也做碎片排序。随后依次执行 APRIOR、UNIQ、NPX 和 E180X 1.1。AB 还增加质量和身份校验，并允许较弱匹配进第 2 位。NPX 重新训练天然产物分类器，E180X 按训练库和天然产物数据库的结构来源下调部分候选。原 11 个公开数据集和 V80 附件均在团队已有配方中。复现保留原单元、配置与顺序，沿用团队过滤 117 条带 NIST 匹配注释 GNPS 记录的口径，并追加一项运行核验。

公开 NPX 保留原有内部准入，读取官方 `train.parquet` 中的已知 `enveda-np-examples` 条目计算天然产物概率。该组已知结构用于原算法门控，也参与天然产物表成员保护。本轮单因素研究不使用该组成绩证明独立泛化。项目本地锁定的验证文件没有挂载给复现版。[冻结清单](../../submission/public_high_repro_20261123/manifest.json) · [工作副本配方](../../submission/public_high_repro_20261123/goodpjw505_v7_gnps_filter/recipe.json)

北京时间 22:31，首次推送响应带取消提示。随后以官方接口按原目标只读核验，同一私有 V1 实际已经启动，源码、附件、私有和离线设置全部匹配。22:32 状态为 RUNNING。只保留这一次上传，并在可见核验完成后提交正式代码。[请求与对账](goodpjw505_v7_gnps_filter/cloud.json) · [绑定回执](goodpjw505_v7_gnps_filter/binding.json)

改进优先检查 FR 放到 P5 后能否提升新生成候选。原 E180X 1.1 已在旧 189 题缓存完成独立组件诊断，21 道首位变化产生 1 次修复、20 次误伤，全部误伤来自 Enveda-180 或 Pluskal 查询。该结果量化了来源先验失效的代价，目标分布仍需独立实测。[下一项验证与适用边界](NEXT.md)

北京时间 22:39 可见运行 COMPLETE，400 行输出、模型与参考文件指纹、原版 APRIOR／UNIQ／NPX／E180X 可见小测均通过。可见状态只覆盖占位数据和各阶段的小测。22:40:32 Kaggle 正式受理 **58783014**，首次读回为 **PENDING**，Public 分数仍为空。已启动只读查分，并保留首轮与最新状态。[可见检查](goodpjw505_v7_gnps_filter/output_audit.json) · [正式受理](goodpjw505_v7_gnps_filter/submission.json) · [最新正式读回](goodpjw505_v7_gnps_filter/score.json) · [监视状态](latest_status.json)
