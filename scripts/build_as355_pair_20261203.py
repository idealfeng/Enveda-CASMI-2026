"""Freeze the AS355 and H1N1 upstream branches for private score reproduction."""

import ast
from pathlib import Path

import kaggle_batch as batch


ROOT = batch.ROOT
SOURCE = ROOT / 'reports/public_high_repro_20261203/sources'
STAGE = ROOT / 'submission/public_high_submit_20261203'
PINS = ROOT / 'reports/public_high_submit_20261203/as355_mount_pins.json'
COMPETITION = batch.COMPETITION
MOUNT_PREFIX = 'competition'
AUDIT_FILE = 'casmi_as355_pair_audit.json'
BRANCHES = {
    'as355_v2': ('kozykappa/casmi26-lb-0-521-isomer-fusion-as355', 2, 'AS355', 0.521,
                'stormseye/casmi26-as355-v2-public-reproduction-1203', 'CASMI26 AS355 V2 public reproduction 1203',
                '397e402ae8804fb922a283316fdc79776159beff5cacce6cba24b6007e4f3536'),
    'h1n1_v6': ('kozykappa/casmi26-lb-0-520-v66ag-overlay-ice-gl', 6, 'H1N1', 0.520,
                'stormseye/casmi26-h1n1-v6-public-reproduction-1203', 'CASMI26 H1N1 V6 public reproduction 1203',
                'f7c0e515faacfb752ad1adc488e42614086b25a911372a509b36d4cf83810afe'),
}
CHECKS = ('official_csv', 'official_sample', 'visible_fast_mode', 'official_test_signature', 'all_data_mounts_present')
VISIBLE_TEST_SIGNATURE = '654e030e4173780e945252b4a5adf70b'
VISIBLE_ONLY = "\nif not IS_RERUN:\n    COMMIT_MODE = 'fast'\n    RUN_PIPELINE = False\n"


AUDIT = r'''
import csv as _kas_csv
import hashlib as _kas_hashlib
import json as _kas_json
import shutil as _kas_shutil
from pathlib import Path as _KasPath

_kas_recipe = __RECIPE__
_kas_checks = {}
_kas_file = _KasPath(ROOT) / 'submission.csv'
_kas_sample = _KasPath(COMP) / 'sample_submission.csv'
if not RUN_PIPELINE and not IS_RERUN:
    # The author fast branch copies the same visible sample before stopping the kernel.
    _kas_shutil.copyfile(_kas_sample, _kas_file)
with _kas_file.open(encoding='utf-8-sig', newline='') as _kas_stream:
    _kas_rows = list(_kas_csv.reader(_kas_stream))
_kas_checks['official_csv'] = bool(
    _kas_rows and _kas_rows[0] == ['molecule_id', 'smiles']
    and [r[0] for r in _kas_rows[1:]] == SAMPLE_IDS
    and len(SAMPLE_IDS) == len(set(SAMPLE_IDS))
    and all(len(r) == 2 and 1 <= len(r[1].split(';')) <= 25 and all(r[1].split(';')) for r in _kas_rows[1:]))
_kas_checks['official_sample'] = not IS_RERUN and _kas_file.read_bytes() == _kas_sample.read_bytes()
_kas_checks['visible_fast_mode'] = not IS_RERUN and not RUN_PIPELINE and COMMIT_MODE == 'fast'
_kas_checks['official_test_signature'] = TEST_SIGNATURE == _kas_recipe['visible_signature']
_kas_needed = {ref.split('/')[1] for ref in _kas_recipe['dataset_sources'] + _kas_recipe['kernel_sources']}
_kas_mounted = {p.name for p in _KasPath(INPUT).rglob('*') if p.name in _kas_needed and p.is_dir()}
_kas_checks['all_data_mounts_present'] = _kas_needed == _kas_mounted
_kas_observations = dict(
    status='passed' if (not IS_RERUN and all(_kas_checks.values())) or (IS_RERUN and _kas_checks['official_csv']) else 'failed',
    scope='hidden_pipeline' if IS_RERUN else 'visible_fast_static',
    branch=_kas_recipe['branch'], version=1, expected_glacier_policy=_kas_recipe['policy'],
    upstream_source_sha256=_kas_recipe['upstream_source_sha256'], checks=_kas_checks,
    hidden_pipeline_done=bool(globals().get('PIPELINE_DONE')), forward_pass=globals().get('_FW'),
    missing_mount_slugs=sorted(_kas_needed - _kas_mounted), rows=len(_kas_rows)-1,
    final_sha256=_kas_hashlib.sha256(_kas_file.read_bytes()).hexdigest())
(_KasPath(ROOT) / 'casmi_as355_pair_audit.json').write_text(
    _kas_json.dumps(_kas_observations, indent=2, default=str) + '\n', encoding='utf-8')
if not IS_RERUN and not all(_kas_checks.values()):
    raise RuntimeError(f'Visible fast-path verification failed: {_kas_checks}; missing={_kas_needed - _kas_mounted}')
'''


def source_text(cell):
    return ''.join(cell['source']) if isinstance(cell['source'], list) else cell['source']


def hidden_code(raw, label):
    # Preserve indentation inside multiline literals and run with the notebook's global namespace.
    return f'if RUN_PIPELINE:\n    exec(compile({raw!r}, {label!r}, "exec"), globals(), globals())\n'


