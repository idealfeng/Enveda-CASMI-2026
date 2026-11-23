%%writefile foxnet/hook_export.py
"""Stage S4, inside the frozen process: run the pinned 0.465 notebook, then export what it decided.

This file runs as its own process (copied next to the frozen notebook as fox_hook_export.py):
    python fox_hook_export.py <frozen.ipynb> <sha256> <work folder>
It checks the notebook bytes, executes every code cell of the frozen notebook in one shared
namespace (in the work folder, as Kaggle would), and after the notebook's last rule reads the
objects it left behind to write the evidence the later stages need:

* submission_baseline0465.csv   - copy of the frozen final answer file (submission.csv)
* frozen_candidate_evidence.parquet - one row per (molecule, listed candidate) in answer order:
  molecule_id, smiles, metric_key, baseline_rank, processed, library_max, proxy_gl, ice, gl,
  main_rank, prefusion_rank, engine2_rank, pubchem_rank (first rank of the candidate's metric
  identity in that channel, 0 when absent)
* effective_query_spectra.parquet - the query spectra the pipeline actually used (its `te` frame)
* frozen_run_info.json and execution_receipt.json - small run receipts.
The notebook itself also writes e004_candidate_inputs.json, e004_verification.json and its other
audit files into the same folder.

Only the standard library is imported before the frozen cells run, so the frozen notebook sees the
same fresh interpreter (thread settings, RDKit bootstrap) as when it runs alone.

Idea reimplemented: runner.py and export_evidence.py by Saner Turhaner (public 0.466 helpers), as
used in taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (notebook code under Apache 2.0). The frozen
notebook is Dmitrii Gluzdov's public 0.465 pipeline, executed unchanged.
Reimplemented for the Fox notebook (prvsiyan).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sys
from pathlib import Path

EVIDENCE_NAME = 'frozen_candidate_evidence.parquet'
CHANNELS = ('main', 'prefusion', 'engine2', 'pubchem')


def _number_or_none(value):
    """float(value) when it is a finite number, else None."""
    try:
        if value is None:
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def first_rank_by_identity(smiles_list, identity) -> dict:
    """{metric identity: first 1-based rank} for one channel list; unparsable entries are skipped."""
    first = {}
    for rank, smi in enumerate(smiles_list, 1):
        ident = identity(smi)
        if ident is not None and ident not in first:
            first[ident] = rank
    return first


def channel_lists(scope: dict, mid: str) -> dict:
    """The four candidate channels the frozen pipeline kept for one molecule."""
    engine1 = scope['BASE'].get(mid, ([], [], 0.0))
    return {
        'main': engine1[0],
        'prefusion': scope.get('PREFUSION_LISTS', {}).get(mid, []),
        'engine2': scope.get('ENG', {}).get(mid, {}).get('smiles', []),
        'pubchem': scope.get('PC', {}).get(mid, {}).get('pc', []),
    }


def evidence_rows(scope: dict, answers) -> list:
    """Evidence rows for every (molecule, listed candidate) of the frozen answer table."""
    identity = scope['metric_identity']
    score_key = scope['chem'].score_key
    processed = set(scope['te'].molecule_id.astype(str))
    proxy = scope.get('N1_GL_MIDS', set())
    rows = []
    for mid, text in answers:
        listed = text.split(';')
        if not 1 <= len(listed) <= 25 or len(set(listed)) != len(listed):
            raise AssertionError(f'frozen answer for {mid} is not a valid list')
        engine1 = scope['BASE'].get(mid, ([], [], 0.0))
        library = _number_or_none(engine1[2]) or 0.0
        firsts = {name: first_rank_by_identity(entries, identity)
                  for name, entries in channel_lists(scope, mid).items()}
        ice_table = scope.get('ICE_SCORES', {}).get(mid, {}) or {}
        gl_table = scope['gl_of'](mid) or {}
        for rank, smi in enumerate(listed, 1):
            ident = identity(smi)
            alt = score_key(smi)
            row = {
                'molecule_id': mid, 'smiles': smi, 'metric_key': ident[0] if ident else None,
                'baseline_rank': rank, 'processed': mid in processed, 'library_max': library,
                'proxy_gl': mid in proxy,
                'ice': _number_or_none(ice_table.get(smi, ice_table.get(alt))),
                'gl': _number_or_none(gl_table.get(smi, gl_table.get(alt))),
            }
            for name in CHANNELS:
                row[f'{name}_rank'] = firsts[name].get(ident, 0)
            rows.append(row)
    return rows


def export_frozen_evidence(scope: dict, root: Path | str) -> int:
    """Write the evidence files from the finished frozen namespace; returns the number of rows."""
    import pandas as pd
    root = Path(root)
    answers = pd.read_csv(root / 'submission.csv', dtype=str, keep_default_na=False)
    shutil.copy2(root / 'submission.csv', root / 'submission_baseline0465.csv')
    rows = evidence_rows(scope, answers.itertuples(index=False))
    pd.DataFrame(rows).to_parquet(root / EVIDENCE_NAME, index=False)
    scope['te'].to_parquet(root / 'effective_query_spectra.parquet', index=False)
    info = {'processed_molecules': len(set(scope['te'].molecule_id.astype(str))),
            'output_molecules': len(answers), 'is_full_run': bool(scope['IS_RERUN']),
            'note': 'frozen 0.465 final answers (after its own Engine 2 rank-2 rule), exported by the Fox hook'}
    (root / 'frozen_run_info.json').write_text(json.dumps(info, indent=2))
    print(f'FROZEN EVIDENCE rows={len(rows)} molecules={len(answers)}', flush=True)
    return len(rows)


def _display_function():
    try:
        from IPython.display import display
        return display
    except ImportError:                       # local tests without IPython
        return print


def execute_frozen(notebook: Path, namespace: dict) -> None:
    """Run each code cell of the notebook in `namespace`, printing START/DONE marks per cell."""
    cells = json.loads(notebook.read_text())['cells']
    for index, cell in enumerate(cells):
        if cell['cell_type'] != 'code':
            continue
        print(f'PIPELINE CELL {index} START', flush=True)
        exec(compile(''.join(cell['source']), f'pipeline_cell_{index}', 'exec'), namespace)
        print(f'PIPELINE CELL {index} DONE', flush=True)


def main(argv) -> int:
    notebook, expected, root = Path(argv[0]), argv[1], Path(argv[2]).resolve()
    if hashlib.sha256(notebook.read_bytes()).hexdigest() != expected:
        raise AssertionError('frozen notebook bytes differ from the pinned SHA-256')
    if os.environ.get('INC_PANEL'):
        raise AssertionError('INC_PANEL replay input must not reach the frozen run')
    root.mkdir(parents=True, exist_ok=True)
    os.chdir(root)
    if (root / 'work' / 'spec_meta.parquet').exists() or (root / 'submission.csv').exists():
        raise AssertionError('the frozen pipeline needs a fresh work folder')
    namespace = {'__name__': '__main__', 'display': _display_function()}
    execute_frozen(notebook, namespace)
    if 'candidate_promotion_evidence' not in namespace:
        raise AssertionError('frozen run finished without its candidate-specific PubChem promotion fix')
    export_frozen_evidence(namespace, root)
    receipt = {'source_sha256': expected, 'mode': 'submission', 'source_adaptations': [],
               'candidate_promotion_fix': True, 'is_full_run': bool(namespace['IS_RERUN']),
               'processed_molecules': int(namespace['te'].molecule_id.nunique())}
    (root / 'execution_receipt.json').write_text(json.dumps(receipt, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))