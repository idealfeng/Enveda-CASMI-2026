"""Render the completed independent C2 experiment from its evaluation and receipts."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'reports/network_followup_20261118/REPORT.md'
PAIRS = ('B-A', 'C-A', 'C-B')
METRICS = ('MRR@25', 'Top-1', 'Recall@25')
GROUPS = {'all': '全体', 'connected': '连边题', 'connected_minus_largest': '连边题去最大分量'}
CONFIDENCE = {'high': '高置信命中', 'low': '低置信命中', 'no_hit': '无可用命中'}
REASONS = {
    'hit_passed_guard': '通过 AB 合法性检查', 'hit_guard_rejected': 'AB 合法性回滚',
    'evaluated_below_threshold': 'AB 已查未达阈值', 'internal_protected': '内部库高置信保护',
    'other_not_evaluated': '其他未评估',
}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def inside(path):
    value = path.as_posix().replace('\\', '/')
    for prefix in ('/mnt/d/paper/casmi/', 'd:/paper/casmi/'):
        if value.casefold().startswith(prefix):
            path = ROOT / value[len(prefix):]
            break
    path = path.resolve(strict=True)
    path.relative_to(ROOT)
    return path


def link(path, label):
    relative = os.path.relpath(path, REPORT.parent).replace(os.sep, '/')
    return f'[{label}]({quote(relative, safe="/")})'


def table(headers, rows):
    yield '| ' + ' | '.join(headers) + ' |'
    yield '| ' + ' | '.join('---' for _ in headers) + ' |'
    for row in rows:
        yield '| ' + ' | '.join(str(x) for x in row) + ' |'


def section(lines, title, headers, rows):
    lines.extend(['', f'## {title}', '', *table(headers, rows)])


def signed(value):
    value = float(value)
    if abs(value) < .5e-6:
        return '0.000000'
    return f'{value:+.6f}'


def count(value, n):
    return f'{round(value * n)}/{n}'


def interval(bounds, *, difference=True):
    fmt = signed if difference else lambda value: f'{value:.6f}'
    return f'[{fmt(bounds[0])}, {fmt(bounds[1])}]' if bounds is not None else '—'


def pvalue(value):
    return '—' if value is None else f'{value:.4g}'


def top1_pair(gain, gain_n, loss, loss_n):
    repair = f'{gain}/{gain_n}' if gain_n else '—'
    harm = f'{loss}/{loss_n}' if loss_n else '—'
    return f'{repair} / {harm}'


def top1_rate(row):
    return top1_pair(row['top1_repairs'], row['repair_opportunities'],
                     row['top1_harms'], row['harm_opportunities'])


def ab_action(rows):
    correct = sum(row['head_rank'] == '1' for row in rows)
    repair = sum(row['head_rank'] != '1' and row['A_rank'] == '1' for row in rows)
    harm = sum(row['head_rank'] == '1' and row['A_rank'] != '1' for row in rows)
    return top1_pair(repair, len(rows) - correct, harm, correct)


def show_rank(rank):
    return str(rank) if rank is not None else '未入前 25'


def decision(group, adjusted, components, sensitivity, low_confidence):
    post = group['paired']['C-B']['MRR@25']
    top1 = group['top1_repair_harm']['C-B']
    delta_without_largest = sensitivity['paired']['C-B']['MRR@25']['delta_mean']
    if (post['delta_mean'] > 0 and adjusted['C-B'] <= .05 and post['positive_components'] > 1
            and delta_without_largest > 0 and top1['top1_repairs'] > top1['top1_harms']):
        return ('新面板支持继续验证后置网络。优先在另一批完整分量上复核同一顺序，'
                '同时检验高置信 AB 首位保护能否保留后置网络的净收益。正式替换要以独立复验和正式读回为依据。')
    if low_confidence['n'] and low_confidence['top1_repair_harm']['C-B']['top1_repairs'] > 0:
        return ('保留正式前置网络配方。优先验证一个固定的动态干预规则。'
                '仅当低置信 AB 实际改首，且后置网络把共享头的原首位恢复到第 1 时采用后置分支。'
                '按官方结构身份比较首位，其余题走生产前置分支。'
                '用新非锁定分量同时对照 B 和全量 C，分别报告首位净纠正、MRR 和 Recall@25。'
                '需要增加允许独立同身份谱的参考条件，验证保留正确高置信 AB 命中的效果。'
                '该规则由本轮案例提出，尚未在任何新样本上检验。')
    if post['delta_mean'] > 0:
        return ('保留正式前置网络配方。后置网络的正向点估计尚需跨分量复现。'
                '优先验证按 AB 置信度保留首位能否减少误伤，再用完整分量复核纠错是否保留。')
    if any(float(row['C-B_MRR@25']) > 1e-12 for row in components):
        return ('保留正式前置网络配方。下一条待验证假设是低置信 AB 改写才适合接受后置网络复核。'
                '冻结头、图、置信阈值和分量划分，要求弱命中纠错与强命中保留分别在独立分量上出现。')
    return ('保留正式前置网络配方，暂停全量后置。优先复核弱 AB 命中与连边证据是否在独立分量重叠，'
            '有足够的实际改写机会后再验证窄范围的按置信度后置。')


def render(run, evaluation):
    result_path = evaluation / 'result.json'
    result = read(result_path)
    proof_path = run / 'verification.json'
    proof = read(proof_path)
    config_path = run / 'configuration.json'
    config = read(config_path)
    ab_path = run / 'AB_once/verification.json'
    ab = read(ab_path)
    runtime_path = run / 'AB_once/external_overlay_runtime.json'
    runtime = read(runtime_path)
    mask_path = run / 'AB_once/champion_AB_reference_mask.json'
    mask_proof = read(mask_path)
    seal_path = evaluation / 'prediction_bindings_before_labels.json'
    seal = read(seal_path)
    if (result['status'] != 'completed_independent_c2_evaluation'
            or proof['status'] != 'completed_shared_head'
            or proof['full_parent_initialization_executed'] is not True
            or config['reference_mode'] != 'class2'
            or ab['status'] != 'completed_frozen_AB'
            or mask_proof['status'] != 'runtime_reference_filter_observed'
            or runtime['library_matching_performed'] is not True
            or seal['status'] != 'predictions_sealed'):
        raise ValueError('A completed independent C2 evaluation and production receipts are required')
    if (sha(config_path) != proof['configuration_sha256']
            or sha(proof_path) != ab['parent_verification_sha256']
            or sha(runtime_path) != ab['bindings'][runtime_path.name]
            or sha(mask_path) != ab['bindings'][mask_path.name]
            or proof['query_sha256'] != ab['query_sha256']
            or proof['query_sha256'] != config['query_test_sha256']
            or seal['permutation_trials'] != result['placebo_draws']
            or seal['bindings'][proof_path.relative_to(ROOT).as_posix()] != sha(proof_path)
            or seal['bindings'][ab_path.relative_to(ROOT).as_posix()] != sha(ab_path)):
        raise ValueError('Evaluation and production receipts do not bind the same run')

    components_path = evaluation / 'components.csv'
    per_query_path = evaluation / 'per_query.csv'
    cases_path = evaluation / 'changed_cases.json'
    components = read_csv(components_path)
    queries = read_csv(per_query_path)
    cases = read(cases_path)
    connected = [row for row in queries if int(row['degree'])]
    n, connected_n = result['n'], result['connected_queries']
    if (n, connected_n, len(components)) != (189, 51, 19) or len(queries) != n or len(connected) != connected_n:
        raise ValueError('Evaluation rows differ from the fixed graph and 189-query panel')
    if sum(int(row['queries']) for row in components) != connected_n:
        raise ValueError('Connected component sizes differ from the graph total')
    groups = result['by_group']
    adjusted = result['primary_holm_adjusted_p']
    whole = groups['all']
    edge = groups['connected']
    sensitivity = groups['connected_minus_largest']
    if (whole['n'], edge['n']) != (n, connected_n):
        raise ValueError('Metric denominators differ from the fixed cohorts')
    sizes = sorted((int(row['queries']) for row in components), reverse=True)
    nonzero = edge['paired']['C-B']['MRR@25']
    highest = int(result['largest_component'])
    donor = edge['real_vs_placebo']['C-A']['MRR@25']
    c_repair = edge['top1_repair_harm']['C-B']
    lines = [
        '# 谱图网络独立面板实验结果', '',
        f'189 题独立 C2 面板、共享生产排序头、原 guarded AB 和三种网络顺序均已完成。本地全体 MRR@25 为 '
        f'A {whole["metrics"]["A"]["MRR@25"]:.6f}、B {whole["metrics"]["B"]["MRR@25"]:.6f}、'
        f'C {whole["metrics"]["C"]["MRR@25"]:.6f}。连边题 C−B 为 {signed(nonzero["delta_mean"])}，'
        f'95% 整分量区间 {interval(nonzero["component_bootstrap_ci_95"])}，Holm 校正 p={pvalue(adjusted["C-B"])}。', '',
        f'连边题的后置真实邻居比置换均值高 {signed(donor["real_minus_placebo_mean"])}，'
        f'条件置换右尾 p={pvalue(donor["conditional_one_sided_p_under_donor_exchangeability"])}。'
        f'C 相对 B 修复 {c_repair["top1_repairs"]} 题首位，丢失 {c_repair["top1_harms"]} 题首位，'
        f'MRR 净差在 {nonzero["positive_components"]} 个分量为正、{nonzero["negative_components"]} 个分量为负。'
        '这些结果提供逐题机制证据，整分量区间仍跨零。', '',
        decision(edge, adjusted, components, sensitivity, groups['connected_low']), '',
        '正式榜分与本地结果分开记录。冻结部署对照为 Kaggle 58455510，官方 Public MRR@25 为 0.492。'
        '本轮没有新提交或新榜分。'
        + link(ROOT / 'reports/public_network_20261117/ROUND_RESULT_20261117.md', '官方读回'), '',
        '## 面板与比较', '',
        f'面板固定 189 道非锁定题、872 张谱和 {result["edges"]} 条边。51 个连边节点构成 19 个非孤立分量，'
        f'最大分量含 {sizes[0]} 题，{sizes.count(2)} 个分量各含 2 题。其余 {n-connected_n} 题保留在全体分母。'
        f'连边题中有 {sum(row["molecule_id"].startswith("np_") for row in connected)} 个 NP 来源节点。'
        '面板在打分前按原来源和谱可用性冻结，排除旧诊断题和锁定 final250。C2 运行屏蔽整面板身份的参考谱并保留候选结构。'
        '身份屏蔽不能消除公共预训练权重已有的曝光。'
        + link(REPORT.parent / 'PROTOCOL.md', '预先冻结的方案'), '',
        '三臂共用同一个完整生产排序头。A 只接原 guarded AB，B 先网络再 AB，C 先 AB 再网络。'
        'B 复现所比较的正式顺序。固定模型权重、候选生成、C2 参考隔离、图和网络参数。'
        '三臂共用一次真实 AB 匹配，按各自的输入顺序重放插入、截断和身份合法性检查。'
        '排名按官方 V14 的去立体、互变异构标准化 InChIKey14 计算。'
        + link(proof_path, '生产排序头核验') + ' · ' + link(ab_path, '原 AB 核验'),
        '',
        'E2 审计记录保留 1,137,233 个静态结构候选，31,111 条 C2 排除参考从直接检索及代表谱索引中屏蔽。'
        '共享头核验绑定原公共模型、固定 v2 模型、LOTUS、MASS 先验和原晚接入排序头。'
        + link(run / 'kaggle/working/validation_e2_reference_audit.json', '候选池与参考隔离')
        + ' · ' + link(REPORT.parent / 'REPRODUCE.md', '模型版本、哈希和启动命令'), '',
        f'网络采用原生产设置 λ={seal["network"]["LAM"]:.2f}、余弦阈值 {seal["network"]["TAU"]:.2f}、'
        f'至少 {seal["network"]["matched_peaks_min"]} 个匹配峰、余弦边权的 {seal["network"]["edge_power"]} 次方。'
        f'每个邻居取前 {seal["network"]["neighbor_top_k"]} 个候选，用归一化的名次倒数加权。'
        '结构相似度使用半径 2、2,048 位的 Morgan 指纹。',
    ]

    metric_rows = []
    for key in ('all', 'connected'):
        group = groups[key]
        group_n = group['n']
        for arm in ('A', 'B', 'C', 'B_placebo_mean', 'C_placebo_mean'):
            values = group['metrics'][arm]
            actual = arm in ('A', 'B', 'C')
            label = arm if actual else arm[0] + ' 置换均值'
            metric_rows.append((f'{GROUPS[key]} {group_n}', label, f'{values["MRR@25"]:.6f}',
                                f'{values["Top-1"]:.2%} ({count(values["Top-1"], group_n)})' if actual else f'{values["Top-1"]:.4%}',
                                f'{values["Recall@25"]:.2%} ({count(values["Recall@25"], group_n)})' if actual else f'{values["Recall@25"]:.4%}'))
    section(lines, '全体与连边题表现', ('查询范围', '顺序', 'MRR@25', 'Top-1', 'Recall@25'), metric_rows)

    paired_rows, placebo_rows, net_top1 = [], [], []
    for key in ('all', 'connected', 'connected_minus_largest'):
        group = groups[key]
        label = f'{GROUPS[key]} {group["n"]}'
        for pair in PAIRS:
            rate = group['top1_repair_harm'][pair]
            mock_rates = group['top1_repair_harm_placebo_mean'][pair]
            net_top1.append((label, pair, top1_rate(rate), rate['top1_repairs'] - rate['top1_harms'],
                             f'{mock_rates["repairs"]:.2f} / {mock_rates["harms"]:.2f}'))
            for metric in METRICS:
                item = group['paired'][pair][metric]
                holm = adjusted[pair] if key == 'connected' and metric == 'MRR@25' else None
                paired_rows.append((label, pair, metric, signed(item['delta_mean']),
                                    interval(item['component_bootstrap_ci_95']),
                                    f'{item["positive_components"]}/{item["negative_components"]}/{item["tied_components"]}',
                                    pvalue(item['exact_component_sign_p_two_sided']),
                                    pvalue(item['exact_component_sign_flip_p_two_sided']), pvalue(holm)))
                if key == 'connected_minus_largest':
                    continue
                placebo = group['real_vs_placebo'][pair][metric]
                quantiles = placebo['placebo_quantiles_025_50_975']
                bounds = placebo['percentile_bounds']
                placebo_rows.append((label, pair, metric, signed(placebo['placebo_mean']),
                                     interval((quantiles[0], quantiles[2])), signed(placebo['real_minus_placebo_mean']),
                                     f'{bounds[0]:.1%}–{bounds[1]:.1%}',
                                     pvalue(placebo['conditional_one_sided_p_under_donor_exchangeability'])))

    section(lines, '按连通分量配对', ('查询范围', '比较', '指标', '真实差', '95% 区间', '正/负/零分量',
                                   '双侧符号 p', '双侧符号翻转 p', '主检验 Holm p'), paired_rows)
    lines.extend(['', f'每次重采样抽取整分量，共 {seal["bootstrap_trials"]:,} 次。组内按题加权。区间为各项的逐项区间。'
                  '全体包含独立的孤立节点分量，其网络差异均为零。双侧符号检验只用非零分量，符号翻转检验还固定各分量效应的幅度。'
                  '二者依赖分量间独立和相应零假设。Holm 家族按预案只含连边题 MRR@25 的三个对比。'
                  f'去最大分量的敏感性分析移除分量 {highest}（{sizes[0]} 题）。'])

    section(lines, '真实邻居与条件置换', ('查询范围', '比较', '指标', '置换均差', '置换中央 95%', '真实减置换均值',
                                         '真实分位范围', '右尾 p'), placebo_rows)
    lines.extend(['', f'固定种子 `{result["seed"]}`，从同一 51 节点连边池抽取 {result["placebo_draws"]} 个不同映射，'
                  'B 与 C 共用映射。连边、边权、接收题候选和排序先验固定。排除会把接收题候选返给自身的映射，允许固定点，'
                  '真实映射属于同一可行空间。右尾 p 为 `(1 + 至少达到真实差的置换数) / (1 + 置换总数)`，'
                  '解释依赖 donor 在固定图和候选池中可交换。化学结构、来源和候选质量的相关性限制该假设。'
                  '置换分布用于补充机制证据，跨分量效果以配对分析为主。'
                  + link(evaluation / 'donor_mappings.json', '映射') + ' · ' + link(evaluation / 'placebo_scores.csv', '逐次分数')])

    section(lines, '首位纠错与误伤', ('查询范围', '比较', '纠错 / 误伤', '净纠正题数', '置换平均纠错 / 误伤'), net_top1)
    lines.extend(['', '纠错的分母为参照臂首位错误题数。误伤的分母为参照臂首位正确题数。Recall@25 用所在组全部查询作分母。'])

    component_metrics = []
    for row in components:
        mrr = ' / '.join(signed(row[f'{pair}_MRR@25']) for pair in PAIRS)
        top1 = ' / '.join(str(int(row[f'{pair}_top1_repairs']) - int(row[f'{pair}_top1_harms'])) for pair in PAIRS)
        recall = ' / '.join(signed(row[f'{pair}_Recall@25']) for pair in PAIRS)
        placebo = ' / '.join(signed(row[f'{arm}_minus_placebo_MRR@25']) for arm in ('B', 'C'))
        component_metrics.append((row['component_id'], row['queries'], f'{row["high_hits"]}/{row["low_hits"]}',
                                  row['accepted_ab_top1_changes'], mrr, top1, recall, placebo))
    section(lines, '19 个非孤立分量', ('分量', '题数', 'AB 高/低置信命中', 'AB 实际改首',
                                  'ΔMRR B−A / C−A / C−B', '首位净纠正 B−A / C−A / C−B',
                                  'ΔRecall B−A / C−A / C−B', 'MRR 真实减置换 B / C'), component_metrics)
    lines.extend(['', link(components_path, '逐分量原始指标、置换区间与首位变更')])

    ab_rows, reason_rows = [], []
    for key, cohort in [('all', queries), ('connected', connected)]:
        reason_counts = Counter(row['ab_reason'] for row in cohort)
        reason_rows.append((GROUPS[key], len(cohort), *(reason_counts[reason] for reason in REASONS)))
        for level, level_label in CONFIDENCE.items():
            group = groups[f'{key}_{level}']
            rows = [row for row in cohort if row['ab_confidence'] == level]
            if len(rows) != group['n']:
                raise ValueError('AB subgroup CSV and result JSON disagree')
            score = ' / '.join(f'{group["metrics"][arm]["MRR@25"]:.6f}' for arm in 'ABC') if rows else '—'
            rates = [top1_rate(group['top1_repair_harm'][pair]) for pair in PAIRS] if rows else ['—'] * 3
            ab_rows.append((GROUPS[key], level_label, len(rows), sum(row['ab_changed_top1'] == 'True' for row in rows),
                            score, ab_action(rows), *rates))
    section(lines, 'AB 置信分层', ('查询范围', '置信组', '题数', 'AB 实际改首', 'MRR A / B / C',
                                 'AB 相对头纠错 / 误伤', 'B−A 纠错 / 误伤', 'C−A 纠错 / 误伤',
                                 'C−B 纠错 / 误伤'), ab_rows)
    lines.extend(['', '生产 AB 命中需要余弦 ≥ .80 且匹配峰 ≥ 4。命中中余弦 ≥ .90 且匹配峰 ≥ 6 为高置信。'
                  '其余有效命中归为低置信。未达阈值或未评估均归为无可用命中。小样本分层用于描述。'
                  'C2 排除了面板全部正确结构的匹配参考，AB 命中结构在此面板中只能是非目标结构。'
                  '生产中有正确 AB 参考时的网络误伤率需要单独验证。'])
    section(lines, 'AB 实际路径', ('查询范围', '题数', *REASONS.values()), reason_rows)
    counters = result['ab_counters']
    lines.extend(['', f'共享头上的真实 AB 观察记录有 {counters["observed"]} 条，实际首位改动 '
                  f'{counters["accepted_top1"]} 题，合法性回滚 {counters["invalid_preserved"]} 题。'
                  + link(runtime_path, 'AB 匹配与合法性回执') + ' · ' + link(mask_path, 'C2 外库排除回执')])

    case_rows = []
    for pair in ('C-B', 'B-A', 'C-A', 'A-head'):
        left, right = pair.split('-')
        for orientation, predicate in [('获益', lambda a, b: a > b), ('受损', lambda a, b: a < b)]:
            chosen = [row for row in cases if predicate(row[f'{left}_rr'], row[f'{right}_rr'])]
            if not chosen:
                continue
            case = min(chosen, key=lambda row: (-abs(row[f'{left}_rr'] - row[f'{right}_rr']), row['molecule_id']))
            ranks = ' → '.join(show_rank(case[f'{arm}_rank']) for arm in ('head', 'A', 'B', 'C'))
            status = CONFIDENCE[case['ab_confidence']]
            if case['ab_cosine'] is not None:
                status += f'（余弦 {case["ab_cosine"]:.4f}，{case["ab_matched_peaks"]} 峰）'
            wrong_formula = '/'.join(arm for arm in 'ABC' if case[f'{arm}_same_formula_wrong_top1']) or '—'
            case_rows.append((pair, orientation, f'`{case["molecule_id"]}`', case['component_id'], ranks,
                              status, wrong_formula))
    if case_rows:
        section(lines, '实测排名变化案例', ('比较', '方向', '查询', '分量', '共享头 → A → B → C 的正确名次',
                                        'AB 匹配', '同分子式但首位结构错误的臂'), case_rows)
        lines.extend(['', '每个比较各列最多一条改善和一条受损案例，按绝对 RR 变化排序，同分按查询 ID。'
                      '案例级候选、网络支持和合并得分保存在原始记录。' + link(cases_path, '实测候选与得分')])
        repairs = [case for case in cases if case['C_rank'] == 1 and case['B_rank'] != 1]
        if repairs:
            descriptions = []
            for case in repairs:
                descriptions.append(f'`{case["molecule_id"]}`（分量 {case["component_id"]}，'
                                    f'置换 C 首位命中 {case["C_placebo_top1_rate"]:.2%}）')
            lines.extend(['', 'C 相对 B 的全部首位修复为' + '、'.join(descriptions) + '。'])
    else:
        lines.extend(['', '## 实测排名变化案例', '', '没有观测到正确候选名次变化。'])

    lines.extend(['', '## 运行与复核', '',
                  f'共享头续算用时 {proof["seconds"]:.1f} 秒，原 AB 阶段用时 {ab["step"]["elapsed_seconds"]:.1f} 秒，'
                  f'固定图重放、置换和评分用时 {result["elapsed_seconds"]:.1f} 秒。官方 RDKit `{result["official_rdkit"]}`。'
                  '真实排序和置换输出在读取真值前写入指纹。'
                  + link(seal_path, '评分前封存指纹') + ' · ' + link(per_query_path, '逐题结果')
                  + ' · ' + link(result_path, '完整机器结果'), '',
                  '首轮冷启动因 GLACIER 加载时内存与交换同时耗尽而触发监督保护。ICE 成功的 12,681 个分数经输入核验复用。'
                  '148 题 GLACIER 在独立进程完成 12,137 个分数后复用，末段继续执行原 N1 和共享头。'
                  + link(REPORT.parent / 'PROGRESS.md', '冷启动、资源保护和恢复回执'), '',
                  f'- 查询谱 SHA256 `{proof["query_sha256"]}`',
                  f'- 共享排序头 SHA256 `{ab["head_sha256"]}`',
                  f'- 冻结冠军 Notebook SHA256 `{proof["network_notebook_sha256"]}`',
                  f'- 隔离真值 SHA256 `{result["truth_sha256"]}`', '',
                  '本地比较保留现有候选召回边界。连边又集中于 NP 域，每个组件的样本量较小。'
                  '不同参考条件、无连边题和竞赛完整隐藏集上的外推需要另外验证。', '',
                  '```powershell',
                  '.venv-network-win/Scripts/python.exe scripts/evaluate_independent_network_20261118.py '
                  f'--run-root "{run.relative_to(ROOT).as_posix()}" --out "<新评价目录>"',
                  '.venv-network-win/Scripts/python.exe scripts/render_independent_network_report_20261118.py '
                  f'--run-root "{run.relative_to(ROOT).as_posix()}" --evaluation "{evaluation.relative_to(ROOT).as_posix()}"',
                  '```', ''])
    REPORT.write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', type=Path, required=True)
    parser.add_argument('--evaluation', type=Path, required=True)
    args = parser.parse_args()
    render(inside(args.run_root), inside(args.evaluation))
    print(REPORT.relative_to(ROOT).as_posix())
