"""Recover the interrupted C1 ICE scoring from committed query batches."""

import math
import subprocess
import sys
import time
from pathlib import Path

from run_network_production_20261117 import OUT, read, save, sha

PACKAGE = Path('casmi26-attributed-v4g-reproduction-assets/casmi26-iceberg')
ICE_FILES = ('ice_in.json', 'ice_out.json', 'ice_out.json.meta.json')
CHECKPOINT = 'panel_class1_r2'
FIRST_BATCH_SIZE = 12
SHARD_QUERIES = 18


def package_pins(path):
    names = [Path('ice_runner.py'), Path('fuse.py'), Path('ckpt/gen.pt'), Path('ckpt/inten.pt')]
    names.extend(p.relative_to(path) for folder in ('src', 'wheels') for p in (path / folder).rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts)
    return {str(name): sha(path / name) for name in sorted(names)}


def finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def check_scores(items, scores):
    if set(scores) != {item['mid'] for item in items}:
        raise ValueError('ICE output query set differs from input')
    for item in items:
        row = scores[item['mid']]
        if set(row) != set(item['cands']) or not all(v is None or finite(v) for v in row.values()):
            raise ValueError('ICE candidate keys or score types differ: ' + item['mid'])


def split_checkpoint(items, scores, meta):
    check_scores(items, scores)
    covered = [item for item in items if item['spectra']]
    completed = covered[:meta['n_mols_scored']]
    pending = covered[meta['n_mols_scored']:]
    completed_ids = {item['mid'] for item in completed}
    n_scores = sum(finite(v) for row in scores.values() for v in row.values())
    if (len(items) != 199 or len(covered) != 162 or len(completed) != 108 or len(pending) != 54
            or meta['status'] != 'error' or meta['device'] != 'cuda' or len(covered) != meta['n_mols_covered']
            or n_scores != meta['n_scored'] or n_scores != 9352
            or not any('illegal memory access' in e for e in meta['errors'])):
        raise ValueError('Unexpected C1 failed ICE checkpoint')
    for mid, row in scores.items():
        if mid in completed_ids:
            if not row or not all(finite(v) for v in row.values()):
                raise ValueError('Previously committed ICE query is partial: ' + mid)
        elif any(v is not None for v in row.values()):
            raise ValueError('Uncommitted ICE query has scores: ' + mid)
    return pending


def seal_ice(run, input_sha):
    source = OUT / CHECKPOINT
    cfg = read(run / 'configuration.json')
    old = read(source / 'configuration.json')
    prep = read(source / 'preparation.json')
    if sha(source / 'configuration.json') != prep['configuration_sha256']:
        raise ValueError('Source C1 configuration changed')
    for k in ('reference_mode', 'query_test_sha256', 'panel_manifest_sha256', 'active_ids',
              'original_notebook_sha256', 'network_notebook_sha256'):
        if old[k] != cfg[k]:
            raise ValueError('Source C1 configuration differs: ' + k)
    for name, expected in prep['source_pins'].items():
        if sha(source / 'executed_sources' / name) != expected:
            raise ValueError('Source C1 executed script differs: ' + name)
    work = source / 'kaggle/working'
    ice = work / 'ice_work'
    if (sha(ice / 'ice_in.json') != input_sha or read(source / 'ice_input_replay.json')['status'] != 'matched_original'
            or read(source / 'supervisor_result.json')['returncode'] != 1):
        raise ValueError('Source C1 failed run does not bind to the current ICE input')
    split_checkpoint(*(read(ice / name) for name in ICE_FILES))
    return {'files': {name: sha(ice / name) for name in ICE_FILES},
            'package': package_pins(source / 'kaggle/input' / PACKAGE)}


