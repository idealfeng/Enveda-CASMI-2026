from pathlib import Path
import sys, subprocess, json, hashlib, os
INPUT = Path('/kaggle/input')
WORK = Path('/kaggle/working')
os.environ['NUMBA_CACHE_DIR'] = str(WORK / '.numba_cache')
try:
    import rdkit
except ImportError:
    wheels = list(INPUT.rglob(f'rdkit*cp{sys.version_info.major}{sys.version_info.minor}*.whl'))
    assert wheels, 'Attach metric/rdkit-2026-3-3-wheel'
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-index', '--no-deps', str(wheels[0])], check=True)
import rdkit
assert rdkit.__version__ == '2026.03.3'
manifests = list(INPUT.rglob('MANIFEST.json'))
matches = [p for p in manifests if json.loads(p.read_text()).get('code_version') == 'entropy-audit-1.1.0']
assert len(matches) == 1, 'Attach the matching audit dataset version'
DATA = matches[0].parent
manifest = json.loads(matches[0].read_text())
for name, digest in manifest['files'].items():
    assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == digest, name
sys.path.insert(0, str(DATA))
from entropy_rerank import prepare, pair_score, aggregate, rerank, selftest
assert selftest()
print('RDKit', rdkit.__version__, '| source integrity checked | 8 deterministic checks passed')
