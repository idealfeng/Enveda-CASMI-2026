"""Replay complete GLACIER H1 and N1 driver outputs from the C1 ICE failure."""

import hashlib
import json
import math
import shutil
from pathlib import Path


GL_MANIFEST_PIN = '53bf3f8724cb0d8ddbb104254deda88b0a90502e3ab031aa42cbbf010b38634d'
N1_CORE_PIN = 'f7a3b8cd8802a7ba3b69a297603241784a63c069044cf7bd6efda7d68cc8fdfa'
N1_DRIVER_PIN = 'e919a154b57bda5a52573481348e38d8b4e7c97883532ea5b385bc3cb6f98502'
GL_RUNNER_PIN = '5c4f74313ac54263d05d987c39d012d81ec57c5f35e1095ecd49a5bcb6440fca'
GL_MOUNT = '/kaggle/input/casmi26-attributed-v4g-reproduction-assets/casmi26-glacier'
ICE_WHEELS = '/kaggle/input/casmi26-attributed-v4g-reproduction-assets/casmi26-iceberg/wheels'
SITE = '/kaggle/working/ice_site'
DRIVERS = {'gl': 'gl_runner.py', 'n1': 'glb_driver.py'}
FILES = {channel: tuple(f'{channel}_work/{channel}_{name}.json'
                        for name in ('in', 'out', 'out.json.meta'))
         for channel in DRIVERS}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def canonical_json(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':'))


def finite_or_null(value):
    return value is None or (type(value) in (float, int) and math.isfinite(value))


def completed_capture(source, channel):
    matches = []
    for path in (source / 'process_capture').glob('*_inner/run_*/result.json'):
        result = read(path)
        command = result.get('command', [])
        if (len(command) >= 5 and Path(command[1]).name == DRIVERS[channel]
                and command[3:5] == [f'/kaggle/working/{item}' for item in FILES[channel][:2]]):
            matches.append((path, result))
    if len(matches) != 1:
        raise ValueError(f'Expected one {channel} subprocess receipt')
    path, result = matches[0]
    budget = {'gl': '4000.0', 'n1': '1200.0'}[channel]
    expected = ['--device', 'cuda', '--budget', budget, '--site', SITE, '--wheels', ICE_WHEELS]
    if channel == 'gl':
        expected.append('--any-rdkit')
    if (result['status'] != 'finished' or result['returncode'] != 0
            or result['command'][2] != GL_MOUNT or result['command'][5:] != expected):
        raise ValueError(f'{channel} subprocess did not exit successfully')
    return path


def validated_channel(source, channel):
    items, output, meta = (read(source / name) for name in FILES[channel])
    ids = [item['mid'] for item in items]
    if (meta['status'] != 'ok' or meta.get('n_pred_fail') != 0
            or meta.get('n_feat_fail') != 0 or meta.get('device') != 'cuda'
            or meta.get('rdkit') != '2025.03.6' or meta.get('torch') != '2.9.1+cu126'
            or len(ids) != meta['n_mols']
            or len(set(ids)) != len(ids) or set(output) != set(ids)):
        raise ValueError(f'Invalid {channel} driver status, coverage or runtime')
    if channel == 'gl':
        if (len(ids) != 158 or meta['n_mols_scored'] != len(ids)
                or meta['n_mols_covered'] != len(ids)
                or sum(len(item['cands']) for item in items) != meta['n_cands']
                or (meta['n_cands'], meta['n_scored'], meta['n_bad_smiles']) != (12633, 12629, 4)
                or len(meta['errors']) != 4
                or not all(error.startswith('smiles rejected (element outside VALID_ATOM_NUM): ')
                           for error in meta['errors'])):
            raise ValueError('GL driver finished with unexpected coverage')
        for item in items:
            scores = output[item['mid']]
            if set(scores) != set(item['cands']) or not all(map(finite_or_null, scores.values())):
                raise ValueError('Invalid GL candidate scores')
        if sum(v is not None for scores in output.values() for v in scores.values()) != meta['n_scored']:
            raise ValueError('GL finite score count drifted')
    else:
        if (len(ids) != 18 or meta.get('fake') is not False or meta['done'] != ids
                or meta['n_mols_done'] != len(ids) or meta.get('gl_runner_sha256') != GL_RUNNER_PIN
                or sum(len(item['spectra']) for item in items) != meta['n_spec']
                or meta['n_spec_covered'] != meta['n_spec'] or meta['n_spec'] != 55
                or meta['n_bad_smiles'] != 0 or meta['errors']):
            raise ValueError('N1 driver finished with unexpected coverage')
        for item in items:
            record = output[item['mid']]
            input_tags = {spectrum['sid']: spectrum['tag'] for spectrum in item['spectra']}
            output_tags = {sid: spectrum['tag'] for sid, spectrum in record['spec'].items()}
            if record['cands'] != item['cands'] or input_tags != output_tags:
                raise ValueError('N1 candidate or spectrum coverage drifted')
            for spectrum in record['spec'].values():
                for mode in ('mean', 'merged'):
                    if len(spectrum[mode]) != len(item['cands']) or not all(map(finite_or_null, spectrum[mode])):
                        raise ValueError('Invalid N1 candidate scores')
    return items, output, meta


