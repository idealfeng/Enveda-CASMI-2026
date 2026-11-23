# 本轮WSL连接失去响应：保留现场，不认定完整运行

实际运行：`runs/network_followup_20261117/canary_class2_r3`，北京时间2026-11-18 01:12开始，进入outer14/inner32的E2 build_pool，原算法保留、workers=1。进程监督器与子树身份已持续保存。

最后持久化资源采样为UTC `2026-11-17T17:20:27.463357+00:00`（北京时间01:20:27）：RAM总7724876KiB、MemAvailable132020KiB，swap总2097152KiB、剩余960368KiB。随后采样停止；没有完成的production verification、最终CSV或监督器退出码，旧supervisor_result中的running是最后快照，不能据此认定当前任务仍正常运行。

此后两次启动只读/小型WSL调用均返回 `Wsl/Service/HCS_E_CONNECTION_TIMEOUT`；原先Linux进程harness通过的事实不受影响，但新的网络observer Linux self-check没有实际启动，不能称通过。Windows侧vmmemWSL仍可见，仅这个进程存在不能证明客体健康。

已尝试只读列WSL/Hyper-V-Compute事件目录：Lxss日志不存在，Hyper-V-Compute日志当前执行账户仍无权限（正常升级执行后也如此）。没有取得新的内核OOM或实际returncode证据，**不能将本次失去响应直接命名为OOM**。可确认的是它发生在建池内存压力期间。

处置：暂停扩大完整生产，不修改/覆盖本轮与旧r2现场，不凭fast_static或合法占位CSV替代。本轮没有运行任何新正式Kaggle提交。继续开展独立Windows CPU面板准备和图观测；该路径不替代Linux完整模型推理。

Windows独立环境位于D盘`.venv-network-win`，下载轮子和安装缓存也在D盘。NumPy2.2.6、pandas2.2.3、Arrow19.0.1、RDKit2026.03.3与Linux固定版本一致；新增环境用于无模型数据/图，原`.venv-linux`与冻结资产未修改。网络observer小夹具已在Windows实际通过，与原函数输出CSV逐字节一致，证据见[验证](observer_check_windows/verification.json)；这不是模型或效益验证。

恢复更新：已通过正常升级审批执行 `wsl --terminate Ubuntu`，返回码0；未执行全局shutdown或终止docker-desktop。随后Ubuntu只读状态成功，可用RAM6802MiB、swap2048MiB全部空闲。本轮旧canary按中断保留，不重跑同目录；supervisor原running快照不覆盖，也没有倒填子进程rc。下一次必须另建revision，并先验证减少分配峰值的等价资源方案，不能原样重跑证明单worker可用。
