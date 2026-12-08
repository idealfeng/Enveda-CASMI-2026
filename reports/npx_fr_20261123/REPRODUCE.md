# 离线复现

以下命令从 D 盘仓库根目录执行。重新执行原生 P5 时使用新的运行目录名。

```powershell
python -X utf8 scripts/audit_npx_fr_cohort_20261123.py --out reports/npx_fr_20261123/cohort_recheck

$casmiSparsePackages = python -c "from pathlib import Path; import scipy; print(Path(scipy.__file__).resolve().parents[1])"
.venv-network-win/Scripts/python.exe -u -X utf8 scripts/replay_taey_heads_20261123.py --scipy-parent "$casmiSparsePackages"

wsl.exe -d Ubuntu -u root -- unshare -m --propagation private bash /mnt/d/Paper/casmi/scripts/run_offline_p5_tail_20261123.sh p5_native_recheck
python -X utf8 scripts/run_offline_p5_tail_20261123.py fingerprints --out reports/npx_fr_20261123/p5_native_recheck

python -X utf8 scripts/replay_taey_aprior_20261123.py train
python -X utf8 scripts/npx_rank25_validation_20261123.py --out reports/npx_fr_20261123/npx_v7_gate_deny_recheck train --exclude-public-gate-keys
```

相同代码和模型可使用 `p5_native/verification.json` 验证过的真实 P5 预测带。FR 使用 RDKit 2026.03.3 和 Torch 2.9.1 CPU，Numba 缓存放 D 盘。也可用 `--early-cache` 复用同输入、同权重的早期 FR 检查点。

```powershell
$casmiRound = 'reports/npx_fr_20261123'
$casmiTest = 'runs/network_followup_20261117/panel_189_class2_r2/kaggle/input/enveda-CASMI26-molecule-id-mass-spectra/test.parquet'
$env:PYTHONPATH = (Resolve-Path .venv-network-win/Lib/site-packages).Path
$env:PYTHONHASHSEED = '0'
$env:NUMBA_CACHE_DIR = 'D:/Paper/casmi/runs/npx_fr_20261123/fr_numba'
python -u -X utf8 scripts/replay_offline_fr_after_p5_20261123.py --pre-fr "$casmiRound/taey_head/pre_fr.csv" --pre-fr-receipt "$casmiRound/taey_head/receipt.json" --spectra "$casmiTest" --input-scope taey_cached_inner_c2_0498_head_through_ab --tape "$casmiRound/p5_native/p5tail_e1.json" --out "$casmiRound/fr_replay_recheck"
```

统一应用 APRIOR 后，在 FR-only 上锁定最终的基线 Top-2。V7 NPX 对两个输入顺序使用同一权重。前四臂的每题候选多重集和 Top-1 必须完全相同。

```powershell
$casmiFr = "$casmiRound/fr_replay"
$casmiArms = "$casmiRound/factorial"
$casmiNpx = "$casmiRound/npx_v7_gate_deny"
python -X utf8 scripts/replay_taey_aprior_20261123.py apply --test "$casmiTest" --input base "$casmiFr/baseline_fr_p5.csv" --input fr_pure "$casmiFr/fr_after_p5_fixed.csv" --input native "$casmiFr/fr_after_p5_native.csv" --input no_p5 "$casmiFr/early_fr_before_p5.csv" --output "$casmiArms"
python -X utf8 scripts/score_npx_fr_ablation_20261123.py protect-top2 --baseline "$casmiArms/base.csv" --fr "$casmiArms/fr_pure.csv" --output "$casmiArms/fr.csv"
python -X utf8 scripts/npx_rank25_validation_20261123.py --out "$casmiNpx" apply --input "$casmiArms/base.csv" --tag taey_c2_npx
python -X utf8 scripts/npx_rank25_validation_20261123.py --out "$casmiNpx" apply --input "$casmiArms/fr.csv" --tag taey_c2_combo
python -X utf8 scripts/score_npx_fr_ablation_20261123.py evaluate --input base "$casmiArms/base.csv" --input fr "$casmiArms/fr.csv" --input npx "$casmiNpx/taey_c2_npx.csv" --input combo "$casmiNpx/taey_c2_combo.csv" --input fr_pure "$casmiArms/fr_pure.csv" --input native "$casmiArms/native.csv" --input no_p5 "$casmiArms/no_p5.csv" --p5-metadata "$casmiFr/per_query_p5.csv" --output "$casmiRound/factorial_v7_gate_deny" --scope taey_0498_derived_c2_clean_aprior_v7_gate_deny
```

模型、数据和源码的指纹见 `taey_head/receipt.json`、`p5_native/data_and_model_fingerprints.json`、`fr_replay/fr_receipt.json`、`aprior/fit_receipt.json`、`npx_v7_gate_deny/training_receipt.json` 和 `factorial_v7_gate_deny/predictions_seal.json`。
