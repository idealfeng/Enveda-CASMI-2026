"""Recreate the pinned author's public ICE+GL final CSVs from published scores."""

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import importlib.util
import json
from pathlib import Path

import pandas as pd
from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ARTIFACTS = HERE / 'discovery_sources/public_outputs'
OUTPUT = HERE / 'public_visible_replay'
AS355 = 'kozykappa__casmi26-lb-0-521-isomer-fusion-as355'
H1N1 = 'kozykappa__casmi26-lb-0-520-v66ag-overlay-ice-gl'
SOURCE_PINS = {
    (AS355, 2): '397e402ae8804fb922a283316fdc79776159beff5cacce6cba24b6007e4f3536',
    (H1N1, 6): 'f7c0e515faacfb752ad1adc488e42614086b25a911372a509b36d4cf83810afe',
}
GL_FUSE = ROOT / ('assets/kaggle/dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/'
                  'v9/casmi26-glacier/gl_fuse.py')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


@lru_cache(maxsize=None)
def formula(smi):
    molecule = Chem.MolFromSmiles(smi)
    return rdMolDescriptors.CalcMolFormula(molecule) if molecule is not None else ''


def verify_sources():
    cells = []
    for (ref, version), expected in SOURCE_PINS.items():
        path = HERE / 'sources' / f'{ref}_v{version}' / 'source.ipynb'
        if sha(path) != expected:
            raise ValueError(f'Public source changed: {ref} V{version}')
        cells.append([''.join(c['source']) for c in read(path)['cells'] if c['cell_type'] == 'code'])
    a, b = cells
    if len(a) != 36 or a[:-1] != b[:-1] or a[-1].replace(" = 'AS355'", " = 'H1N1'", 1) != b[-1]:
        raise ValueError('Uncontrolled code change between V2 and V6')


def replay(ref, version, policy, rerank_multi, output):
    folder = ARTIFACTS / f'{ref}__{version}'
    pins = read(folder / 'selective_download.json')['outputs']
    for filename, info in pins.items():
        if sha(folder / filename) != info['sha256']:
            raise ValueError(f'Published artifact changed: {filename}')

    before = pd.read_csv(folder / 'submission_pre_icegl2.csv', dtype=str, keep_default_na=False)
    result = before.copy()
    if list(result.columns) != ['molecule_id', 'smiles'] or not result.molecule_id.is_unique:
        raise ValueError('Published visible CSV schema changed')
    ice = read(folder / 'ice_work/ice_out.json')
    gl = read(folder / 'gl_work/gl_out.json')
    lists = []
    altered = moved_r1 = 0
    for row in before.itertuples(index=False):
        sep = ';' if ';' in row.smiles else ' '
        candidates = [s for s in row.smiles.split(sep) if s]
        if len(candidates) > 25:
            raise ValueError('Published shortlist exceeds 25')
        formulas = [formula(s) for s in candidates] if len(candidates) >= 2 else []
        if len(candidates) >= 2:
            base = [1.0 / (i + 1) for i in range(len(candidates))]
            scores = [ice.get(row.molecule_id, {}), gl.get(row.molecule_id, {})]
            order = rerank_multi(candidates, None, base, formulas, scores,
                                 [0.5, 0.5], top_n=25, min_covered=2)
            ranked = [candidates[i] for i in order]
            if Counter(ranked) != Counter(candidates) or formulas != [formula(s) for s in ranked]:
                raise ValueError('Candidate identity or formula slots changed')
            altered += ranked != candidates
            moved_r1 += ranked[0] != candidates[0]
        else:
            ranked = candidates
        lists.append(sep.join(ranked))
    result['smiles'] = lists
    csv = output / f'{policy}.csv'
    result.to_csv(csv, index=False, lineterminator='\n')
    expected = folder / 'submission.csv'
    if csv.read_bytes() != expected.read_bytes():
        raise ValueError(f'{policy} failed exact CSV replay: {sha(csv)} versus {sha(expected)}')
    return {
        'policy': policy, 'notebook_sha256': SOURCE_PINS[(ref, version)], 'visible_rows': len(result),
        'changed_lists': altered, 'top1_changed': moved_r1, 'ice': read(folder / 'ice_work/ice_out.json.meta.json'),
        'gl': read(folder / 'gl_work/gl_out.json.meta.json'), 'verified_asset_hashes': pins,
        'published_csv_sha256': sha(expected), 'replayed_csv_sha256': sha(csv), 'exact_bytes_equal': True,
    }


def main(output):
    if rdBase.rdkitVersion != '2026.03.3':
        raise RuntimeError('Use fixed RDKit 2026.03.3')
    verify_sources()
    spec = importlib.util.spec_from_file_location('gl_fuse', GL_FUSE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output.mkdir(parents=True, exist_ok=False)
    runs = [replay(AS355, 2, 'AS355', module.rerank_multi, output),
            replay(H1N1, 6, 'H1N1', module.rerank_multi, output)]
    receipt = {
        'scope': 'Exact visible final ranking replay using author-published ICE and GL scores. No model inference or label-based assessment was performed.',
        'rdkit': rdBase.rdkitVersion, 'gl_fuse_sha256': sha(GL_FUSE), 'script_sha256': sha(Path(__file__)),
        'arms': runs, 'arms_have_identical_visible_predictions': runs[0]['replayed_csv_sha256'] == runs[1]['replayed_csv_sha256'],
    }
    (output / 'result.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print('Reproduced both published visible final CSVs byte for byte.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    main(parser.parse_args().output)
