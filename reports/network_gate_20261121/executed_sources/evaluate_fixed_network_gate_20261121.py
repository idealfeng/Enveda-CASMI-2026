"""Replay the fixed low-confidence AB rescue gate using three frozen CASMI tails."""

from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path
import sys

import numpy as np
import rdkit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evaluate_network_followup_20261117 import check_equal, csv_rows, inside, read, save, sha
from scripts.network_component_statistics_20261118 import classify_ab_confidence, summarize_paired
from validation.metric import assert_official_rdkit, first_correct_rank, identity, parse_guesses

REPORT = ROOT / 'reports/network_gate_20261121'
RUNS = ROOT / 'runs/network_followup_20261117'
HIST = ROOT / 'reports/network_followup_20261117'
INDEP = ROOT / 'reports/network_followup_20261118/evaluation'
ARMS = ('A', 'B', 'C', 'G')
STRONG = 'ab_pass_strong'
LOW = 'ab_pass_moderate'


def write_rows(path, fields, rows):
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def by_id(rows):
    indexed = {row['molecule_id']: row for row in rows}
    check_equal(len(indexed), len(rows), 'unique molecule IDs')
    return indexed


def head_identity(raw):
    key = identity(parse_guesses(raw)[0])
    if key is None:
        raise ValueError('Invalid first candidate in frozen input')
    return key


def choose_tail(level, head_key, a_key, c_key):
    return 'C' if level == LOW and a_key != head_key and c_key == head_key else 'B'


def load_frozen(name, run, evaluation, truth, sealed):
    independent = name == 'independent_189_c2'
    seal_path = evaluation / 'prediction_bindings_before_labels.json'
    sealed[seal_path] = sha(seal_path)
    source = read(seal_path)['bindings']

    def check(path, expected=None):
        path = inside(path)
        pin = source[path.relative_to(ROOT).as_posix()] if expected is None else expected
        digest = sha(path)
        check_equal(digest, pin, str(path))
        sealed[path] = digest
        return path

    completed_path = evaluation / ('result.json' if independent else 'evaluation.json')
    completed = read(completed_path)
    check_equal(completed['status'], 'completed_independent_c2_evaluation' if independent else
                'completed_official_identity_diagnostic', 'prior evaluation completed')
    sealed[completed_path] = sha(completed_path)
    truth_pin = completed['truth_sha256']
    runtime_path = run / ('AB_once' if independent else 'tails/A') / 'external_overlay_runtime.json'
    runtime = read(check(runtime_path))
    check_equal(runtime['status'], 'applied', 'real guarded AB completed')
    check_equal(runtime['library_matching_performed'], True, 'real AB matching occurred')
    check_equal(runtime['original_function_sha256'],
                '9ceaa95ddda0fb304758c9acd7dd1f256c528fcb4a8304c0152f8b6d8e3e3e76',
                'original AB matcher')
    paths = {arm: evaluation / f'{arm}.csv' if independent else run / f'tails/{arm}/submission.csv'
             for arm in ('A', 'B', 'C')}
    paths['head'] = evaluation / 'head.csv' if independent else run / 'tails/A/submission_external_control.csv'
    predictions = {}
    for arm, path in paths.items():
        check(path)
        predictions[arm] = {mid: row['smiles'] for mid, row in by_id(csv_rows(path)).items()}
    check_equal(sha(paths['head']), runtime['control_sha256'], 'AB input frozen head')
    check_equal(sha(paths['A']), runtime['output_sha256'], 'AB accepted A')
    graph = RUNS / 'independent_graph_preview_20261118_r2/graph' if independent else run / 'graph'
    nodes = by_id(csv_rows(check(graph / 'nodes.csv')))
    ids = list(predictions['head'])
    check_equal(len(ids), 189 if independent else 200, 'frozen cohort size')
    for arm, values in predictions.items():
        check_equal(list(values), ids, arm + ' prediction row order')
    check_equal(set(nodes), set(ids), 'graph cohort')
    splits = {}
    if not independent:
        frozen_split = read(check(truth.parent / 'evaluation_split.json'))
        splits = {**dict.fromkeys(frozen_split['development_ids'], 'development'),
                  **dict.fromkeys(frozen_split['holdout_ids'], 'holdout')}
        check_equal(set(splits), set(ids), 'frozen evaluation split')
    rows = route_fixed_gate(ids, predictions, nodes, runtime, splits)
    return rows, predictions, truth_pin