def verify_hidden_before_saving(cells, originals, origin):
    for index, (cell, raw) in enumerate(zip(cells, originals, strict=True)):
        if cell['cell_type'] != 'code':
            continue
        changed = source_text(cell)
        compile(changed, f'{origin}/cell{index}', 'exec')
        if index == 2:
            assert changed == raw + VISIBLE_ONLY
        elif index == 1:
            assert changed == raw
        else:
            guard = ast.parse(changed).body[0]
            assert isinstance(guard, ast.If) and isinstance(guard.test, ast.Name) and guard.test.id == 'RUN_PIPELINE'
            assert guard.body[0].value.args[0].args[0].value == raw


def stage():
    pin_recap = batch.read(PINS)
    if not (pin_recap['dataset_ids_exact'] and pin_recap['kernel_ids_exact']):
        raise ValueError('Exact public dataset and kernel IDs must reproduce the published mounts')
    for branch, (ref, version, policy, score, target, title, expected_sha) in BRANCHES.items():
        origin = SOURCE / f'{ref.replace("/", "__")}_v{version}'
        author = batch.read(origin / 'metadata.json')
        book_path = origin / 'source.ipynb'
        sha = batch.sha(book_path)
        if sha != expected_sha or sha != author['source_sha256'] or author['currentVersionNumber'] != version:
            raise ValueError(f'Frozen upstream version mismatch: {ref}/{version}')
        book = batch.read(book_path)
        source_mounts = book['metadata']['kaggle']['dataSources']
        if source_mounts != pin_recap['original_source_ids']:
            raise ValueError(f'Author mount metadata differs: {ref}/{version}')
        pins = {d['pin'].rsplit('/', 1)[0]: d['pin'] for d in pin_recap['datasets']}
        data = [pins[ref] for ref in author['datasetDataSources']]
        kernels = [item['pin'] for item in pin_recap['kernels']]
        if [ref.rsplit('/', 1)[0] for ref in kernels] != author['kernelDataSources']:
            raise ValueError('Unexpected upstream kernel source')
        recipe = dict(branch=branch, policy=policy, upstream=ref, upstream_version=version,
                      upstream_source_sha256=sha, upstream_reported_public=score,
                      current_team_baseline_ref=58878001, current_team_public=0.511,
                      builder_sha256=batch.sha(Path(__file__)), source_ids=source_mounts,
                      dataset_sources=data, kernel_sources=kernels, visible_signature=VISIBLE_TEST_SIGNATURE,
                      mounts_pin_recap=PINS.relative_to(ROOT).as_posix(),
                      adapt_visible='Use official sample-file branch. Skip the remaining original cells only in fast mode.',
                      adapt_hidden='Run all original cells in order and preserve all original ranking policy and weights.',
                      author_stats_note='Author notebook score is reported in the title. Exact score/version linkage remains unverified.')
        originals = [source_text(c) for c in book['cells']]
        assert originals[1].count("COMMIT_MODE = 'smoke'") == 1
        assert f"ICEGL_GL_POLICY = '{policy}'" in originals[-1]
        for index, cell in enumerate(book['cells']):
            if cell['cell_type'] != 'code':
                continue
            cell['outputs'], cell['execution_count'] = [], None
            cell['metadata'] = {}
            if index == 2:
                cell['source'] = originals[index] + VISIBLE_ONLY
            elif index > 2:
                cell['source'] = hidden_code(originals[index], f'{ref}/V{version}/cell{index}')
        verify_hidden_before_saving(book['cells'], originals, ref)
        audit = AUDIT.replace('__RECIPE__', repr(recipe))
        compile(audit, f'{ref}/observer', 'exec')
        book['cells'].append(dict(id='as355-fast-audit', cell_type='code', source=audit, execution_count=None, outputs=[], metadata={}))
        book['metadata'].pop('papermill', None)
        leaf = STAGE / branch
        leaf.mkdir(parents=True, exist_ok=False)
        local = dict(id=target, title=title, code_file='notebook.ipynb', language='python', kernel_type='notebook',
                     is_private=True, enable_gpu=True, enable_internet=False, machine_shape=author['machineShape'],
                     docker_image=author['dockerImage'], docker_image_pinning_type='original',
                     competition_sources=[COMPETITION], dataset_sources=data, kernel_sources=kernels)
        batch.save(leaf / 'notebook.ipynb', book)
        batch.save(leaf / 'kernel-metadata.json', local)
        batch.save(leaf / 'recipe.json', recipe)
        notebook_pin = batch.sha(leaf / 'notebook.ipynb')
        review = dict(status='passed', target=target, version=1, notebook_sha256=notebook_pin,
                      checks=dict(exact_author_snapshot=True, visible_only_wrapper=True, source_cell_order_preserved=True,
                                  hidden_code_exact=True, complete_dataset_ids_bound=True, t4_and_image_pinned=True))
        batch.save(leaf / 'static_review.json', review)
        record = dict(name=branch, target=target, version=1, description=title,
                      validation_mode='fast_static', stage_dir=leaf.relative_to(ROOT).as_posix(),
                      notebook_sha256=notebook_pin, metadata_sha256=batch.sha(leaf / 'kernel-metadata.json'),
                      static_review_path=(leaf / 'static_review.json').relative_to(ROOT).as_posix(),
                      required_runtime_audits=[dict(name=AUDIT_FILE, expected_fields=dict(
                          scope='visible_fast_static', branch=branch, version=1, upstream_source_sha256=sha,
                          expected_glacier_policy=policy), required_true_checks=list(CHECKS))])
        batch.save(leaf / 'branch.json', record)
        batch.local_preflight(None, record)
        print(branch, notebook_pin, f'{ref}/{version}', flush=True)


if __name__ == '__main__':
    stage()
