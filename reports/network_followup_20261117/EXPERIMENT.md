# 0.492网络后续：多查询图审计与A/B/C受控对照

- 状态：2026-11-18 北京时间 21:44，C1/C2 的 200 题 A/B/C 本地诊断均完成。C2 通过独立 GLACIER 续算复用已核验的 ICE 和候选阶段，后置网络相对前置网络的收益来自开发集一题升首。[最终读回与边界](RESUME_20261118.md) · [C1 本地诊断](panel_class1_evaluation/REPORT.md) · [C2 本地诊断](panel_class2_evaluation/REPORT.md) · [工作流回执](workflow_c2_resume/status.json)
- 父版：58455510/V1/Public .492，Notebook SHA `e8f5e733961da9d0030b0961712e67ff8953470f3ef52414431eb6432e79206a`；公开共最高58455482/.492，旧无网络58156482/.488均保留。
- 核心比较：A=head→AB；B=head→固定network(.35/.6)→AB；C=head→AB→同一network。固定实际模型、候选/参考来源和隔离条件，比较加入网络整体与执行顺序整体，不能把顺序效应拆成某一参数因果。
- 本轮无新训练/权重、无生成扩展、不重做produre1/2、不接触锁定final250评价。正式新高仍为.492。
- 面板：预先固定100 NP+100 cross开发身份的确定性选择规则，排除旧48及locked；目标200，实际可用数量以冻结manifest为准。推理输入仅官方字段，truth/mask/control分离；公共模型曝光边界保留。
- 图：只读观测谱，沿用原函数所有预处理/边规则，先报告图边、孤立节点、连通分量及adduct覆盖，再投入模型运行。无边两题与合成夹具仅用于工程验证。
- 工程先决条件：新revision真实FROZEN初始化到CSV，E2单worker、释放闲置分配器、完整returncode/stdout/stderr、失败即停；首轮/r2原现场不覆盖。完整共享前段通过后才扩大。
- 初始资源（WSL只读检查）：RAM7543MiB，可用6799MiB；swap2048MiB未使用；RTX4060 Laptop GPU8188MiB，总已用2850MiB（不据此猜测其它任务）；未见在跑的大型CASMI Python。单worker尚未证明解决建池峰值，实际运行继续观察。
- 输出：`runs/network_followup_20261117/`；报告与正负/失败证据保存在本目录，缓存与临时文件全部在D盘。
- 实际代码、数据、模型SHA、命令、资源上限及进展以各子任务configuration/manifest/verification/process记录为准。此初始记录没有运行成功或新指标声明。

## 执行记录

1. 已按项目要求重读PROJECT_INDEX、LESSONS、提升账本与批准计划。
2. 已核既有生产runner仍绑定旧48和旧目录；直接换成.492 BASE会把network cell当AB安装，不能这么复用。新监督器和运行入口另建，不修改冻结提交。
3. Windows项目venv缺少本轮数据/图依赖，使用已有WSL `.venv-linux`与已固定官方RDKit，不新增安装。WSL访问在sandbox被拒绝后已走正常升级授权。
4. 三条并行工作：面板冻结与无标签图；原算法旁路观察与输出一致性；完整生产恢复及持久化监督。模型大索引只允许一个进程，面板提取先完成以控制总内存。
5. Linux实际小型[进程监督检查](production_harness_check/verification.json)已通过：正常stdout/stderr、非零返回码7、TimeoutExpired与部分输出均保留。它没有运行模型或证明生产成功；Windows先前WinError5现场保留。
6. 北京时间01:12，已启动新 `canary_class2_r3`，原48全cohort参考屏蔽条件下的固定1题8谱，目的是恢复生产路径，不是网络效果面板。监督器PID420，配置SHA `61dd94ca6074d6e4b39718ddb5834c7bed72d9369c109bf6a218e202e650111a`；[实际启动](../../runs/network_followup_20261117/canary_class2_r3/supervisor_launch.json)、[当前监督结果](../../runs/network_followup_20261117/canary_class2_r3/supervisor_result.json)。低内存数据任务可流式准备，进入E2高峰时不并行高内存提取。当前已到outer14/inner32，不提前认定初始化或最终CSV成功。
7. r3在E2建池期间WSL失去响应，未取得完整CSV/rc，现场保留；两次连接超时后定向terminate Ubuntu恢复，没有倒填OOM。[中断说明](WSL_INTERRUPTION.md)。旧running仅最后快照。
8. 独立Windows CPU环境完成200题/1008谱、24495条C2参考屏蔽行/215 raw keys；[面板独审](panel/AUDIT.md)通过所有artifact SHA、身份排斥、160/40划分、官方输入列与mask覆盖。全图80边/44有邻居/156孤立，保留40题仅4个有邻居，不能宣称有充分独立泛化验证。参考mask实际生产生效仍待运行证据。
9. 原算法旁路observer在Windows与Linux小型工程夹具均通过，与未改原函数CSV字节相同：[Linux验证](observer_check/verification.json)、[Windows验证](observer_check_windows/verification.json)。未计算效益指标。
10. 新资源方案保全结构与原指纹函数，静态FP只读mmap、训练FP顺序分块落盘、最终原stable-sort分块gather，避免fork/res列表/stack/vstack及完整FP排序拷贝。[Windows](e2_pool_mmap_check/verification.json)和[Linux](e2_pool_mmap_check_linux/verification.json)三种真实源码小夹具（完整源、可选PC缺失、极端质量排序）逐数组一致；仅工程等价证据，尚非全量/模型通过。
11. 北京时间01:43:18已启动`canary_class2_r4`，使用新资源方案，监督器PID415；[实际启动](../../runs/network_followup_20261117/canary_class2_r4/supervisor_launch.json)。r3与旧资产不覆盖，仍以完整CSV/各stage审计为完成条件。本次只读内存实测Ubuntu容量仍7.5GiB，新增主机空闲不自动改变其上限。
12. 已启动[本地顺序工作流](workflow/status.json)，PID516：只等待r4完成并验证，再做真实ABC/贡献观察；通过后顺序运行冻结200题C1、C2共享前段和ABC评价。同一时刻仅一个大索引，任一步失败立即保留并停止，绝不自动重试；无新训练或Kaggle提交。它用本地文件更新状态，避免反复启动WSL查状态消耗交互。`canary_only`阶段不计算效益指标。
13. 北京时间01:47:44实际r4进度：全静态union891642结构，训练来源245591个待指纹结构已顺序处理73728个；E2 RSS4769928KiB、无swap，系统MemAvailable1824912KiB。磁盘映射路径已真实开始并持续产出进度，不再是仅接口检查；仍须等待全建池及完整CSV，不能将这一时点当成功或提分。