def route_fixed_gate(ids, predictions, nodes, runtime, splits):
    matches = by_id(runtime['actual_matches'])
    details = by_id(runtime['details'])
    check_equal(set(details), set(ids), 'AB accepted decision cohort')
    if not set(matches).issubset(details):
        raise ValueError('AB match outside the cohort')
    levels = classify_ab_confidence(
        [matches.get(mid, {}).get('cosine') for mid in ids],
        [matches.get(mid, {}).get('matched_peaks') for mid in ids],
        has_match=np.array([bool(matches.get(mid, {}).get('smiles')) for mid in ids]),
    )
    rows = []
    for mid, level in zip(ids, levels):
        hit = matches.get(mid, {})
        check_equal(bool(level in (LOW, STRONG)), hit.get('above_threshold', False), 'AB threshold parity')
        keys = {arm: head_identity(predictions[arm][mid]) for arm in ('head', 'A', 'C')}
        chosen = choose_tail(level, keys['head'], keys['A'], keys['C'])
        identity_change = keys['A'] != keys['head']
        if identity_change and not details[mid]['accepted_top1_changed']:
            raise ValueError('AB runtime did not accept its changed first candidate')
        rows.append(dict(
            molecule_id=mid, evaluation_split=splits.get(mid, 'hypothesis_generating'),
            degree=int(nodes[mid]['degree']), component_id=nodes[mid]['component_id'],
            ab_confidence=str(level), ab_cosine=hit.get('cosine'), ab_matched_peaks=hit.get('matched_peaks'),
            ab_match_identity=identity(hit['smiles']) if hit.get('above_threshold') else None,
            actual_ab_changed_identity=identity_change,
            c_restored_head_identity=keys['C'] == keys['head'], gate_arm=chosen,
            gate_changed_list=predictions[chosen][mid] != predictions['B'][mid],
        ))
    predictions['G'] = {r['molecule_id']: predictions[r['gate_arm']][r['molecule_id']] for r in rows}
    return rows


def metric_value(rank, metric):
    if metric == 'MRR@25':
        return 1.0 / rank if rank else 0.0
    return float(rank == 1 if metric == 'Top-1' else rank is not None)


def score_cohort(rows, predictions, truth, prior_ranks=None):
    check_equal(set(truth), set(predictions['G']), 'frozen truth cohort')
    if prior_ranks is not None:
        check_equal(set(prior_ranks), set(truth), 'previous A/B/C rank cohort')
    for row in rows:
        mid = row['molecule_id']
        target = truth[mid]
        check_equal(identity(target['smiles']), target['official_identity'], 'official truth identity')
        row['ab_match_correct'] = row['ab_match_identity'] == target['official_identity']
        for arm in ARMS:
            result = first_correct_rank(target['official_identity'], predictions[arm][mid])
            row[arm + '_rank'] = result
            if arm != 'G' and prior_ranks is not None:
                check_equal('' if result is None else str(result), prior_ranks[mid][arm + '_rank'],
                            f'frozen {arm} rank parity for {mid}')
    metrics = ('MRR@25', 'Top-1', 'Recall@25')
    values = {metric: {arm: np.array([metric_value(row[arm + '_rank'], metric) for row in rows])
                       for arm in ARMS} for metric in metrics}
    components = [row['component_id'] for row in rows]
    groups = {
        'all': lambda r: True,
        'connected': lambda r: r['degree'] > 0,
        'holdout_40': lambda r: r['evaluation_split'] == 'holdout',
        'holdout_connected': lambda r: r['evaluation_split'] == 'holdout' and r['degree'] > 0,
        'low_actual_AB_flip': lambda r: r['ab_confidence'] == LOW and r['actual_ab_changed_identity'],
        'strong_correct_AB_hit': lambda r: r['ab_confidence'] == STRONG and r['ab_match_correct'] and r['A_rank'] == 1,
        'strong_correct_AB_flip': lambda r: r['ab_confidence'] == STRONG
        and r['ab_match_correct'] and r['actual_ab_changed_identity'] and r['A_rank'] == 1,
        'gate_triggered': lambda r: r['gate_arm'] == 'C',
    }
    results = {}
    for group, include in groups.items():
        mask = np.array([include(row) for row in rows], dtype=bool)
        if not mask.any():
            continue
        subset = [row for row, keep in zip(rows, mask) if keep]
        results[group] = dict(
            n=len(subset), opted_C=sum(r['gate_arm'] == 'C' for r in subset),
            changed_lists=sum(r['gate_changed_list'] for r in subset),
            absolute={arm: {metric: float(values[metric][arm][mask].mean()) for metric in metrics} for arm in ARMS},
            comparisons={f'G_minus_{before}': {
                metric: summarize_paired(values[metric]['G'], values[metric][before], components, mask=mask)
                for metric in metrics
            } for before in ('B', 'C')},
        )
    return results


