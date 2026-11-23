"""Run the original C2 GLACIER job outside the memory-heavy notebook process."""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from reuse_network_gl_checkpoint_20261118 import (
    GL_MANIFEST_PIN, GL_MOUNT, GL_RUNNER_PIN, ICE_WHEELS, SITE,
    canonical_json, finite_or_null, verify_scorer,
)
from run_network_production_20261117 import OUT, ROOT, now, read, save, sha

GL_FILES = ('gl_in.json', 'gl_out.json', 'gl_out.json.meta.json')
SOURCE_RUN = OUT / 'panel_class2_r1'
SOURCE_INPUT_PIN = '7bf72c7ebe35e736445faa121133cdfb4ce64186fb5363062241397287375134'
BUDGET = 4000
VERSION_FIELDS = {'device': 'cuda', 'rdkit': '2025.03.6', 'torch': '2.9.1+cu126'}


def source_context(source_work):
    work = Path(source_work).resolve(strict=True)
    if work != (SOURCE_RUN / 'kaggle/working').resolve(strict=True):
        raise ValueError('Expected the frozen interrupted C2 working directory')
    status = read(SOURCE_RUN / 'supervisor_result.json')
    if status['status'] != 'resource_guard_abort':
        raise ValueError('C2 checkpoint is not from the stopped production run')
    package = work.parent / 'input/casmi26-attributed-v4g-reproduction-assets/casmi26-glacier'
    wheels = work.parent / 'input/casmi26-attributed-v4g-reproduction-assets/casmi26-iceberg/wheels'
    site = work / 'ice_site'
    input_path = work / 'gl_work/gl_in.json'
    if sha(input_path) != SOURCE_INPUT_PIN:
        raise ValueError('C2 GLACIER input changed from the stopped run')
    wheel_names = sorted({p.name for pattern in ('*.whl.ice', '*.whl') for p in wheels.glob(pattern)})
    ready = site / '.ice_site_ok'
    if not wheel_names or ready.read_text(encoding='utf-8') != '\n'.join(wheel_names):
        raise ValueError('C2 ICE wheel site is not ready for read-only reuse')
    return input_path, package, wheels, site


def validate_output(directory, expected_input):
    inp, out, meta_path = (directory / name for name in GL_FILES)
    if sha(inp) != expected_input:
        raise ValueError('Standalone GLACIER input bytes differ')
    items, scores, meta = read(inp), read(out), read(meta_path)
    ids = [r['mid'] for r in items]
    if (len(ids) != 158 or len(set(ids)) != len(ids) or set(scores) != set(ids)
            or meta.get('status') != 'ok'
            or any(meta.get(k) != v for k, v in VERSION_FIELDS.items())
            or any(meta.get(k) != len(ids) for k in ('n_mols', 'n_mols_scored', 'n_mols_covered'))
            or any(meta.get(k) != 0 for k in ('n_pred_fail', 'n_feat_fail'))):
        raise ValueError('Incomplete C2 GLACIER scoring or runtime mismatch')
    n_candidates = n_scored = 0
    unscored_smiles = set()
    for item in items:
        row = scores[item['mid']]
        if set(row) != set(item['cands']) or not all(map(finite_or_null, row.values())):
            raise ValueError('Invalid GLACIER candidate scores for ' + item['mid'])
        n_candidates += len(row)
        n_scored += sum(v is not None for v in row.values())
        unscored_smiles.update(smiles for smiles, value in row.items() if value is None)
    if (meta.get('n_cands') != n_candidates or meta.get('n_scored') != n_scored
            or n_scored == 0 or len(unscored_smiles) != meta.get('n_bad_smiles')
            or len(meta['errors']) != min(5, meta['n_bad_smiles'])
            or not all(msg.startswith('smiles rejected (') for msg in meta['errors'])):
        raise ValueError('GLACIER metadata does not account for every candidate score')
    return scores, meta


