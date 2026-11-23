# 189 题 C2 运行进度

2026-11-18 22:54（北京时间）启动冻结共享头推理。Windows 已准备 189 题、872 张谱、31,111 条参考排除记录。完整推理输入的构图投影重新生成后与冻结预览逐字节一致。全体 51 个连边查询的 19 个分量都保留。[面板清单](../../runs/network_followup_20261118/panel/manifest.json) · [图分量](../../runs/network_followup_20261118/panel/graph/components.csv) · [运行监督回执](../../runs/network_followup_20261117/panel_189_class2_r1/supervisor_result.json)

启动时可用的历史排序头属于另一批身份，因此对新面板生成新的共享头。分析的 499 个合法置换和原 C2 归档的 B/C 400 条网络输出先通过本地自检。[预先固定的实验方案](PROTOCOL.md) · [主日志](../../runs/network_followup_20261117/panel_189_class2_r1/full_run.log) · [候选和推理日志](../../runs/network_followup_20261117/panel_189_class2_r1/kaggle/working/submission_pipeline.log)

23:28 更新。E2 和 PubChem 均生成了 189 题列表。E2 隔离审计通过，排除的 31,111 条记录未进入直接或代表谱索引，候选池保留 1,137,233 个结构。E1 开始读取已有谱缓存。续算进程会在真实共享头完成后运行 AB 和评分。[E2 参考审计](../../runs/network_followup_20261117/panel_189_class2_r1/kaggle/working/validation_e2_reference_audit.json) · [续算状态](execution.json)

23:39，E1 处理全部 189 题，日志记录 0 个错误。ICE 启动，冻结输入 189 题、15,113 候选条目，其中 156 题含支持谱。23:57，ICE 已落盘 38 题、2,400 个有效候选分数。这是模型检查点进展，MRR@25、Top-1 和 Recall@25 将在真实候选排名产生后计算。[ICE 检查点](../../runs/network_followup_20261117/panel_189_class2_r1/kaggle/working/ice_work/ice_out.json)

11 月 19 日 00:25，ICE 正常退出，156 道支持谱查询覆盖完整，12,681 个有效分数，0 个预测失败。00:27，原进程与 GLACIER 并存时可用内存降到 10,620 KiB，交换剩余为 0，监督器以资源保护结束首轮。接续脚本已核验完整 ICE 和原 GLACIER 输入，并启动独立 GLACIER 进程处理相同 148 题。[ICE 完成回执](../../runs/network_followup_20261117/panel_189_class2_r1/kaggle/working/ice_work/ice_out.json.meta.json) · [停止回执](../../runs/network_followup_20261117/panel_189_class2_r1/supervisor_result.json) · [独立 GLACIER](../../runs/network_followup_20261117/panel_189_class2_gl_r1/receipt.json)

00:33，独立 GLACIER 正常完成 148 题和 12,137 个有效分数。共享头续算已启动。它逐项核对重建后的候选评分输入并复用 ICE 和 GLACIER，后续执行 N1、融合和最终排序。[续算检查点](../../runs/network_followup_20261117/panel_189_class2_r2/resume_checkpoint.json) · [续算监督回执](../../runs/network_followup_20261117/panel_189_class2_r2/supervisor_result.json)

01:11，189 题真实共享头完成。ICE/GLACIER 复用均通过原输入核对，N1 完成 11/11 题且无预测失败，两路神经模型完成 4,682 个初始最终候选条目的特征评分，随后融合并通过末端检查。AB 已启动。[共享头完成回执](../../runs/network_followup_20261117/panel_189_class2_r2/verification.json) · [AB 日志](../../runs/network_followup_20261117/panel_189_class2_r2/AB_once/cell32_AB.stdout.log)

01:16，AB 阶段通过。14 题达到生产命中阈值，其中 12 题实际改首，1 题守卫回滚。01:19，真实 A/B/C 和 499 次置换全部评分完成。后置网络的两题首位修复出现在不同分量。[最终报告](REPORT.md) · [完整评分回执](evaluation/result.json) · [AB 核验](../../runs/network_followup_20261117/panel_189_class2_r2/AB_once/verification.json)
