"""Observe the pinned public network without labels or algorithm changes.

The graph helper executes the original function prefix.  Candidate ranking is
not run by graph_from_test; query selection must be frozen before calling it.
"""
from pathlib import Path
import argparse
from collections import Counter
from contextlib import redirect_stdout
import csv
import hashlib
import io
import json
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'reports/public_review_20261116/network_audit/rogers_n1c_function.py'
SOURCE_PIN = '33153de76fccebe4ed2325bea7649573219e4cfb964483cd5c335ac7dc7e93b8'
GRAPH_COLUMNS = ['molecule_id', 'adduct', 'precursor_mz', 'ms2_mzs',
                 'ms2_normalized_intensities']


def _official_rdkit():
    if sys.platform.startswith('linux'):
        official_path = str(ROOT / '.cache/rdkit-official-linux-2026033')
        if official_path not in sys.path:
            sys.path.insert(0, official_path)
    import rdkit
    if rdkit.__version__ != '2026.03.3':
        raise ValueError('Network audit requires official RDKit 2026.03.3')
    return rdkit.__version__


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def original_source():
    source = SOURCE.read_text(encoding='utf-8')
    if hashlib.sha256(source.encode('utf-8')).hexdigest() != SOURCE_PIN:
        raise ValueError('Pinned normalized original network source differs')
    return source


def _inside(path):
    path = Path(path).resolve()
    if path == ROOT or not path.is_relative_to(ROOT):
        raise ValueError('Output paths must stay inside the D workspace')
    return path


def _save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n',
                          encoding='utf-8')


def _csv(path, columns, rows):
    with Path(path).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _graph_prefix(test_path):
    _official_rdkit()
    source = original_source()
    start = source.index('    t0 = time.time(); sp =')
    end = source.index('    from rdkit import Chem, DataStructs')
    cutoff = source.index('    z = lambda v:')
    # Only replace file discovery and the candidate-file setup.  Every
    # preprocessing, mcos, threshold, and edge construction statement below
    # is the exact pinned original source.  Dummy candidate strings merely
    # make every frozen query eligible for the original `m not in L` test.
    setup = (
        '    te = pd.read_parquet(test_path, columns=GRAPH_COLUMNS)\n'
        '    ids = te.molecule_id.astype(str).drop_duplicates().tolist()\n'
        '    L = {m: [] for m in ids}\n'
    )
    prefix = source[:start] + setup + source[end:cutoff]
    prefix += '    return SP, E, L, mcos, len(te)\n'
    prefix = prefix.replace(
        "def _n1c(work='/kaggle/working', inp='/kaggle/input', LAM=0.25, TAU=0.6):",
        'def _graph_only(test_path, TAU=0.6):', 1)
    scope = dict(GRAPH_COLUMNS=GRAPH_COLUMNS)
    exec(compile(prefix, str(SOURCE) + ':graph_prefix', 'exec'), scope)
    return scope['_graph_only'](str(test_path), TAU=.6)


def _write_graph(output_dir, SP, E, L, test_path, rows, elapsed):
    ids = sorted(L)
    component = {}
    component_rows = []
    for node in ids:
        if node in component:
            continue
        component_id = len(component_rows)
        stack, members = [node], []
        component[node] = component_id
        while stack:
            current = stack.pop()
            members.append(current)
            for other, _ in E.get(current, []):
                if other not in component:
                    component[other] = component_id
                    stack.append(other)
        component_rows.append(dict(component_id=component_id, nodes=len(members),
                                   molecule_ids=json.dumps(sorted(members))))
    edges = [dict(source=a, target=b, weight=float(w))
             for a in sorted(E) for b, w in E[a] if a < b]
    nodes = [dict(molecule_id=m, degree=len(E.get(m, [])),
                  component_id=component[m],
                  with_supported_spectrum=m in SP,
                  supported_adducts=';'.join(sorted(SP.get(m, {})))) for m in ids]
    _csv(output_dir / 'edges.csv', ['source', 'target', 'weight'], edges)
    _csv(output_dir / 'nodes.csv', ['molecule_id', 'degree', 'component_id',
                                  'with_supported_spectrum', 'supported_adducts'], nodes)
    _csv(output_dir / 'components.csv', ['component_id', 'nodes', 'molecule_ids'], component_rows)
    summary = dict(status='completed_pinned_graph_only',
        official_rdkit_version=_official_rdkit(),
        query_test_sha256=sha(test_path),
        source_normalized_utf8_sha256=SOURCE_PIN,
        projected_query_columns=GRAPH_COLUMNS,
        LAM=.35, TAU=.6, minimum_matched_peaks=6, edge_weight_power=4,
        neighbor_top_k=5, molecules=len(ids), input_rows=rows,
        with_spectra=len(SP), with_neighbors=len(E), edges=len(edges),
        isolated_nodes=sum(not E.get(m) for m in ids),
        connected_components=len(component_rows),
        component_sizes=sorted([r['nodes'] for r in component_rows], reverse=True),
        graph_density=(2 * len(edges) / (len(ids) * (len(ids) - 1))) if len(ids) > 1 else 0.,
        supported_adduct_groups=sum(len(v) for v in SP.values()),
        query_membership_uses_all_input_molecules=True,
        labels_read=False, candidate_predictions_read=False,
        efficacy_metrics_computed=False, full_production_executed=False,
        seconds=elapsed,
        schema=dict(nodes=['molecule_id', 'degree', 'component_id',
                           'with_supported_spectrum', 'supported_adducts'],
                    edges=['source', 'target', 'weight']))
    _save(output_dir / 'summary.json', summary)
    return summary


