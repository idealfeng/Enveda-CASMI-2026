# 复现说明

在 Windows 项目根目录，用含 PyArrow、Pandas、NumPy 的 Python。RDKit 使用已固定的 2026.03.3。

```powershell
$env:PYTHONPATH = (Resolve-Path .venv-network-win/Lib/site-packages).Path
$env:PYTHONDONTWRITEBYTECODE = '1'
$fg = 'reports/formula_group_reranking_20261125'
python -B -X utf8 "$fg/audit.py"
python -B -X utf8 "$fg/reproduce.py" build --output "$fg/v7_formula_group_off.ipynb"
python -B -X utf8 "$fg/selftest.py"
python -B -X utf8 scripts/prepare_formula_group_holdout_20261125.py --seal-existing
```

首次创建工作副本执行 `build`。该命令使用独占创建保护既有源码。现有副本可直接重跑 `selftest.py`。局部夹具仅验证排序契约与回滚。运行扩展时将 `CASMI_FORMULA_GROUP_MODE` 设为 `off`、`main_rank` 或 `protected_main_rank`，默认 `off`。启用要求原 V7 生产路径已运行至最终名单并完成内层证据导出。

正式对照所需回执的 `scope` 为 `frozen_v7_505_full_nonlocked`。字段包含 `kaggle_submission`、`parent_notebook_sha256`、`predictions_sha256`、`inner_evidence_sha256`、`cohort_sha256`，以及映射 D 盘相对路径到实际 SHA256 的 `source_model_data_sha256`。出处需确认完整流程，与本地训练和锁定验证隔离。回执要求 `complete_pipeline=true`，`used_locked_validation=false`、`used_truth_in_inference=false`、`used_new_fit=false`。仅对真实可溯源的 A 运行以下命令。

```powershell
python -B -X utf8 "$fg/reproduce.py" evaluate `
  --answer <frozen-V7-final.csv> --evidence <matching-frozen_candidate_evidence.parquet> `
  --cohort "$fg/holdout/cohort.json" --truth "$fg/holdout/truth.csv" `
  --parent-receipt <v7-execution-receipt.json> --output "$fg/formal"
```

真值文件在三臂封存后才打开。输出包含 A、B、C 原始名单、封存、逐题 CSV 与分层指标。
