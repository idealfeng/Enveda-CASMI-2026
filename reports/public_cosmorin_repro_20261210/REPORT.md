# Cosmorin Iter17 0.532 公开复现

作者的正式提交 59614013 为 Public MRR@25 **0.532**，比团队冻结 Ozertuu V237（59598298）高 0.001。官方团队接口确认实分。发布的 V1（脚本版本 380606354）是作者声明同代码的公开副本，评分原版源码接口返回 403。[官方成绩](source/official_score.json) · [V1 源码](source/source.ipynb)

## 复现配方与已验证证据

- 公开 V1 的前 39 个执行单元与冻结 V237 一致，包括原 C2 换首。Iter17 跳过查询级谱库置信度至少 0.80 的榜单，使用八个新增评分器和四路缓存碎裂分数，仅重排第 2–25 名。原代码校验首位、候选多重集与查询顺序。
- 固定 24 项数据、v80 V1 及竞赛输入。新权重包固定 V11，它是作者版本中首个包含本配方使用的 FragDiff-Bridge 的版本。23 项共享数据沿用 V237 数字版本，并核对发布时间。作者公开 SDK 只返回共享挂载名，未返回原评分环境的数字挂载清单。[挂载指纹](mounts/mount_pins.json) · [事实核对](mounts/public_mount_readback.json)
- 作者 V1 可见运行 12 道实际排序题全部受谱库保护。单独的四题 CUDA 自测消费八个新评分器与四路缓存分数，实际重排四题、两题前五名变化，首位零变化。[作者可见回执](source/visible_output_receipt.json)
- 团队 V1 保留原 T4、离线镜像和作者原生可见流程。封装只收集可见自测结果并校验 CSV、e160、八个模型、缓存分数和首位。本地用作者正式可见产物重放检查器，九项通过；同时确认除可见证据采集外的执行代码一致。[复现构建脚本](stage_repro.py) · [团队冻结清单](../../submission/public_cosmorin_repro_20261210/manifest.json)

## 上传与正式提交状态

已发起一次私有 V1 Notebook 上传请求，传输超时。首次尝试的代理错误发生在上传请求前。上传请求后的只读核对未在完整团队 Notebook 列表发现目标，指定版本查询返回 403。保留本地准备与请求证据，等待 Kaggle 确认结果与版本绑定。[上传请求](iter17_keep1/cloud.json) · [云端核对](iter17_keep1/launch_reconciliation.json)

未发起正式提交。作者权重包标为 CC0，并声明使用公开比赛训练数据。包内提供权重及推理融合脚本，复查作者公开 Notebook、数据集、讨论和链接后仍缺这八个新增权重的原训练代码。主办方在与此情形直接对应的答复中明确要求原训练代码，规则覆盖只用 `train.parquet` 的第三方发布权重。取得原训练入口或适用于这批权重的主办方许可后，才可推进正式参赛评估。[权重包 V11](https://www.kaggle.com/datasets/cosmorin/casmi26-neon-3neural-scorers/versions/11) · [主办方澄清](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/750612)

团队正式最佳继续以 59598298 的 0.531 为准。正式参赛次数未改变。
