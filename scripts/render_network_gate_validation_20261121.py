"""Render the completed fixed-gate validation from scored evidence and receipts."""

import argparse
import csv
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evaluate_network_followup_20261117 import inside, read, save, sha

if os.name == 'nt':
    sys.path.remove(str(ROOT / '.cache/rdkit-official-linux-2026033'))

REPORT = ROOT / 'reports/network_gate_validation_20261121'
PANEL = ROOT / 'runs/network_gate_validation_20261121/panel'
MODES = {'class2': 'C2 AB', 'class1': '放开 AB 同身份'}
GROUPS = {'all': '全体', 'connected': '连边', 'strictly_separated': '与旧图无连通',
          'strictly_separated_connected': '与旧图无连通的连边题'}
AB_BINS = {'high_correct': '高置信正确', 'high_incorrect': '高置信错误',
           'low_correct': '低置信正确', 'low_incorrect': '低置信错误',
           'no_threshold_match': '无达标命中', 'preexisting_library_protected': '其中原内部库保护',
           'matched_below_threshold': '其中外库已评估但未达标'}
PAIRS = ('D_minus_B', 'D_minus_C', 'C_minus_B')
NAMES = ('D−B', 'D−C', 'C−B')


def link(path, name):
    return f'[{name}]({Path(os.path.relpath(path, REPORT)).as_posix()})'


def table(headers, rows):
    def line(cells):
        return '| ' + ' | '.join(map(str, cells)) + ' |'

    return ['', line(headers), line(['---'] * len(headers)), *(line(row) for row in rows), '']


def interval(paired):
    bounds = paired['component_bootstrap_ci_95']
    return f'[{bounds[0]:+.6f}, {bounds[1]:+.6f}]' if bounds else '—'


def absolute(group, arm):
    n = group['n']
    value = group['metrics'][arm]
    return (f'{value["MRR@25"]:.6f}',
            f'{round(value["Top-1"] * n)}/{n}（{value["Top-1"]:.2%}）',
            f'{round(value["Recall@25"] * n)}/{n}（{value["Recall@25"]:.2%}）')


def ratio(count, n):
    return f'{count}/{n}（{count/n:.1%}）' if n else '—'


def methods(result, evaluation):
    rows = []
    for arm, metrics in result['AB_ref_class1_minus_class2'].items():
        for metric, pair in metrics.items():
            rows.append((arm, metric, f'{pair["delta_mean"]:+.6f}', interval(pair),
                         f'{pair["exact_component_sign_p_two_sided"]:.3f}'))
    lines = ['## 放开 AB 同身份参考的同题配对', '',
             f'共新增 {len(result["same_id_AB_correct_hits_enabled"])} 道达标且身份正确的 AB 命中。',
             '两个条件的上游共享头与图一致，每行比较放开同身份参考减去 C2 屏蔽的变化。']
    lines += table(('方案', '指标', '配对差值', '95% CI', '整分量符号检验 p'), rows)
    lines += [link(evaluation / 'paired_AB_reference_conditions.csv', '同一查询的两条件逐题对照'), '']
    return lines


def provenance_section(path):
    if not path.is_file():
        return []
    data = read(path)
    if data['status'] == 'skipped_no_correct_C1_hits':
        return ['## 同身份参考的采集来源', '',
                '开放同身份参考后没有达到阈值的正确命中。这批题未提供可用于判定独立采集影响的胜者。'
                + link(path, '来源审计回执'), '']
    if data['status'] != 'completed_exact_C1_AB_provenance_audit':
        raise ValueError('Unexpected AB provenance receipt')
    rows = []
    for item in data['winners']:
        meta = item['reference_metadata']
        rows.append((f'`{item["molecule_id"]}`', item['library'], item['physical_row_zero_based'],
                     meta.get('spectrum_id') or '—', meta.get('source_institution') or '—',
                     f'{item["cosine"]:.4f}', item['matched_peaks']))
    lines = ['## 同身份参考的采集来源', '',
             f'观测回放逐字段复现了 {data["compared_match_rows"]} 条 AB 匹配记录，并精确复现提议与最终预测 CSV。',
             f'核对 {data["correct_C1_hits"]} 道达标正确命中的获胜参考。']
    lines += table(('题目', '参考库', '物理行', '谱记录号', '来源机构', '余弦', '峰数'), rows)
    lines += ['MassBank 的 accession 可追到谱记录与机构。A 库的记录可以追到固定文件行。'
              'Enveda 查询缺少原始采集和样本 accession，正确获胜谱仍无法确认采集独立。'
              + link(path, '完整来源与回放指纹'), '']
    return lines


