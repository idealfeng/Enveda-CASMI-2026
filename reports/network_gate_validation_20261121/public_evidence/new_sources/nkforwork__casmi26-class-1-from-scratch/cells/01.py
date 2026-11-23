import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

slug = 'enveda-CASMI26-molecule-id-mass-spectra'
inputs = Path('/kaggle/input')
roots = [root / name for root in (inputs / 'competitions', inputs) for name in (slug, slug.lower())]
data = next(root for root in roots if (root / 'train.parquet').is_file())
work = Path('/kaggle/working')
scratch = tempfile.TemporaryDirectory(prefix='casmi-class1-')
src = Path(scratch.name)
for folder in ('experiments/library', 'experiments/ranking', 'experiments/tutorial', 'curation/reference_index'):
    (src / folder).mkdir(parents=True)
os.chdir(src)
tag = f'cp{sys.version_info.major}{sys.version_info.minor}'
wheel_roots = [inputs / 'datasets/metric/rdkit-2026-3-3-wheel', inputs / 'rdkit-2026-3-3-wheel']
wheel = next(p for folder in wheel_roots for p in folder.glob(f'rdkit-2026.3.3-{tag}-{tag}-*.whl'))
subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-index', '--no-deps', str(wheel)], check=True)
print({p: importlib.metadata.version(p) for p in ['duckdb', 'pyarrow', 'numpy', 'numba', 'scikit-learn', 'rdkit']})
for folder in ('experiments/library', 'experiments/ranking', 'experiments/tutorial'):
    sys.path.insert(0, str(src / folder))
