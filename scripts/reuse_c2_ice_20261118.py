"""Replay the complete ICEBERG result saved before the C2 resource stop."""

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import shutil


PACKAGE = Path('casmi26-attributed-v4g-reproduction-assets/casmi26-iceberg')
MOUNT = '/kaggle/input/' + PACKAGE.as_posix()
SITE = '/kaggle/working/ice_site'
WORK = '/kaggle/working/ice_work'
MANIFEST_PIN = '78ab2dff112b1e9a043a8025bf8b57839be3f4b94f2e87fc61becbef4c804f8b'
FILES = tuple('ice_work/' + name for name in
              ('ice_in.json', 'ice_out.json', 'ice_out.json.meta.json'))


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def verify_package(package):
    manifest = package / 'MANIFEST.json'
    if sha(manifest) != MANIFEST_PIN:
        raise ValueError('ICEBERG package manifest differs from the completed C2 run')
    for relative, entry in read(manifest)['files'].items():
        if relative == 'dataset-metadata.json':
            # Kaggle metadata is not read by the scorer.
            continue
        asset = package / relative
        if asset.stat().st_size != entry['bytes'] or sha(asset) != entry['sha256']:
            raise ValueError('ICEBERG package file differs: ' + relative)


def completed_capture(source):
    command_tail = [
        MOUNT + '/ice_runner.py', MOUNT,
        WORK + '/ice_in.json', WORK + '/ice_out.json',
        '--device', 'cuda', '--budget', '5400.0', '--site', SITE,
        '--any-rdkit', '--bs', '12', '--chunk-jobs', '1000',
    ]
    matches = []
    for path in (source / 'process_capture').glob('*_inner/run_*/result.json'):
        result = read(path)
        if result.get('command', [])[1:] == command_tail:
            matches.append((path, result))
    if len(matches) != 1:
        raise ValueError('Expected one completed C2 ICEBERG subprocess receipt')
    path, result = matches[0]
    if (result.get('status') != 'finished' or result.get('returncode') != 0
            or result.get('timeout') != 5700.0):
        raise ValueError('C2 ICEBERG subprocess did not finish successfully')
    return path


def completed_scores(source):
    items, scores, meta = (read(source / artifact) for artifact in FILES)
    ids = [item['mid'] for item in items]
    if len(ids) != len(set(ids)) or set(scores) != set(ids):
        raise ValueError('Saved ICEBERG query coverage differs from the C2 input')
    covered = scored = finite_count = candidates = 0
    missing = []
    for item in items:
        row = scores[item['mid']]
        candidate_ids = item['cands']
        if len(candidate_ids) != len(set(candidate_ids)) or set(candidate_ids) != set(row):
            raise ValueError('Saved ICEBERG candidate keys differ for ' + item['mid'])
        candidates += len(row)
        finite = 0
        for smiles, score in row.items():
            if score is None:
                if item['spectra']:
                    missing.append(smiles)
            elif type(score) not in (float, int) or not math.isfinite(score):
                raise ValueError('Invalid saved ICEBERG score for ' + item['mid'])
            else:
                finite += 1
        if item['spectra']:
            covered += 1
        elif finite:
            raise ValueError('Unexpected ICEBERG score for an unsupported query')
        scored += bool(finite)
        finite_count += finite

    expected = {
        'status': 'ok', 'n_mols': len(ids), 'n_mols_covered': covered,
        'n_mols_scored': scored, 'n_cands': candidates, 'n_scored': finite_count,
        'n_pred_fail': 0, 'n_bad_smiles': len(missing), 'device': 'cuda',
        'rdkit': '2025.03.6', 'torch': '2.9.1+cu126',
    }
    if ((len(ids), covered, scored, candidates, finite_count, len(missing))
            != (199, 162, 162, 15853, 13230, 4)
            or any(meta.get(field) != value for field, value in expected.items())):
        raise ValueError('Saved C2 ICEBERG completeness or environment differs')
    reason = "smiles rejected (elements ['Sn']): "
    errors = meta.get('errors', [])
    if (not all(error.startswith(reason) for error in errors)
            or Counter(error[len(reason):] for error in errors) != Counter(missing)):
        raise ValueError('Missing ICEBERG scores do not match the recorded candidate rejections')
    return items, scores, meta


def seal_c2_ice(source_work):
    """Check C2 scores, the successful command and package before sealing files."""
    source = Path(source_work).resolve(strict=True)
    runtime = read(source.parent.parent / 'configuration.json')
    if runtime.get('reference_mode') != 'class2' or runtime.get('ice_batch_limit') != 12:
        raise ValueError('Expected the original C2 configuration and ICEBERG batching')
    verify_package(source.parent / 'input' / PACKAGE)
    completed_scores(source)
    receipt = completed_capture(source).relative_to(source).as_posix()
    return {name: sha(source / name) for name in (*FILES, receipt)}


def install_c2_ice(cell_text, scope, run, source_work, pins):
    """Rebuild ICE inputs using the frozen cell and reuse only identical scores."""
    source = Path(source_work).resolve(strict=True)
    if seal_c2_ice(source) != pins:
        raise ValueError('Saved C2 ICEBERG checkpoint changed after sealing')
    marker = 'ICE_SCORES = ice_fuse.run_ice('
    if cell_text.count(marker) != 1:
        raise ValueError('Frozen ICEBERG invocation changed')

    def reuse(package, items, *, workdir, device, budget_s, site, extra_args):
        if (str(package) != MOUNT or str(workdir) != WORK or str(site) != SITE
                or device != 'cuda' or budget_s != 5400 or list(extra_args) != ['--any-rdkit']):
            raise ValueError('Resumed ICEBERG options differ')
        package = Path(package).resolve(strict=True)
        if Path(scope['ice_fuse'].__file__).resolve() != (package / 'fuse.py').resolve():
            raise ValueError('Resumed ICEBERG fusion module differs')
        verify_package(package)
        for name, expected in pins.items():
            if sha(source / name) != expected:
                raise ValueError('Saved ICEBERG artifact changed: ' + name)
        saved_items, scores, meta = completed_scores(source)
        if items != saved_items:
            raise ValueError('Regenerated C2 ICEBERG input differs in spectra, candidates or order')

        destination = Path(workdir).resolve()
        if destination == source / 'ice_work':
            raise ValueError('ICEBERG replay requires a fresh work directory')
        destination.mkdir(parents=True, exist_ok=False)
        for relative in FILES:
            copy = destination / Path(relative).name
            shutil.copyfile(source / relative, copy)
            if sha(copy) != pins[relative]:
                raise ValueError('Copied ICEBERG artifact differs: ' + relative)

        receipt = {
            'status': 'reused_complete_c2_ice', 'source_work': str(source),
            'source_files_sha256': pins, 'package_manifest_sha256': MANIFEST_PIN,
            'identical_regenerated_input': True, 'original_batch_size': 12,
            'queries': meta['n_mols'], 'queries_scored': meta['n_mols_scored'],
            'finite_scores': meta['n_scored'],
        }
        with (Path(run) / 'c2_ice_reuse.json').open('x', encoding='utf-8') as stream:
            json.dump(receipt, stream, indent=2)
            stream.write('\n')
        print(f"Reused {meta['n_scored']} completed C2 ICEBERG scores", flush=True)
        return scores

    scope['_reuse_c2_ice'] = reuse
    return cell_text.replace(marker, 'ICE_SCORES = _reuse_c2_ice(', 1)
