# 复现记录

本轮从旧非锁定面板余下身份的冻结谱行开始。Windows 使用仓库内 `.venv-network-win` 和官方 RDKit 2026.03.3。上游推理走已有 Ubuntu WSL `.venv-linux`，由单独的本地进程监督器管理，产物、临时文件和缓存都留在 D 盘。生产配方及模型版本见父版的 [资产版本](../../submission/optimization_20261109/mass_guarded_extlib/kernel-metadata.json)、[外库与源码指纹](../../submission/optimization_20261109/mass_guarded_extlib/recipe.json) 和 [当前冠军网络配方](../../submission/public_network_20261117/champion_network/recipe.json)。

## 本轮实际启动命令

在 Windows 项目根目录准备面板。

```powershell
.venv-network-win/Scripts/python.exe scripts/prepare_independent_network_panel_20261118.py
```

以上一步的 manifest 准备 WSL 推理视图。此命令以现有 WSL 用户 `storm` 执行，每批 ICE 最多 12，候选指纹使用原内核分块 mmap，只有资源执行方式与批次改变。

```bash
cd /mnt/d/Paper/casmi
source scripts/linux_env.sh
.venv-linux/bin/python scripts/run_network_production_20261117.py \
  --prepare --arm class2 --pool-mmap --shared-head-stop --ice-batch-limit 12 \
  --panel-manifest runs/network_followup_20261118/panel/manifest.json \
  --run-root runs/network_followup_20261117/panel_189_class2_r1
```

使用本地 root 监督器绑定此次 D 盘映射。它只监督本轮的推理进程，在内存和交换空间连续不足或者超时的情况下停止所属进程。第二条命令等真实共享头完成，继而做一次原 AB、三臂及置换评分。如首次触发内存保护且 ICE 已完整，续算先校验本轮 ICE 回执，再单独运行同一 GLACIER 任务，最终续到共享头。

```bash
source scripts/linux_env.sh
.venv-linux/bin/python scripts/mount_network_production_20261117.py \
  --run-root runs/network_followup_20261117/panel_189_class2_r1 \
  --timeout-seconds 14400 --sample-seconds 5
.venv-linux/bin/python scripts/advance_independent_network_20261118.py
```

运行目录采用新建模式。需要再次运行时使用新目录，保留原运行、面板、回执和评分。具体阶段的实参和退出状态来自 [执行状态](execution.json) 及相应阶段日志。脚本冻结并校验父 Notebook、训练数据清单、候选池输入、共享头、AB 回执、数据投影、源码和预测输出。

## 输入和复核

- 面板清单 SHA256 为 `216757fb4812afc735e5ff96472b4a14bf921c844d88d67a97fbcd66bea5223f`，完整 12 列参考隔离查询 Parquet SHA256 为 `c2e9b74a60797d4f433f19e13564243b03b05f3d9cd65003029dc009d0d4810a`。WSL 启动器写出的运行版 Parquet 字节受序列化元数据影响，图字段逐列逐谱与冻结输入按数值精确复核。[面板清单](../../runs/network_followup_20261118/panel/manifest.json)
- 构图投影 SHA256 为 `6e0dda86d44dc06d6e57217182529dd2d095d180d6151ff12b2c6c7d290cd81c`，冻结 Rogers 源码 SHA256 为 `33153de76fccebe4ed2325bea7649573219e4cfb964483cd5c335ac7dc7e93b8`。AB 原函数 SHA256 为 `9ceaa95ddda0fb304758c9acd7dd1f256c528fcb4a8304c0152f8b6d8e3e3e76`。[图分量](../../runs/network_followup_20261118/panel/graph/components.csv)
- 冷启动的源码快照、参数和隔离证明绑定到实际运行。监督器的进程及内存日志保留在 D 盘。真实排序、499 个 donor 映射、候选编码、置换预测和分量 bootstrap 使用固定种子 `20261118`。置换预测以紧凑的排序索引保存，结合候选索引文件可还原逐题候选列表。[统计方案](PROTOCOL.md) · [冷启动配置](../../runs/network_followup_20261117/panel_189_class2_r1/configuration.json)
