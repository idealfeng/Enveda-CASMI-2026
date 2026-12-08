"""Run the frozen GLACIER model on paired AS355 and H1N1 inputs in one CPU process."""

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from replay import HERE, PACKAGE, read, sha, write


def main(out, deps):
    gl = PACKAGE / 'casmi26-glacier'
    runner = gl / 'gl_runner.py'
    checkpoint = gl / 'ckpt/glacier.pt'
    pins = {runner: '5c4f74313ac54263d05d987c39d012d81ec57c5f35e1095ecd49a5bcb6440fca',
            checkpoint: '9192e4c2eeafe83317d5a2c2641e1fc4d68934488757a4faafeb66f2ab397a12'}
    if any(sha(path) != pin for path, pin in pins.items()):
        raise ValueError('GLACIER executable or checkpoint pin changed')
    preflight = read(out / 'preflight.json')
    arms = {name: read(out / f'{name}_input.json') for name in ('h1n1', 'as355')}
    mids = preflight['canary_ids']
    if not mids or any([i['mid'] for i in arm] != mids for arm in arms.values()):
        raise ValueError('GLACIER inputs differ from the sealed subset')
    if any(a['cands'] != b['cands'] for a, b in zip(*arms.values())):
        raise ValueError('Candidate sets differ between the two model arms')
    paired_input = out / 'paired_model_input.json'
    write(paired_input, [dict(row, mid=f'{name}:{row["mid"]}') for name, rows in arms.items() for row in rows])
    scores = out / 'paired_model_scores.json'
    cmd = [sys.executable, '-B', '-X', 'utf8', str(runner), str(gl), str(paired_input), str(scores),
           '--device', 'cpu', '--site', 'none', '--any-rdkit', '--budget', '180', '--threads', '4']
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join([str(deps), env['PYTHONPATH']])
    env['TEMP'] = env['TMP'] = str(out.resolve())
    env['NUMBA_CACHE_DIR'] = str(out.resolve() / 'numba_cache')
    with (out / 'glacier_cpu.log').open('xb') as log:
        result = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=210, check=False)
    meta_path = scores.with_name(scores.name + '.meta.json')
    meta = read(meta_path) if meta_path.is_file() else None
    write(out / 'model_run.json', dict(returncode=result.returncode, cmd=cmd, source_hashes={p.name: s for p, s in pins.items()},
          score_sha256=sha(scores) if scores.exists() else None, runner_meta=meta, cached_ice=True,
          original_runner=True, official_rank_rdkit='2026.03.3', gl_rdkit_override=True))
    if result.returncode or not meta or meta.get('status') != 'ok':
        raise RuntimeError('The pinned local model runner did not finish; see model_run.json')
    data = read(scores)
    for name, rows in arms.items():
        arm = {r['mid']: data[f'{name}:{r["mid"]}'] for r in rows}
        count = sum(v is not None and math.isfinite(v) for row in arm.values() for v in row.values())
        if not count:
            raise RuntimeError(f'{name} model arm has no finite scores')
        path = out / f'{name}_scores.json'
        write(path, arm)
        write(path.with_name(path.name + '.meta.json'), dict(status='ok', n_scored=count, rdkit=meta['rdkit'],
              device=meta['device'], parent_model_run_sha256=sha(out / 'model_run.json')))
    print('GLACIER finite scores', meta['n_scored'], 'in', meta['seconds'], 'seconds')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--deps', type=Path, default=HERE.parents[1] / '.cache/glacier_windows_20261203')
    args = parser.parse_args()
    main(args.out.resolve(), args.deps.resolve())
