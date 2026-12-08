"""Replay the public AS355 overlay and terminal ranker on nonlocked C2 caches."""

import argparse
import ast
from collections import Counter
import csv
from functools import lru_cache
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
from rdkit import Chem, RDLogger
from rdkit.Chem import rdMolDescriptors


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = HERE / 'sources/kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2/source.ipynb'
SOURCE_PIN = '397e402ae8804fb922a283316fdc79776159beff5cacce6cba24b6007e4f3536'
INPUT = ROOT / 'runs/vt_preflight_20261125/c2_full/vt_keep_top2.csv'
C2 = ROOT / 'runs/network_followup_20261117/panel_189_class2_r2/kaggle'
SPECTRA = C2 / 'input/enveda-CASMI26-molecule-id-mass-spectra/test.parquet'
ICE_CACHE = C2 / 'working/ice_work/ice_out.json'
TRUTH = ROOT / 'runs/network_followup_20261118/panel/truth.csv'
ASSET = ROOT / 'assets/kaggle/dmitriigluzdov'
PACKAGE = ASSET / 'casmi26-attributed-v4g-reproduction-assets/v9'
ICE = PACKAGE / 'casmi26-iceberg/fuse.py'
GL = PACKAGE / 'casmi26-glacier/gl_fuse.py'
ANNOTATION = ASSET / 'casmi26-pubchem-popularity-prior/v13/pubchemlite_annotations.parquet'
PATHS = {'casmi26-v2-pool/pool_meta.parquet': PACKAGE / 'casmi26-v2-pool/pool_meta.parquet',
         'casmi26-v4b-models/code/casmi/chem.py': PACKAGE / 'casmi26-v4b-models/code/casmi/chem.py',
         'pubchemlite_annotations.parquet': ANNOTATION}


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, data):
    with path.open('x', encoding='utf-8') as file:
        json.dump(data, file, indent=2)


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cells():
    if sha(SOURCE) != SOURCE_PIN:
        raise ValueError('Public AS355 V2 source digest changed')
    result = [''.join(cell['source']) for cell in read(SOURCE)['cells'] if cell['cell_type'] == 'code']
    for index, source in enumerate(result):
        compile(source, f'{SOURCE.name}:code{index}', 'exec')
    return result


class OverlayInput:
    def rglob(self, pattern):
        return iter([PATHS[pattern]])


def frame(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False).set_index('molecule_id', verify_integrity=True)['smiles']


def formula(smiles):
    mol = Chem.MolFromSmiles(smiles)
    return rdMolDescriptors.CalcMolFormula(mol) if mol is not None else ''


def compare(a, b):
    if not a.index.equals(b.index):
        raise ValueError('Query order changed')
    lists = [(x.split(';'), y.split(';')) for x, y in zip(a, b)]
    if not all(Counter(x) == Counter(y) for x, y in lists):
        raise ValueError('Candidate counts or identities changed')
    return {'n': len(lists), 'changed_lists': sum(x != y for x, y in lists),
            'changed_top1': sum(x[0] != y[0] for x, y in lists)}


