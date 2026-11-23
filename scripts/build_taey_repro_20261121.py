"""Freeze the Taey V2 reproduction with a narrow reference-provenance exclusion."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'reports/public_repro_20261121'
OUT = ROOT / 'submission/public_repro_20261121'
SOURCE = REPORT / 'sources/taeyangg4__casmi26-lb-0-495-network-fr-p5-tail'
BRANCH = 'taey0495_gnps_filter'
TARGET = 'stormseye/casmi26-taey0495-gnps-filter-1121'
COMPETITION = 'enveda-CASMI26-molecule-id-mass-spectra'
UPSTREAM_SHA = '82a14431a2b4c59d9fe0f3d1423519747f9a77d8f8e2d5eb010aab7a6610152a'
PUBLIC_MODEL = '44436b2daec64373e66f9120dd2389c24fc83dd9430ebeeac18e3cb49dcb9642'
V80_MODEL = 'c08d2101154d057890de088be63834eb622468892a3b842512fdc5a65e02ff46'
FR_MODEL = '4888123625bfff8b56ee631b4048a402c5620ab5e7d403132de39814687443df'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode())


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def text(cell):
    source = cell['source']
    return ''.join(source) if isinstance(source, list) else source


def dataset_pins(slug, filenames):
    directory = ROOT / 'assets/kaggle/taeyangg4' / slug / 'v1'
    expected = {}
    for line in (directory / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        fields = line.split(maxsplit=1)
        if len(fields) == 2:
            expected[fields[1].lstrip('*').strip()] = fields[0]
    pins = {}
    for name in filenames:
        digest = sha(directory / name)
        if expected[name] != digest:
            raise ValueError(f'Published SHA256 mismatch for {slug}/{name}')
        pins[name] = digest
    return pins


AUDIT = r'''
# Reproduction observer. Ranking cells preserve the original algorithms.
import csv as _taey_csv
import glob as _taey_glob
import rdkit as _taey_rdkit

_taey_recipe = __RECIPE__
_taey_checks = {}
def _taey_sha(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()

def _taey_input(slug, filename):
    paths = [p for p in INPUT.rglob(filename) if slug in p.parts]
    if len(paths) != 1:
        raise ValueError(f'Expected one input for {slug}/{filename}')
    return paths[0]

_taey_network = json.loads((ROOT / 'n035net_audit.json').read_text())
_taey_ab = json.loads((ROOT / 'apex_extlib_audit.json').read_text())
_taey_ab_filter = json.loads((ROOT / 'taey_gnps_filter.json').read_text())
_taey_fr = json.loads((ROOT / 'fr3to25_audit.json').read_text())
_taey_p5 = json.loads((ROOT / 'p5tail_audit.json').read_text())
_taey_csv_path = ROOT / 'submission.csv'
with _taey_csv_path.open(newline='') as _taey_file:
    _taey_reader = _taey_csv.DictReader(_taey_file)
    _taey_rows = list(_taey_reader)
    _taey_checks['official_csv_order'] = (_taey_reader.fieldnames == ['molecule_id', 'smiles']
                                          and [row['molecule_id'] for row in _taey_rows] == SAMPLE_IDS
                                          and len(set(SAMPLE_IDS)) == len(SAMPLE_IDS))
_taey_guesses = [row['smiles'].split(';') for row in _taey_rows]
_taey_checks['candidate_counts'] = all(1 <= len(row) <= 25 and all(row) for row in _taey_guesses)
_taey_checks['official_rdkit'] = _taey_rdkit.__version__ == '2026.03.3'
_taey_checks['frozen_base_configuration'] = (COMMIT_MODE == 'fast' and V8 == 'MASS'
                                             and (POP_W, SPEC_W, NP_W) == (.12, .12, .12))
_taey_checks['public_and_v80_exact_weights'] = (
    _taey_sha(Path(PUB_BUNDLE) / 'final_model.pt') == _taey_recipe['public_model_sha256']
    and _taey_sha(Path(OURS_BUNDLE) / 'final_model.pt') == _taey_recipe['v80_model_sha256'])
_taey_checks['network_fixed_d_l1'] = (_taey_network.get('arm') == 'D'
                                    and _taey_network.get('lock1') is True
                                    and _taey_network.get('lambda_value') == .35)

_taey_mounts = {}
for _taey_name, _taey_expected in _taey_recipe['gnps_sha256'].items():
    _taey_path = _taey_input('casmi26-extlib-gnps-full', _taey_name)
    _taey_mounts[_taey_name] = _taey_sha(_taey_path)
    _taey_refs = sorted(_taey_glob.glob(str(INPUT) + '/**/' + _taey_name, recursive=True), key=len)
    _taey_checks['gnps_' + _taey_name] = (_taey_mounts[_taey_name] == _taey_expected
                                         and Path(_taey_refs[0]) == _taey_path)
_taey_massbank = _taey_input('casmi-2026-spectral-library-massbankharmonized', 'spectra.parquet')
_taey_checks['massbank_exact'] = _taey_sha(_taey_massbank) == _taey_recipe['massbank_sha256']
_taey_checks['raw_ab_completed'] = (_taey_ab.get('molecules') == len(SAMPLE_IDS)
                                    and isinstance(_taey_ab.get('hits'), int)
                                    and (ROOT / 'submission_pre_apex_extlib.csv').is_file())
_taey_checks['gnps_provenance_filtered'] = (_taey_ab_filter == {
    'input_rows': 198581, 'excluded_nist_annotated': 117, 'retained_rows': 198464})
_taey_checks['fragment_assets_exact'] = all(
    _taey_sha(_taey_input('casmi26-fr3to25-clean', name)) == expected
    for name, expected in _taey_recipe['fr_sha256'].items())
_taey_checks['p5_final_csv_bound'] = _taey_p5.get('output_sha256') == _taey_sha(_taey_csv_path)
if IS_RERUN:
    _taey_mode = 'hidden_full'
    _taey_checks['expected_stage_scope'] = (
        all(globals().get(name) for name in ('PIPELINE_DONE', 'NEURAL_OK', 'CONSENSUS_OK'))
        and _taey_network.get('status') == 'applied'
        and _taey_fr.get('status') == 'applied' and _taey_p5.get('status', '').startswith('applied'))
    _taey_checks['network_training_anchors_executed'] = bool(_taey_network.get('library', {}).get('library_entries'))
    _taey_checks['p5_consumed_fragment_output'] = _taey_p5.get('input_sha256') == _taey_fr.get('output_sha256')
else:
    _taey_mode = 'visible_smoke'
    _taey_checks['expected_stage_scope'] = (
        not PIPELINE_DONE and _taey_network.get('status') == 'fast commit: original bytes kept'
        and _taey_fr.get('status') == 'fast commit: dry run only, submission.csv unchanged'
        and _taey_p5.get('status') == 'fast commit: self-test and selection only, submission.csv unchanged'
        and _taey_p5.get('rerun', {}).get('molecules', 0) > 0)
_taey_receipt = dict(
    status='passed' if all(_taey_checks.values()) else 'failed',
    branch=_taey_recipe['branch'], version=1, mode=_taey_mode, checks=_taey_checks,
    upstream_source_sha256=_taey_recipe['upstream_source_sha256'],
    csv_sha256=_taey_sha(_taey_csv_path), network=_taey_network, ab=_taey_ab,
    fragment_status=_taey_fr.get('status'), p5_status=_taey_p5.get('status'), gnps=_taey_mounts,
    gnps_filter=_taey_ab_filter)
(ROOT / 'taey_repro_audit.json').write_text(json.dumps(_taey_receipt, indent=2) + '\n', encoding='utf-8')
if _taey_receipt['status'] != 'passed':
    raise RuntimeError('Taey reproduction observer: ' + repr(_taey_checks))
'''


SOURCE_A_FILTER = r'''
            # Exclude the GNPS records whose structure annotation references NIST.
            # Keep original row indices for the aligned m/z and intensity arrays.
            _taey_drop_nist = meta_df['source_library'].astype('string').str.contains(
                'NIST', case=False, regex=False, na=False)
            _taey_filter = dict(input_rows=len(meta_df), excluded_nist_annotated=int(_taey_drop_nist.sum()),
                                retained_rows=int((~_taey_drop_nist).sum()))
            if _taey_filter != dict(input_rows=198581, excluded_nist_annotated=117, retained_rows=198464):
                raise ValueError('Unexpected GNPS provenance counts')
            meta_df = meta_df.loc[~_taey_drop_nist].copy()
            (Path(work) / 'taey_gnps_filter.json').write_text(json.dumps(_taey_filter), encoding='utf-8')
'''


def main():
    notebook = SOURCE / 'source.ipynb'
    meta = read(SOURCE / 'metadata.json')
    if sha(notebook) != UPSTREAM_SHA or meta['current_version_number'] != 2:
        raise ValueError('Unexpected Taey source version')
    book = read(notebook)
    original_cells = book['cells'].copy()
    alex = REPORT / 'sources/alexchilton__casmi26-0-495-what-moved-the-board-60-arms/source.ipynb'
    original_code = [text(c) for c in original_cells if c['cell_type'] == 'code']
    if original_code != [text(c) for c in read(alex)['cells'] if c['cell_type'] == 'code']:
        raise ValueError('Taey and Alex executable cells differ')
    versions = read(REPORT / 'assets/versions.json')
    deps = [f'{ref}/{versions[ref]["version"]}' for ref in meta['dataset_data_sources']]
    if any(versions[ref]['status'] != 'files_read' or not versions[ref]['version']
           for ref in meta['dataset_data_sources']):
        raise ValueError('Unverified upstream dependency')
    kernel = 'popwenman/casmi26-scorer-train-v80'
    if meta['kernel_data_sources'] != [kernel] or meta['model_data_sources']:
        raise ValueError('Unexpected notebook or model mount')
    gnps = dataset_pins('casmi26-extlib-gnps-full', ('ext_meta.parquet', 'ext_mz.npy', 'ext_in.npy'))
    fr = dataset_pins('casmi26-fr3to25-clean', ('model.py', 'fragfeat.py', 'fr_model.pt'))
    if fr['fr_model.pt'] != FR_MODEL:
        raise ValueError('FR weight differs from upstream code pin')
    parent = read(ROOT / 'submission/optimization_20261109/mass_guarded_extlib/recipe.json')
    massbank = next(x['sha256'] for x in parent['files'] if x['file'] == 'spectra.parquet')
    stage = OUT / BRANCH
    stage.mkdir(parents=True, exist_ok=False)
    ab_original = text(original_cells[27])
    marker = '            mass_df = pd.read_parquet(mass_hits[0]) if mass_hits else None\n'
    if ab_original.count(marker) != 1:
        raise ValueError('Expected one Source A mount hook')
    book['cells'][27] = dict(original_cells[27], source=ab_original.replace(marker, marker + SOURCE_A_FILTER))
    recipe = dict(
        branch=BRANCH,
        upstream=meta['ref'], upstream_version=2, upstream_source_sha256=UPSTREAM_SHA,
        alex_source_sha256=sha(alex), alex_reported_submission=58517542, claimed_public=.495,
        comparison_ref=58455510, comparison_public=.492, original_code_cells=len(original_code),
        public_model_sha256=PUBLIC_MODEL, v80_model_sha256=V80_MODEL, fr_sha256=fr,
        gnps_sha256=gnps, massbank_sha256=massbank, dataset_sources=deps,
        kernel_sources=[kernel + '/1'],
        notebook_adaptation='Source A excludes 117 GNPS NIST-annotated references, and a non-ranking observer is appended',
        original_matching_math_retained=True,
        kernel_mount_versions_are_current_public_readback=True, own_public_score=None,
    )
    save(stage / 'recipe.json', recipe)
    source = AUDIT.replace('__RECIPE__', repr(recipe))
    book['cells'].append(dict(cell_type='code', source=source, outputs=[], metadata={}, execution_count=None))
    for cell in book['cells']:
        if cell['cell_type'] == 'code':
            compile(text(cell), meta['ref'], 'exec')
    save(stage / 'notebook.ipynb', book)
    metadata = dict(id=TARGET, title='CASMI26 Taey0495 GNPS Filter 1121', code_file='notebook.ipynb',
                    language='python', kernel_type='notebook', is_private=True, enable_gpu=True,
                    enable_internet=False, machine_shape=meta['machine_shape'], docker_image=meta['docker_image'],
                    competition_sources=[COMPETITION], dataset_sources=deps, kernel_sources=recipe['kernel_sources'])
    save(stage / 'kernel-metadata.json', metadata)
    checks = dict(upstream_version_and_sha=True,
                  other_original_cells=all(c == book['cells'][i] for i, c in enumerate(original_cells) if i != 27),
                  ab_cell_backdiff=text(book['cells'][27]).replace(SOURCE_A_FILTER, '') == ab_original,
                  alex_code_cells_identical=True, readable_versioned_datasets=True,
                  published_asset_sha_match=True, compiled_code=True)
    review = dict(status='passed', version=1, target=TARGET, checks=checks, notebook_sha256=sha(stage/'notebook.ipynb'))
    save(stage / 'static_review.json', review)
    contract = dict(name='taey_repro_audit.json',
                    expected_fields=dict(branch=BRANCH, version=1, mode='visible_smoke', upstream_source_sha256=UPSTREAM_SHA),
                    required_true_checks=['official_csv_order', 'official_rdkit', 'public_and_v80_exact_weights',
                                          'network_fixed_d_l1', 'raw_ab_completed', 'fragment_assets_exact',
                                          'p5_final_csv_bound', 'expected_stage_scope', 'gnps_provenance_filtered'])
    branch = dict(name=BRANCH, target=TARGET, version=1, description='CASMI26 Taey V2 0495 reproduction GNPS provenance filter 1121',
                  stage_dir=stage.relative_to(ROOT).as_posix(), notebook_sha256=review['notebook_sha256'],
                  metadata_sha256=sha(stage / 'kernel-metadata.json'), validation_mode='smoke',
                  static_review_path=(stage / 'static_review.json').relative_to(ROOT).as_posix(),
                  required_runtime_audits=[contract])
    save(OUT/'manifest.json', dict(schema_version=1, competition=COMPETITION, batch_id=OUT.name,
                                   state_root=REPORT.relative_to(ROOT).as_posix(), max_submissions=1,
                                   baseline_public_score=.492, branches=[branch]))
    print(json.dumps(branch, indent=2))


if __name__ == '__main__':
    main()