def score_c2_gl(source_run, completed_dir):
    run = Path(source_run).resolve(strict=True)
    inp, package, wheels, site = source_context(run / 'kaggle/working')
    directory = Path(completed_dir).resolve()
    if directory == ROOT or not directory.is_relative_to(OUT) or directory == OUT:
        raise ValueError('Use a fresh output directory inside the D experiment root')
    directory.mkdir(parents=True, exist_ok=False)
    verify_scorer(package)
    original_pin = sha(inp)
    ready_pin = sha(site / '.ice_site_ok')
    copy = directory / GL_FILES[0]
    shutil.copyfile(inp, copy)
    if sha(copy) != original_pin:
        raise ValueError('Copied C2 GLACIER input differs')
    command = [
        sys.executable, str(package / 'gl_runner.py'), str(package), str(copy),
        str(directory / GL_FILES[1]), '--device', 'cuda', '--budget', str(float(BUDGET)),
        '--site', str(site), '--wheels', str(wheels), '--any-rdkit',
    ]
    receipt = dict(status='running', command=command, started_at_utc=now(),
                   input_sha256=original_pin, gl_manifest_sha256=GL_MANIFEST_PIN,
                   gl_runner_sha256=GL_RUNNER_PIN, source_run=str(run))
    save(directory / 'receipt.json', receipt)
    print('C2 GLACIER standalone scoring on the original 158-query input', flush=True)
    try:
        with (directory / 'run.log').open('x', encoding='utf-8') as stream:
            process = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT,
                                     timeout=BUDGET + 300)
        receipt['returncode'] = process.returncode
        if process.returncode != 0:
            raise RuntimeError(f'GLACIER runner exited with code {process.returncode}')
        scores, meta = validate_output(directory, original_pin)
        if sha(inp) != original_pin or sha(site / '.ice_site_ok') != ready_pin:
            raise ValueError('Original GLACIER input or reused wheel site changed')
        receipt.update(status='ok', finished_at_utc=now(), queries=len(scores),
                       n_scored=meta['n_scored'], files={name: sha(directory / name) for name in GL_FILES})
        save(directory / 'receipt.json', receipt)
        print(f"C2 GLACIER complete: {len(scores)} queries, {meta['n_scored']} finite candidate scores", flush=True)
    except BaseException as error:
        receipt.update(status='failed_preserved', finished_at_utc=now(), message=str(error))
        save(directory / 'receipt.json', receipt)
        raise


def seal_c2_gl(source_work, completed_dir):
    inp, package, wheels, site = source_context(source_work)
    completed = Path(completed_dir).resolve(strict=True)
    receipt = read(completed / 'receipt.json')
    expected = [
        str(package / 'gl_runner.py'), str(package), str(completed / GL_FILES[0]),
        str(completed / GL_FILES[1]), '--device', 'cuda', '--budget', str(float(BUDGET)),
        '--site', str(site), '--wheels', str(wheels), '--any-rdkit',
    ]
    original_pin = sha(inp)
    if (receipt.get('status') != 'ok' or receipt.get('returncode') != 0
            or receipt.get('input_sha256') != original_pin or receipt['command'][1:] != expected
            or receipt.get('gl_manifest_sha256') != GL_MANIFEST_PIN
            or receipt.get('gl_runner_sha256') != GL_RUNNER_PIN
            or receipt.get('source_run') != str(SOURCE_RUN)):
        raise ValueError('Invalid standalone C2 GLACIER execution receipt')
    files = {name: sha(completed / name) for name in GL_FILES}
    if files != receipt['files']:
        raise ValueError('Standalone C2 GLACIER evidence changed')
    validate_output(completed, original_pin)
    return dict(input_sha256=original_pin, files=files,
                receipt_sha256=sha(completed / 'receipt.json'))


def install_c2_gl(cell_text, scope, run, source_work, completed_dir, pins):
    """Restore checked full GL scores at the original H1 call and leave N1 live."""
    marker = 'GL_SCORES = gl_fuse.run_gl(GL_PKG, gl_items,'
    if cell_text.count(marker) != 1:
        raise ValueError('Frozen GLACIER call changed')
    if seal_c2_gl(source_work, completed_dir) != pins:
        raise ValueError('Sealed C2 GLACIER evidence changed')
    source_input, _, _, _ = source_context(source_work)
    completed = Path(completed_dir)

    def reuse(package, items, *, workdir, device, budget_s, site, wheels, extra_args):
        opts = (str(package), str(workdir), device, budget_s, str(site), str(wheels), list(extra_args))
        expected = (GL_MOUNT, '/kaggle/working/gl_work', 'cuda', BUDGET, SITE, ICE_WHEELS, ['--any-rdkit'])
        if opts != expected:
            raise ValueError('Regenerated GLACIER runner settings differ')
        if Path(scope['gl_fuse'].__file__).resolve() != (Path(package) / 'gl_fuse.py').resolve():
            raise ValueError('Different GLACIER fusion module imported')
        verify_scorer(package)
        if (sha(source_input) != pins['input_sha256']
                or canonical_json(items) != canonical_json(read(source_input))):
            raise ValueError('Regenerated C2 GLACIER input differs')
        scores, meta = validate_output(completed, pins['input_sha256'])
        destination = Path(workdir)
        destination.mkdir(exist_ok=True)
        for name, expected_hash in pins['files'].items():
            target = destination / name
            if target.exists():
                raise FileExistsError(target)
            if sha(completed / name) != expected_hash:
                raise ValueError('Saved GLACIER evidence changed: ' + name)
            shutil.copyfile(completed / name, target)
            if sha(target) != expected_hash:
                raise ValueError('Copied GLACIER evidence changed: ' + name)
        save(Path(run) / 'gl_input_replay.json',
             dict(status='matched_original', input_sha256=pins['input_sha256'],
                  queries=len(items), n_scored=meta['n_scored'], files=pins['files']))
        print(f"Reused validated C2 GLACIER output for {len(scores)} queries", flush=True)
        return scores

    scope['_reuse_c2_gl'] = reuse
    return cell_text.replace(marker, 'GL_SCORES = _reuse_c2_gl(GL_PKG, gl_items,', 1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-run', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    score_c2_gl(args.source_run, args.out)