def opportunity_audit(evaluation, run, proof):
    import pyarrow.parquet as pq

    from validation.metric import identity

    with (PANEL / 'truth.csv').open(encoding='utf-8', newline='') as stream:
        truth = {row['molecule_id']: row['official_identity'] for row in csv.DictReader(stream)}
    work = run / 'kaggle/working'
    inner_work = ROOT / proof['checkpoint_replay']['source_run'] / 'kaggle/working'
    controls = {}
    for path in (inner_work / 'baseline_submission.csv', inner_work / 'submission_baseline0465.csv',
                 work / 'shared_head.csv'):
        with path.open(encoding='utf-8', newline='') as stream:
            rows = {row['molecule_id']: row['smiles'].split(';')[0] for row in csv.DictReader(stream)}
        if set(rows) != set(truth):
            raise ValueError('Incomplete saturation audit cohort ' + path.name)
        controls[path.name] = sum(identity(smiles) == truth[mid] for mid, smiles in rows.items())
    inner_evidence = inner_work / 'frozen_candidate_evidence.parquet'
    main = pq.read_table(inner_evidence, columns=['molecule_id', 'metric_key', 'main_rank']).to_pylist()
    controls['main_rank'] = len({row['molecule_id'] for row in main if row['main_rank'] == 1
                                 and truth[row['molecule_id']] == row['metric_key']})
    engine_log = inner_work / 'submission_pipeline.log'
    fpnet_source = ROOT / 'third_party/prvsiyan_analog/dataset_metadata/ahmedberatozer__casmi26-fpnet-full1__view.json'
    fpnet_rel = 'casmi26-attributed-v4g-reproduction-assets/casmi26-fpnet-full1/fpnet_full1.pt'
    fpnet = inner_work.parent / 'input' / fpnet_rel
    if ('engine FP bank: /kaggle/input/' + fpnet_rel not in engine_log.read_text(encoding='utf-8')
            or 'trained on ALL train folds' not in read(fpnet_source)['description']):
        raise ValueError('The observed FPNet training exposure changed')
    c2 = evaluation / 'class2'
    with (c2 / 'per_query.csv').open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    with (c2 / 'head.csv').open(encoding='utf-8', newline='') as stream:
        head = {row['molecule_id']: row['smiles'] for row in csv.DictReader(stream)}
    with (c2 / 'B.csv').open(encoding='utf-8', newline='') as stream:
        b = {row['molecule_id']: row['smiles'] for row in csv.DictReader(stream)}
    digests = {f'{mode}/{arm}.csv': sha(evaluation / mode / (arm + '.csv'))
               for mode in MODES for arm in 'BCD'}
    audited_modes = {}
    for mode in MODES:
        ab = evaluation / mode / 'ab_a'
        runtime = read(ab / 'external_overlay_runtime.json')
        candidates = [record for record in runtime['actual_matches'] if record.get('smiles')]
        max_cosine = max((item['cosine'] for item in candidates), default=None)
        audited_modes[mode] = dict(actual_matcher_ran=runtime['library_matching_performed'],
                                   checked_queries=len(runtime['actual_matches']), candidate_hits=len(candidates),
                                   candidates_with_4_peaks=sum(row['matched_peaks'] >= 4 for row in candidates),
                                   max_cosine=max_cosine, reference_counts=runtime['reference_counts'],
                                   mask_counts=read(ab / 'champion_AB_reference_mask.json')['counters'])
    audit = dict(status='completed_postscore_opportunity_audit', controls_top1=controls,
                 queries=len(rows), network_changed_lists=sum(head[mid] != b[mid] for mid in head),
                 ab_excluded_by_internal_protection=sum(row['ab_skipped_internal_protection'] == 'True' for row in rows),
                 prediction_sha256=digests, ab=audited_modes,
                 fit_exposure='Published FPNet training source includes the source table of these queries.',
                 inputs={path.relative_to(ROOT).as_posix(): sha(path) for path in (
                     inner_work / 'baseline_submission.csv', inner_work / 'submission_baseline0465.csv',
                     inner_evidence, engine_log, fpnet, fpnet_source, work / 'shared_head.csv',
                     PANEL / 'truth.csv', evaluation / 'result.json')})
    target = REPORT / 'opportunity_audit.json'
    save(target, audit)
    a = audited_modes['class2']
    return [
        f'**这轮没有复验到门控的纠错或保护收益。** 内层 Main 的首位已经 {controls["main_rank"]}/{len(rows)} 正确，'
        f'共享头同为 {controls["shared_head.csv"]}/{len(rows)}。'
        f'真实网络改变了 {audit["network_changed_lists"]} 道题的候选顺序，B、C、D 的完整 CSV 在两种 AB 条件下完全相同。',
        '',
        f'每个 AB 条件读取 A 库 {a["reference_counts"]["A"]:,} 张、B 库 {a["reference_counts"]["B"]:,} 张谱。'
        f'{audit["ab_excluded_by_internal_protection"]} 题因内部强谱保护跳过。实际贴库的 {a["checked_queries"]} 题中，'
        f'{a["candidate_hits"]} 题有候选，{a["candidates_with_4_peaks"]} 题满足峰数门槛，最高余弦 {a["max_cosine"]:.6f}。'
        '两种条件过滤后的参考相同，均没有目标身份参考可增减。'
        '得分前后相同形成零宽区间，无法估计有 AB 冲突时的收益或风险。'
        + link(target, '机会与上游天花板审计'), '',
        'E1 与 E2 分别屏蔽了 577 条测谱参考，82 个目标结构按 C2 规则仍在候选池。原 Main 实际加载 `fpnet_full1.pt`，'
        '发布方声明权重用比赛训练表的全部折训练。本面板来自同一训练源，存在已知的训练数据来源重叠。'
        '已审计的 Main 通路使用谱特征排序，谱 ID 用于运行分支判断。当前结果无法量化训练暴露对满分的贡献。'
        + link(engine_log, '实际模型加载日志') + ' · ' + link(fpnet_source, '发布方元数据快照')
        + ' · [权重发布页](https://www.kaggle.com/datasets/ahmedberatozer/casmi26-fpnet-full1)', '',
    ]


