"""Audit fresh components in the exact spectral union with the two design panels."""

from collections import Counter
import csv
from pathlib import Path
import sys
import time

import pandas as pd
import rdkit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.network_followup_audit_20261117 import GRAPH_COLUMNS, SOURCE_PIN, original_source
from scripts.prepare_gate_validation_panel_20261121 import HISTORY, OUT, require
from scripts.prepare_network_panel_20261117 import read, save, sha
from validation.metric import assert_official_rdkit


def kernel(frame):
    source = original_source()
    start = source.index('    t0 = time.time(); sp =')
    spectra = source.index('    SP = {}')
    graph_end = source.index('    z = lambda v:')
    body = source[source.index('    import glob'):start]
    context = ('def _audit_spectra(te):\n' + body
               + '    L = set(te.molecule_id.astype(str))\n'
               + '    TAU = .6\n' + source[spectra:graph_end] + '    return E\n')
    namespace = {}
    exec(compile(context, '<locked_spectrum_projection>', 'exec'), namespace)
    return namespace['_audit_spectra'](frame)


def main():
    started = time.monotonic()
    require(rdkit.__version__ == assert_official_rdkit(), 'Wrong official RDKit runtime')
    output = ROOT / 'reports/network_gate_validation_20261121/component_independence.json'
    require(not output.exists(), 'Preserve existing graph overlap audit')
    manifest = read(OUT / 'manifest.json')
    fresh_path = OUT / 'test.parquet'
    component_path = OUT / 'graph/nodes.csv'
    edge_path = OUT / 'graph/edges.csv'
    require(sha(fresh_path) == manifest['artifact_sha256'][fresh_path.name],
            'Fresh spectrum binding differs')
    require(sha(component_path) == manifest['artifact_sha256']['graph/nodes.csv'],
            'Fresh graph node binding differs')
    require(sha(edge_path) == manifest['artifact_sha256']['graph/edges.csv'],
            'Fresh graph edge binding differs')
    with component_path.open(encoding='utf-8', newline='') as handle:
        nodes = list(csv.DictReader(handle))
    fresh = pd.read_parquet(fresh_path, columns=GRAPH_COLUMNS)
    fresh_ids = set(fresh['molecule_id'])
    history_frames, pins = [], {}
    for label, folder in zip(('old200', 'old189'), HISTORY[1:]):
        path = folder / 'queries.parquet'
        digest = sha(path)
        require(digest == read(folder / 'manifest.json')['artifact_sha256'][path.name],
                'Historical spectrum binding differs')
        history = pd.read_parquet(path, columns=GRAPH_COLUMNS)
        history['molecule_id'] = 'history_' + label + '_' + history['molecule_id'].astype(str)
        history_frames.append(history)
        pins[path.relative_to(ROOT).as_posix()] = digest
    history = pd.concat(history_frames, ignore_index=True)
    keys = set(history['molecule_id'])
    require(not fresh_ids & keys, 'Cross-audit identifiers must be disjoint')
    union = kernel(pd.concat((fresh, history), ignore_index=True))
    with edge_path.open(encoding='utf-8', newline='') as handle:
        induced = {(row['source'], row['target']): float(row['weight']) for row in csv.DictReader(handle)}
    require({(mid, other): weight for mid in fresh_ids for other, weight in union.get(mid, ())
             if other in fresh_ids and mid < other} == induced,
            'Union graph failed induced-edge parity on frozen fresh node set')
    edges = [dict(fresh_molecule_id=new, historical_molecule_id=old, weight=float(weight))
             for new in sorted(fresh_ids) for old, weight in union.get(new, ()) if old in keys]
    touched = {edge['fresh_molecule_id'] for edge in edges}
    connected = [row for row in nodes if int(row['degree']) > 0]
    fresh_comp = {row['molecule_id']: row['component_id'] for row in nodes}
    union_comp, union_rows = {}, []
    for mid in sorted(fresh_ids | keys):
        if mid in union_comp:
            continue
        stack, members = [mid], set()
        while stack:
            current = stack.pop()
            if current in members:
                continue
            members.add(current)
            union_comp[current] = len(union_rows)
            stack.extend(other for other, _ in union.get(current, ()) if other not in members)
        new, old = members & fresh_ids, members & keys
        new_components = sorted({fresh_comp[item] for item in new}, key=int)
        union_rows.append(dict(union_component_id=len(union_rows),
                               fresh_component_ids=new_components,
                               fresh_count=len(new), old_count=len(old),
                               bridges_fresh_components_through_history=bool(old and len(new_components) > 1)))
    components = []
    by_component = {}
    for row in nodes:
        by_component.setdefault(row['component_id'], []).append(row['molecule_id'])
    for component, mids in sorted(by_component.items(), key=lambda item: int(item[0])):
        scope = [union_rows[union_comp[mid]] for mid in mids]
        require(all(item == scope[0] for item in scope), 'Fresh component splits in graph union')
        components.append(dict(component_id=component, fresh_size=len(mids), fresh_ids=mids,
                               direct_historical_edges=sum(edge['fresh_molecule_id'] in mids for edge in edges),
                               strictly_separated=not scope[0]['old_count'], **scope[0]))
    isolated_components = {row['component_id'] for row in components if row['strictly_separated']}
    separated = [row['molecule_id'] for row in nodes if row['component_id'] in isolated_components]
    separated_connected = [row['molecule_id'] for row in connected if row['component_id'] in isolated_components]
    output.parent.mkdir(parents=True, exist_ok=True)
    save(output, dict(status='completed_frozen_spectral_overlap_audit', seed=manifest['seed'],
                      source='Exact original Rogers graph on fresh, old 200 and old 189 nonlocked spectra',
                      graph_threshold=.6, minimum_matched_peaks=6, original_source_sha256=SOURCE_PIN,
                      source_sha256=sha(__file__), fresh_query_sha256=sha(fresh_path),
                      fresh_graph_nodes_sha256=sha(component_path), fresh_graph_edges_sha256=sha(edge_path),
                      panel_manifest_sha256=sha(OUT / 'manifest.json'), historical_queries_sha256=pins,
                      fresh_queries=len(fresh_ids), historical_queries=len(keys),
                      cross_edges=len(edges), cross_edges_by_historical_panel=dict(Counter(
                          edge['historical_molecule_id'].split('_', 2)[1] for edge in edges)),
                      touched_fresh_queries=len(touched),
                      touched_fresh_connected_components=sorted({row['component_id'] for row in connected
                                                                  if row['component_id'] not in isolated_components}, key=int),
                      strictly_separated_fresh_ids=sorted(separated),
                      strictly_separated_connected_ids=sorted(separated_connected),
                      bridged_union_component_ids=[row['union_component_id'] for row in union_rows
                                                     if row['bridges_fresh_components_through_history']],
                      per_fresh_component=components, cross_edge_rows=edges,
                      old_donors_used_in_predictions=False, locked_queries_used=False,
                      no_predictions_or_labels_read=True, seconds=time.monotonic() - started))
    print(f'{len(edges)} cross edges; {len(separated_connected)} strictly separated connected queries')


if __name__ == '__main__':
    main()
