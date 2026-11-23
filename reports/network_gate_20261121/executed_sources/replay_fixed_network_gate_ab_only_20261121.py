"""Stress the fixed gate by relaxing only external AB's identity-family mask."""

from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import importlib.util
from pathlib import Path
import shutil
import sys

import rdkit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import champion_reference_masks_20261115 as masks
from scripts.evaluate_fixed_network_gate_20261121 import (
    INDEP, REPORT, RUNS, by_id, render, route_fixed_gate, score_cohort, write_rows,
)
from scripts.evaluate_independent_network_20261118 import (
    PANEL, fixed_graph, local_path, seal, verify_original_network,
)
from scripts.evaluate_network_followup_20261117 import check_equal, csv_rows, inside, read, save, sha
from scripts.replay_network_neighbor_shuffle_20261118 import prediction_csv, replay_ab, rerank
from validation.metric import assert_official_rdkit

RUN = RUNS / 'panel_189_class2_r2'
OLD_AB = RUN / 'AB_once'
AB_HELPER = 'external_library_overlay_20261109.py'
AB_FUNCTION = 'alex_v12_external_function.py'
HELPER_PIN = 'a31c55a2958139cbeea948ea4d11fa32eb40e3d3d7b0bac157f6d0fdc51025db'
FUNCTION_PIN = '9ceaa95ddda0fb304758c9acd7dd1f256c528fcb4a8304c0152f8b6d8e3e3e76'


def run_c1_ab(out, query, head_path, work, ids, archived, sealed):
    ab = out / 'ab_a'
    ab.mkdir()
    config_path = ab / 'configuration.json'
    save(config_path, dict(reference_mode='class1', work_root=str(ab), queries_file=str(query),
                           inference_queries_file=str(query)))
    seal(sealed, config_path)
    for name, pin in ((AB_HELPER, HELPER_PIN), (AB_FUNCTION, FUNCTION_PIN)):
        source = seal(sealed, OLD_AB / 'p2s_code' / name, pin)
        shutil.copyfile(source, ab / name)
        seal(sealed, ab / name, pin)
    evidence = work / 'frozen_candidate_evidence.parquet'
    shutil.copyfile(evidence, ab / evidence.name)
    seal(sealed, ab / evidence.name, sha(evidence))
    shutil.copyfile(head_path, ab / 'submission.csv')
    spec = importlib.util.spec_from_file_location('_ab_only_class1', ab / AB_HELPER)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    masks.install_ab_observer_filter(config_path, helper)
    old_runtime, old_mask = archived
    files = [dict(file=name, **{key: row[key] for key in ('ref', 'version', 'bytes', 'sha256')})
             for name, row in old_runtime['libraries'].items()]
    args = (ab, query.parent.parent, query, True, ids, read(work / 'guarded_tail_audit.json'),
            ab / AB_FUNCTION, FUNCTION_PIN, files)
    print('Running frozen AB matcher with the query-duplicate mask and C1 external references', flush=True)
    with (ab / 'matching.log').open('w', encoding='utf-8') as stream, redirect_stdout(stream):
        runtime = helper.run(*args)
        audit = helper.audit(*args, 'class1_ab_only_controlled_stress', sha(REPORT / 'AB_ONLY_PROTOCOL.md'))
    mask_receipt = read(ab / 'champion_AB_reference_mask.json')
    check_equal(mask_receipt['reference_mode'], 'class1', 'external C1 mask selected')
    check_equal(mask_receipt['status'], 'runtime_reference_filter_observed', 'external mask audit')
    check_equal(mask_receipt['query_signature_count'], old_mask['query_signature_count'], 'same query signatures')
    for source in ('A', 'B'):
        before, after = old_mask['counters'], mask_receipt['counters']
        for event in ('considered', 'query_content_removed'):
            key = f'{source}_{event}'
            check_equal(after.get(key, 0), before.get(key, 0), 'matched mask policy for ' + key)
        check_equal(after.get(f'{source}_target_identity_removed', 0), 0, 'no C1 identity exclusion')
        check_equal(runtime['reference_counts'][source],
                    old_runtime['reference_counts'][source] + before.get(f'{source}_target_identity_removed', 0),
                    'only the C2 identity mask was relaxed')
    for name, pin in (('external_overlay_runtime.json', audit['runtime_report_sha256']),
                      ('submission.csv', audit['csv_sha256']),
                      ('submission_external_control.csv', sha(head_path)),
                      ('external_overlay_audit.json', None), ('champion_AB_reference_mask.json', None),
                      ('submission_external_proposed.csv', None), ('champion_AB_mask_install.json', None)):
        seal(sealed, ab / name, pin)
    return runtime, ab, mask_receipt


