# 新网络面板：准备状态

2026-11-18，实验已获用户授权。选择顺序已冻结于 `runs/network_followup_20261117/panel/selection_plan.json`，SHA `864002c5acda0bbf25fc4f72984b350997dc90f57711b895a7e6bb84d01f2261`。

- 来源：原冻结NP250与cross-development200；旧48官方身份排除，锁定final250只使用其身份清单作排除，不抽谱、不评价。
- 剩余候选：226个NP、176个cross；目标固定100+100。seed20261117；NP按身份哈希，cross按源轮转及身份哈希排序。
- 只允许按“冻结来源是否有官方支持adduct的实测谱”跳过无谱项，不按网络连边、排序得分或标签表现选题。每分子cap12是开发预算，按adduct/CE桶优先后固定行哈希填充。
- 最终身份、谱行与160开发/40一次保留分组在任何网络图和模型评分前封存。图上的标签保留不代表独立网络cohort泛化。
- `queries.parquet`含source_row等控制元数据；`test.parquet`严格官方12列；truth单独存放，列为molecule_id,smiles,official_identity,panel,query_source。
- 使用已完成的277566条唯一raw-key/SMILES组成审计，针对新目标组成补官方身份规范化；随后流扫描全部train行构建C2家族与C1精确重复mask，不重新扫描全库结构catalog或重做produre。
- 公共模型已有训练曝光，定位是参考隔离机制诊断；准备mask本身不证明运行时E1/E2/AB都实际遵守隔离。

本页建立时只完成JSON候选顺序冻结和脚本AST检查，尚未物化200题谱、mask或图。正式完成以后以manifest、preparation_summary及图summary为准。

准备脚本：`scripts/prepare_network_panel_20261117.py --materialize`。root按资源统一执行，避免与E2建池内存峰值重叠。当前没有面板提取进程在运行。