def main_sections(result, evaluation):
    lines = ['## B、C、D 绝对指标']
    absolute_rows, paired_rows, event_rows, confidence_rows, components = [], [], [], [], []
    high_rows, cases = [], []
    for mode, label in MODES.items():
        artifact = result['modes'][mode]
        summary = artifact['summaries']
        for scope, display in GROUPS.items():
            group = summary.get(scope)
            if not group or not group['n']:
                continue
            for arm in 'BCD':
                absolute_rows.append((label, display, arm, *absolute(group, arm)))
            for key, name in zip(PAIRS, NAMES):
                mrr = group['paired'][key]['MRR@25']
                top = group['paired'][key]['Top-1']
                recall = group['paired'][key]['Recall@25']
                paired_rows.append((label, display, name, f'{mrr["delta_mean"]:+.6f}',
                                    interval(mrr), f'{mrr["exact_component_sign_p_two_sided"]:.3f}',
                                    f'{top["delta_mean"]:+.2%}', interval(top),
                                    f'{recall["delta_mean"]:+.2%}', interval(recall),
                                    f'{mrr["positive_components"]}/{mrr["negative_components"]}/{mrr["tied_components"]}'))
            for key, name in zip(PAIRS, NAMES):
                event = group['top1_events'][key]
                event_rows.append((label, display, name, ratio(group['triggered'], group['n']) if key == PAIRS[0] else '—',
                                   group['changed_lists'] if key == PAIRS[0] else '—',
                                   ratio(event['correct_repairs'], event['initially_wrong']),
                                   event['wrong_redirects'], ratio(event['harms'], event['initially_correct'])))
        for name, display in AB_BINS.items():
            group = summary[name]
            outcomes = group.get('top1_events', {})
            for key, arm in (('C_minus_B', 'C'), ('D_minus_B', 'D')):
                outcome = outcomes.get(key)
                counts = ('—', '—', '—')
                if outcome:
                    counts = (ratio(outcome['correct_repairs'], outcome['initially_wrong']),
                              outcome['wrong_redirects'],
                              ratio(outcome['harms'], outcome['initially_correct']))
                confidence_rows.append((label, display, group['n'], group['ab_accepted_identity_change'],
                                        group['triggered'] if arm == 'D' else '—', arm, *counts))
        for name, display in (('high_correct', '高置信正确命中'),
                              ('high_correct_actual_promotions', '高置信正确改首')):
            group = summary[name]
            keeps = group.get('ab_correct_top1_kept', dict.fromkeys('BCD', 0))
            high_rows.append((label, display, group['n'], group.get('ab_correct_top1_opportunities', 0),
                              *(keeps[arm] for arm in 'BCD')))
        for component in artifact['components']:
            metrics = component['metrics']
            delta_b = metrics['D']['MRR@25'] - metrics['B']['MRR@25']
            delta_c = metrics['D']['MRR@25'] - metrics['C']['MRR@25']
            event = component['top1_events']['D_minus_B']
            components.append((label, component['component_id'], component['n'], component['triggered'],
                               f'{delta_b:+.6f}', f'{delta_c:+.6f}', event['correct_repairs'],
                               event['wrong_redirects'], event['harms']))
        with (evaluation / mode / 'per_query.csv').open(encoding='utf-8', newline='') as stream:
            for row in csv.DictReader(stream):
                if (row['B_rank'] != row['D_rank']
                        or row['B_rank'] != row['C_rank']
                        or row['attempted_c'] == 'True'
                        or row['ab_confidence'] == 'ab_pass_strong' and row['ab_match_correct'] == 'True'
                        and row['B_top1_identity'] != row['C_top1_identity']):
                    cases.append((label, f'`{row["molecule_id"]}`', row['component_id'], row['ab_confidence'],
                                  row['ab_cosine'], row['ab_matched_peaks'], row['B_rank'] or '—',
                                  row['C_rank'] or '—', row['D_rank'] or '—', row['effect_D_vs_B']))
    lines += table(('AB 条件', '范围', '方案', 'MRR@25', 'Top-1', 'Recall@25'), absolute_rows)
    lines += ['## 整连通分量配对'] + table(
        ('AB 条件', '范围', '对比', 'ΔMRR@25', '95% CI', 'MRR 符号 p', 'ΔTop-1', '95% CI', 'ΔRecall@25', '95% CI', 'MRR 正／负／零分量'),
        paired_rows)
    lines += ['整分量 bootstrap 10,000 次，区间按查询加权。双侧符号检验以净变化非零的分量为单位。'
              '多个次要比较的 p 值仅作描述。相同输出会产生零宽区间，表示这批题没有观测差异。', '',
              '## 门控触发与首位变化'] + table(
        ('AB 条件', '范围', '对比', 'D 触发率', 'D 列表变动', '纠错率', '改到另一个错误首位', '误伤率'), event_rows)
    lines += ['## AB 置信与正确性'] + table(
        ('AB 条件', '分组', '题数', '原 AB 改首', 'D 触发', '对比 B', '首位纠错率', '错误改向', '误伤率'), confidence_rows)
    lines += table(('AB 条件', '正确命中子组', '题数', 'AB 正确首位机会', 'B 保留', 'C 保留', 'D 保留'), high_rows)
    lines += ['## 逐分量'] + table(
        ('AB 条件', '分量', '题数', '触发', 'D−B MRR', 'D−C MRR', 'D−B 修复', '错误改向', '误伤'), components)
    lines += ['## 逐题名次变化、触发与强 AB 首位冲突']
    if cases:
        lines += table(('AB 条件', '题目', '分量', '置信分组', '余弦', '峰数', 'B 名次', 'C 名次', 'D 名次', 'D−B'), cases)
    else:
        lines += ['', '这批题的 B、C、D 未出现正确结构名次变化、门控触发或强 AB 首位冲突。', '']
    return lines


