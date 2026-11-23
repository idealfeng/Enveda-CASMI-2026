%%writefile foxnet/neural.py
"""Stage S4, neural evidence: score every listed (and outside) candidate with spectrum-structure models.

Two retrieval models with the same architecture are used:
* the public scorer bundle `sanpier/casmi-spectrum-model-v1` (features.py, model.py, config.json,
  final_model.pt, pinned by SHA-256), Saner Turhaner's model trained on the competition data
  (CC BY-NC 4.0 data);
* a second, longer-trained checkpoint found under the inputs (shipped: kernel output
  `popwenman/casmi26-scorer-train-v80`, licence not stated), loaded with the public bundle's code
  and config.json.

For each processed molecule every query spectrum that survives the bundle's own peak filter is
embedded, every candidate structure is embedded from its fingerprint, and per (spectrum,
candidate) pair the bundle's combined score cos/temperature + fp_weight * fingerprint agreement is
formed. A candidate's evidence is the mean over spectra (plus the spread and the two parts).
Molecules the pipeline did not process, or whose inputs cannot be featurised, get zeros and
neural_ok = False; any other failure ends the process (the stage fails closed).

The two models are then combined per molecule: z-score each model's candidate scores within the
molecule (population std, floor 1e-6) and average them 50/50. Outside candidates are scored by the
second model only.

Ideas reimplemented: neural_scores.py (Saner Turhaner, public 0.466 helpers) and the private-model
swap with the 0.5/0.5 z-ensemble (bgunshui), as assembled in
taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (notebook code under Apache 2.0).
Reimplemented for the Fox notebook (prvsiyan).

Self-contained (numpy, pandas, torch) so the stage can copy it next to the frozen notebook and run
it in a fresh process after the frozen pipeline has released the GPU:
    python fox_neural.py <bundle> <checkpoint> <evidence.parquet> <queries.parquet> <out.parquet> [device]
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import types
from pathlib import Path
from typing import List, Tuple

EVIDENCE_COLUMNS = ['neural_cos', 'neural_fp', 'neural_score', 'neural_std', 'n_spectra', 'n_adducts']
SPECTRUM_BATCH = 64
PUBLIC_NAME_TAG = 'casmi-spectrum-model-v1'


# ---------------------------------------------------------------- bundle loading
def _bundle_namespace(bundle: Path) -> str:
    """A private package name per bundle folder, so its features/model modules never clash."""
    return '_fox_scorer_' + hashlib.sha1(str(bundle.resolve()).encode()).hexdigest()[:10]


def load_scorer(bundle: Path | str, checkpoint: str, device: str):
    """Return (network in eval mode, the bundle's features module, its config dict)."""
    import torch
    bundle = Path(bundle)
    package = _bundle_namespace(bundle)
    holder = types.ModuleType(package)
    holder.__path__ = [str(bundle)]
    sys.modules[package] = holder
    loaded = {}
    for part in ('features', 'model'):
        spec = importlib.util.spec_from_file_location(f'{package}.{part}', bundle / f'{part}.py')
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        loaded[part] = module
    config = json.loads((bundle / 'config.json').read_text())
    network = loaded['model'].SpectrumCandidateModel(config).to(device)
    state = torch.load(bundle / checkpoint, map_location=device, weights_only=True)
    network.load_state_dict(state['state_dict'])
    network.eval()
    return network, loaded['features'], config


# ---------------------------------------------------------------- per-molecule scoring
def usable_spectra(rows, feats, config) -> list:
    """(peaks, n_peaks, metadata, adduct index) for each query row that passes the bundle filters."""
    kept = []
    for row in rows.itertuples(index=False):
        try:
            peak_block, n_peaks = feats.peaks(row.ms2_mzs, row.ms2_normalized_intensities, row.precursor_mz,
                                              config['max_peaks'])
            if n_peaks < config['min_peaks']:
                continue
            meta, adduct_index = feats.metadata(row.precursor_mz, row.adduct, row.ionization_mode,
                                                row.collision_energy_ev)
        except (ValueError, TypeError):
            continue
        kept.append((peak_block, n_peaks, meta, adduct_index))
    return kept


def pair_scores(network, config, spectra: list, fingerprints: list, device: str):
    """Matrices (spectra x candidates) of embedding cosine and fingerprint agreement."""
    import numpy as np
    import torch
    bits = config['fp_bits']
    fp_matrix = torch.tensor(np.stack(fingerprints), device=device, dtype=torch.float32)
    structure_emb = network.encode_molecules(fp_matrix)
    cos_parts, fp_parts = [], []
    for start in range(0, len(spectra), SPECTRUM_BATCH):
        chunk = spectra[start:start + SPECTRUM_BATCH]
        peaks = torch.tensor(np.stack([c[0] for c in chunk]), device=device)
        lengths = torch.tensor([c[1] for c in chunk], device=device, dtype=torch.long)
        meta = torch.tensor(np.stack([c[2] for c in chunk]), device=device)
        adducts = torch.tensor([c[3] for c in chunk], device=device, dtype=torch.long)
        spec_emb, fp_logits = network.encode_spectra(peaks, lengths, meta, adducts)
        cos_parts.append((spec_emb @ structure_emb.T).cpu().numpy())
        fp_parts.append((fp_logits @ fp_matrix.T / bits).cpu().numpy())
    return np.concatenate(cos_parts), np.concatenate(fp_parts)


def _zero_fill(part):
    for column in EVIDENCE_COLUMNS:
        part[column] = 0.
    return part


def score_candidates(bundle, checkpoint, evidence, queries, output, device: str = 'cuda',
                     threads: int = 4) -> List[dict]:
    """Write `output` = evidence rows + neural_ok + EVIDENCE_COLUMNS; return the per-molecule failures."""
    import numpy as np
    import pandas as pd
    import torch
    with torch.inference_mode():           # the whole run, model construction included
        torch.set_num_threads(threads)
        if device == 'cuda' and not torch.cuda.is_available():
            raise AssertionError('neural scoring needs a GPU (device cuda requested, none available)')
        network, feats, config = load_scorer(bundle, checkpoint, device)
        table = pd.read_parquet(evidence)
        spectra_table = pd.read_parquet(queries)
        spectra_table['molecule_id'] = spectra_table['molecule_id'].astype(str)
        by_molecule = {mid: rows for mid, rows in spectra_table.groupby('molecule_id', sort=False)}
        fingerprint_cache, pieces, failures = {}, [], []
        for count, (mid, part) in enumerate(table.groupby('molecule_id', sort=False), 1):
            part = part.sort_values('baseline_rank', kind='stable').copy()
            part['neural_ok'] = False
            if not part['processed'].iloc[0]:
                pieces.append(_zero_fill(part))
                continue
            if mid not in by_molecule:
                raise AssertionError(f'no query spectra for processed molecule {mid}')
            try:
                spectra = usable_spectra(by_molecule[mid], feats, config)
                if not spectra:
                    raise ValueError('no query spectrum passes the scorer preprocessing')
                fingerprints = []
                for smi in part['smiles']:
                    if smi not in fingerprint_cache:
                        fingerprint_cache[smi] = feats.structure(smi, config['fp_bits'])[-1]
                    fingerprints.append(fingerprint_cache[smi])
                cos, agree = pair_scores(network, config, spectra, fingerprints, device)
                combined = cos / config['temperature'] + config['fp_score_weight'] * agree
                if not np.isfinite(combined).all():
                    raise AssertionError(f'non-finite neural score for {mid}')
                part['neural_cos'] = cos.mean(0)
                part['neural_fp'] = agree.mean(0)
                part['neural_score'] = combined.mean(0)
                part['neural_std'] = combined.std(0)
                part['n_spectra'] = len(spectra)
                part['n_adducts'] = by_molecule[mid]['adduct'].nunique()
                part['neural_ok'] = True
                pieces.append(part)
            except (ValueError, TypeError) as exc:
                failures.append({'molecule_id': mid, 'error': str(exc)})
                pieces.append(_zero_fill(part))
            if count % 25 == 0:
                print(f'NEURAL progress {count} molecules', flush=True)
    result = pd.concat(pieces, ignore_index=True)
    if len(result) != len(table):
        raise AssertionError('neural output lost rows')
    result.to_parquet(output, index=False)
    Path(f'{output}.errors.json').write_text(json.dumps(failures, indent=2))
    print(f'NEURAL done rows={len(result)} failures={len(failures)} checkpoint={checkpoint}', flush=True)
    return failures


# ---------------------------------------------------------------- the two-model blend
def within_molecule_z(values):
    """(x - molecule mean) / max(molecule population std, 1e-6) on a (molecule_id, smiles) index."""
    groups = values.groupby(level=0)
    spread = groups.transform(lambda chunk: chunk.std(ddof=0)).clip(lower=1e-6)
    return (values - groups.transform('mean')) / spread


def blend_two_models(public_path, second_path, out_path) -> None:
    """neural_candidate_features = public rows with the 0.5/0.5 z-blend of both models' scores.

    neural_cos, neural_fp and neural_std become plain 50/50 means (second model missing -> 0) and
    neural_ok requires both models. Row order is the public file's.
    """
    import pandas as pd
    keys = ['molecule_id', 'smiles']
    first = pd.read_parquet(public_path).set_index(keys)
    second = pd.read_parquet(second_path).set_index(keys).reindex(first.index)
    first['neural_score'] = (0.5 * within_molecule_z(first['neural_score'].fillna(0.0))
                             + 0.5 * within_molecule_z(second['neural_score'].fillna(0.0)))
    for column in ('neural_cos', 'neural_fp', 'neural_std'):
        first[column] = 0.5 * first[column] + 0.5 * second[column].fillna(0.0)
    first['neural_ok'] = first['neural_ok'].astype(bool) & second['neural_ok'].fillna(False).astype(bool)
    first.reset_index().to_parquet(out_path, index=False)


# ---------------------------------------------------------------- second model and parent-side runs
def stage_second_bundle(input_root: Path | str, public_bundle: Path | str, dest: Path | str) -> str:
    """Copy the first attached private checkpoint next to the public code; fall back to the public bundle.

    A candidate is any final_model.pt under the inputs outside the public bundle (and its staged copy)
    whose folder has config_used.json or whose path names an own/v2 scorer. The copy uses the public
    bundle's model.py, features.py and config.json; config_used.json is copied but not read.
    """
    found = []
    for weights in Path(input_root).rglob('final_model.pt'):
        text = str(weights)
        if PUBLIC_NAME_TAG in text or 'kit_staged' in text:
            continue
        if ((weights.parent / 'config_used.json').is_file() or 'casmi_spectrum_model_ours' in text
                or 'scorer-v2-model' in text):
            found.append(weights)
    if not found:
        print('second scorer: none attached, the blend uses the public bundle twice', flush=True)
        return str(public_bundle)
    source, public_bundle, dest = found[0].parent, Path(public_bundle), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for name in ('model.py', 'features.py'):
        shutil.copy2(public_bundle / name, dest / name)
    if (source / 'config_used.json').is_file():
        shutil.copy2(source / 'config_used.json', dest / 'config_used.json')
    shutil.copy2(public_bundle / 'config.json', dest / 'config.json')
    shutil.copy2(source / 'final_model.pt', dest / 'final_model.pt')
    print('second scorer staged from', source, '->', dest, flush=True)
    return str(dest)


def run_scorer(runner, script, bundle, evidence, queries, output, log, label, device: str = 'cuda') -> bool:
    """Parent side: one scoring process; False (with a message) if it fails."""
    try:
        runner.run([sys.executable, script, bundle, 'final_model.pt', evidence, queries, output, device], log, label)
        return True
    except Exception as exc:                                    # reported, the caller decides
        print(f'{label} failed: {type(exc).__name__}: {str(exc)[:300]}', flush=True)
        return False


def main(argv: List[str]) -> int:
    bundle, checkpoint, evidence, queries, output = argv[:5]
    device = argv[5] if len(argv) > 5 else 'cuda'
    threads = int(os.environ.get('FOX_NEURAL_THREADS', '4'))     # local replays only; Kaggle uses 4
    score_candidates(bundle, checkpoint, evidence, queries, output, device, threads)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))