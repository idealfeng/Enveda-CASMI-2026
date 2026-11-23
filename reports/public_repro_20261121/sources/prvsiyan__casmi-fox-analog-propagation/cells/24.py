import hashlib, pandas as pd
if str(WORK) not in sys.path:
    sys.path.insert(0, str(WORK))
from foxnet import core, pipeline

INPUTS = Path('/kaggle/input')
def find_competition(root):
    for name in ('competitions/enveda-CASMI26-molecule-id-mass-spectra', 'enveda-CASMI26-molecule-id-mass-spectra',
                 'enveda-casmi26-molecule-id-mass-spectra'):
        folder = root / name
        if all((folder / f).is_file() for f in ('train.parquet', 'test.parquet', 'sample_submission.csv')):
            return folder
    for cand in sorted(root.rglob('sample_submission.csv'), key=lambda p: len(str(p))):
        folder = cand.parent
        if (folder / 'test.parquet').is_file() and (folder / 'train.parquet').is_file():
            return folder
    raise FileNotFoundError('attach the competition data')
COMP = find_competition(INPUTS)
_ids = pd.read_parquet(COMP / 'test.parquet', columns=['spectrum_id']).spectrum_id.astype(str)
VISIBLE_SIGNATURE = '654e030e4173780e945252b4a5adf70b'
IS_RERUN = bool(os.getenv('KAGGLE_IS_COMPETITION_RERUN')) or \
    hashlib.md5(','.join(sorted(_ids)).encode()).hexdigest() != VISIBLE_SIGNATURE
ORDER = pd.read_csv(COMP / 'sample_submission.csv', dtype=str).molecule_id.tolist()
ctx = core.RunContext(work=WORK, inputs=INPUTS, comp=COMP, order=ORDER, rerun=IS_RERUN, started=FOX_T0,
                      settings={'COMMIT_MODE': COMMIT_MODE})
plan = pipeline.Plan(frozen_b64=FROZEN_B64, frozen_sha256=FROZEN_SHA256, model_pins=MODEL_PINS,
                     commit_mode=COMMIT_MODE, **FOX_PLAN)
print('mode:', 'scoring rerun' if IS_RERUN else f'commit ({COMMIT_MODE})', '| molecules:', len(ORDER))
FOX = pipeline.Run(ctx, plan)
# Bound this visible smoke; the hidden rerun uses the pipeline's own guards.
if not IS_RERUN:
    import signal
    signal.alarm(2400)
FOX.run()
for name, seconds, status in FOX.timings:
    print(f'{name:<22s} {status:<9s} {seconds:8.1f} s')