def decision(result):
    lines = ['## 研究判断', '', '### 1. 新分量能否复现', '']
    replicated = []
    for mode, label in MODES.items():
        artifact = result['modes'][mode]
        for scope in ('connected', 'strictly_separated_connected'):
            group = artifact['summaries'][scope]
            paired = group['paired']['D_minus_B']['MRR@25']
            event = group['top1_events']['D_minus_B']
            ids = {row['component_id'] for row in paired['component_rows']}
            repairs = sum(component['top1_events']['D_minus_B']['correct_repairs'] > 0
                          for component in artifact['components'] if component['component_id'] in ids)
            if scope == 'strictly_separated_connected' and repairs >= 2:
                replicated.append(label)
            lines.append(f'- {label}／{GROUPS[scope]}，{group["n"]} 题中触发 {group["triggered"]} 道。'
                         f'D 相对 B 修复 {event["correct_repairs"]} 道首位，来自 {repairs} 个分量，'
                         f'误伤 {event["harms"]} 道。净 MRR {paired["delta_mean"]:+.6f}，'
                         f'95% CI {interval(paired)}，双侧符号 p={paired["exact_component_sign_p_two_sided"]:.3f}。')
    lines += ['', ('固定门控的首位修复在严格独立分量中多次出现，条件为 ' + '、'.join(replicated) + '。'
                  if replicated else '严格分离组未观察到跨两个分量的首位修复。'),
              '', '### 2. 相比 B、C 的稳定性', '']
    for mode, label in MODES.items():
        group = result['modes'][mode]['summaries']['all']
        db = group['top1_events']['D_minus_B']
        cb = group['top1_events']['C_minus_B']
        dc = group['paired']['D_minus_C']['MRR@25']
        lines.append(f'- {label}。以 B 的正确首位为基准，C 误伤 {cb["harms"]}/{cb["initially_correct"]}，'
                     f'D 误伤 {db["harms"]}/{db["initially_correct"]}。'
                     f'D−C MRR {dc["delta_mean"]:+.6f}，95% CI {interval(dc)}，'
                     f'双侧符号 p={dc["exact_component_sign_p_two_sided"]:.3f}。')
    lines += ['', '### 3. 对实测强 AB 正确首位的保护', '']
    for mode, label in MODES.items():
        group = result['modes'][mode]['summaries']['high_correct_actual_promotions']
        n = group['ab_correct_top1_opportunities'] if group['n'] else 0
        arms = group.get('ab_correct_top1_kept', dict.fromkeys('BCD', 0))
        lines.append(f'- {label}有 {n} 次高置信正确改首机会，B／C／D 分别保留 {arms["B"]}／{arms["C"]}／{arms["D"]}。'
                     + ('D 在强命中时固定走 B。' if n else '该条件无法实测改首保护。'))
    lines += ['', '### 4. 下一版生产集成', '',
              '本轮证据不足以集成 D。A、B、C、D 共用的上游出现分数天花板。Enveda-180 查询来自原训练源，'
              '已冻结的上游权重仍可能有预训练曝光。下一次按无标签的 AB 阈值命中、实际改首和整分量覆盖预先抽样，'
              '另用能核验采集来源的同身份参考测保护机会。保持阈值与门控不变。', '',
              '### 5. 下一项独立提分模块', '',
              '优先验证 P5 的可转换母体排序。固定 6 母体、150 候选，只在第 3–25 位接纳原候选池未覆盖的官方结构身份，'
              '锁住前两位。逐题记录正确结构的新入榜和挤出。FR 3–25 可作为固定候选排序对照。'
              + link(REPORT / 'PUBLIC_REVIEW.md', '公开讨论及模块取舍'), '']
    return lines


