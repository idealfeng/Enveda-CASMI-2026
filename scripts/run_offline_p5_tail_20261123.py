"""Replay the official .498 P5 tape against the frozen 189-query C2 input."""

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / 'submission/aprior_repro_20261122/taey0495_aprior'
PANEL = ROOT / 'runs/network_followup_20261117/panel_189_class2_r2'
COMPETITION = 'enveda-CASMI26-molecule-id-mass-spectra'
FROZEN_PIN = 'd1e757c2b71b46e6e8a5777f14302a4737d0fdbcd56d8365093c039b93c5fd88'
BOOK_PIN = 'd2f882201f5213e64ac8f56228c74bfd12cafdb091d591a9b7e774ca800fb62a'
RUNNER_PIN = '39c0d4c0271b26c199f4831ec56921c9fbe3f609deade013d631d4ab4ed81df2'
PANEL_PIN = '10ec9f3abb1e52b676cedc256d66e24859743c9cc6cb15de81c1165f2f1b1639'
CONFIG_PIN = 'fff7ee7a5b031ddd59f6f3a86eb94580b32b2d7b2c9dc76873146c60c9ac0efe'
# This is the receipt for the E1 isolation hook and cached library used in the .492 C2 replay.
PREVIOUS_E1_AUDIT = PANEL / 'kaggle/working/validation_e1_reference_audit.json'
E1_ASSETS = {
    'dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/v9': (
        'casmi26-v4b-models/MANIFEST.json', 'casmi26-fpnet-full1/fpnet_full1.pt',
        'casmi26-v2-pool/pool_meta.parquet', 'casmi26-v2-pool/pool_fp.npy',
        'casmi26-v2-pool/pool_frag_off.npy', 'casmi26-v2-pool/pool_frag_mass.npy',
        'casmi26-v2-pool/fp_bits.npy', 'casmi26-v2-pool/train_structs.parquet',
        'casmi26-v2-pool/train_fp_sel.npy',
    ),
    'dmitriigluzdov/casmi26-natural-product-knowledge-table/v10': (
        'external_reference_spectra/external_delta.parquet',
        'external_reference_spectra/external_record_quality.parquet',
        'external_reference_spectra/external_scorer_sid_links.parquet',
    ),
    'dmitriigluzdov/casmi26-pubchem-popularity-prior/v13': ('pool_lsid.npy', 'pool_lpmid.npy'),
    'dmitriigluzdov/casmi26-fold-safe-fpnet/v5': ('fpnet_fold0.pt',),
    'metric/rdkit-2026-3-3-wheel/v1': ('rdkit-2026.3.3-cp312-cp312-manylinux_2_28_x86_64.whl',),
}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def embedded_runner():
    notebook = BASELINE / 'notebook.ipynb'
    if sha(notebook) != BOOK_PIN:
        raise ValueError('Official .498 notebook differs from the fixed recipe')
    source = ''.join(load(notebook)['cells'][37]['source'])
    runner = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                  if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '_P5_RUNNER'
                                                          for t in node.targets))
    if hashlib.sha256(runner.encode('utf-8')).hexdigest() != RUNNER_PIN:
        raise ValueError('Official .498 P5 runner differs from the fixed recipe')
    return runner


def check_inputs():
    config_path = PANEL / 'configuration.json'
    if sha(config_path) != CONFIG_PIN:
        raise ValueError('Frozen C2 configuration differs')
    config = load(config_path)
    old_input = PANEL / 'kaggle/input' / COMPETITION
    if sha(old_input / 'test.parquet') != PANEL_PIN:
        raise ValueError('Frozen, nonlocked C2 inference input differs')
    if config['reference_mode'] != 'class2' or len(set(config['active_ids'])) != 189:
        raise ValueError('Expected the original C2 cohort of 189 queries')
    path = PANEL / 'kaggle/working/p2s_code/frozen_0465.ipynb'
    if sha(path) != FROZEN_PIN:
        raise ValueError('Frozen inner production source differs')
    return config, old_input, path


