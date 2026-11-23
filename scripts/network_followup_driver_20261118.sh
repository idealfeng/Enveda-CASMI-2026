#!/usr/bin/env bash
# Bounded entry points for this approved experiment; all artifacts remain on D:.
set -euo pipefail
cd /mnt/d/Paper/casmi
source scripts/linux_env.sh
action="${1:-status}"
case "$action" in
  harness)
    runuser -u storm -- bash -lc 'cd /mnt/d/Paper/casmi && source scripts/linux_env.sh && .venv-linux/bin/python reports/network_followup_20261117/production_harness_check/check_harness.py'
    ;;
  start-canary)
    .venv-linux/bin/python scripts/mount_network_production_20261117.py --arm class2 --canary-old48 --timeout-seconds 14400 --sample-seconds 5
    ;;
  observer-check)
    runuser -u storm -- bash -lc 'cd /mnt/d/Paper/casmi && source scripts/linux_env.sh && .venv-linux/bin/python scripts/network_followup_audit_20261117.py --self-check --out reports/network_followup_20261117/observer_check'
    ;;
  panel-materialize)
    runuser -u storm -- bash -lc 'cd /mnt/d/Paper/casmi && source scripts/linux_env.sh && export PYTHONPATH=/mnt/d/Paper/casmi/.cache/rdkit-official-linux-2026033:/mnt/d/Paper/casmi && .venv-linux/bin/python -u scripts/prepare_network_panel_20261117.py --prepare'
    ;;
  evaluation-gates)
    runuser -u storm -- bash -lc 'cd /mnt/d/Paper/casmi && source scripts/linux_env.sh && .venv-linux/bin/python reports/network_followup_20261117/evaluation_gate_check/check_evaluation_gates.py --run-root runs/network_followup_20261117/canary_class2_r3 --graph-root runs/network_followup_20261117/panel/graph --out reports/network_followup_20261117/evaluation_gate_check/incomplete_run01'
    ;;
  prepare-canary-r4)
    runuser -u storm -- bash -lc 'cd /mnt/d/Paper/casmi && source scripts/linux_env.sh && .venv-linux/bin/python scripts/run_network_production_20261117.py --prepare --arm class2 --canary-old48 --pool-mmap --run-root runs/network_followup_20261117/canary_class2_r4'
    ;;
  start-canary-r4)
    .venv-linux/bin/python scripts/mount_network_production_20261117.py --run-root runs/network_followup_20261117/canary_class2_r4 --timeout-seconds 14400 --sample-seconds 5
    ;;
  pool-check)
    runuser -u storm -- bash -lc 'cd /mnt/d/Paper/casmi && source scripts/linux_env.sh && .venv-linux/bin/python scripts/network_e2_pool_mmap_20261118.py --self-check --out reports/network_followup_20261117/e2_pool_mmap_check_linux'
    ;;
  start-workflow)
    .venv-linux/bin/python scripts/network_followup_workflow_20261118.py
    ;;
  resume-workflow)
    .venv-linux/bin/python scripts/network_followup_workflow_20261118.py --resume
    ;;
  recover-ice-workflow)
    .venv-linux/bin/python scripts/network_followup_workflow_20261118.py --recover-ice
    ;;
  resume-c2-workflow)
    .venv-linux/bin/python scripts/network_followup_workflow_20261118.py --resume-c2
    ;;
  status)
    free -m
    printf '\nWSL limits and active task processes\n'
    cat /proc/sys/vm/overcommit_memory
    ps -eo pid,comm,rss,args --sort=-rss | head -n 10
    .venv-linux/bin/python - <<'PY'
from pathlib import Path
import json
root = Path('/mnt/d/Paper/casmi/runs/network_followup_20261117')
for folder in sorted(root.glob('*')):
    if not folder.is_dir():
        continue
    row = {'run': folder.name}
    for filename in ('supervisor_result.json', 'progress.json', 'failure.json', 'verification.json', 'interruption_readback.json'):
        path = folder / filename
        if path.is_file():
            data = json.loads(path.read_text(encoding='utf-8'))
            row[filename] = {k: data[k] for k in ('status', 'returncode', 'last_complete_outer_cell', 'seconds', 'exception', 'message') if k in data}
    print(json.dumps(row, ensure_ascii=False))
PY
    ;;
  *)
    printf 'Unsupported experiment action: %s\n' "$action" >&2
    exit 2
    ;;
esac