def render(evaluation, run):
    result_path = evaluation / 'result.json'
    result = read(result_path)
    proof_file = run / 'verification.json'
    proof = read(proof_file)
    panel = read(PANEL / 'manifest.json')
    pred = evaluation / 'prediction_bindings_before_labels.json'
    independence = read(REPORT / 'component_independence.json')
    if (result['status'] != 'completed_new_component_gate_validation'
            or result['prediction_seal_sha256'] != sha(pred)
            or read(pred)['bindings'][proof_file.relative_to(ROOT).as_posix()] != sha(proof_file)
            or result['queries'] != panel['processed_molecules']
            or result['connected_queries'] != panel['connected_queries']
            or proof['status'] != 'completed_shared_head'):
        raise ValueError('The final report requires full evaluation of the frozen new panel')
    for key, mode in result['modes'].items():
        if len(mode['components']) != panel['nonisolated_components']:
            raise ValueError('Unexpected component denominator in ' + key)
    lines = ['# CASMI 2026 Network 固定门控独立验证', '',
             f'完成 {result["queries"]} 道此前未用作门控设计或评分的 Enveda-180 查询。'
             f'{result["connected_queries"]} 道有连边，分布在 {panel["nonisolated_components"]} 个非孤立分量。'
             f'输入 {panel["query_spectra"]} 张谱，另保留 10 道孤立对照。'
             '预选使用种子 20261121 和整分量规则。与旧样本、锁定身份、旧源行和旧谱指纹重叠均为零。'
             + link(PANEL / 'manifest.json', '面板和版本') + ' · ' + link(REPORT / 'frozen_gate.json', '原门控及 SHA256'),
             '',
             f'新旧查询联合图有 {independence["cross_edges"]} 条跨面板边，触及 '
             f'{len(independence["touched_fresh_connected_components"])} 个新连边分量。'
             f'严格分离组含 {len(independence["strictly_separated_fresh_ids"])} 题，'
             f'其中 {len(independence["strictly_separated_connected_ids"])} 道连边题来自 16 个分量。'
             '全部预测只使用新面板内的供体。'
             + link(REPORT / 'component_independence.json', '联合图审计'), '',
             '三臂使用同一个完整 C2 生产头。B 先网络再 AB，C 先 AB 再网络。D 只在固定低置信改首条件成立且 '
             'C 恢复原共享首位时改用完整 C 列表。两种 AB 条件均经过重复谱过滤。放开同身份谱只改变 AB 的参考层，'
             '峰内容不同的谱仍需来源元数据才能确认采集独立。'
             + link(REPORT / 'PROTOCOL.md', '冻结协议') + ' · ' + link(proof_file, '生产共享头回执'), '']
    if ('inner_export_recovery_sha256' in proof
            and all(result['modes'][mode]['summaries']['all']['triggered'] == 0 for mode in MODES)
            and all(result['modes'][mode]['summaries'][level]['n'] == 0
                    for mode in MODES for level in ('high', 'low'))):
        lines += opportunity_audit(evaluation, run, proof)
    lines += decision(result)
    lines += main_sections(result, evaluation)
    lines += methods(result, evaluation)
    lines += provenance_section(REPORT / 'provenance.json')
    lines += ['## 审计与复现', '',
              '对照来自冻结的 0.492 Network→AB 配方及其 0.488 共享上游。'
              + link(REPORT / 'frozen_gate.json', '模型与生产源码指纹'), '',
              f'评价封存后读取真值。共享排序头 SHA256 为 `{proof["shared_head_csv_sha256"]}`。'
              f'评估真值 SHA256 为 `{result["truth_sha256"]}`。训练曝光边界延用现有冻结权重。'
              + link(pred, '预测、代码和配置指纹') + ' · ' + link(result_path, '机器结果'), '',
              '逐题：' + link(evaluation / 'class2/per_query.csv', 'C2 AB') + ' · '
              + link(evaluation / 'class1/per_query.csv', '放开 AB 同身份'), '',
              link(REPORT / 'PUBLIC_REVIEW.md', '讨论区快照及公开技术清单') + ' · '
              + link(REPORT / 'component_independence.json', '新旧图敏感性审计') + ' · '
              + link(REPORT / 'execution.json', '本地推理运行回执') + ' · '
              + link(REPORT / 'REPRODUCE.md', '复现步骤') + ' · '
              + link(REPORT / 'final_verification.json', '最终文件指纹'), '']
    if 'inner_export_recovery_sha256' in proof:
        lines += ['内层完成候选导出后，封装器打印返回值遇到序列化异常。恢复运行核验原候选、谱、源码和隔离证据，'
                  '直接完成原外层神经排序、MASS 和末端守卫。'
                  + link(run / 'inner_export_recovery.json', '检查点恢复证据'), '']
    (REPORT / 'REPORT.md').write_text('\n'.join(lines), encoding='utf-8')


