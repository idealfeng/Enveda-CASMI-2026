"""Audit frozen panel artifacts and graph coverage without scoring candidates."""
from pathlib import Path
import csv
import hashlib
import json
import sys
from collections import Counter
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from validation.metric import identity
from scripts.run_network_production_20261117 import FIELDS
P = ROOT / 'runs/network_followup_20261117/panel'
O = Path(__file__).resolve().parent
def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
manifest = read(P / 'manifest.json')
for name, expected in manifest['artifact_sha256'].items():
    assert sha(P / name) == expected, name
truth = list(csv.DictReader((P / 'truth.csv').open(encoding='utf-8-sig')))
ids = {r['molecule_id'] for r in truth}
official = {r['official_identity'] for r in truth}
assert len(truth) == len(ids) == len(official) == 200
assert all(identity(r['smiles']) == r['official_identity'] for r in truth)
splits = read(ROOT / 'runs/validation_pilot_v2_20261104/frozen_splits.json')
locked = {r['official_identity'] for r in splits['cross_final_locked']}
old = {r['official_identity'] for r in csv.DictReader((ROOT / 'runs/validation_pilot_v2_20261104/truth.csv').open(encoding='utf-8-sig'))}
assert not official & (old | locked)
split = read(P / 'evaluation_split.json')
dev, hold = set(split['development_ids']), set(split['holdout_ids'])
assert len(dev) == 160 and len(hold) == 40 and not dev & hold and dev | hold == ids
test, control = pd.read_parquet(P / 'test.parquet'), pd.read_parquet(P / 'queries.parquet')
assert list(test.columns) == FIELDS and len(test) == len(control) == 1008
assert set(test.molecule_id) == ids and set(control.molecule_id) == ids
assert control.source_row.is_unique
exclude = pd.read_parquet(P / 'class2_exclusion_rows.parquet')
dups = pd.read_parquet(P / 'query_duplicate_exclusion_rows.parquet')
assert set(control.source_row).issubset(exclude.source_row)
assert set(control.source_row).issubset(dups.source_row)
assert len(exclude) == manifest['reference_exclusion_rows'] == 24495
assert set(read(P / 'class2_exclusion_keys.json')['blocked_official_identities']) == official
graph = read(P / 'graph/summary.json')
assert graph['query_test_sha256'] == sha(P / 'test.parquet')
nodes = {r['molecule_id']: r for r in csv.DictReader((P / 'graph/nodes.csv').open(encoding='utf-8'))}
assert set(nodes) == ids
coverage = []
for panel in ('np', 'cross', 'all'):
    for label, selected in (('development', dev), ('holdout', hold), ('all', ids)):
        rows = [r for r in truth if r['molecule_id'] in selected and (panel == 'all' or r['panel'] == panel)]
        coverage.append(dict(panel=panel, split=label, n=len(rows),
            supported=sum(nodes[r['molecule_id']]['with_supported_spectrum'] == 'True' for r in rows),
            with_neighbors=sum(int(nodes[r['molecule_id']]['degree']) > 0 for r in rows)))
result = dict(status='passed_frozen_panel_and_graph_audit', artifact_sha_checked=len(manifest['artifact_sha256']),
    manifest_sha256=sha(P / 'manifest.json'), queries=200, spectra=1008,
    locked_and_old48_disjoint=True, split160_40=True, official_schema_exact=True,
    selected_rows_covered_by_both_masks=True, coverage=coverage,
    runtime_reference_masks_verified=False, models_executed=False, efficacy_measured=False,
    caveat='Holdout has only four nodes with neighbors; cannot establish stable network generalization.')
(O / 'verification.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
text = ['# 冻结面板与真实图核查', '',
    '200个官方身份、1008张谱，全部排除旧48和锁定250；160开发/40保留。已核所有冻结artifact SHA、官方输入列、查询行与参考mask覆盖。参考mask仅准备完成，尚未证明生产运行时生效。', '',
    '| 来源 | 划分 | N | 有支持谱 | 有邻居 |', '| --- | --- | ---: | ---: | ---: |']
for row in coverage:
    text.append(f"| {row['panel']} | {row['split']} | {row['n']} | {row['supported']} | {row['with_neighbors']} |")
text += ['', '真实图80条边、44个有邻居节点、156个孤立节点；最大连通分量32个节点。只读观测谱，无候选分数或效益指标。',
    '邻居集中NP；保留40中只有4个有邻居，不足以用一次保留集净分宣称稳定泛化。孤立查询继续保留全部分母，不为连边或收益换题。', '']
(O / 'AUDIT.md').write_text('\n'.join(text), encoding='utf-8')
print(json.dumps({'status': result['status'], 'queries': 200, 'spectra': 1008, 'coverage': coverage}))
