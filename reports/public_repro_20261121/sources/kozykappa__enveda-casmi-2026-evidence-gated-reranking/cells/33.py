# ===== v15 · safety net, then every audit and report the layers wrote =====
# The answer file must satisfy the submission rules (header, every molecule_id of the sample once and in order, no empty
# field, 1-25 distinct non-empty guesses). If the final file fails, the newest snapshot that passes is used instead.
def _v15_valid(path):
    f = pd.read_csv(path, dtype=str, keep_default_na=False)
    assert list(f.columns) == ['molecule_id', 'smiles'], 'columns'
    assert f.molecule_id.tolist() == SAMPLE_IDS and f.molecule_id.is_unique, 'molecule ids'
    lists = f.smiles.str.split(';')
    assert lists.map(len).between(1, 25).all(), 'list length'
    assert lists.map(lambda a: all(x.strip() for x in a) and len(set(a)) == len(a)).all(), 'empty or repeated guess'
    return f


try:
    _v15_final = _v15_valid(ROOT / 'submission.csv')
    print('SAFETY NET: final answer file valid', f'({len(_v15_final)} rows, median',
          int(_v15_final.smiles.str.count(';').add(1).median()), 'guesses)')
except Exception as _v15_exc:
    print('SAFETY NET: final answer file invalid ->', repr(_v15_exc)[:200])
    for _tag, _path in reversed(SNAPS):
        try:
            _v15_valid(_path)
            shutil.copyfile(_path, ROOT / 'submission.csv')
            print('SAFETY NET: restored snapshot', _tag)
            break
        except Exception:
            continue
    else:
        assert not IS_RERUN, 'no valid answer file in the scoring rerun'
        shutil.copyfile(COMP / 'sample_submission.csv', ROOT / 'submission.csv')
        print('SAFETY NET: sample file written (commit run)')

print(f'session time {(time.time() - NB_T0) / 3600:.2f} h | snapshots: ' + ', '.join(t for t, _ in SNAPS))
if len(SNAPS) >= 2:      # how many lists / leaders each step changed (snapshot i -> snapshot i+1 -> final)
    _v15_chain = [(t, pd.read_csv(p, dtype=str, keep_default_na=False).smiles.tolist()) for t, p in SNAPS]
    _v15_chain.append(('final', pd.read_csv(ROOT / 'submission.csv', dtype=str, keep_default_na=False).smiles.tolist()))
    for (_ta, _a), (_tb, _b) in zip(_v15_chain, _v15_chain[1:]):
        _ch = sum(x != y for x, y in zip(_a, _b))
        _t1 = sum(x.split(';')[0] != y.split(';')[0] for x, y in zip(_a, _b))
        print(f'  {_ta:>18} -> {_tb:<18} lists changed {_ch:4d} | rank 1 changed {_t1:3d}')

import json as _json
from pathlib import Path as _Path
for _p in sorted(_Path('/kaggle/working').glob('*.json')):
    if any(k in _p.name for k in ('audit', 'report', 'status', 'decisions')):
        try:
            print(_p.name, '->', _json.dumps(_json.loads(_p.read_text()))[:400])
        except Exception as _e:
            print(_p.name, '-> unreadable:', repr(_e)[:120])