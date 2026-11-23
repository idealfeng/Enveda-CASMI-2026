"""Freeze the published goodpjw2008 V7 pipeline and bind its runtime audit."""

import ast
import hashlib
from pathlib import Path

import kaggle_batch
from build_taey_repro_20261121 import SOURCE_A_FILTER, read, save, sha, text

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'reports/public_high_repro_20261123'
OUT = ROOT / 'submission/public_high_repro_20261123'
UPSTREAM = 'goodpjw2008/enveda-casmi-stack-npx-e180x-1-1-lb-0-505'
SOURCE = REPORT / 'sources' / UPSTREAM.replace('/', '__')
SOURCE_SHA = 'a7e9b7f609ed56a24e67d90eea23ed522e5fe9ec21da9de4fb04f73e1d45eddb'
PARENT = ROOT / 'submission/public_repro_20261121/taey0495_gnps_filter'
BRANCH = 'goodpjw505_v7_gnps_filter'
TARGET = 'stormseye/casmi26-goodpjw505-v7-1123'

AUDIT = r'''
import csv as _v7_csv
import hashlib as _v7_hashlib
import io as _v7_io
import json as _v7_json
from pathlib import Path as _V7Path
import rdkit as _v7_rdkit

_v7_recipe = __RECIPE__
_v7_checks = {}
_v7_work = _V7Path(ROOT)
_v7_input = _V7Path(INPUT)
_v7_hidden = bool(IS_RERUN)

def _v7_sha(path):
    with path.open('rb') as handle:
        return _v7_hashlib.file_digest(handle, 'sha256').hexdigest()

def _v7_read(name):
    return _v7_json.loads((_v7_work / name).read_text(encoding='utf-8'))

def _v7_asset(slug, name, expected):
    hits = [p for p in _v7_input.rglob(name) if slug in p.parts]
    return len(hits) == 1 and _v7_sha(hits[0]) == expected

_v7_csv_path = _v7_work / 'submission.csv'
_v7_rows = list(_v7_csv.reader(_v7_io.StringIO(_v7_csv_path.read_text(encoding='utf-8'), newline='')))
_v7_checks['official_csv'] = (
    _v7_rows[0] == ['molecule_id', 'smiles']
    and [row[0] for row in _v7_rows[1:]] == SAMPLE_IDS
    and len(SAMPLE_IDS) == len(set(SAMPLE_IDS))
    and all(len(row) == 2 and 1 <= len(row[1].split(';')) <= 25
            and all(row[1].split(';')) for row in _v7_rows[1:]))
_v7_checks['official_rdkit'] = _v7_rdkit.__version__ == '2026.03.3'
_v7_checks['parent_weights'] = (
    _v7_sha(_V7Path(PUB_BUNDLE) / 'final_model.pt') == _v7_recipe['public_model_sha256']
    and _v7_sha(_V7Path(OURS_BUNDLE) / 'final_model.pt') == _v7_recipe['v80_model_sha256'])
_v7_checks['library_assets'] = (
    all(_v7_asset('casmi26-extlib-gnps-full', name, pin)
        for name, pin in _v7_recipe['gnps_sha256'].items())
    and _v7_asset('casmi-2026-spectral-library-massbankharmonized', 'spectra.parquet',
                   _v7_recipe['massbank_sha256']))
_v7_checks['gnps_filter'] = _v7_read('taey_gnps_filter.json') == {
    'input_rows': 198581, 'excluded_nist_annotated': 117, 'retained_rows': 198464}
_v7_checks['npx_and_fr_assets'] = (
    all(_v7_asset('casmi26-fr3to25-clean', name, pin)
        for name, pin in _v7_recipe['fr_sha256'].items())
    and _v7_asset('casmi26-natural-product-knowledge-table', 'natural_products.parquet',
                  _v7_recipe['natural_products_sha256']))
_v7_net = _v7_read('n035net_audit.json')
_v7_ab = _v7_read('apex_extlib_audit.json')
_v7_p5 = _v7_read('p5tail_audit.json')
_v7_fr = _v7_read('fr3to25_audit.json')
_v7_checks['network_and_ab_config'] = (
    _v7_net.get('arm') == 'D' and _v7_net.get('lock1') is True
    and _v7_net.get('lambda_value') == .35 and _v7_ab.get('molecules') == len(SAMPLE_IDS)
    and (_v7_work / 'submission_pre_apex_extlib.csv').is_file())
_v7_checks['published_tail_config'] = (
    (_F3_KEEP, _F3_W) == (2, 3.0)
    and (_AP_ON, _AP_KEEP1, _AP_LAM, _AP_GAMMA, _AP_N_TRAIN, _AP_TREES) == (True, True, .5, 1.5, 60000, 300)
    and not globals().get('_AP_GATE', False)
    and (_UNIQ_ON, _UNIQ_FP, _UNIQ_DELTA_FP) == (True, True, 0.0)
    and (_NPX_ON, _NPX_RANK1, _NPX_LAM, _NPX_N) == (True, True, .35, 25000)
    and (_EX_ON, _EX_TIER_B, _EX_VERSION, _EX_COMMON_MIN, _EX_SOLO_A) ==
        (True, True, '1.1.0', 2, ('pluskal_ms2', 'drug_plus')))

if _v7_hidden:
    _v7_audit = {key: _v7_read(key + '_audit.json') for key in ('aprior', 'uniq', 'npx', 'e180x')}
    _v7_checks['stage_scope'] = (
        all(globals().get(name) is True for name in ('PIPELINE_DONE', 'NEURAL_OK', 'CONSENSUS_OK'))
        and _v7_net.get('status') == 'applied'
        and _v7_p5.get('status', '').startswith('applied')
        and _v7_fr.get('status') == 'applied'
        and all(row.get('status') == 'applied' for row in _v7_audit.values()))
    _v7_checks['stage_order_bound'] = _v7_fr.get('input_sha256') == _v7_p5.get('output_sha256')
    _v7_checks['new_components_exercised'] = (
        _v7_audit['aprior'].get('train_molecules') == 60000
        and _v7_audit['aprior'].get('scored', 0) > 0
        and _v7_audit['aprior'].get('top1_changed') == 0
        and all(_v7_audit[name].get('molecules') == len(SAMPLE_IDS) for name in ('uniq', 'npx', 'e180x'))
        and _v7_audit['e180x'].get('tier_a', 0) > 100000)
else:
    _v7_audit = {'aprior': globals().get('_ap_info'), 'npx': globals().get('_info'),
                 'e180x': globals().get('_ex_info')}
    _v7_checks['stage_scope'] = (
        not PIPELINE_DONE and _v7_net.get('status') == 'fast commit: original bytes kept'
        and _v7_p5.get('status') == 'fast commit: self-test and selection only, submission.csv unchanged'
        and _v7_fr.get('status') == 'fast commit: dry run only, submission.csv unchanged'
        and _v7_p5.get('rerun', {}).get('molecules', 0) > 0)
    _v7_checks['stage_order_bound'] = _v7_p5.get('output_sha256') == _v7_sha(_v7_csv_path)
    _v7_checks['new_components_exercised'] = (
        len(globals().get('_ap_models', [])) == 4 and len(globals().get('_ap_ll', [])) > 0
        and all(len(row) == 4 and all(x is not None for x in row) for row in _ap_ll)
        and len(globals().get('_gaps', {})) == 6
        and all(len(row) == 3 for row in _gaps.values())
        and globals().get('_m') is not None
        and isinstance(globals().get('_info'), dict)
        and isinstance(globals().get('_ex_info'), dict) and _ex_info.get('tier_a', 0) > 100000
        and npx_reorder(list('abcd'), [0.01, 0.1, 0.9, 0.5],
                        [False, True, True, False]) == list('cabd')
        and ex_reorder(list('pqrs'), ['KA', 'x', 'KB', 'y'], {'KA'}, {'KB'}) == list('qsrp'))

_v7_receipt = dict(status='passed' if all(_v7_checks.values()) else 'failed',
                   branch=_v7_recipe['branch'], version=1,
                   mode='hidden_full' if _v7_hidden else 'visible_smoke',
                   upstream_source_sha256=_v7_recipe['upstream_source_sha256'],
                   checks=_v7_checks, csv_sha256=_v7_sha(_v7_csv_path), components=_v7_audit)
(_v7_work / 'goodpjw505_repro_audit.json').write_text(
    _v7_json.dumps(_v7_receipt, indent=2, default=str) + '\n', encoding='utf-8')
if _v7_receipt['status'] != 'passed':
    raise RuntimeError('V7 reproduction checks failed: ' + repr(_v7_checks))
'''


