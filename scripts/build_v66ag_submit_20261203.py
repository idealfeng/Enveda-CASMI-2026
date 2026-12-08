"""Freeze the V66AG V1 inference with its byte-identical published analog assets."""

import ast
from base64 import b85decode, b85encode
from hashlib import sha256
import json
from lzma import compress, decompress
from pathlib import Path
from textwrap import dedent, indent

from kaggle_batch import COMPETITION, ROOT, read, save, sha


ROUND = 'public_high_submit_20261203'
ROOT_REPORT = ROOT / 'reports' / ROUND
SOURCE_DIR = ROOT / 'reports/public_high_repro_20261203/sources'
AUTHOR = SOURCE_DIR / 'josepedrosolano__casmi26-v66ag_v1'
SOURCE_PIN = 'e9e35c495980edbed410fe831fa6674f434782ebc4a67bb327ddb1c60b0cf100'
PUBLIC_FORK = SOURCE_DIR / 'kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2/source.ipynb'
FORK_PIN = '397e402ae8804fb922a283316fdc79776159beff5cacce6cba24b6007e4f3536'
ANALOG_PATH = ROOT_REPORT / 'v66ag_provenance'
TARGET = 'stormseye/casmi26-v66ag-v1-0517-public-repro-1203'
BRANCH = 'v66ag_v1'
STAGE = ROOT / 'submission' / ROUND / BRANCH
OBSERVER_NAME = 'v66ag_v1_audit.json'
LOCATOR = "    src = next(iter(glob.glob('/kaggle/input/**/analog_core.py', recursive=True)), None)"
PINNED_LOCATOR = "    src = str(_v66ag_input / 'analog_core.py')"

OBSERVER = dedent('''
    from pathlib import Path as _ObservedPath
    import hashlib as _observe_hashlib
    import json as _observe_json
    import pandas as _observe_pd

    _observed_analog = __ANALOG_PINS__
    _observed_input = _ObservedPath('/kaggle/input')
    _observed_csv = _ObservedPath('/kaggle/working/submission.csv')
    _observed_sample = COMP / 'sample_submission.csv'
    if not RUN_PIPELINE:
        materialise_sources()
        _observed_csv.write_bytes(_observed_sample.read_bytes())
    _observed_pred = _observe_pd.read_csv(_observed_csv, dtype=str, keep_default_na=False)
    _observed_ids = _observe_pd.read_csv(_observed_sample, dtype=str, keep_default_na=False)
    _observed_pid = [p for p in _observed_input.rglob('vt_pid.npy') if 'casmi26-vtpid' in str(p)]
    _observed_checks = {
        'dynamic_csv': list(_observed_pred) == list(_observed_ids) == ['molecule_id', 'smiles']
            and _observed_pred.molecule_id.tolist() == _observed_ids.molecule_id.tolist()
            and _observed_pred.molecule_id.is_unique and len(_observed_pred) > 0
            and all(1 <= len(s.split(';')) <= 25 and all(s.split(';')) for s in _observed_pred.smiles),
        'public_analog_payload': all(
            _observe_hashlib.sha256((_v66ag_input / name).read_bytes()).hexdigest() == pin
            for name, pin in _observed_analog.items()),
        'public_vt_parent_input': len(_observed_pid) == 1 and _observed_pid[0].stat().st_size == 190809696,
        'run_scope': bool(globals().get('PIPELINE_DONE')) if IS_RERUN else (
            not RUN_PIPELINE and len(_observed_pred) == 400 and _observed_csv.read_bytes() == _observed_sample.read_bytes()),
    }
    _observed_receipt = dict(status='passed' if all(_observed_checks.values()) else 'failed',
        branch='v66ag_v1', version=1, mode='hidden_full' if IS_RERUN else 'fast_static',
        checks=_observed_checks, upstream_source_sha256=__SOURCE_PIN__,
        output_sha256=_observe_hashlib.sha256(_observed_csv.read_bytes()).hexdigest(),
        model_inference_performed=bool(globals().get('PIPELINE_DONE')), output_rows=len(_observed_pred),
        analog_candidates_saved=_ObservedPath('/kaggle/working/analog_cands.json').is_file(),
        parent_spectrum_stage_output_saved=_ObservedPath('/kaggle/working/vt_lists.json').is_file())
    _observed_csv.with_name('__OBSERVER_NAME__').write_text(_observe_json.dumps(_observed_receipt, indent=2) + '\\n')
    if not all(_observed_checks.values()):
        raise RuntimeError('V66AG V1 source and output checks failed: ' + repr(_observed_checks))
''').lstrip()