def evaluate(out):
    assert_official_rdkit()
    out.mkdir(parents=True, exist_ok=False)
    archive_path = INDEP / 'prediction_bindings_before_labels.json'
    archived = read(archive_path)['bindings']
    sealed = {}

    def frozen(path):
        return seal(sealed, path, archived[path.relative_to(ROOT).as_posix()])

    helpers = ('evaluate_fixed_network_gate_20261121.py', 'evaluate_independent_network_20261118.py',
               'evaluate_network_followup_20261117.py', 'replay_network_neighbor_shuffle_20261118.py',
               'network_followup_audit_20261117.py', 'network_component_statistics_20261118.py')
    for path in (archive_path, Path(__file__), REPORT / 'PROTOCOL.md', REPORT / 'AB_ONLY_PROTOCOL.md',
                 ROOT / 'validation/metric.py', *(ROOT / 'scripts' / name for name in helpers)):
        seal(sealed, path)
    config = read(frozen(RUN / 'configuration.json'))
    proof = read(frozen(RUN / 'verification.json'))
    check_equal(proof['status'], 'completed_shared_head', 'frozen production head completed')
    check_equal(config['reference_mode'], 'class2', 'upstream remains C2')
    work = local_path(config['work_root'])
    head_path = frozen(work / 'shared_head.csv')
    check_equal(proof['shared_head_csv_sha256'], sha(head_path), 'verified shared C2 head')
    for name in ('frozen_candidate_evidence.parquet', 'guarded_tail_audit.json'):
        frozen(work / name)
    ids = config['active_ids']
    check_equal(len(set(ids)), 189, 'frozen cohort')
    head = prediction_csv(head_path, ids)
    b_pre = prediction_csv(frozen(INDEP / 'B_pre_AB.csv'), ids)
    query = frozen(local_path(config['inference_queries_file']))
    old_runtime = read(frozen(OLD_AB / 'external_overlay_runtime.json'))
    old_mask = read(frozen(OLD_AB / 'champion_AB_reference_mask.json'))
    old_install = read(frozen(OLD_AB / 'champion_AB_mask_install.json'))
    seal(sealed, Path(masks.__file__), old_install['source_script_sha256'])
    for ref in old_runtime['libraries'].values():
        seal(sealed, local_path(ref['path']), ref['sha256'])

    graph, connected, components = fixed_graph(query, sealed)
    for path, digest in sealed.items():
        if path in archived:
            check_equal(digest, archived[path], 'archived dependency: ' + path)
    actual_donors = {mid: mid for mid in connected}
    check_equal(rerank(head, graph, actual_donors), b_pre, 'exact original B network input')
    runtime, ab, mask_receipt = run_c1_ab(out, query, head_path, work, ids, (old_runtime, old_mask), sealed)
    matches = by_id(runtime['actual_matches'])
    a = prediction_csv(ab / 'submission.csv', ids)
    proposals, accepted = replay_ab(head, matches)
    check_equal(proposals, prediction_csv(ab / 'submission_external_proposed.csv', ids), 'real A proposal parity')
    check_equal(a, accepted, 'real A validity guard parity')
    b_proposed, b = replay_ab(b_pre, matches)
    c = rerank(a, graph, actual_donors)
    seal(sealed, verify_original_network(a, c, query, out / 'C_original_network'))
    predictions = dict(head=head, A=a, B=b, C=c)
    nodes = {mid: dict(degree=len(graph[mid]), component_id=components[mid]) for mid in ids}
    rows = route_fixed_gate(ids, predictions, nodes, runtime, {})
    for name, values in {**predictions, 'B_proposed': b_proposed}.items():
        path = out / f'{name}.csv'
        write_rows(path, ('molecule_id', 'smiles'),
                   ({'molecule_id': mid, 'smiles': raw} for mid, raw in values.items()))
        seal(sealed, path)
    decisions = out / 'routing.csv'
    write_rows(decisions, tuple(rows[0]), rows)
    seal(sealed, decisions)
    save(out / 'prediction_bindings_before_labels.json',
         dict(status='predictions_sealed', rdkit=rdkit.__version__, ab_reference_mode='class1',
              shared_head_reference_mode='class2', bindings=sealed))

    manifest = read(frozen(PANEL / 'manifest.json'))
    truth = PANEL / 'truth.csv'
    truth_pin = manifest['artifact_sha256']['truth.csv']
    check_equal(sha(truth), truth_pin, 'frozen nonlocked 189 truth')
    results = score_cohort(rows, predictions, by_id(csv_rows(truth)))
    routed = [r for r in rows if r['gate_arm'] == 'C']
    write_rows(out / 'per_query.csv', tuple(rows[0]), rows)
    for path, digest in sealed.items():
        check_equal(sha(ROOT / path), digest, 'sealed input or prediction remains unchanged')
    save(out / 'result.json', dict(status='completed_class1_ab_only_controlled_stress',
                                  truth_sha256=truth_pin, results=results, switched=routed,
                                  ab_reference_counts=runtime['reference_counts'], mask=mask_receipt))
    label = '189 C2 共享头 + C1 AB'
    render(out, {label: results}, {label: routed},
           scope_note=('此压力测试沿用 189 道发现题的 C2 共享头和谱图，仅放开 AB 处的同身份外部参考。'
                       '两库仍按原 float32 与量化规范排除重复查询谱。谱内容不同可以降低重复风险，采集独立性需独立元数据。'
                       '这是固定上游的 AB 参考条件对照。模型的上游仍是 C2，先前也已查看过这些发现题。'))
    summary = results['all']
    print('Controlled AB-C1 stress n', summary['n'], 'opted C', summary['opted_C'],
          'G−B MRR', summary['comparisons']['G_minus_B']['MRR@25']['delta_mean'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=REPORT / 'ab_only_stress')
    evaluate(inside(parser.parse_args().out))
