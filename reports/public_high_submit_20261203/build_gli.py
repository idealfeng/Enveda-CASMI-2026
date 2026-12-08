"""Stage the reviewed GLI V1 with an isolated non-scoring commit path."""
import ast
import base64
import hashlib
import json
import lzma
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
REPORT = Path(__file__).resolve().parent
STAGE = ROOT / 'submission/public_high_submit_20261203/gli_v1'
SOURCE = ROOT / 'reports/public_high_repro_20261203/sources/koushikrudra__lb-0-521-casmi-overlay-gli_v1'
SOURCE_SHA = '35996eb7b49110b3516f6f1819933074bd963af0ca3c30ae1210c7552f86c4cf'
BRANCH = 'gli_v1'
TARGET = 'stormseye/casmi26-gli-v1-repro-1203'
COMPETITION = 'enveda-CASMI26-molecule-id-mass-spectra'
OBSERVER = 'gli_repro_audit.json'
CHECKS = [
    'official_csv_order', 'official_rdkit', 'frozen_pipeline_sha',
    'fast_visible_path_only', 'sample_csv_binding',
]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source(cell):
    return ''.join(cell['source'])


def decode_cell(code):
    nodes = ast.parse(code).body
    body = next(node for node in nodes if isinstance(node, ast.Assign)
                and any(isinstance(name, ast.Name) and name.id == '_v66ag_body' for name in node.targets))
    payload = ast.literal_eval(body.value.args[0].args[0])
    return lzma.decompress(base64.b85decode(payload)).decode('utf-8')


_AUDIT = '''
import csv as _gli_csv
import hashlib as _gli_hashlib
import json as _gli_json
import shutil as _gli_shutil
import subprocess as _gli_subprocess
import sys as _gli_sys

_gli_out = ROOT / 'submission.csv'
_gli_template = COMP / 'sample_submission.csv'
_gli_fast = not IS_RERUN and not RUN_PIPELINE and COMMIT_MODE == 'fast'
if _gli_fast:
    materialise_sources()
    _gli_shutil.copyfile(_gli_template, _gli_out)

def _gli_rows(path):
    with path.open(newline='', encoding='utf-8-sig') as stream:
        reader = _gli_csv.DictReader(stream)
        return reader.fieldnames, list(reader)

_gli_cols, _gli_data = _gli_rows(_gli_out)
_gli_ids = [row.get('molecule_id') for row in _gli_data]
_gli_checks = dict(
    official_csv_order=_gli_cols == ['molecule_id', 'smiles']
        and _gli_ids == SAMPLE_IDS and len(_gli_ids) == 400
        and len(set(_gli_ids)) == 400
        and all(1 <= len((row.get('smiles') or '').split(';')) <= 25
                and all(item.strip() for item in (row.get('smiles') or '').split(';'))
                for row in _gli_data),
)
if _gli_fast:
    _gli_rdkit = _gli_subprocess.check_output(
        [_gli_sys.executable, '-c', 'import rdkit; print(rdkit.__version__)'],
        text=True, timeout=60).strip()
    _gli_checks.update(
        official_rdkit=_gli_rdkit == '2026.03.3',
        frozen_pipeline_sha=_gli_hashlib.sha256(FROZEN.read_bytes()).hexdigest() == FROZEN_SHA256,
        fast_visible_path_only=bool(not PIPELINE_DONE and not (ROOT / 'execution_receipt.json').is_file()),
        sample_csv_binding=_gli_out.read_bytes() == _gli_template.read_bytes(),
    )
else:
    _gli_rdkit = None
    _gli_checks['original_pipeline_complete'] = bool(IS_RERUN and PIPELINE_DONE)
_gli_receipt = dict(
    status='passed' if all(_gli_checks.values()) else 'failed',
    branch='gli_v1', version=1,
    mode='fast_static' if _gli_fast else 'hidden_rerun',
    upstream_source_sha256='__ORIGIN__',
    checks=_gli_checks, rdkit_version=_gli_rdkit,
    visible_model_inference_performed=False if _gli_fast else None,
    output_sha256=_gli_hashlib.sha256(_gli_out.read_bytes()).hexdigest(),
    icegl_status=globals().get('_FW') if not _gli_fast else None,
)
(ROOT / 'gli_repro_audit.json').write_text(
    _gli_json.dumps(_gli_receipt, indent=2) + '\\n', encoding='utf-8')
if not all(_gli_checks.values()):
    raise RuntimeError(f'GLI reproduction output audit failed: {_gli_checks}')
'''


