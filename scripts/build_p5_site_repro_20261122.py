"""Freeze the scored Taey notebook plus the independent P5 site evidence stage."""

import ast
from hashlib import sha256
import json

from build_taey_repro_20261121 import ROOT, read, save, sha, text
from kaggle_batch import branch_sha, load_manifest, local_preflight
from p5_site_evidence_20261122 import smoke_test


PARENT = ROOT / 'submission/public_repro_20261121/taey0495_gnps_filter'
OUT = ROOT / 'submission/p5_site_repro_20261122'
REPORT = ROOT / 'reports/p5_site_repro_20261122'
BRANCH = 'taey0495_p5_site'
TARGET = 'stormseye/casmi26-taey0495-p5-site-1122'
PARENT_SHA = '7564c1339257b266d39557b47c8a7b875495b70d287622940c4c6a5fbc238495'
PARENT_RUNNER_SHA = '39c0d4c0271b26c199f4831ec56921c9fbe3f609deade013d631d4ab4ed81df2'
P5_CELL = 37
SIDE = 'p5_site_parent_spectra.json'
AUDIT = 'p5_site_audit.json'

EXPORT = '''
    # Observational extension, after the original P5 tape has been written.
    from casmi.build import LIBS as _site_libs, INSTR as _site_instr
    _site_runtime = {'__name__': 'p5_site_parent_export'}
    exec(compile(__RUNTIME__, 'p5_site_runtime', 'exec'), _site_runtime)
    _site_parents = _site_runtime['collect_parent_spectra'](
        L, mols, _site_libs.index('enveda-180'), _site_instr.index('timsTOF'))
    _site_export = out.with_name(__SIDE__)
    if _site_export.exists():
        raise FileExistsError('P5 site sidecar already exists')
    _site_tmp = _site_export.with_suffix('.tmp')
    _site_record = dict(tape_sha256=sha(out), runner_sha256=sha(__file__),
                        source='native_library/enveda-180/timsTOF', parents=_site_parents)
    _site_tmp.write_text(json.dumps(_site_record, allow_nan=False, separators=(',', ':')), encoding='utf-8')
    os.replace(_site_tmp, _site_export)
'''

ATTRIBUTION = '''## P5 fragment evidence at an explicit candidate edit site

The frozen Kaggle V1 with official score 0.495 (submission 58652294) supplies the candidate list and the P5 parent assignments. The original generator and insertion rules still execute. An observation after Engine 1's tape write records measured spectra for already assigned parents. The separate final cell uses an original deterministic RDKit implementation of a modified-fragment consistency check. The idea of comparing shifted peaks at modification sites is described by [Shahneh et al., ModiFinder](https://doi.org/10.1021/jasms.4c00061). No ModiFinder implementation or model is included.

Ranks one and two stay in place. Only slots occupied by comparable positional isomers generated from one measured parent may move. This requires agreement at two distinct single-energy settings of a compatible adduct. The visible notebook run checks live tape and sidecar provenance, and runs a synthetic positive example without changing the format submission. The held-out rerun directly audits the candidate multiset, fixed top two, coverage and final CSV.
'''

