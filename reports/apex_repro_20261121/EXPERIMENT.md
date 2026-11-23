# 11 月 21 日 Apex 公开配方复现

本轮将 Apex Sovereign 的公开代码与团队已正式获得 0.495 的 Taey V2 配方做同口径复现。Taey 对照提交为 58652294。Apex 两个公开版本的源码 SHA256 都是 `01760bd86908fa5a6f0a784405a4b6bff7a0b8f41b7199c36fd828fca234b738`。源码相对 Taey V2 的唯一可执行差异在合并排序单元，增加了 LOTUS 标记和两类升首。公开版本标题 0.498 的原成绩尚无源版本绑定。[Taey 正式读回](../public_repro_20261121/taey0495_gnps_filter/score.json) · [Apex 原版与预检](../public_repro_20261121/SOURCES.md) · [Apex Sovereign](https://www.kaggle.com/code/jtheyogi/enveda-casmi26-apex-0498-sovereign)

工作副本使用同一套双神经、D-L1、AB、FR、P5 和 GNPS 117 条排除口径，额外挂载 LOTUS V2。这个挂载与 Apex 排名单元共同构成相对团队 Taey 的变更。LOTUS V2 有 149,983 个结构键，固定 Parquet 的 SHA256 为 `7684b51f72a2d4c073a8d2435fff14cce0a0e7364ac7904101b8f93990f0ac2f`。复现沿用公开发布的权重，原 LOTUS 导出按 CC BY 4.0 署名。适配、软件环境与版本以冻结清单为准。[LOTUS V2 文件指纹](../../assets/kaggle/qwertykeypadapple/casmi26-lotus-candidates/v2/DOWNLOAD_MANIFEST.json) · [上游导出及许可](https://zenodo.org/records/19360665)

原公开版本可见运行的 `merge_report.json` 为 `skipped_fast_commit`。正式工作副本分开核对可见运行、正式代码提交和榜分读回，隐藏重跑要求 Apex 合并实际完成且读到固定 LOTUS 数据。可见占位数据用于校验路径与格式。分数只在正式回执 COMPLETE 后登记。

## 执行读回

本地已从冻结的 82 道非锁定题复用原有合并输入，运行原 Apex 合并单元。82 行完成，LOTUS 全表和结构键投影均读入 149,983 行，发生两次谱库标志升首。这个组件试验不计算得分。隐藏守卫小样确认，退回 CUSTOM 时审计会失败。[本地合并与指纹](local_merge_probe.json) · [本地预检](local_preflight.json) · [复现细节](REPORT.md)

北京时间 23:40，Kaggle 接收私有 V1 的可见运行。服务端按标题生成实际地址 `stormseye/casmi26-apex-sovereign-gnps-filter-1121`。23:41 已通过只读校验，将同一 V1 绑定到其实际地址，源码内容、附件列表、私有和离线设置均匹配，状态 RUNNING。[受理与地址绑定](apex0498_gnps_filter/cloud.json) · [可见状态](apex0498_gnps_filter/binding.json)

北京时间 23:47，可见 V1 正常完成，400 行占位输出及模型、库、LOTUS 指纹通过核验。23:47:56，Kaggle 正式受理代码提交 **58676384**。23:48 首次官方读回为 **PENDING**，Public 分数留空。只读监视器继续保存正式状态。[可见审计](apex0498_gnps_filter/output_audit.json) · [正式提交](apex0498_gnps_filter/submission.json) · [最新分数](apex0498_gnps_filter/score.json) · [实时读回](latest_status.json)

11 月 22 日北京时间 15:57，官方提交接口确认 **58676384 COMPLETE，Public MRR@25 0.495，无错误**。本组 Apex 原合并规则与 LOTUS V2 的组合在榜面上与同参考条件的 Taey 58652294 打平。隐藏逐题结果仍待独立证据。团队下一轮以 Taey 作为两项单因素实验的共同对照。[Apex 正式回执](apex0498_gnps_filter/score.json) · [两项独立模块](../independent_modules_20261122/EXPERIMENT.md)

## 下一轮研究

公开追踪找到已从官方团队提交接口确认的 APRIOR **0.498**。该成绩对应 goodpjw2008 的 58655983。其作者归因表显示，固定首位、只重排第 2–25 名的加合物先验改善该基座。把这种先验放开到首位则明显降分。下一轮先做固定 Taey 候选的尾部配对。与此同时，MassBank 2026.11 的新实测谱可用于建立来源独立的验证组，再检验 P5 生成的同式、不同修饰位点候选能否被多张实测谱区分。[公开高分追踪](PUBLIC_TRACKING.md) · [优先级与验证设计](NEXT_RESEARCH.md)