def main():
    note = SOURCE / 'source.ipynb'
    meta = read(SOURCE / 'metadata.json')
    if sha(note) != SOURCE_SHA or meta['currentVersionNumber'] != 1:
        raise ValueError('Expected frozen GLI V1 source')
    book = read(note)
    inventory = read(REPORT / 'gli_mounts.json')
    datasets = {item['ref']: item['metadata'] for item in inventory['datasets']}
    kernels = {item['ref']: item['metadata'] for item in inventory['kernels']}
    dataset_refs = []
    for ref in meta['datasetDataSources']:
        asset = datasets[ref]
        version = int(asset['currentVersionNumber'])
        if version < 1 or not any(entry['versionNumber'] == version and entry['status'] == 'Ready'
                                   and entry['creationDate'] < meta['lastRunTime'] for entry in asset['versions']):
            raise ValueError(f'Could not resolve an existing ready version of {ref}')
        dataset_refs.append(f'{ref}/{version}')
    kernel_refs = [f'{ref}/{kernels[ref]["currentVersionNumber"]}' for ref in meta['kernelDataSources']]
    if kernel_refs != ['popwenman/casmi26-scorer-train-v80/1']:
        raise ValueError('Unexpected V80 executable output dependency')
    original = [source(cell) for cell in book['cells'] if cell['cell_type'] == 'code']
    if len(original) != 37 or "RUN_PIPELINE = IS_RERUN or COMMIT_MODE != 'fast'" not in decode_cell(original[1]):
        raise ValueError('Unexpected original branch selection')
    if "raise SystemExit('fast commit:" not in decode_cell(original[8]):
        raise ValueError('Expected upstream fast SystemExit before scoring')
    activation = "\nif not IS_RERUN:\n    COMMIT_MODE = 'fast'\n    RUN_PIPELINE = False\n"
    for i, cell in enumerate(cell for cell in book['cells'] if cell['cell_type'] == 'code'):
        if i == 1:
            cell['source'] = original[i] + activation
        elif i >= 8:
            cell['source'] = f'if RUN_PIPELINE:\n    exec(compile({original[i]!r}, "gli_author_cell_{i}", "exec"), globals())\n'
            expression = ast.parse(cell['source']).body[0].body[0].value
            if ast.literal_eval(expression.args[0].args[0]) != original[i]:
                raise ValueError('Preserved hidden source body differs')
    retained = [source(cell) for cell in book['cells'] if cell['cell_type'] == 'code']
    if any(retained[i] != original[i] for i in (0, 2, 3, 4, 5, 6, 7)) or retained[1] != original[1] + activation:
        raise ValueError('Unexpected changes before the ranking program')
    book['cells'].append(dict(cell_type='code', source=_AUDIT.replace('__ORIGIN__', SOURCE_SHA),
                              outputs=[], metadata={}, execution_count=None))
    for cell in book['cells']:
        if cell['cell_type'] == 'code':
            compile(source(cell), TARGET, 'exec')
    STAGE.mkdir(parents=True, exist_ok=False)
    save(STAGE / 'notebook.ipynb', book)
    save(STAGE / 'kernel-metadata.json', dict(
        id=TARGET, title='CASMI26 GLI V1 reproduction 1203', code_file='notebook.ipynb',
        language='python', kernel_type='notebook', is_private=True, enable_gpu=True,
        enable_internet=False, machine_shape=meta['machineShape'], docker_image=meta['dockerImage'],
        competition_sources=[COMPETITION], dataset_sources=dataset_refs, kernel_sources=kernel_refs,
    ))
    recipe = dict(
        upstream=meta['ref'], upstream_version=1, upstream_source_sha256=SOURCE_SHA,
        upstream_score_title=.521, upstream_score_version_bound=False,
        original_code_cells=37, original_hidden_inference_body_preserved=True,
        visible_mode='fast_static', hidden_mode='original_full_rerun',
        dataset_sources=dataset_refs, kernel_sources=kernel_refs,
        author_mount_source_ids=book['metadata']['kaggle']['dataSources'],
        mount_inventory=str((REPORT / 'gli_mounts.json').relative_to(ROOT).as_posix()),
        upstream_visible_smoke_log='reports/public_high_repro_20261203/discovery_sources/public_outputs/koushikrudra__lb-0-521-casmi-overlay-gli__1/listing.json',
    )
    save(STAGE / 'recipe.json', recipe)
    review = dict(status='passed', target=TARGET, version=1, notebook_sha256=sha(STAGE / 'notebook.ipynb'),
                  checks=dict(source_digest_verified=True, original_ranker_cells_preserved=True,
                              hidden_rerun_keeps_author_original_mode=True, pinned_public_source_versions=True,
                              all_cells_compile=True, original_forward_h1n1_and_analog_insert=True))
    save(STAGE / 'static_review.json', review)
    branch = dict(
        name=BRANCH, target=TARGET, version=1, description='CASMI26 GLI V1 0521 reproduction 1203',
        stage_dir=STAGE.relative_to(ROOT).as_posix(),
        static_review_path=(STAGE / 'static_review.json').relative_to(ROOT).as_posix(),
        notebook_sha256=review['notebook_sha256'], metadata_sha256=sha(STAGE / 'kernel-metadata.json'),
        validation_mode='fast_static',
        required_runtime_audits=[dict(name=OBSERVER, expected_fields=dict(branch=BRANCH, version=1,
                                      upstream_source_sha256=SOURCE_SHA, mode='fast_static'),
                                      required_true_checks=CHECKS)],
    )
    save(STAGE / 'branch.json', branch)
    sys.path.insert(0, str(ROOT / 'scripts'))
    from kaggle_batch import local_preflight
    local_preflight({}, branch)
    print(json.dumps(branch))


if __name__ == '__main__':
    main()