def prepare(output):
    config, old_input, frozen = check_inputs()
    runner = embedded_runner()
    output.mkdir(parents=True)
    inputs = output / 'kaggle/input'
    inputs.mkdir(parents=True)
    (output / 'kaggle/working').mkdir()
    versions = {}
    for spec in load(BASELINE / 'kernel-metadata.json')['dataset_sources']:
        owner, slug, version = spec.split('/')
        # These attachments are exclusive to outer operations and do not enter P5.
        if slug in {'casmi26-extlib-gnps-full', 'casmi26-fr3to25-clean', 'catalogue-experiment-saner',
                    'casmi-spectrum-model-v1', 'casmi-2026-spectral-library-massbankharmonized'}:
            continue
        asset = ROOT / 'assets/kaggle' / owner / slug / f'v{version}'
        if owner == 'metric' and not list(asset.glob('rdkit-2026.3.3-cp312-cp312-manylinux*.whl')):
            raise FileNotFoundError('Missing local platform RDKit wheel in ' + str(asset))
        (inputs / slug).symlink_to(asset.resolve(strict=True), target_is_directory=True)
        versions[spec] = str(asset)
    (inputs / COMPETITION).symlink_to(old_input, target_is_directory=True)
    config.update(work_root=str(output / 'kaggle/working'), run_root=str(output))
    save(output / 'configuration.json', config)
    (output / 'embedded_p5tail_runner.py').write_bytes(runner.encode('utf-8'))
    save(output / 'input_bindings.json', {'official_baseline_notebook_sha256': BOOK_PIN,
                                         'frozen_inner_sha256': FROZEN_PIN, 'p5_runner_sha256': RUNNER_PIN,
                                         'historical_c2_config_sha256': CONFIG_PIN,
                                         'runtime_c2_config_sha256': sha(output / 'configuration.json'),
                                         'query_test_sha256': PANEL_PIN, 'nonlocked_queries': len(config['active_ids']),
                                         'assets': versions, 'frozen_source': str(frozen),
                                         'exclusion_rows_sha256': sha(config['exclusion_rows_file']),
                                         'exclusion_keys_sha256': sha(config['exclusion_keys_file']),
                                         'mask_script_sha256': sha(ROOT / 'scripts/champion_reference_masks_20261115.py'),
                                         'reference_cache_receipt_sha256': sha(Path(config['shared_spec_cache']) / 'cache_complete.json'),
                                         'seed': 0, 'p5_threads': 4})


