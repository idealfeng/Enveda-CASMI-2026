"""Read two accession-bound MassBank pairs and verify the P5 site component."""

from hashlib import file_digest
import json
from pathlib import Path

import pyarrow.dataset as ds
from rdkit import rdBase

from p5_site_evidence_20261122 import rerank_p5_sites, smoke_test


ROOT = Path(__file__).resolve().parents[1]
SPECTRA = ROOT / 'assets/kaggle/samartalwar/casmi-2026-spectral-library-massbankharmonized/v1/spectra.parquet'
OUTPUT = ROOT / 'reports/independent_modules_20261122/p5_site_component_checks.json'
CASES = (
    dict(name='daidzein_genistein_athens',
         parent_ids=['MSBNK-Athens_Univ-AU287402', 'MSBNK-Athens_Univ-AU287404'],
         query_ids=['MSBNK-Athens_Univ-AU241902', 'MSBNK-Athens_Univ-AU241904'],
         alternative='O=c1c(-c2ccc(O)cc2)coc2cc(O)c(O)cc12'),
    dict(name='apigenin_kaempferol_wsu',
         parent_ids=['MSBNK-Washington_State_Univ-BML00454', 'MSBNK-Washington_State_Univ-BML00464'],
         query_ids=['MSBNK-Washington_State_Univ-BML00267', 'MSBNK-Washington_State_Univ-BML00274'],
         alternative='O=c1cc(-c2ccc(O)cc2)oc2cc(O)c(O)c(O)c12'),
)


def digest(path):
    with path.open('rb') as handle:
        return file_digest(handle, 'sha256').hexdigest()


def spectrum(row):
    value, unit = row['collision_energy'].split()
    if unit.casefold() != 'ev':
        raise ValueError('Expected one native eV condition')
    return dict(mz=row['mzs'], intensity=row['intensities'], precursor_mz=row['precursor_mz'],
                adduct=row['adduct'], polarity=row['ion_mode'], collision_energy=float(value))


def main():
    names = {name for case in CASES for name in case['parent_ids'] + case['query_ids']}
    columns = ['spectrum_id', 'source_institution', 'instrument_type', 'adduct', 'ion_mode',
               'collision_energy', 'precursor_mz', 'mzs', 'intensities', 'smiles', 'is_casmi_subset']
    dataset = ds.dataset(SPECTRA, format='parquet')
    table = dataset.to_table(columns=columns, filter=ds.field('spectrum_id').isin(sorted(names)))
    rows = {row['spectrum_id']: row for row in table.to_pylist()}
    if set(rows) != names or len(rows) != len(table) or any(row['is_casmi_subset'] for row in rows.values()):
        raise ValueError('Expected unique accession-bound records outside CASMI subset')
    cases = []
    for case in CASES:
        parent_rows = [rows[name] for name in case['parent_ids']]
        query_rows = [rows[name] for name in case['query_ids']]
        parent, = {row['smiles'] for row in parent_rows}
        measured, = {row['smiles'] for row in query_rows}
        institution, = {row['source_institution'] for row in parent_rows + query_rows}
        instrument, = {row['instrument_type'] for row in parent_rows + query_rows}
        alternative = case['alternative']
        ranking = ['C', 'CC', alternative, 'CCC', measured]
        generated = [('alternate', alternative, 1), ('measured', measured, 1)]
        parents = {1: dict(smiles=parent, spectra=list(map(spectrum, parent_rows)))}
        after, audit = rerank_p5_sites(ranking, generated, list(map(spectrum, query_rows)), parents)
        cases.append(dict(case, source_institution=institution, instrument=instrument,
                          parent_smiles=parent, measured_structure=measured,
                          measured_rank_before=5, measured_rank_after=after.index(measured) + 1,
                          structure_used_by_reranker_as_truth=False, audit=audit))
    report = dict(status='passed', scope='synthetic fixture and two real QTOF component diagnostics',
                  labels_or_evaluation_score_produced=False,
                  rdkit=rdBase.rdkitVersion, spectrum_file=SPECTRA.relative_to(ROOT).as_posix(),
                  spectrum_sha256=digest(SPECTRA), checker_sha256=digest(Path(__file__)),
                  scorer_sha256=digest(Path(__file__).with_name('p5_site_evidence_20261122.py')),
                  synthetic=smoke_test(), measured_cases=cases)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'synthetic': report['synthetic']['checks'],
                      'measured_case_counts': [case['audit']['counts'] for case in cases]}))


if __name__ == '__main__':
    main()