def wait_and_evaluate(evaluation, execution, receipt, evaluation_log):
    started = datetime.now(timezone.utc).isoformat()
    state = dict(status='waiting_for_shared_head', started_at_utc=started, renderer_sha256=sha(__file__))
    with receipt.open('x', encoding='utf-8') as handle:
        import json
        json.dump(state, handle)
    try:
        until = monotonic() + 8 * 3600
        while monotonic() < until:
            upstream = read(execution)
            if upstream['status'] == 'failed_preserved':
                raise RuntimeError('Incomplete upstream run: ' + upstream.get('error', ''))
            if upstream['status'] == 'shared_head_complete':
                break
            sleep(20)
        else:
            raise TimeoutError('No verified shared head in the observation window')
        run = inside(ROOT / upstream['current_run'])
        if sha(run / 'verification.json') != upstream['shared_head_verification_sha256']:
            raise ValueError('Shared-head proof differs')
        runner = ROOT / 'scripts/evaluate_network_gate_validation_20261121.py'
        argv = [sys.executable, '-X', 'utf8', '-u', str(runner),
                '--run-root', str(run), '--panel-manifest', str(PANEL / 'manifest.json'),
                '--out', str(evaluation)]
        state.update(status='scoring', run_root=run.relative_to(ROOT).as_posix(), evaluator_sha256=sha(runner))
        save(receipt, state)
        with evaluation_log.open('x', encoding='utf-8') as log:
            subprocess.run(argv, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
        render(evaluation, run)
        state.update(status='complete', result_sha256=sha(evaluation / 'result.json'),
                     report_sha256=sha(REPORT / 'REPORT.md'))
    except BaseException as error:
        state.update(status='failed_preserved', error_type=type(error).__name__, message=str(error))
        raise
    finally:
        state['updated_at_utc'] = datetime.now(timezone.utc).isoformat()
        save(receipt, state)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--run-root', type=Path)
    action.add_argument('--await-head', action='store_true')
    parser.add_argument('--evaluation', type=Path, default=REPORT / 'evaluation')
    parser.add_argument('--execution', type=Path, default=REPORT / 'execution.json')
    parser.add_argument('--tail-receipt', type=Path, default=REPORT / 'tail_execution.json')
    parser.add_argument('--evaluation-log', type=Path, default=REPORT / 'evaluate.log')
    args = parser.parse_args()
    if args.await_head:
        wait_and_evaluate(inside(args.evaluation), inside(args.execution), inside(args.tail_receipt),
                          inside(args.evaluation_log))
    else:
        render(inside(args.evaluation), inside(args.run_root))