def prepare(out):
    all_cells = cells()
    overlay = ast.parse(all_cells[-2])
    terminal = ast.parse(all_cells[-1])
    call = overlay.body.pop()
    if not isinstance(call, ast.Expr) or not ast.unparse(call.value).startswith("print(apply_overlay('formula_consensus',"):
        raise ValueError('Unexpected public overlay entry point')
    scope = {}
    exec(compile(overlay, 'public_overlay', 'exec'), scope)
    out.mkdir(parents=True, exist_ok=False)
    overlay_path = out / 'overlay.csv'
    shutil.copyfile(INPUT, overlay_path)
    diag = scope['apply_overlay']('formula_consensus', overlay_path, SPECTRA.parent, OverlayInput())
    before, after = frame(INPUT), frame(overlay_path)
    stats = compare(before, after)
    if stats['n'] != 189:
        raise ValueError('Expected the full historical C2 panel')

    ice = module(ICE, 'public_ice_glue')
    by_mid = {}
    for mid, joined in after.items():
        top25 = joined.split(';')[:25]
        members = ice.ice_candidates(top25, [formula(s) for s in top25], top_n=25)
        if members:
            by_mid[mid] = members
    spectra = pd.read_parquet(SPECTRA)
    candidate_items = ice.build_ice_input(spectra, by_mid, covered_only=True)
    all_items = ice.build_ice_input(spectra, by_mid, covered_only=False)
    helpers = [n for n in terminal.body if isinstance(n, ast.FunctionDef) and n.name in
               {'_fw_keep_below', '_fw_proxy', '_fw_gl_items', '_fw_selftest'}]
    scope = dict(math=math, _FW_PROTON=1.007276, _FW_NH4=18.033823, _FW_H2O=18.010565, _FW_CUT=1.5)
    exec(compile(ast.Module(body=helpers, type_ignores=[]), 'public_gl_input', 'exec'), scope)
    assert scope['_fw_selftest']() == 'ok'
    h1n1, h_diag = scope['_fw_gl_items'](candidate_items, all_items, 'H1N1')
    # Match V2 cell 36, which passes the covered ICE input directly into GLACIER.
    as355 = candidate_items
    changes = [(a, b) for a, b in zip(h1n1, as355, strict=True) if a['spectra'] != b['spectra']]
    with_sodium = [pair for pair in changes if any(s['adduct'] == '[M+Na]+' for s in pair[1]['spectra'])]
    # Bound the real model canary by candidate and spectrum counts, without using truth.
    selected = sorted(with_sodium, key=lambda ab: (len(ab[1]['cands']) * len(ab[1]['spectra']), ab[1]['mid']))[:6]
    for i, mode in enumerate(('h1n1', 'as355')):
        payload = [ab[i] for ab in selected]
        with (out / f'{mode}_input.json').open('x', encoding='utf-8') as file:
            json.dump(payload, file, default=lambda a: a.item())
    inputs = [SOURCE, SPECTRA, INPUT, ICE, GL, ICE_CACHE, *PATHS.values(),
              *[ANNOTATION.with_name('pool_' + c + '.npy') for c in ('lsid', 'lpmid', 'lotus_refs', 'np', 'src_mask')]]
    write(out / 'preflight.json', dict(status='component_inputs_sealed', overlay=stats, diagnostics=diag,
          affected_policy_inputs=len(changes), affected_real_sodium_inputs=len(with_sodium),
          h1n1=h_diag, simulator_candidates=len(candidate_items), canary_ids=[a['mid'] for a, _ in selected],
          hashes={str(p.relative_to(ROOT)): sha(p) for p in inputs},
          runner_sha256=sha(Path(__file__)), partial_notebook=True, labels_read=False))
    print(stats, 'AS355/H1N1 input differences', len(changes), 'real Na', len(with_sodium), flush=True)


