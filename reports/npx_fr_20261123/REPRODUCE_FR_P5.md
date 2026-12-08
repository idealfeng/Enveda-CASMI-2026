# FR 与 P5 回放

P5 从正式 0.498 的 Notebook 提取原执行器，以同一 189 题 C2 推理输入重跑 Engine 1。私有挂载指向本轮 D 盘目录。原 Notebook、数据和模型只读。运行适配包括原 C2 屏蔽、既有共享谱缓存，以及校验本地已安装的 RDKit 2026.03.3。P5 的父候选排序、生成候选上限、排名与插入规则沿用原实现。

```powershell
wsl -d Ubuntu -u root -- unshare -m --propagation private bash /mnt/d/Paper/casmi/scripts/run_offline_p5_tail_20261123.sh p5_native_r2
python scripts/run_offline_p5_tail_20261123.py fingerprints --out reports/npx_fr_20261123/p5_native_r2
```

运行输出 `verification.json` 绑定 189 题的完整候选生成中间结果和 C2 屏蔽 SHA256，`data_and_model_fingerprints.json` 保存本地读取的数据和模型 SHA256。E1 模型目录的固定 `MANIFEST.json` 绑定 64 个文件。历史配置指纹、网络和外库评分参考的数据校验各由相应阶段的运行回执记录。

在包含 CPU PyTorch 与 Numba 的 Windows Python 中运行以下命令。`PYTHONPATH` 将同一 Python 3.12 的本地官方 RDKit 加入环境。`NUMBA_CACHE_DIR` 指向 D 盘。

```powershell
$env:PYTHONPATH = 'D:/Paper/casmi/.venv-network-win/Lib/site-packages'
$env:PYTHONHASHSEED = '0'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:NUMBA_CACHE_DIR = 'D:/Paper/casmi/.cache/numba-fr-offline-20261123'
$run = 'reports/npx_fr_20261123'
$test = 'runs/network_followup_20261117/panel_189_class2_r2/kaggle/input/enveda-CASMI26-molecule-id-mass-spectra/test.parquet'
python -u scripts/replay_offline_fr_after_p5_20261123.py `
  --pre-fr "$run/taey_head/pre_fr.csv" --pre-fr-receipt "$run/taey_head/receipt.json" `
  --spectra $test --input-scope taey_cached_inner_c2_0498_head_through_ab `
  --tape "$run/p5_native_r2/p5tail_e1.json" --out "$run/fr_replay_r2"
```

`baseline_fr_p5.csv` 保存原顺序。`fr_after_p5_fixed.csv` 沿用原顺序最终留下的候选，将 P5 新候选放在原插槽并恢复其余候选的上游次序，再用原 FR 评分。`fr_after_p5_native.csv` 执行原生交换顺序。三份名单是 APRIOR 前的输出。`per_query_p5.csv` 保存每题插入结构、名次、两条原生顺序的候选差异和新增结构获得 FR 评分的数量。`p5_new_candidate_movement.csv` 在存在实际插入时保存新增结构的 FR 原始分数与排名。`fr_receipt.json` 绑定代码、权重、预测和推理版本。所有 FR 预测只接收谱图和候选 CSV。