FINAL = r'''
import csv as _ps_csv
from collections import Counter as _ps_count
from hashlib import sha256 as _ps_sha256
import json as _ps_json
import os as _ps_os
from pathlib import Path as _ps_path
import time as _ps_time

_ps_started = _ps_time.monotonic()
_ps_runtime = {'__name__': 'p5_site_runtime'}
_ps_core = {'__name__': 'p5_site_core'}
exec(compile(__RUNTIME__, 'p5_site_runtime', 'exec'), _ps_runtime)
exec(compile(__CORE__, 'p5_site_evidence', 'exec'), _ps_core)
_ps_root = _ps_path(ROOT)
_ps_sub = _ps_root / 'submission.csv'
_ps_before = _ps_sub.read_bytes()
_ps_original = _ps_json.loads((_ps_root / 'taey_repro_audit.json').read_text(encoding='utf-8'))
_ps_p5 = _ps_json.loads((_ps_root / 'p5tail_audit.json').read_text(encoding='utf-8'))
_ps_tape_bytes = (_ps_root / 'p5tail_e1.json').read_bytes()
_ps_side_bytes = (_ps_root / __SIDE__).read_bytes()
_ps_tape = _ps_json.loads(_ps_tape_bytes)
_ps_side = _ps_json.loads(_ps_side_bytes)
_ps_hidden = bool(IS_RERUN)
_ps_mode = 'hidden_full' if _ps_hidden else 'visible_smoke'
_ps_ids, _ps_rank = _p5_read(_ps_sub)
_ps_checks = {
    'native_parent_stage_passed': (
        _ps_original.get('status') == 'passed' and all(_ps_original['checks'].values())
        and _ps_original.get('mode') == _ps_mode
        and _ps_original.get('csv_sha256') == _ps_sha256(_ps_before).hexdigest()
        and _ps_p5.get('output_sha256') == _ps_sha256(_ps_before).hexdigest()),
    'p5_tape_bound': (
        _ps_tape.get('runner_sha256') == __RUNNER_SHA__
        and _ps_p5.get('runner_sha256') == __RUNNER_SHA__
        and _ps_tape.get('frozen_sha256') == FROZEN_SHA256
        and bool(_ps_tape.get('is_rerun')) == _ps_hidden
        and isinstance(_ps_tape.get('molecules_data'), dict)
        and _ps_tape.get('molecules') == len(_ps_tape['molecules_data'])
        and _ps_tape.get('n_err') == 0
        and (set(_ps_tape['molecules_data']) == set(_ps_ids) if _ps_hidden else
             bool(_ps_tape['molecules_data']) and set(_ps_tape['molecules_data']) <= set(_ps_ids))),
    'native_sidecar_bound': (
        _ps_side.get('tape_sha256') == _ps_sha256(_ps_tape_bytes).hexdigest()
        and _ps_side.get('runner_sha256') == __RUNNER_SHA__
        and _ps_side.get('source') == 'native_library/enveda-180/timsTOF'
        and isinstance(_ps_side.get('parents'), dict)),
}
if not all(_ps_checks.values()):
    raise RuntimeError('P5 site source and parent checks: ' + repr(_ps_checks))

_ps_data = _ps_tape['molecules_data']
_ps_parents = _ps_side['parents']
_ps_observed = _ps_core['smoke_test']()
_ps_checks['positive_and_abstention_canary'] = (
    _ps_observed['status'] == 'passed' and all(_ps_observed['checks'].values()))
_ps_core_details = None
_ps_counts = {
    'p5_tape_queries': len(_ps_data),
    'p5_tape_generated': sum(len(record['gen']) for record in _ps_data.values()),
    'native_parent_entries': len(_ps_parents),
    'native_parent_spectra': sum(len(parent['spectra']) for parent in _ps_parents.values()),
}
_ps_result = _ps_rank
if _ps_hidden:
    _ps_left = 8.9 * 3600 - (_ps_time.time() - NB_T0)
    if _ps_left <= 0:
        raise TimeoutError('P5 site scoring exceeded the session guard')
    _ps_deadline = _ps_started + min(600, _ps_left)
    _ps_tests = _ps_path(COMP) / 'test.parquet'
    _ps_result, _ps_live_counts, _ps_core_details = _ps_runtime['evaluate'](
        _ps_rank, _ps_data, _ps_parents, _ps_tests, _p5_ident, _ps_core['rerank_p5_sites'], _ps_deadline)
    _ps_counts.update(_ps_live_counts)
    _ps_counts['status'] = (
        'reordered' if _ps_counts.get('queries_reordered', 0)
        else 'replicated_site_already_ranked' if _ps_counts.get('groups_with_replicated_site', 0)
        else 'insufficient_site_evidence' if _ps_counts.get('comparable_group_observations', 0)
        else 'no_comparable_site_group')
else:
    _ps_counts['status'] = 'native_tape_plus_synthetic_canary'

_ps_checks['all_original_candidates_and_top_two_kept'] = (
    list(_ps_result) == _ps_ids
    and all(_ps_rank[mid].split(';')[:2] == _ps_result[mid].split(';')[:2]
            and _ps_count(_ps_rank[mid].split(';')) == _ps_count(_ps_result[mid].split(';'))
            for mid in _ps_ids))
_ps_checks['expected_scoring_scope'] = (
    bool(_ps_p5.get('status', '').startswith('applied')) and _ps_core_details is not None if _ps_hidden
    else _ps_result == _ps_rank and _ps_core_details is None)
if not all(_ps_checks.values()):
    raise RuntimeError('P5 site candidate and scope checks: ' + repr(_ps_checks))
if _ps_sub.read_bytes() != _ps_before:
    raise RuntimeError('P5 site input changed during scoring')
if _ps_result != _ps_rank:
    _ps_tmp = _ps_sub.with_suffix('.p5-site.tmp')
    with _ps_tmp.open('w', encoding='utf-8', newline='') as _ps_handle:
        _ps_writer = _ps_csv.writer(_ps_handle, lineterminator='\n')
        _ps_writer.writerow(('molecule_id', 'smiles'))
        _ps_writer.writerows((mid, _ps_result[mid]) for mid in _ps_ids)
    if _p5_read(_ps_tmp) != (_ps_ids, _ps_result):
        raise RuntimeError('P5 site output was not written faithfully')
    if _ps_time.monotonic() > _ps_deadline:
        raise TimeoutError('P5 site scoring finished beyond the reserved budget')
    _ps_os.replace(_ps_tmp, _ps_sub)
_ps_final = _ps_sub.read_bytes()
_ps_checks['final_csv_bound'] = (
    _p5_read(_ps_sub) == (_ps_ids, _ps_result)
    and (_ps_hidden or _ps_final == _ps_before))
if not all(_ps_checks.values()):
    raise RuntimeError('P5 site final CSV check failed')

_ps_report = dict(status='passed', branch=__BRANCH__, version=1, mode=_ps_mode, checks=_ps_checks,
                  core_sha256=__CORE_SHA__, runtime_sha256=__RUNTIME_SHA__, runner_sha256=__RUNNER_SHA__,
                  input_sha256=_ps_sha256(_ps_before).hexdigest(), output_sha256=_ps_sha256(_ps_final).hexdigest(),
                  tape_sha256=_ps_sha256(_ps_tape_bytes).hexdigest(), sidecar_sha256=_ps_sha256(_ps_side_bytes).hexdigest(),
                  rows=len(_ps_ids), counts=_ps_counts, visible_canary=_ps_observed['checks'],
                  seconds=round(_ps_time.monotonic() - _ps_started, 3))
(_ps_root / __AUDIT__).write_text(_ps_json.dumps(_ps_report, indent=2) + '\n', encoding='utf-8')
if _ps_core_details is not None:
    (_ps_root / 'p5_site_details.json').write_text(
        _ps_json.dumps(_ps_core_details, separators=(',', ':'), allow_nan=False), encoding='utf-8')
print('[p5-site]', _ps_json.dumps(_ps_report), flush=True)
'''