def build():
    path = SOURCE / 'source.ipynb'
    metadata = read(SOURCE / 'metadata.json')
    if sha(path) != SOURCE_SHA or metadata['currentVersionNumber'] != 7 or metadata['ref'] != UPSTREAM:
        raise ValueError('Wrong source version')
    book = read(path)
    original = book['cells'].copy()
    parent = read(PARENT / 'kernel-metadata.json')
    for local, upstream in (('dataset_sources', 'datasetDataSources'), ('kernel_sources', 'kernelDataSources')):
        if [item.rsplit('/', 1)[0] for item in parent[local]] != metadata[upstream]:
            raise ValueError('Public V7 and team baseline dependency ordering differs')
    marker = '            mass_df = pd.read_parquet(mass_hits[0]) if mass_hits else None\n'
    raw_overlay = text(original[26])
    if raw_overlay.count(marker) != 1:
        raise ValueError('Expected exactly one GNPS loader hook')
    book['cells'][26] = dict(original[26], source=raw_overlay.replace(marker, marker + SOURCE_A_FILTER))
    recipe = read(PARENT / 'recipe.json')
    np_path = (ROOT / 'assets/kaggle/dmitriigluzdov/casmi26-natural-product-knowledge-table/v10'
               / 'natural_products.parquet')
    recipe.update(
        branch=BRANCH, upstream=UPSTREAM, upstream_version=7, upstream_source_sha256=SOURCE_SHA,
        upstream_confirmed_submission=58749432, upstream_public_score=.505,
        comparison_ref=58715019, comparison_public=.498,
        natural_products_sha256=sha(np_path), original_code_cells=sum(c['cell_type'] == 'code' for c in original),
        stage_order=['Network', 'AB', 'P5', 'FR', 'APRIOR', 'UNIQ', 'NPX', 'E180X 1.1'],
        notebook_adaptation='Same 117 GNPS NIST-annotation exclusions as team baseline plus appended observer.',
        training='Published APRIOR and NPX runtime training; final locked project files are not mounted.',
        training_validation='Published NPX gate is retained and uses labelled public enveda-np-examples from train.parquet.',
        builder_sha256=sha(Path(__file__)), own_public_score=None,
    )
    observer = AUDIT.replace('__RECIPE__', repr(recipe))
    book['cells'].append(dict(cell_type='code', source=observer, execution_count=None, outputs=[], metadata={}))
    for i, cell in enumerate(book['cells']):
        if cell['cell_type'] == 'code':
            compile(text(cell), f'{UPSTREAM}/V7/cell{i}', 'exec')
    for i in (34, 36, 38, 40, 42, 44):
        ast.parse(text(original[i]))
    stage = OUT / BRANCH
    stage.mkdir(parents=True, exist_ok=False)
    save(stage / 'recipe.json', recipe)
    save(stage / 'notebook.ipynb', book)
    parent.update(id=TARGET, title='CASMI26 Goodpjw505 V7 1123', docker_image=metadata['dockerImage'],
                  machine_shape=metadata['machineShape'])
    save(stage / 'kernel-metadata.json', parent)
    checks = dict(public_source_bound=sha(path) == SOURCE_SHA, all_cells_compiled=True,
                  original_cell_order_and_contents=all(original[i] == book['cells'][i]
                                                       for i in range(len(original)) if i != 26),
                  overlay_reversible=text(book['cells'][26]).replace(SOURCE_A_FILTER, '') == raw_overlay,
                  same_mounted_source_refs=True)
    notebook_pin = sha(stage / 'notebook.ipynb')
    review = dict(status='passed', target=TARGET, version=1, notebook_sha256=notebook_pin, checks=checks)
    save(stage / 'static_review.json', review)
    contract = dict(name='goodpjw505_repro_audit.json',
                    expected_fields=dict(branch=BRANCH, version=1, mode='visible_smoke',
                                         upstream_source_sha256=SOURCE_SHA),
                    required_true_checks=['official_csv', 'official_rdkit', 'parent_weights', 'library_assets',
                                          'gnps_filter', 'npx_and_fr_assets', 'network_and_ab_config',
                                          'published_tail_config', 'stage_scope', 'stage_order_bound',
                                          'new_components_exercised'])
    branch = dict(name=BRANCH, target=TARGET, version=1, description='CASMI26 Goodpjw 0.505 V7 repro GNPS filter',
                  stage_dir=stage.relative_to(ROOT).as_posix(), notebook_sha256=notebook_pin,
                  metadata_sha256=sha(stage / 'kernel-metadata.json'), validation_mode='smoke',
                  static_review_path=(stage / 'static_review.json').relative_to(ROOT).as_posix(),
                  required_runtime_audits=[contract])
    manifest = dict(schema_version=1, competition=kaggle_batch.COMPETITION, batch_id=OUT.name,
                    state_root=REPORT.relative_to(ROOT).as_posix(), max_submissions=1,
                    baseline_public_score=.498, branches=[branch])
    save(OUT / 'manifest.json', manifest)
    kaggle_batch.local_preflight(kaggle_batch.load_manifest(OUT / 'manifest.json'), branch)
    save(REPORT / 'local_preflight.json', review)


if __name__ == '__main__':
    build()
