"""Freeze the public Apex notebook with the team's existing GNPS reference policy."""

from pathlib import Path

import pyarrow.parquet as pq

from build_taey_repro_20261121 import (
    AUDIT, COMPETITION, ROOT, SOURCE_A_FILTER, dataset_pins, read, save, sha, text,
)
from kaggle_batch import branch_sha, load_manifest, local_preflight


REPORT = ROOT / 'reports/apex_repro_20261121'
OUT = ROOT / 'submission/apex_repro_20261121'
PUBLIC = ROOT / 'reports/public_repro_20261121/sources'
TAEY = ROOT / 'submission/public_repro_20261121/taey0495_gnps_filter'
SOVEREIGN = PUBLIC / 'jtheyogi__enveda-casmi26-apex-0498-sovereign'
V606 = PUBLIC / 'k3rn3l__casmi26-v606-apex498'
TAEY_ORIGINAL = PUBLIC / 'taeyangg4__casmi26-lb-0-495-network-fr-p5-tail/source.ipynb'
BRANCH = 'apex0498_gnps_filter'
TARGET = 'stormseye/casmi26-apex0498-gnps-filter-1121'
APEX_SHA = '01760bd86908fa5a6f0a784405a4b6bff7a0b8f41b7199c36fd828fca234b738'
LOTUS_REF = 'qwertykeypadapple/casmi26-lotus-candidates'
LOTUS_SHA = '7684b51f72a2d4c073a8d2435fff14cce0a0e7364ac7904101b8f93990f0ac2f'
LOTUS_COLUMNS = ['smiles', 'inchikey14', 'formula', 'monoisotopic_mass', 'source']
LOTUS_FILE = 'candidates_lotus.parquet'
POP_SHA = '33955e2fb32d3e8b6d030f5585f7823097194829f434df90f8214be44b7ba764'

ATTRIBUTION = """
## Reproduction credits and data licenses

This notebook reproduces [jtheyogi's Apex 0498 Sovereign V1](https://www.kaggle.com/code/jtheyogi/enveda-casmi26-apex-0498-sovereign), which has the same notebook bytes as [k3rn3l's V606 V2](https://www.kaggle.com/code/k3rn3l/casmi26-v606-apex498). It builds on [Taeyang's Network, FR and P5 V2](https://www.kaggle.com/code/taeyangg4/casmi26-lb-0-495-network-fr-p5-tail). The original credits and license notices are preserved. This working copy pins dependencies, filters 117 GNPS records with NIST matching annotations to match our Taeyang comparison, and adds runtime checks.

The [Natural Product Knowledge Table v10](https://www.kaggle.com/datasets/dmitriigluzdov/casmi26-natural-product-knowledge-table) credits the LOTUS initiative and its contributors for materials distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribution includes the [LOTUS initiative publication](https://doi.org/10.7554/eLife.70780), by Adriano Rutz and colleagues. The separately mounted [LOTUS candidate table v2](https://www.kaggle.com/datasets/qwertykeypadapple/casmi26-lotus-candidates), prepared by qwertykeypadapple from the [LOTUS frozen metadata](https://doi.org/10.5281/zenodo.19360665), is marked CC0 1.0 in its file README and is used unchanged.

The visible fast run checks the inputs, format example, AB, and lightweight tail diagnostics. The actual Apex merge and full ranking pipeline execute during the scoring rerun. The 0.498 label comes from the upstream title.
"""

# Both original LOTUS reads happen in cell 22. Observe the returned frames
# without changing selection, errors, data, or the original cell.
WATCH_MERGE = r'''
def _apex_sha(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()

_apex_lotus_asset = __LOTUS__
_apex_lotus_paths = list(INPUT.rglob(_apex_lotus_asset['filename']))
if (len(_apex_lotus_paths) != 1
        or 'casmi26-lotus-candidates' not in _apex_lotus_paths[0].parts
        or _apex_sha(_apex_lotus_paths[0]) != _apex_lotus_asset['sha256']):
    raise ValueError('Apex requires one exact LOTUS candidate table')
_apex_lotus_path = _apex_lotus_paths[0]
if list(INPUT.rglob('ext_mass.parquet')):
    raise ValueError('The pinned GNPS table has no aligned ext_mass.parquet')
_apex_pop_paths = list(INPUT.rglob('pool_popularity.csv'))
if (len(_apex_pop_paths) != 1 or 'casmi26-pubchem-popularity-prior' not in _apex_pop_paths[0].parts
        or _apex_sha(_apex_pop_paths[0]) != __POP_SHA__):
    raise ValueError('Apex requires the pinned documentation and spectral prior')

_apex_lotus_reads = []
_apex_original_read_parquet = pd.read_parquet

def _apex_read_parquet(path, *args, **kwargs):
    frame = _apex_original_read_parquet(path, *args, **kwargs)
    if isinstance(path, (str, Path)) and Path(path).resolve() == _apex_lotus_path.resolve():
        projection = kwargs.get('columns')
        _apex_lotus_reads.append(dict(projection=list(projection) if projection is not None else None,
                                     columns=list(frame.columns), rows=len(frame)))
    return frame

pd.read_parquet = _apex_read_parquet
'''