def run(output):
    if not os.path.samefile('/kaggle/working', output / 'kaggle/working'):
        raise ValueError('Private mount must use the new D-backed experiment working directory')
    if not os.path.samefile(Path('/kaggle/input') / COMPETITION,
                            PANEL / 'kaggle/input' / COMPETITION):
        raise ValueError('Private mount must only expose the historical nonlocked query input')
    _, _, frozen = check_inputs()
    config_path = output / 'configuration.json'
    config = load(config_path)
    manifest = load(output / 'input_bindings.json')
    if sha(config_path) != manifest['runtime_c2_config_sha256']:
        raise ValueError('Runtime C2 configuration drift')
    official = (output / 'embedded_p5tail_runner.py').read_text(encoding='utf-8')
    if hashlib.sha256(official.encode('utf-8')).hexdigest() != RUNNER_PIN:
        raise ValueError('Embedded runner source drift')
    runner_path = output / 'executed_p5tail_runner.py'
    tape_path = output / 'p5tail_e1.json'
    marker = '        if i == LAST:\n'
    if official.count(marker) != 1:
        raise ValueError('P5 source hook moved')
    # Only install the same C2 reference mask and verified shared cache as the historical panel.
    hook = '\n'.join([
        'from reproduction_io import install_shared_cache',
        f'install_shared_cache(V4CODE, {config["shared_spec_cache"]!r}, mmap_pool=True)',
        'from champion_reference_masks_20261115 import install_e1',
        f'install_e1(V4CODE, {str(config_path)!r})',
    ]) + '\n'
    injected = ('        if i == 36:\n'
                '            _marker = "from casmi.build import build_spec_cache"\n'
                '            assert code.count(_marker) == 1\n'
                f'            code = code.replace(_marker, {hook!r} + _marker, 1)\n')
    executed = official.replace(marker, injected + marker, 1)
    runner_path.write_bytes(executed.encode('utf-8'))
    # Frozen stage 26's pip-install is a no-op if RDKit is already usable. Preserve
    # its local wheel integrity check and fail for every other pip invocation.
    import subprocess
    from rdkit import rdBase
    assert rdBase.rdkitVersion == '2026.03.3', rdBase.rdkitVersion
    real_run = subprocess.run

    def use_installed_rdkit(args, *positional, **kwargs):
        if len(args) > 4 and args[:4] == [sys.executable, '-m', 'pip', 'install']:
            wheel = Path(args[-1])
            if wheel.is_file() and wheel.name.startswith('rdkit-2026.3.3-'):
                return subprocess.CompletedProcess(args, 0, 'Pinned RDKit already installed locally', '')
            raise ValueError('Unexpected notebook pip invocation')
        return real_run(args, *positional, **kwargs)

    subprocess.run = use_installed_rdkit
    os.environ['P5TAIL_THREADS'] = '4'
    os.environ['KAGGLE_IS_COMPETITION_RERUN'] = '1'
    os.environ['MPLBACKEND'] = 'Agg'
    os.environ.pop('INC_PANEL', None)
    sys.path.insert(0, str(ROOT))
    try:
        scope = {'__name__': '__p5_offline__', '__file__': str(runner_path)}
        exec(compile(executed, str(runner_path), 'exec'), scope)
        scope['main']([str(runner_path), str(frozen), FROZEN_PIN, str(output / 'engine1'), str(tape_path)])
    finally:
        subprocess.run = real_run
    tape = load(tape_path)
    if not tape['is_rerun'] or tape['n_err'] or set(tape['molecules_data']) != set(config['active_ids']):
        raise ValueError('P5 engine did not complete the complete frozen cohort')
    current_mask = load(output / 'kaggle/working/validation_e1_reference_audit.json')
    old_mask = load(PREVIOUS_E1_AUDIT)
    for record in old_mask['libraries']:
        if any(current['reference_mask_sha256'] == record['reference_mask_sha256']
               for current in current_mask['libraries']):
            break
    else:
        raise ValueError('P5 reference isolation differs from the frozen 189 C2 mask')
    save(output / 'verification.json', {'status': 'passed', 'queries': tape['molecules'],
                                         'new_rows': tape['new_rows'], 'parents_changed': tape['parents_changed'],
                                         'runner_sha256': sha(runner_path), 'tape_sha256': sha(tape_path),
                                         'reference_mask_sha256': record['reference_mask_sha256'],
                                         'device': tape['dev'], 'engine_wall_s': tape['wall_s']})


def fingerprints(output):
    config, _, _ = check_inputs()
    asset_root = ROOT / 'assets/kaggle'
    paths = [asset_root / version / name for version, names in E1_ASSETS.items() for name in names]
    shared = ROOT / 'runs/shared_spec_cache'
    paths.extend(shared / name for name in ('cache_complete.json', 'spec_off.npy', 'spec_mz.npy', 'spec_it.npy',
                                            'spec_meta.parquet'))
    paths.append(ROOT / COMPETITION / 'train.parquet')
    inventory = {}
    for path in paths:
        actual = sha(path)
        receipt = path.with_name(path.name + '.receipt.json')
        expected = load(receipt).get('sha256') if receipt.is_file() else None
        if expected and actual != expected:
            raise ValueError(f'{path.name} differs from its downloaded dataset receipt')
        inventory[path.relative_to(ROOT).as_posix()] = {'sha256': actual, 'bytes': path.stat().st_size,
                                                        'matches_download_receipt': True if expected else None}
    save(output / 'data_and_model_fingerprints.json', {
        'mode': 'locally_read_sha256', 'fingerprint_workflow_sha256': sha(__file__),
        'files': inventory, 'query_test_sha256': config['query_test_sha256'],
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'run', 'fingerprints'])
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if not output.is_relative_to(ROOT / 'reports/npx_fr_20261123'):
        raise ValueError('Use a directory inside this experiment on D:')
    if args.action in ('prepare', 'run') and os.name != 'posix':
        raise ValueError('Native P5 uses the local WSL runtime')
    {'prepare': prepare, 'run': run, 'fingerprints': fingerprints}[args.action](output)


if __name__ == '__main__':
    main()