def finalize(out):
    preflight = read(out / 'preflight.json')
    rerank = module(GL, 'public_gl_reranker').rerank_multi
    ice = read(ICE_CACHE)
    preds = {'historical_vt': frame(INPUT), 'public_overlay': frame(out / 'overlay.csv')}
    rt = {}
    for mode in ('h1n1', 'as355'):
        path = out / f'{mode}_scores.json'
        if not path.exists():
            continue
        meta = read(path.with_name(path.name + '.meta.json'))
        scores = read(path)
        expected = preflight['canary_ids']
        if meta['status'] != 'ok' or not meta['n_scored'] or set(scores) != set(expected):
            raise ValueError(f'{mode} model scores incomplete')
        arm = preds['public_overlay'].loc[expected].copy()
        for mid, joined in arm.items():
            top = joined.split(';')
            order = rerank(top, None, [1/(i+1) for i in range(len(top))], [formula(s) for s in top],
                           [ice.get(mid, {}), scores[mid]], [0.5, 0.5], top_n=25, min_covered=2)
            arm.loc[mid] = ';'.join(top[i] for i in order)
        preds[mode] = arm
        rt[mode] = {**compare(preds['public_overlay'].loc[expected], arm), 'runner': meta,
                    'score_sha256': sha(path), 'ice_exact_score_matches': sum(
                        ice.get(mid, {}).get(s) is not None for mid, v in arm.items() for s in v.split(';'))}
        arm.to_csv(out / f'{mode}_ranked.csv', header=True, lineterminator='\n')
    if len(rt) == 2:
        rt['AS355_vs_H1N1'] = compare(preds['h1n1'], preds['as355'])
    names = ['overlay.csv'] + [f'{m}_ranked.csv' for m in ('h1n1', 'as355') if m in preds]
    write(out / 'prediction_seal.json', {name: sha(out / name) for name in names})
    print(json.dumps(rt.get('AS355_vs_H1N1', {})))
    score(out, preds, rt)


def score(out, preds, rt):
    # Import the pinned contest identity normalizer only after predictions are sealed.
    import sys
    sys.path.insert(0, str(ROOT))
    from validation.metric import heavy_atom_composition, identity
    truth = pd.read_csv(TRUTH, dtype=str).set_index('molecule_id')
    target = truth['official_identity']
    compositions = truth['smiles'].map(heavy_atom_composition)
    cached_identity = lru_cache(maxsize=10000)(identity)
    cached_composition = lru_cache(maxsize=10000)(heavy_atom_composition)
    stats, ranks = {}, {}
    for arm, lists in preds.items():
        ranks[arm] = {mid: next((j for j, s in enumerate(v.split(';'), 1)
                               if cached_composition(s) == compositions.loc[mid] and cached_identity(s) == target.loc[mid]), 26)
                      for mid, v in lists.items()}
        arr = np.array(list(ranks[arm].values()))
        stats[arm] = dict(n=len(arr), mrr25=float(np.where(arr <= 25, 1/arr, 0).mean()),
                          top1=int((arr == 1).sum()), recall25=int((arr <= 25).sum()))
    with (out / 'per_query.csv').open('x', encoding='utf-8', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['molecule_id', *ranks])
        for mid in preds['historical_vt'].index:
            writer.writerow([mid, *(r.get(mid) for r in ranks.values())])
    pairs = {}
    for a, b in [('historical_vt', 'public_overlay'), ('h1n1', 'as355')]:
        if b not in ranks or a not in ranks:
            continue
        mids = list(ranks[b])
        old = np.array([ranks[a][mid] for mid in mids])
        new = np.array([ranks[b][mid] for mid in mids])
        delta = np.where(new <= 25, 1/new, 0) - np.where(old <= 25, 1/old, 0)
        boot = np.random.default_rng(20261203).choice(delta, size=(10000, len(delta))).mean(axis=1)
        pairs[b + '_vs_' + a] = dict(delta_mrr25=float(delta.mean()), ci95=np.quantile(boot, [.025, .975]).tolist(),
                                    improved=int((new < old).sum()), harmed=int((new > old).sum()),
                                    corrected_top1=int(((old != 1) & (new == 1)).sum()),
                                    harmed_top1=int(((old == 1) & (new != 1)).sum()))
    write(out / 'results.json', dict(status='component_replay', metrics=stats, paired=pairs, diagnostics=rt,
          scope='0.498-derived nonlocked C2 diagnostic, official train exposed, no full public notebook score',
          truth_sha256=sha(TRUTH), score_missing_rank=26, score_ci_seed=20261203))
    print(json.dumps(stats))


if __name__ == '__main__':
    RDLogger.DisableLog('rdApp.*')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['prepare', 'finalize'])
    parser.add_argument('out', type=Path)
    opts = parser.parse_args()
    (prepare if opts.stage == 'prepare' else finalize)(opts.out)