def text(cell):
    return ''.join(cell['source'])


def packed(source, index, *, visible=False):
    """Execute the exact original cell in IPython's user namespace on the hidden path."""
    payload = b85encode(compress(source.encode('utf-8'), preset=6)).decode('ascii')
    restored = decompress(b85decode(payload)).decode('utf-8')
    if restored != source:
        raise ValueError('Source did not round-trip')
    compile(restored, f'author_v66ag_v1_cell_{index}', 'exec')
    wrapped = ('import base64 as _v66ag_base85, lzma as _v66ag_lzma\n'
               'exec(compile(_v66ag_lzma.decompress(_v66ag_base85.b85decode('
               f'{payload!r})).decode("utf-8"), "author_v66ag_v1_cell_{index}", "exec"), globals())\n')
    return wrapped if visible else 'if RUN_PIPELINE:\n' + indent(wrapped, '    ')


def code(source, identifier):
    return dict(cell_type='code', id=identifier, source=source, execution_count=None, outputs=[], metadata={})


def build():
    if sha(AUTHOR / 'source.ipynb') != SOURCE_PIN or sha(PUBLIC_FORK) != FORK_PIN:
        raise ValueError('Source SHA256 changed')
    book = read(AUTHOR / 'source.ipynb')
    metadata = read(AUTHOR / 'metadata.json')
    if metadata['ref'] != 'josepedrosolano/casmi26-v66ag' or metadata['currentVersionNumber'] != 1:
        raise ValueError('Expected the exact V66AG V1 author notebook')
    fork = read(PUBLIC_FORK)
    analog_cell = text(fork['cells'][31])
    loop = next(node for node in ast.parse(analog_cell).body if isinstance(node, ast.For))
    archive = ast.literal_eval(loop.iter.func.value)
    pins = {}
    for filename, (pin, payload) in archive.items():
        f = ANALOG_PATH / filename
        if decompress(b85decode(payload)) != f.read_bytes() or sha(f) != pin:
            raise ValueError(f'Published V66AG V1 output differs from AS355 copy: {filename}')
        pins[filename] = pin
    mount_report = ROOT_REPORT / 'gli_mounts.json'
    mounts = read(mount_report)
    datasets = {row['ref']: row['metadata'] for row in mounts['datasets']}
    public = []
    for ref in filter(None, metadata['datasetDataSources']):
        asset = datasets[ref]
        versions = [v['versionNumber'] for v in asset['versions']
                    if v['status'] == 'Ready' and v['creationDate'] < metadata['lastRunTime']]
        if not versions:
            raise ValueError(f'No ready public version preceding author run: {ref}')
        public.append(f'{ref}/{max(versions)}')
    kernels = ['popwenman/casmi26-scorer-train-v80/1']
    if [ref.rsplit('/', 1)[0] for ref in kernels] != metadata['kernelDataSources']:
        raise ValueError('V66AG V1 public output dependency differs')

    cells = book['cells']
    if len(cells) != 33 or not all(c['cell_type'] == 'code' for c in cells):
        raise ValueError('Expected the pinned set of author cells')
    if "RUN_PIPELINE = IS_RERUN or COMMIT_MODE != 'fast'" not in text(cells[1]):
        raise ValueError('Author hidden execution guard changed')
    if text(cells[30]).count(LOCATOR) != 1:
        raise ValueError('Expected exactly one private analog mount locator')
    activation = "if not IS_RERUN:\n    COMMIT_MODE = 'fast'\n    RUN_PIPELINE = False\n"
    final = [dict(cells[0], outputs=[], execution_count=None), dict(cells[1], outputs=[], execution_count=None),
             code(activation, 'v66ag-fast-static'), code(analog_cell, 'v66ag-public-analog-files')]
    for i, cell in enumerate(cells[2:], start=2):
        source = text(cell)
        if i == 30:
            source = source.replace(LOCATOR, PINNED_LOCATOR)
        final.append(dict(cell, source=packed(source, i, visible=i in (5, 6)),
                          outputs=[], execution_count=None))
    observer = (OBSERVER.replace('__ANALOG_PINS__', repr(pins)).replace('__SOURCE_PIN__', repr(SOURCE_PIN))
                .replace('__OBSERVER_NAME__', OBSERVER_NAME))
    final.append(code(observer, 'v66ag-observer'))
    for i, cell in enumerate(final):
        compile(text(cell), f'private_v66ag_cell_{i}', 'exec')
    staged = json.dumps(dict(book, cells=final), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(staged) >= 1_000_000:
        raise ValueError(f'Kaggle source-size cap: {len(staged)} bytes')
    STAGE.mkdir(parents=True, exist_ok=False)
    (STAGE / 'notebook.ipynb').write_bytes(staged)
    save(STAGE / 'kernel-metadata.json', dict(id=TARGET, title='CASMI26 V66AG V1 0517 Public Repro 1203',
         code_file='notebook.ipynb', language='python', kernel_type='notebook', is_private=True, enable_gpu=True,
         enable_internet=False, machine_shape=metadata['machineShape'], docker_image=metadata['dockerImage'],
         competition_sources=[COMPETITION], dataset_sources=public, kernel_sources=kernels))
    recipe = dict(branch=BRANCH, author_ref=metadata['ref'], author_version=1, author_source_sha256=SOURCE_PIN,
         claimed_public=0.517, dataset_sources=public, kernel_sources=kernels,
         numeric_dataset_mount_provenance='Latest Ready public versions preceding author run from official reads; José V1 metadata omits numeric IDs.',
         mount_proof_path=mount_report.relative_to(ROOT).as_posix(), mount_proof_sha256=sha(mount_report),
         original_anonymous_mount_replacement='Only analog_core.py locator changes to materialized exact source V1 published output files.',
         analog_public_outputs_sha256=pins, public_output_version=1, as355_payload_sha256=sha256(analog_cell.encode()).hexdigest(),
         visible_mode='fast_static', hidden_mode='original complete pipeline', storage='lossless LZMA cell wrappers',
         deployment_checks_not_used_to_rank=True, estimated_author_visible_smoke_seconds=2543)
    save(STAGE / 'recipe.json', recipe)
    notebook_pin = sha(STAGE / 'notebook.ipynb')
    checks = dict(author_notebook_hash=True, all_author_cells_roundtripped=True,
                  public_analog_files_have_exact_author_bytes=True, only_analog_locator_changed=True,
                  public_dependency_refs_and_order_verified=True, fast_visible_original_hidden_gate=True,
                  upstream_gpu_image_pinned=True, compiled_private_cells=True)
    review = dict(status='passed', target=TARGET, version=1, notebook_sha256=notebook_pin, checks=checks,
                  recipe_sha256=sha(STAGE / 'recipe.json'), source_size_bytes=len(staged))
    save(STAGE / 'static_review.json', review)
    save(STAGE / 'branch.json', dict(name=BRANCH, target=TARGET, version=1,
         description='CASMI26 V66AG V1 0517 public reproduction 1203', stage_dir=STAGE.relative_to(ROOT).as_posix(),
         notebook_sha256=notebook_pin, metadata_sha256=sha(STAGE / 'kernel-metadata.json'),
         static_review_path=(STAGE / 'static_review.json').relative_to(ROOT).as_posix(), validation_mode='fast_static',
         required_runtime_audits=[dict(name=OBSERVER_NAME, expected_fields=dict(branch=BRANCH, version=1,
             mode='fast_static', upstream_source_sha256=SOURCE_PIN), required_true_checks=[
                 'dynamic_csv', 'public_analog_payload', 'public_vt_parent_input', 'run_scope'])]))
    print(TARGET, notebook_pin, len(staged))


if __name__ == '__main__':
    build()
