"""Run the frozen APRIOR stage on historical nonlocked candidate lists."""

import csv
from hashlib import sha256
import io
import os
from pathlib import Path
from shutil import copyfile
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
REPORT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'scripts'))

from build_aprior_repro_20261122 import BRANCH, COMPETITION, OUT, read, save, sha, text
from kaggle_batch import load_manifest


def main():
    import lightgbm

    official_rdkit = str(ROOT / '.venv-network-win/Lib/site-packages')
    sys.path.insert(0, official_rdkit)
    try:
        import rdkit
        from rdkit import Chem
    finally:
        sys.path.remove(official_rdkit)
    if rdkit.__version__ != '2026.03.3' or Chem.MolFromSmiles('CCO') is None:
        raise ValueError('Expected the locally installed official-metric RDKit')
    manifest = load_manifest(OUT / 'manifest.json')
    notebook = OUT / BRANCH / 'notebook.ipynb'
    if sha(notebook) != manifest['branches'][0]['notebook_sha256']:
        raise ValueError('Notebook differs from the dispatched APRIOR candidate')
    book = read(notebook)
    code = text(book['cells'][-1]).removesuffix('\n_ap_execute(ROOT, INPUT, COMP, hidden=bool(IS_RERUN))\n')
    scope = {'NB_T0': time.time()}
    exec(compile(text(book['cells'][-2]), 'frozen_aprior_definitions', 'exec'), scope)
    exec(compile(code, 'frozen_aprior_runtime', 'exec'), scope)

    train_path = ROOT / COMPETITION / 'train.parquet'
    test_path = ROOT / 'runs/network_followup_20261118/panel/test.parquet'
    source = ROOT / 'reports/network_followup_20261118/evaluation/B.csv'
    work = REPORT / 'local_hidden_component'
    work.mkdir()
    bound_input = work / 'mass-spectra'
    bound_input.mkdir()
    scoped_train = bound_input / 'train.parquet'
    scoped_test = bound_input / 'test.parquet'
    os.link(train_path, scoped_train)
    try:
        copyfile(test_path, scoped_test)
        rows = csv.DictReader(io.StringIO(source.read_text(encoding='utf-8-sig')))
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(['molecule_id', 'smiles'])
        writer.writerows((row['molecule_id'], row['smiles']) for row in rows)
        before = stream.getvalue().encode('utf-8')
        (work / 'submission.csv').write_bytes(before)
        initial = scope['_ap_parse_csv'](before)
        print('Running frozen APRIOR on 189 historical nonlocked query lists', flush=True)
        started = time.monotonic()
        result = scope['_ap_hidden'](work, bound_input, bound_input, before, initial)
        save(work / 'component_receipt.json', dict(
            status='passed', scope='aprior_component_on_historical_network_b_nonlocked',
            notebook_sha256=sha(notebook), historical_input_sha256=sha(source),
            initial_csv_sha256=sha256(before).hexdigest(), test_sha256=sha(test_path),
            rdkit_version=rdkit.__version__, lightgbm_version=lightgbm.__version__,
            elapsed_seconds=round(time.monotonic() - started, 3),
            reads_truth=False, submits_to_kaggle=False, **{
                key: value for key, value in result.items() if key != 'test_sha256'
            }))
        print((work / 'component_receipt.json').read_text(encoding='utf-8'), flush=True)
    except Exception as error:
        save(work / 'component_failure.json', dict(status='failed', error=repr(error)))
        raise
    finally:
        if scoped_train.resolve().parent == bound_input.resolve():
            scoped_train.unlink()


if __name__ == '__main__':
    main()