def render(out, results, routed, scope_note=None, additional_links=()):
    def link(label, path):
        target = Path(os.path.relpath(path, out)).as_posix()
        return f'[{label}]({target})'

    lines = [
        '# 固定 AB 门控回放', '',
        '选择 C 的条件为低置信 AB 实际改首，且 C 的首位恢复共享头的官方结构身份。',
        '其余题保留 B 的完整候选列表。所有阈值沿用原协议。',
        '门控使用匹配余弦、共享头及三臂预测，评估标签在选臂落盘后才读取。',
        '表中的 G 指门控臂。' + link('门控协议', REPORT / 'PROTOCOL.md'), '',
        '## 全体结果', '',
        '| 面板 | 题数 | 切 C / 列表变动 | MRR@25 B / C / G | 首位 B / C / G | Recall@25 B / C / G | G−B MRR@25 | 95% 整分量区间 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]

    def line(label, block):
        n = block['n']
        absolute = block['absolute']
        contrast = block['comparisons']['G_minus_B']['MRR@25']
        score = ' / '.join(f'{absolute[a]["MRR@25"]:.6f}' for a in ('B', 'C', 'G'))
        top1 = ' / '.join(str(round(absolute[a]['Top-1'] * n)) for a in ('B', 'C', 'G'))
        recall = ' / '.join(str(round(absolute[a]['Recall@25'] * n)) for a in ('B', 'C', 'G'))
        lo, hi = contrast['component_bootstrap_ci_95']
        return (f'| {label} | {n} | {block["opted_C"]} / {block["changed_lists"]} | {score} | '
                f'{top1} | {recall} | {contrast["delta_mean"]:+.6f} | [{lo:+.6f}, {hi:+.6f}] |')

    for label, block in results.items():
        lines.append(line(label, block['all']))
        for group, label_suffix in (('connected', '有连边'), ('holdout_40', '旧保留集'), ('holdout_connected', '旧保留集有连边')):
            if group in block:
                lines.append(line(f'{label} {label_suffix}', block[group]))

    lines += ['', '## 切换逐题', '',
              '| 面板 | 题目 | 余弦 / 峰数 | 分量 | B → C 名次 |',
              '|---|---|---:|---:|---:|']
    for label, rows in routed.items():
        for row in rows:
            lines.append(f'| {label} | `{row["molecule_id"]}` | {row["ab_cosine"]:.4f} / '
                         f'{row["ab_matched_peaks"]} | {row["component_id"]} | {row["B_rank"] or "—"} → {row["C_rank"] or "—"} |')
    lines += ['', '## 高置信正确 AB 的观察', '']
    for label, blocks in results.items():
        hits = blocks.get('strong_correct_AB_hit', {}).get('n', 0)
        flips = blocks.get('strong_correct_AB_flip', {}).get('n', 0)
        lines.append(f'- {label} 有 {hits} 道高置信正确 AB 命中，其中 {flips} 道实际改首。')
        for key, text in (('strong_correct_AB_hit', '全部命中'), ('strong_correct_AB_flip', '实际改首')):
            if key in blocks:
                block = blocks[key]
                n = block['n']
                correct = [round(block['absolute'][arm]['Top-1'] * n) for arm in ('B', 'C', 'G')]
                lines.append(f'  {text}组的 B / C / G 分别保留 {correct[0]} / {correct[1]} / {correct[2]} 道正确首位。')
    if scope_note is None:
        scope_note = ('189 题为提出规则的面板。历史 200 题的 C1 和 C2 使用同一批查询，历史保留集已在原实验中读回。'
                      '本轮估计重放差异和护栏机会，整分量区间为描述性结果。'
                      '当前同配方缓存只覆盖这两批查询和已用过的单题 canary。'
                      '189 面板冻结时已尝试当时筛选方案剩余的全部非锁定身份。')
    lines += ['', scope_note, '',
              ' · '.join([link('原 189 题分析', INDEP.parent / 'REPORT.md'),
                          link('原 200 题记录', HIST / 'RESUME_20261118.md'),
                          *additional_links, '[机器结果](result.json)',
                          '[预测与源码指纹](prediction_bindings_before_labels.json)'])]
    (out / 'REPORT.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=REPORT / 'replay')
    args = parser.parse_args()
    out = inside(args.out)
    assert_official_rdkit()
    out.mkdir(parents=True, exist_ok=False)
    specs = {
        'independent_189_c2': (RUNS / 'panel_189_class2_r2', INDEP, ROOT / 'runs/network_followup_20261118/panel/truth.csv'),
        'historical_200_c1': (RUNS / 'panel_class1_r3', HIST / 'panel_class1_evaluation', RUNS / 'panel/truth.csv'),
        'historical_200_c2': (RUNS / 'panel_class2_r2', HIST / 'panel_class2_evaluation', RUNS / 'panel/truth.csv'),
    }
    inputs = (Path(__file__), REPORT / 'PROTOCOL.md', ROOT / 'validation/metric.py',
              ROOT / 'scripts/network_component_statistics_20261118.py')
    sealed = {path: sha(path) for path in inputs}
    prepared = {}
    for name, (run, evaluation, truth_path) in specs.items():
        rows, predictions, truth_pin = load_frozen(name, run, evaluation, truth_path, sealed)
        prepared[name] = (rows, predictions, truth_pin)
        prediction_path = out / f'{name}_gate.csv'
        write_rows(prediction_path, ('molecule_id', 'smiles'),
                   ({'molecule_id': mid, 'smiles': raw} for mid, raw in predictions['G'].items()))
        sealed[prediction_path] = sha(prediction_path)
        decision_path = out / f'{name}_routing.csv'
        write_rows(decision_path, tuple(rows[0]), rows)
        sealed[decision_path] = sha(decision_path)
    save(out / 'prediction_bindings_before_labels.json',
         dict(status='predictions_sealed', rdkit=rdkit.__version__,
              bindings={path.relative_to(ROOT).as_posix(): pin for path, pin in sealed.items()}))

    results, routed, score_inputs = {}, {}, {}
    for name, (_, evaluation, truth_path) in specs.items():
        rows, predictions, truth_pin = prepared[name]
        check_equal(sha(truth_path), truth_pin, 'frozen truth file')
        old_path = evaluation / 'per_query.csv'
        old_ranks = by_id(csv_rows(old_path))
        score_inputs[name] = {path.relative_to(ROOT).as_posix(): sha(path)
                              for path in (truth_path, old_path)}
        results[name] = score_cohort(rows, predictions, by_id(csv_rows(truth_path)), old_ranks)
        routed[name] = [r for r in rows if r['gate_arm'] == 'C']
        write_rows(out / f'{name}_per_query.csv', tuple(rows[0]), rows)
    for path, pin in sealed.items():
        check_equal(sha(path), pin, 'sealed input or output unchanged')
    save(out / 'result.json', dict(status='completed_cached_gate_replay', results=results, switched=routed,
                                  score_input_sha256=score_inputs,
                                  evidence_scope='Retrospective 189 discovery panel and historical 200 C1/C2.'))
    render(out, results, routed)
    for name, blocks in results.items():
        summary = blocks['all']
        print(name, 'n', summary['n'], 'opted C', summary['opted_C'],
              'G−B MRR', summary['comparisons']['G_minus_B']['MRR@25']['delta_mean'])


if __name__ == '__main__':
    main()