def seal_gl_n1(source_work):
    """Check completed r2 artifacts and return relative file names and SHA256 pins."""
    source = Path(source_work).resolve(strict=True)
    names = [f for channel in FILES.values() for f in channel]
    for channel in DRIVERS:
        validated_channel(source, channel)
        names.append(completed_capture(source, channel).relative_to(source).as_posix())
    for name, expected in [('n1_work/glb_core.py', N1_CORE_PIN), ('n1_work/glb_driver.py', N1_DRIVER_PIN)]:
        if sha(source / name) != expected:
            raise ValueError('N1 embedded source differs: ' + name)
        names.append(name)
    return {name: sha(source / name) for name in names}


def verify_scorer(package):
    package = Path(package)
    manifest = package / 'MANIFEST.json'
    if sha(manifest) != GL_MANIFEST_PIN:
        raise ValueError('Attached GLACIER manifest differs from the scoring package')
    for relative, entry in read(manifest)['files'].items():
        if relative == 'dataset-metadata.json':
            # Kaggle download metadata is not imported or used by the driver.
            continue
        path = package / relative
        if path.stat().st_size != entry['bytes'] or sha(path) != entry['sha256']:
            raise ValueError('Attached GLACIER asset differs: ' + relative)


def install_gl_n1(cell_text, scope, source_work, expected_pins):
    """Replace the two driver calls and let their original downstream logic execute."""
    source = Path(source_work).resolve(strict=True)
    if seal_gl_n1(source) != expected_pins:
        raise ValueError('Completed GL/N1 evidence changed from the sealed checkpoint')
    scorer_checked = set()
    completed = set()

    def replay(channel, package, items):
        package = Path(package).resolve()
        if package not in scorer_checked:
            verify_scorer(package)
            scorer_checked.add(package)
        old_items, output, meta = validated_channel(source, channel)
        if canonical_json(items) != canonical_json(old_items):
            raise ValueError('Regenerated input differs for ' + channel)
        work = Path.cwd()
        if (work / f'{channel}_work').resolve() == (source / f'{channel}_work').resolve():
            raise ValueError('GL reuse requires a fresh output directory')
        for relative in FILES[channel]:
            target = work / relative
            target.parent.mkdir(exist_ok=True)
            if target.exists():
                raise FileExistsError(target)
            if sha(source / relative) != expected_pins[relative]:
                raise ValueError('GL evidence changed: ' + relative)
            shutil.copyfile(source / relative, target)
            if sha(target) != expected_pins[relative]:
                raise ValueError('Copied GL evidence differs: ' + relative)
        print(f'Reused validated {channel} subprocess output for {len(old_items)} queries', flush=True)
        completed.add(channel)
        return output, meta

    def reuse_gl(package, items, *, workdir, device, budget_s, site, wheels, extra_args):
        if (str(workdir) != '/kaggle/working/gl_work' or (device, budget_s) != ('cuda', 4000)
                or str(site) != SITE or str(package) != GL_MOUNT
                or str(wheels) != ICE_WHEELS or list(extra_args) != ['--any-rdkit']):
            raise ValueError('GL runner settings differ')
        if Path(scope['gl_fuse'].__file__).resolve() != (Path(package) / 'gl_fuse.py').resolve():
            raise ValueError('Different GL fusion module imported')
        return replay('gl', package, items)[0]

    def reuse_n1(package, items, budget):
        if (budget != 1200 or scope['N1_DEVICE'] != 'cuda' or scope['N1_DRIVER_EXTRA']
                or str(scope['N1_SITE']) != SITE or str(package) != GL_MOUNT
                or str(Path(scope['ICE_PKG']) / 'wheels') != ICE_WHEELS):
            raise ValueError('N1 driver settings differ')
        work = Path(scope['N1_WORK'])
        if sha(work / 'glb_core.py') != N1_CORE_PIN or sha(work / 'glb_driver.py') != N1_DRIVER_PIN:
            raise ValueError('Regenerated N1 embedded source differs')
        output, meta = replay('n1', package, items)
        return output, meta, set(meta['done'])

    for old, new in (
        ('GL_SCORES = gl_fuse.run_gl(GL_PKG, gl_items,', 'GL_SCORES = _reuse_checkpoint_gl(GL_PKG, gl_items,'),
        ('= n1_run(_n1_run, N1_BUDGET) if _n1_run else', '= _reuse_checkpoint_n1(GL_PKG, _n1_run, N1_BUDGET) if _n1_run else'),
    ):
        if cell_text.count(old) != 1:
            raise ValueError('Frozen cell41 driver call changed: ' + old)
        cell_text = cell_text.replace(old, new, 1)
    def assert_replayed():
        if completed != set(DRIVERS):
            raise ValueError('Missing validated GL/N1 replay: ' + ', '.join(sorted(set(DRIVERS) - completed)))
        if not scope['N1_HEALTH'].startswith('N1 OK:'):
            raise ValueError('N1 complement did not complete: ' + scope['N1_HEALTH'])

    scope.update(_reuse_checkpoint_gl=reuse_gl, _reuse_checkpoint_n1=reuse_n1,
                 _assert_gl_n1_replayed=assert_replayed)
    return cell_text + '\n_assert_gl_n1_replayed()\n'