def install_recovery(cell, scope, run, pins):
    marker = 'ICE_SCORES = ice_fuse.run_ice('
    if cell.count(marker) != 1:
        raise ValueError('Frozen ICE invocation changed')

    def recover(pkg_dir, items, *, workdir, device, budget_s, site, extra_args):
        prior = OUT / CHECKPOINT / 'kaggle/working/ice_work'
        for name, expected in pins['files'].items():
            if sha(prior / name) != expected:
                raise ValueError('Saved ICE checkpoint file changed: ' + name)
        if items != read(prior / 'ice_in.json') or package_pins(Path(pkg_dir)) != pins['package']:
            raise ValueError('Recovered ICE inputs or model package changed')
        if device != 'cuda' or extra_args != ['--any-rdkit']:
            raise ValueError('Unexpected original ICE execution options')
        scores, old_meta = (read(prior / name) for name in ICE_FILES[1:])
        pending = split_checkpoint(items, scores, old_meta)
        dest = Path(workdir)
        dest.mkdir(parents=True, exist_ok=False)
        save(dest / 'ice_in.json', items)
        attempts = []
        progress = run / 'ice_recovery_progress.json'
        started = time.monotonic()

        def scoring(subset, bs):
            directory = dest / f'shard_{len(attempts)+1:02d}'
            directory.mkdir()
            inp, out = directory / 'input.json', directory / 'output.json'
            save(inp, subset)
            task = {'directory': directory.name, 'queries': len(subset), 'batch_size': bs,
                    'first_mid': subset[0]['mid'], 'last_mid': subset[-1]['mid'], 'status': 'running'}
            attempts.append(task)
            save(progress, {'status': 'running', 'retained_queries': 108, 'pending_total': 54, 'attempts': attempts})
            cmd = [sys.executable, str(Path(pkg_dir) / 'ice_runner.py'), pkg_dir, str(inp), str(out),
                   '--device', device, '--budget', str(budget_s), '--site', site,
                   '--bs', str(bs), '--chunk-jobs', '1000', *extra_args]
            print(f'ICE recovery {directory.name}: {len(subset)} queries, max batch {bs}', flush=True)
            with (directory / 'run.log').open('w', encoding='utf-8') as log:
                child = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=budget_s + 300)
            meta_path = out.with_suffix('.json.meta.json')
            meta = read(meta_path) if meta_path.is_file() else {}
            task.update(status=meta.get('status', 'missing'), returncode=child.returncode)
            if child.returncode != 0 or meta.get('status') != 'ok':
                cuda_fault = any('illegal memory access' in err for err in meta.get('errors', []))
                if not cuda_fault or bs == 1:
                    save(progress, {'status': 'failed', 'attempts': attempts})
                    raise RuntimeError(f'ICE shard failed: {directory.name}')
                next_bs = 4 if bs > 4 else 1
                midpoint = max(1, len(subset) // 2)
                scoring(subset[:midpoint], next_bs)
                if subset[midpoint:]:
                    scoring(subset[midpoint:], next_bs)
                return
            result = read(out)
            check_scores(subset, result)
            n_scores = sum(finite(v) for row in result.values() for v in row.values())
            if (meta.get('n_mols_scored') != len(subset) or meta.get('n_mols_covered') != len(subset)
                    or meta.get('n_scored') != n_scores or meta.get('n_pred_fail') != 0
                    or not all(any(finite(v) for v in row.values()) for row in result.values())
                    or any(meta.get(k) != old_meta[k] for k in ('device', 'rdkit', 'torch'))):
                raise ValueError(f'ICE shard coverage or environment check failed: {directory.name}')
            task.update(n_scored=n_scores, input_sha256=sha(inp), output_sha256=sha(out), meta_sha256=sha(meta_path))
            scores.update(result)
            save(progress, {'status': 'running', 'retained_queries': 108, 'pending_total': 54, 'attempts': attempts})

        for start in range(0, len(pending), SHARD_QUERIES):
            scoring(pending[start:start+SHARD_QUERIES], FIRST_BATCH_SIZE)
        original = read(prior / 'ice_out.json')
        pending_ids = {item['mid'] for item in pending}
        if any(scores[mid] != row for mid, row in original.items() if mid not in pending_ids):
            raise ValueError('Completed or unsupported ICE query changed')
        check_scores(items, scores)
        save(dest / 'ice_out.json', scores)
        receipt = {'status': 'ok', 'mode': 'verified_committed_query_recovery', 'n_mols': len(items),
                   'n_mols_covered': len(pending) + 108, 'n_mols_scored': len(pending) + 108,
                   'n_cands': sum(len(row) for row in scores.values()),
                   'n_scored': sum(finite(v) for row in scores.values() for v in row.values()),
                   'retained_queries': 108, 'recovered_queries': len(pending), 'errors': [],
                   'seconds': time.monotonic() - started,
                   **{k: old_meta[k] for k in ('device', 'rdkit', 'torch')},
                   'parent_status': old_meta['status'], 'parent_receipt_sha256': pins['files'][ICE_FILES[2]],
                   'output_sha256': sha(dest / 'ice_out.json'), 'attempts': attempts}
        save(dest / 'ice_out.json.meta.json', receipt)
        save(progress, receipt)
        return scores

    scope['_recover_ice'] = recover
    return cell.replace(marker, 'ICE_SCORES = _recover_ice(', 1)