def fill(template, values):
    for name, value in values.items():
        template = template.replace('__' + name + '__', repr(value))
    return template


def assign_literals(source, values):
    lines = source.splitlines(keepends=True)
    tree = ast.parse(source)
    found = {}
    edits = []
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        name = node.targets[0].id
        if name in values:
            found[name] = ast.literal_eval(node.value)
            edits.append((node.lineno - 1, node.end_lineno, name, values[name]))
    if set(found) != set(values):
        raise ValueError('Original runner literal inspection was incomplete')
    for first, end, name, value in sorted(edits, reverse=True):
        lines[first:end] = [name + ' = ' + repr(value) + '\n']
    return ''.join(lines), found


def build():
    parent_manifest = ROOT / 'submission/public_repro_20261121/manifest.json'
    parent_cfg = load_manifest(parent_manifest)
    parent = local_preflight(parent_cfg, parent_cfg['branches'][0])
    if parent['source'].resolve() != (PARENT / 'notebook.ipynb').resolve() or sha(parent['source']) != PARENT_SHA:
        raise ValueError('Expected the scored Taey V1 notebook')
    parent_score = read(ROOT / 'reports/public_repro_20261121/taey0495_gnps_filter/score.json')
    if (parent_score['submission_ref'], parent_score['status'], parent_score['public_score']) != (58652294, 'COMPLETE', '0.495'):
        raise ValueError('The parent score receipt does not match 58652294')

    core_path = ROOT / 'scripts/p5_site_evidence_20261122.py'
    runtime_path = ROOT / 'scripts/p5_site_runtime_20261122.py'
    core = core_path.read_text(encoding='utf-8')
    runtime = runtime_path.read_text(encoding='utf-8')
    core_sha = sha256(core.encode()).hexdigest()
    runtime_sha = sha256(runtime.encode()).hexdigest()
    measured = smoke_test()
    original = read(parent['source'])
    base = text(original['cells'][P5_CELL])
    _, raw = assign_literals(base, {'_P5_RUNNER': '', '_P5_RUNNER_SHA256': ''})
    original_runner = raw['_P5_RUNNER']
    if raw['_P5_RUNNER_SHA256'] != PARENT_RUNNER_SHA or sha256(original_runner.encode()).hexdigest() != PARENT_RUNNER_SHA:
        raise ValueError('Original P5 runner source changed')
    boundary = '    os.replace(tmp, out)\n'
    if original_runner.count(boundary) != 1:
        raise ValueError('Cannot bind the observer to the original P5 tape write')
    extension = fill(EXPORT, {'RUNTIME': runtime, 'SIDE': SIDE})
    runner = original_runner.replace(boundary, boundary + extension, 1)
    runner_sha = sha256(runner.encode()).hexdigest()
    patched, _ = assign_literals(base, {'_P5_RUNNER': runner, '_P5_RUNNER_SHA256': runner_sha})
    restored, _ = assign_literals(patched, raw)
    normalized_base, _ = assign_literals(base, raw)
    checks = {
        'original_parent_source_and_score': True,
        'original_p5_cell_boundary_and_runner_retained': (
            restored == normalized_base and runner.replace(extension, '', 1) == original_runner),
        'synthetic_candidate_evidence': measured['status'] == 'passed' and all(measured['checks'].values()),
    }
    book = read(parent['source'])
    book['cells'][P5_CELL]['source'] = patched
    checks['all_other_parent_cells_exact'] = all(
        left == right for index, (left, right) in enumerate(zip(original['cells'], book['cells']))
        if index != P5_CELL)
    book['cells'].append(dict(cell_type='markdown', metadata={}, source=ATTRIBUTION))
    final = fill(FINAL, dict(CORE=core, RUNTIME=runtime, CORE_SHA=core_sha, RUNTIME_SHA=runtime_sha,
                            RUNNER_SHA=runner_sha, SIDE=SIDE, BRANCH=BRANCH, AUDIT=AUDIT))
    book['cells'].append(dict(cell_type='code', metadata={}, outputs=[], execution_count=None, source=final))
    for index, cell in enumerate(book['cells']):
        if cell['cell_type'] == 'code':
            compile(text(cell), f'P5 site notebook cell {index}', 'exec')
    compile(runner, 'native P5 runner with parent tape observer', 'exec')
    checks['notebook_and_runner_compile'] = True
    if not all(checks.values()):
        raise RuntimeError(checks)

    branch_dir = OUT / BRANCH
    branch_dir.mkdir(parents=True, exist_ok=False)
    REPORT.mkdir(parents=True, exist_ok=True)
    source_path = branch_dir / 'notebook.ipynb'
    metadata_path = branch_dir / 'kernel-metadata.json'
    save(source_path, book)
    metadata = dict(parent['metadata'], id=TARGET, title='CASMI26 Taey0495 P5 Site 1122')
    save(metadata_path, metadata)
    report = dict(status='passed', target=TARGET, version=1, notebook_sha256=sha(source_path), checks=checks)
    review_path = branch_dir / 'static_review.json'
    save(review_path, report)
    receipt = dict(name=AUDIT, expected_fields=dict(branch=BRANCH, version=1, mode='visible_smoke',
                                                   core_sha256=core_sha, runtime_sha256=runtime_sha,
                                                   runner_sha256=runner_sha),
                   required_true_checks=['native_parent_stage_passed', 'p5_tape_bound', 'native_sidecar_bound',
                                         'positive_and_abstention_canary', 'all_original_candidates_and_top_two_kept',
                                         'expected_scoring_scope', 'final_csv_bound'])
    branch = dict(name=BRANCH, target=TARGET, version=1,
                  description='CASMI26 Taey0495 with deterministic P5 site evidence 1122',
                  stage_dir=branch_dir.relative_to(ROOT).as_posix(), validation_mode='smoke',
                  notebook_sha256=sha(source_path), metadata_sha256=sha(metadata_path),
                  static_review_path=review_path.relative_to(ROOT).as_posix(), required_runtime_audits=[receipt])
    manifest = dict(schema_version=1, competition=parent_cfg['competition'], batch_id=OUT.name,
                    state_root=REPORT.relative_to(ROOT).as_posix(), max_submissions=1,
                    baseline_public_score=.495, branches=[branch])
    save(OUT / 'manifest.json', manifest)
    loaded = load_manifest(OUT / 'manifest.json')
    local_preflight(loaded, loaded['branches'][0])
    save(REPORT / 'local_preflight.json', dict(
        **report, parent_submission=58652294, parent_notebook_sha256=PARENT_SHA,
        branch_sha256=branch_sha(branch), original_runner_sha256=PARENT_RUNNER_SHA,
        observed_runner_sha256=runner_sha, core_sha256=core_sha, runtime_sha256=runtime_sha,
        core_file_sha256=sha(core_path), runtime_file_sha256=sha(runtime_path),
        exact_scope='static plus core synthetic smoke; no complete ranking replay', synthetic=measured,
    ))
    print(json.dumps(dict(branch=BRANCH, target=TARGET, notebook_sha256=sha(source_path),
                          manifest_sha256=sha(OUT / 'manifest.json'), preflight='passed')))


if __name__ == '__main__':
    build()