PROVE_MERGE = r'''
pd.read_parquet = _apex_original_read_parquet
_apex_merge = json.loads((ROOT / 'merge_report.json').read_text())
_apex_hidden = bool(IS_RERUN)
_apex_merge_checks = {
    'apex_lotus_asset_exact': _apex_sha(_apex_lotus_path) == _apex_lotus_asset['sha256'],
}
_apex_counts = {}
if _apex_hidden:
    _apex_counts = {name: _apex_merge.get(name, default) for name, default in
                    (('lotus_fills', None), ('lib_leader_promotions', 0), ('promotions', 0))}
    _apex_merge_checks.update(
        apex_merge_stage_scope=_apex_merge.get('status') == 'applied'
        and _apex_merge.get('rows') == _apex_merge.get('merged') == len(SAMPLE_IDS)
        and _apex_merge.get('output_sha256') == _apex_sha(ROOT / 'submission.csv'),
        apex_lotus_ingestion_scope=_apex_lotus_reads == [
            dict(projection=None, columns=_apex_lotus_asset['columns'], rows=_apex_lotus_asset['rows']),
            dict(projection=['inchikey14'], columns=['inchikey14'], rows=_apex_lotus_asset['rows']),
        ],
        apex_promotion_count_scope=all(type(n) is int and n >= 0 for n in _apex_counts.values())
        and _apex_counts['lib_leader_promotions'] + _apex_counts['promotions'] <= len(SAMPLE_IDS)
        and _apex_counts['lotus_fills'] <= 25 * len(SAMPLE_IDS),
    )
else:
    _apex_merge_checks.update(
        apex_merge_stage_scope=not PIPELINE_DONE and _apex_merge.get('status') == 'skipped_fast_commit',
        apex_lotus_ingestion_scope=not _apex_lotus_reads,
        apex_promotion_count_scope=not _apex_counts,
    )
_apex_merge_receipt = dict(
    status='passed' if all(_apex_merge_checks.values()) else 'failed', checks=_apex_merge_checks,
    stage_executed=_apex_hidden, merge_status=_apex_merge.get('status'),
    merge_output_sha256=_apex_merge.get('output_sha256'), lotus=_apex_lotus_asset,
    lotus_reads=_apex_lotus_reads, counts=_apex_counts,
)
(ROOT / 'apex_merge_audit.json').write_text(json.dumps(_apex_merge_receipt, indent=2) + '\n', encoding='utf-8')
if _apex_merge_receipt['status'] != 'passed':
    raise RuntimeError('Apex merge scope or evidence checks failed: ' + repr(_apex_merge_checks))
'''


def source_cell(kind, source):
    cell = dict(cell_type=kind, source=source, metadata={})
    if kind == 'code':
        cell.update(outputs=[], execution_count=None)
    return cell


def replace_once(source, marker, replacement):
    if source.count(marker) != 1:
        raise ValueError('Expected one pinned source boundary: ' + marker)
    return source.replace(marker, replacement, 1)


def lotus_asset():
    local = ROOT / 'assets/kaggle' / LOTUS_REF / 'v2' / LOTUS_FILE
    info = read(local.with_name(local.name + '.receipt.json'))
    schema = pq.ParquetFile(local)
    if ((info['ref'], info['version'], info['bytes'], info['sha256'])
            != (LOTUS_REF, 2, local.stat().st_size, sha(local))
            or info['sha256'] != LOTUS_SHA or schema.schema_arrow.names != LOTUS_COLUMNS
            or schema.metadata.num_rows != 149983):
        raise ValueError('LOTUS local download receipt or parquet schema differs')
    return dict(ref=LOTUS_REF, version=2, sha256=LOTUS_SHA, rows=schema.metadata.num_rows,
                bytes=local.stat().st_size, columns=LOTUS_COLUMNS, filename=LOTUS_FILE,
                local_path=local.relative_to(ROOT).as_posix(),
                receipt_sha256=sha(local.with_name(local.name + '.receipt.json')))