def graph_from_test(test_path, output_dir):
    """Write nodes/edges/components/summary from the exact original graph prefix.

    nodes.csv columns: molecule_id,degree,component_id,with_supported_spectrum,
    supported_adducts.  edges.csv columns: source,target,weight.  summary.json
    binds the exact input parquet bytes and normalized original source SHA.
    This API never loads truth and never writes a prediction CSV.
    """
    test_path = Path(test_path).resolve()
    output_dir = _inside(output_dir)
    if not test_path.is_file():
        raise FileNotFoundError(test_path)
    output_dir.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    SP, E, L, _, rows = _graph_prefix(test_path)
    return _write_graph(output_dir, SP, E, L, test_path, rows,
                        time.monotonic() - started)


def observe_network(work, inp, output_dir):
    """Run the original ranking with read-only callbacks on a working copy.

    Like the original, this writes work/submission.csv and its pre-network
    backup.  Callers must pass a new run's working copy, not frozen artifacts.
    The observation directory is new and must not exist already.
    """
    _official_rdkit()
    import numpy as np
    import pandas as pd
    import rdkit
    if rdkit.__version__ != '2026.03.3':
        raise ValueError('Ranking observation requires official RDKit 2026.03.3')
    work, inp, out = _inside(work), Path(inp).resolve(), _inside(output_dir)
    if any(part in ('submission', 'assets', 'produre1', 'produre2')
           for part in work.relative_to(ROOT).parts):
        raise ValueError('Observation only runs on non-frozen working copies')
    source_path = work / 'submission.csv'
    before = pd.read_csv(source_path, dtype=str, keep_default_na=False)
    if before.molecule_id.duplicated().any():
        raise ValueError('Duplicate query IDs in input predictions')
    if any(len([s for s in value.split(';') if s]) > 25 for value in before.smiles):
        raise ValueError('Input must already satisfy the production Top25 limit')
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    control_sha = sha(source_path)
    graph_capture, score_capture = {}, {}
    contribution_totals = {}
    contribution_columns = ['molecule_id', 'smiles', 'rank_before', 'neighbor_id',
        'spectral_similarity', 'edge_weight', 'contribution', 'neighbor_top5',
        'neighbor_candidate_tanimotos', 'neighbor_rank_weights']

    def capture_graph(L, SP, E, te, tp):
        if set(te.molecule_id.astype(str)) != set(L):
            raise ValueError('Prediction query IDs differ from the frozen test cohort')
        graph_capture.update(L=L, SP=SP, E=E, test_path=Path(tp[0]), rows=len(te))

    def capture_scores(m, lst, base, N, z, LAM):
        score_capture[m] = dict(base=np.array(base, copy=True), N=np.array(N, copy=True),
            z_base=np.array(z(base), copy=True), z_network=np.array(z(N), copy=True),
            combined=np.array(z(base) + LAM * z(N), copy=True))

    with (out / 'neighbor_contributions.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=contribution_columns)
        writer.writeheader()

        def capture_neighbor(m, i, c, b, w, lb, p, jf, fi, DataStructs):
            similarities = [float(DataStructs.TanimotoSimilarity(fi, fj))
                            if fj is not None else None for fj, _ in jf]
            amount = float(w ** 4 * sum(pp * sim for (_, pp), sim in zip(jf, similarities)
                                       if sim is not None))
            contribution_totals[(m, i)] = contribution_totals.get((m, i), 0.) + amount
            writer.writerow(dict(molecule_id=m, smiles=c, rank_before=i + 1,
                neighbor_id=b, spectral_similarity=float(w), edge_weight=float(w ** 4),
                contribution=amount, neighbor_top5=json.dumps(lb),
                neighbor_candidate_tanimotos=json.dumps(similarities),
                neighbor_rank_weights=json.dumps([float(x) for x in p])))

        source = original_source()
        marker = '    z = lambda v:'
        if source.count(marker) != 1:
            raise ValueError('Graph observation marker changed')
        source = source.replace(marker,
            '    _capture_graph(L, SP, E, te, tp)\n' + marker, 1)
        marker = "            o = np.argsort(-(z(base) + LAM * z(N)), kind='stable'); nl = [lst[i] for i in o]"
        if source.count(marker) != 1:
            raise ValueError('Candidate observation marker changed')
        source = source.replace(marker,
            '            _capture_scores(m, lst, base, N, z, LAM)\n' + marker, 1)
        marker = '                    N[i] += w ** 4 * sum(pp * DataStructs.TanimotoSimilarity(fi, fj) for fj, pp in jf if fj is not None)'
        if source.count(marker) != 1:
            raise ValueError('Neighbor observation marker changed')
        source = source.replace(marker, marker + '\n' +
            '                    _capture_neighbor(m, i, c, b, w, lb, p, jf, fi, DataStructs)', 1)
        marker = 'te = pd.read_parquet(tp[0]);'
        if source.count(marker) != 1:
            raise ValueError('Original test read marker changed')
        source = source.replace(marker, 'te = pd.read_parquet(tp[0], columns=GRAPH_COLUMNS);', 1)
        scope = dict(_capture_graph=capture_graph, _capture_scores=capture_scores,
                     _capture_neighbor=capture_neighbor, GRAPH_COLUMNS=GRAPH_COLUMNS)
        exec(compile(source, str(SOURCE) + ':read_only_observer', 'exec'), scope)
        log = io.StringIO()
        with redirect_stdout(log):
            scope['_n1c'](work=str(work), inp=str(inp), LAM=.35, TAU=.6)
        (out / 'stdout.log').write_text(log.getvalue(), encoding='utf-8')

    if not graph_capture:
        raise ValueError('Original network did not reach graph observation')
    after = pd.read_csv(source_path, dtype=str, keep_default_na=False)
    if before.molecule_id.tolist() != after.molecule_id.tolist():
        raise ValueError('Query order changed')
    candidate_rows, changed, top1_changed = [], 0, 0
    for old, new in zip(before.itertuples(index=False), after.itertuples(index=False)):
        m = str(old.molecule_id)
        old_list = [s for s in old.smiles.split(';') if s]
        new_list = [s for s in new.smiles.split(';') if s]
        if Counter(old_list) != Counter(new_list):
            raise ValueError('Network changed the raw candidate multiset')
        changed += old_list != new_list
        top1_changed += bool(old_list and new_list and old_list[0] != new_list[0])
        # Match duplicate strings by occurrence, preserving their original
        # order.  Normal production should already be identity-deduplicated.
        positions = {}
        for rank, smiles in enumerate(new_list, 1):
            positions.setdefault(smiles, []).append(rank)
        base = -np.log(np.arange(1, len(old_list) + 1))
        if len(base):
            z_base = (base - base.mean()) / (base.std() + 1e-9)
        else:
            z_base = base
        values = score_capture.get(m, dict(base=base, N=np.zeros(len(base)),
            z_base=z_base, z_network=np.zeros(len(base)), combined=z_base))
        degree = len(graph_capture['E'].get(m, []))
        for i, smiles in enumerate(old_list):
            if abs(float(values['N'][i]) - contribution_totals.get((m, i), 0.)) > 1e-12:
                raise ValueError('Observed neighbor contributions do not reproduce network support')
            candidate_rows.append(dict(molecule_id=m, smiles=smiles,
                rank_before=i + 1, rank_after=positions[smiles].pop(0),
                base_score=float(values['base'][i]), network_support=float(values['N'][i]),
                z_base=float(values['z_base'][i]), z_network=float(values['z_network'][i]),
                combined_score=float(values['combined'][i]), neighbor_count=degree,
                eligible_for_rerank=bool(degree and len(old_list) > 1)))
    _csv(out / 'candidate_scores.csv', ['molecule_id', 'smiles', 'rank_before', 'rank_after',
        'base_score', 'network_support', 'z_base', 'z_network', 'combined_score',
        'neighbor_count', 'eligible_for_rerank'], candidate_rows)
    graph_dir = out / 'graph'
    graph_dir.mkdir()
    graph = _write_graph(graph_dir, graph_capture['SP'], graph_capture['E'],
        graph_capture['L'], graph_capture['test_path'], graph_capture['rows'],
        time.monotonic() - started)
    summary = dict(status='completed_pinned_network_observation',
        source_normalized_utf8_sha256=SOURCE_PIN,
        observer_module_sha256=sha(Path(__file__)),
        query_test_sha256=graph['query_test_sha256'],
        control_sha256=control_sha, output_sha256=sha(source_path),
        LAM=.35, TAU=.6, changed_queries=changed, changed_top1=top1_changed,
        candidate_rows=len(candidate_rows), molecules=len(before),
        graph_directory='graph', graph=graph,
        labels_read=False, efficacy_metrics_computed=False,
        full_production_executed=False, source_algorithm_statements_unchanged=True,
        candidate_multisets_preserved=True, seconds=time.monotonic() - started)
    _save(out / 'summary.json', summary)
    return summary


def self_check(output_dir):
    """Use only existing tiny fixtures; exact CSV parity is an engineering check."""
    _official_rdkit()
    import pandas as pd
    import rdkit
    out = _inside(output_dir)
    out.mkdir(parents=True, exist_ok=False)
    results = {}
    for name in ('existing_production2', 'synthetic_edge_fixture'):
        prior = ROOT / 'runs/public_network_canary_20261117' / name
        folder = out / name
        observed, direct = folder / 'observed_work', folder / 'direct_work'
        observed.mkdir(parents=True)
        direct.mkdir()
        control = prior / 'working/network_control.csv'
        shutil.copy2(control, observed / 'submission.csv')
        shutil.copy2(control, direct / 'submission.csv')
        input_root = prior / 'input'
        actual = observe_network(observed, input_root, folder / 'observations')
        namespace = {}
        exec(compile(original_source(), str(SOURCE) + ':unchanged_control', 'exec'), namespace)
        log = io.StringIO()
        with redirect_stdout(log):
            namespace['_n1c'](work=str(direct), inp=str(input_root), LAM=.35, TAU=.6)
        (folder / 'direct_stdout.log').write_text(log.getvalue(), encoding='utf-8')
        if sha(observed / 'submission.csv') != sha(direct / 'submission.csv'):
            raise ValueError('Observed output differs byte-for-byte from original')
        graph = graph_from_test(input_root / 'test.parquet', folder / 'graph_only')
        observed_nodes = pd.read_csv(folder / 'observations/graph/nodes.csv')
        prefix_nodes = pd.read_csv(folder / 'graph_only/nodes.csv')
        observed_edges = pd.read_csv(folder / 'observations/graph/edges.csv')
        prefix_edges = pd.read_csv(folder / 'graph_only/edges.csv')
        if not observed_nodes.equals(prefix_nodes) or not observed_edges.equals(prefix_edges):
            raise ValueError('Graph-only prefix differs from full original graph')
        if name == 'synthetic_edge_fixture' and (graph['edges'] < 1 or actual['changed_top1'] < 1):
            raise ValueError('Fixture did not exercise nonzero edge and score consumption')
        if name == 'existing_production2' and (graph['edges'] != 0 or actual['changed_queries'] != 0):
            raise ValueError('Expected historical two-query no-op differs')
        results[name] = dict(edges=graph['edges'], changed_queries=actual['changed_queries'],
            changed_top1=actual['changed_top1'], exact_original_csv_bytes=True,
            graph_prefix_matches_full_original_graph=True,
            candidate_rows=actual['candidate_rows'])
    summary = dict(status='passed_read_only_observer_and_graph_parity', cases=results,
        official_rdkit_version=rdkit.__version__, source_normalized_utf8_sha256=SOURCE_PIN,
        observer_module_sha256=sha(Path(__file__)), labels_read=False,
        efficacy_metrics_computed=False, synthetic_fixture_not_effect_evidence=True,
        full_production_executed=False)
    _save(out / 'verification.json', summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--test', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--inp', type=Path)
    parser.add_argument('--self-check', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.self_check:
        result = self_check(args.out)
    elif args.work or args.inp:
        if not args.work or not args.inp:
            parser.error('--work and --inp are required together')
        result = observe_network(args.work, args.inp, args.out)
    else:
        if not args.test:
            parser.error('--test is required for graph-only execution')
        result = graph_from_test(args.test, args.out)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
