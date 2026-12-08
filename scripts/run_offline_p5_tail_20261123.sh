#!/usr/bin/env bash
# Isolated WSL process entry point. Invoke as root within a private mount namespace.
set -euo pipefail

workspace=/mnt/d/Paper/casmi
experiment=$workspace/reports/npx_fr_20261123
if [[ $# != 1 || ! $1 =~ ^p5_native(_[a-z0-9]+)?$ ]]; then
  echo 'Provide a fresh p5_native run name.' >&2
  exit 2
fi
if [[ $(id -u) != 0 || $(readlink /proc/self/ns/mnt) == $(readlink /proc/1/ns/mnt) ]]; then
  echo 'A private WSL mount namespace is required.' >&2
  exit 2
fi
run=$experiment/$1
python=$workspace/.venv-linux/bin/python
launcher=$workspace/scripts/run_offline_p5_tail_20261123.py
export PYTHONPATH=$workspace/.cache/rdkit-official-linux-2026033:$workspace:$workspace/scripts
export PYTHONDONTWRITEBYTECODE=1
runuser -u storm -- "$python" "$launcher" prepare --out "$run"
mount --bind "$run/kaggle" /kaggle

runuser -u storm -- bash -c '
  set -eo pipefail
  source /mnt/d/Paper/casmi/scripts/linux_env.sh
  timeout --signal=TERM --kill-after=20s 4500s "$1" -u "$2" run --out "$3" 2>&1 | tee "$3/p5tail_runner.log"
' bash "$python" "$launcher" "$run"