def build():
    book = read(SOVEREIGN / 'source.ipynb')
    originals = book['cells'][:]
    apex, v606 = (read(folder / 'metadata.json') for folder in (SOVEREIGN, V606))
    for folder, meta, version in ((SOVEREIGN, apex, 1), (V606, v606, 2)):
        if sha(folder / 'source.ipynb') != APEX_SHA or meta['current_version_number'] != version:
            raise ValueError('Public notebook version or source bytes differ')
    control = read(TAEY / 'recipe.json')
    control_cells = read(TAEY_ORIGINAL)['cells']
    if (sha(TAEY_ORIGINAL) != control['upstream_source_sha256']
            or len(originals) != len(control_cells)
            or [i for i, c in enumerate(originals) if c['cell_type'] == 'code'
                and text(c) != text(control_cells[i])] != [22]):
        raise ValueError('Apex differs from the fixed Taey control outside the merge cell')
    lotus = lotus_asset()
    deps = control['dataset_sources'] + [LOTUS_REF + '/2']
    if ({ref.rsplit('/', 1)[0] for ref in deps} != set(apex['dataset_data_sources'])
            or apex['dataset_data_sources'] != v606['dataset_data_sources']
            or apex['kernel_data_sources'] != v606['kernel_data_sources']
            or apex['kernel_data_sources'] != [ref.rsplit('/', 1)[0] for ref in control['kernel_sources']]
            or apex['model_data_sources'] or v606['model_data_sources']):
        raise ValueError('Public dependency set differs from fixed control plus LOTUS')
    # Public metadata orders LOTUS before the wheel. Keep that exact order.
    versioned = {ref.rsplit('/', 1)[0]: ref for ref in deps}
    deps = [versioned[ref] for ref in apex['dataset_data_sources']]
    if (dataset_pins('casmi26-extlib-gnps-full', tuple(control['gnps_sha256'])) != control['gnps_sha256']
            or dataset_pins('casmi26-fr3to25-clean', tuple(control['fr_sha256'])) != control['fr_sha256']):
        raise ValueError('Pinned shared GNPS or FR assets differ')
    if sha(ROOT / 'assets/kaggle/dmitriigluzdov/casmi26-pubchem-popularity-prior/v13/pool_popularity.csv') != POP_SHA:
        raise ValueError('Pinned documentation and spectral prior differs')
    recipe = dict(
        branch=BRANCH, upstream=apex['ref'], upstream_version=1, upstream_source_sha256=APEX_SHA,
        same_source=dict(ref=v606['ref'], version=2, docker_image=v606['docker_image']),
        docker_image=apex['docker_image'], official_title_claim=.498, verified_apex_public_score=None,
        comparison_ref=58652294, comparison_public=.495,
        comparison_recipe_sha256=sha(TAEY / 'recipe.json'), original_code_cells=19,
        notebook_adaptation='117 GNPS NIST-annotated entries excluded using the identical Taey hook. '
        'Runtime observations and credits added. Original ranker code unchanged.',
        lotus=lotus, pubchem_prior_sha256=POP_SHA, dataset_sources=deps,
        original_gnps_provenance_policy_changed=True, local_metric='2026.03.3',
        **{key: control[key] for key in ('kernel_sources', 'fr_sha256', 'gnps_sha256',
                                        'massbank_sha256', 'public_model_sha256', 'v80_model_sha256')},
    )
    originals_with_filter = originals[:]
    marker = '            mass_df = pd.read_parquet(mass_hits[0]) if mass_hits else None\n'
    actual_ab = replace_once(text(originals[27]), marker, marker + SOURCE_A_FILTER)
    originals_with_filter[27] = dict(originals[27], source=actual_ab)
    watch = WATCH_MERGE.replace('__LOTUS__', repr(lotus)).replace('__POP_SHA__', repr(POP_SHA))
    final = replace_once(AUDIT, '_taey_receipt = dict(', '''
_taey_checks.update(_apex_merge_checks)
_apex_massbank_paths = sorted(INPUT.rglob('spectra.parquet'),
                              key=lambda p: ('massbank' not in str(p).lower(), len(str(p))))
_taey_checks['massbank_selected'] = bool(_apex_massbank_paths) and _apex_massbank_paths[0] == _taey_massbank
_taey_receipt = dict(apex_stage_executed=_apex_hidden, apex_merge=_apex_merge_receipt,
''').replace('__RECIPE__', repr(recipe)).replace('taey_repro_audit.json', 'apex_repro_audit.json')
    final = final.replace('Taey reproduction observer:', 'Apex reproduction observer:')
    book['cells'] = [*originals_with_filter[:22], source_cell('code', watch), originals_with_filter[22],
                     source_cell('code', PROVE_MERGE), *originals_with_filter[23:],
                     source_cell('markdown', ATTRIBUTION), source_cell('code', final)]
    original_indices = [i for i in range(len(book['cells']) - 2) if i not in (22, 24)]
    if ([book['cells'][i] for i in original_indices] != originals_with_filter
            or actual_ab.replace(SOURCE_A_FILTER, '') != text(originals[27])
            or sum(c['cell_type'] == 'code' for c in originals) != recipe['original_code_cells']):
        raise ValueError('Original notebook reconstruction failed')
    for cell in book['cells']:
        if cell['cell_type'] == 'code':
            compile(text(cell), apex['ref'], 'exec')

    stage = OUT / BRANCH
    stage.mkdir(parents=True, exist_ok=False)
    REPORT.mkdir(parents=True, exist_ok=True)
    save(stage / 'notebook.ipynb', book)
    save(stage / 'recipe.json', recipe)
    metadata = dict(read(TAEY / 'kernel-metadata.json'), id=TARGET,
                    title='CASMI26 Apex Sovereign GNPS Filter 1121',
                    machine_shape=apex['machine_shape'], docker_image=apex['docker_image'], dataset_sources=deps)
    save(stage / 'kernel-metadata.json', metadata)
    review = dict(status='passed', version=1, target=TARGET, notebook_sha256=sha(stage / 'notebook.ipynb'),
                  checks=dict(public_bytes_and_versions=True, sole_apex_source_change_is_merge=True,
                              original_notebook_retained_except_identical_gnps_hook=True,
                              exact_local_lotus_and_shared_assets=True, compiled_code=True))
    save(stage / 'static_review.json', review)
    contract = dict(
        name='apex_repro_audit.json',
        expected_fields=dict(branch=BRANCH, version=1, mode='visible_smoke',
                             upstream_source_sha256=APEX_SHA, apex_stage_executed=False),
        required_true_checks=['official_csv_order', 'official_rdkit', 'public_and_v80_exact_weights',
                              'network_fixed_d_l1', 'raw_ab_completed', 'fragment_assets_exact',
                              'p5_final_csv_bound', 'expected_stage_scope', 'gnps_provenance_filtered',
                              'massbank_selected', 'apex_lotus_asset_exact', 'apex_merge_stage_scope',
                              'apex_lotus_ingestion_scope', 'apex_promotion_count_scope'],
    )
    branch = dict(name=BRANCH, target=TARGET, version=1, description='Apex Sovereign V1 with fixed GNPS policy',
                  stage_dir=stage.relative_to(ROOT).as_posix(), notebook_sha256=review['notebook_sha256'],
                  metadata_sha256=sha(stage / 'kernel-metadata.json'), validation_mode='smoke',
                  static_review_path=(stage / 'static_review.json').relative_to(ROOT).as_posix(),
                  required_runtime_audits=[contract])
    manifest_path = OUT / 'manifest.json'
    save(manifest_path, dict(schema_version=1, competition=COMPETITION, batch_id=OUT.name,
                             state_root=REPORT.relative_to(ROOT).as_posix(), max_submissions=1,
                             baseline_public_score=.495, branches=[branch]))
    local_preflight(load_manifest(manifest_path), branch)
    receipt = dict(status='local_preflight_passed', branch_sha256=branch_sha(branch),
                   manifest=manifest_path.relative_to(ROOT).as_posix(), manifest_sha256=sha(manifest_path),
                   notebook_sha256=branch['notebook_sha256'], kernel_metadata_sha256=branch['metadata_sha256'],
                   recipe_sha256=sha(stage / 'recipe.json'), builder_sha256=sha(Path(__file__)),
                   source_sha256=APEX_SHA, lotus_sha256=LOTUS_SHA, cloud_launched=False,
                   competition_submission_performed=False)
    save(REPORT / 'local_preflight.json', receipt)
    print(receipt)


if __name__ == '__main__':
    build()
