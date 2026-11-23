# 本轮执行入口与证据

在 Windows 项目根目录准备新面板。准备器先确定候选范围和整分量选择，再生成评价标签和 C1/C2 掩码。面板和评估使用官方 RDKit 2026.03.3。已有固定网络与盲评函数全部保持原指纹。

```powershell
.venv-network-win/Scripts/python.exe -X utf8 scripts/prepare_gate_validation_panel_20261121.py
.venv-network-win/Scripts/python.exe -X utf8 scripts/audit_gate_validation_graph_overlap_20261121.py
```

在本地 WSL 调用已经部署的生产推理环境。监督器先跑一次新面板 C2 共享排序头。若内存保护在 ICE 后触发，复用本面板通过输出与过程校验的 ICE，单进程执行相同 GLACIER 输入，再恢复原排序头。

```bash
cd /mnt/d/Paper/casmi
source scripts/linux_env.sh
.venv-linux/bin/python scripts/advance_network_gate_validation_20261121.py
```

Windows 尾部监督器接收共享头成功回执，执行两种 AB 条件、冻结网络、B/C/D 路由、配对得分和报告。可用新输出目录另行复核，保留现有面板、运行和预测。执行过程中本地候选分数和对照 CSV 都放在 D 盘。

```powershell
.venv-network-win/Scripts/python.exe -X utf8 scripts/render_network_gate_validation_20261121.py --await-head
```

这次冷运行在内层 82 题候选导出后，封装器打印返回值遇到元组键序列化异常。保留原退出回执。在新目录从原内层 CSV、逐名次候选和参考隔离证据恢复，执行外层神经排序、MASS 和末端守卫。已完成的内层模型无需重跑。[首次退出回执](execution.json) · [外层恢复回执](execution_after_inner_exit_r2.json)

```bash
# WSL root 会话，项目路径在 D 盘挂载
cd /mnt/d/Paper/casmi
.venv-linux/bin/python scripts/recover_gate_validation_outer_20261121.py --attempt 2
```

```powershell
$report = 'reports/network_gate_validation_20261121'
.venv-network-win/Scripts/python.exe -X utf8 scripts/render_network_gate_validation_20261121.py --await-head --execution "$report/execution_after_inner_exit_r2.json" --tail-receipt "$report/tail_execution_after_inner_exit_r2.json" --evaluation-log "$report/evaluate_after_inner_exit_r2.log"
```

已有共享头回执时，可以在新目录重新执行评价。两种条件仍分别运行真实 AB。比较预测 CSV、逐题名次和 JSON 中的数值。配置里的绝对路径及不同目录下的封存清单会改变文件级 SHA256。

```powershell
$report = 'reports/network_gate_validation_20261121'
$run = (Get-Content "$report/execution_after_inner_exit_r2.json" -Raw | ConvertFrom-Json).current_run
.venv-network-win/Scripts/python.exe -X utf8 scripts/evaluate_network_gate_validation_20261121.py --run-root $run --panel-manifest runs/network_gate_validation_20261121/panel/manifest.json --out "$report/evaluation_recheck"
```

主评价完成后，AB 来源审计先检查放开同身份参考的条件中是否存在达标正确命中。零命中时只写审计回执。有命中时重放同一个匹配器并逐字段核对，输出胜者在固定参考库内的来源。随后可用下列报告命令更新结论和来源证据。

```powershell
.venv-network-win/Scripts/python.exe -X utf8 scripts/audit_gate_validation_ab_provenance_20261121.py --run-root $run
.venv-network-win/Scripts/python.exe -X utf8 scripts/render_network_gate_validation_20261121.py --run-root $run
```

- 冻结面板清单 SHA256 为 `8c7666e65ac14fdac284f14f6c980b9ea4ac6fa5b345e783628f3ef4916e1e8a`，面板推理谱文件 SHA256 为 `1a37b309d54dba65fec6eebebe4f02337ec3758e030f8465d3aaa9eadb9903f6`。[面板与产物](../../runs/network_gate_validation_20261121/panel/manifest.json)
- 新旧图隔离侧车 SHA256 为 `6070add62d4c84ec2e603f1bf3d70ca4731c8bf77c14d65004255b8ae6a9d31d`。按联合图提前冻结敏感性组。[隔离侧车](component_independence.json)
- 两种 AB 固定模型／外库比较保持原候选、网络及 AB 守卫。SHA 以运行回执、冻结门控与封存预测为准。[共享头执行](execution.json) · [尾部运行](tail_execution.json) · [门控冻结清单](frozen_gate.json)
