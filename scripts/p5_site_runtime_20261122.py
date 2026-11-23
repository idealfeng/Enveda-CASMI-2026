"""Export measured Engine 1 parent spectra and audit the late P5 site rerank."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
import time


SPECTRUM_COLUMNS = (
    'instrument_type', 'ionization_mode', 'adduct', 'precursor_mz',
    'collision_energy_ev', 'ms2_mzs', 'ms2_normalized_intensities',
)
ADDUCTS = {'[M+H]+': 'positive', '[M-H]-': 'negative'}
CE_BINS = (20.0, 40.0, 60.0)


def _spectrum(row):
    adduct = row['adduct']
    polarity = row['ionization_mode']
    energies = row['collision_energy_ev'] or []
    mz = row['ms2_mzs']
    intensity = row['ms2_normalized_intensities']
    precursor = row['precursor_mz']
    if (row['instrument_type'] != 'timsTOF' or adduct not in ADDUCTS or ADDUCTS[adduct] != polarity
            or len(energies) != 1 or energies[0] not in CE_BINS or precursor is None
            or not math.isfinite(precursor) or precursor <= 0 or not mz or not intensity
            or len(mz) != len(intensity)
            or not all(v is not None and math.isfinite(v) and v > 0 for v in mz)
            or not all(v is not None and math.isfinite(v) and v >= 0 for v in intensity)):
        return None
    fingerprint = sha256(json.dumps((adduct, polarity, precursor, energies[0], mz, intensity),
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return dict(mz=mz, intensity=intensity, precursor_mz=precursor, adduct=adduct, polarity=polarity,
                collision_energy=energies[0], spectrum_id=fingerprint)


def _queries(test_path, wanted):
    import pyarrow.parquet as pq

    result = {query: {} for query in wanted}
    seen = set()
    table = pq.read_table(test_path, columns=['molecule_id', *SPECTRUM_COLUMNS])
    for row in table.to_pylist():
        query = str(row['molecule_id'])
        if query not in result:
            continue
        seen.add(query)
        spectrum = _spectrum(row)
        if spectrum is not None:
            result[query][spectrum['spectrum_id']] = spectrum
    if seen != set(wanted):
        raise ValueError('P5 queries not found in the opened competition query file')
    return {query: list(values.values()) for query, values in result.items()}


def collect_parent_spectra(library, tape, source_code, instrument_code):
    """Read a single projection of the original P5 runner's measured library."""
    import numpy as np

    wanted = set()
    for record in tape.values():
        grouped = defaultdict(set)
        for _, smiles, sid in record['gen']:
            grouped[int(sid)].add(smiles)
        wanted.update(sid for sid, smiles in grouped.items() if len(smiles) >= 2)
    if any(sid < 0 or sid >= len(library.struct_smiles) for sid in wanted):
        raise ValueError('P5 parent SID is outside the original library')
    result = {str(sid): dict(smiles=str(library.struct_smiles[sid]), raw_key=str(library.struct_key[sid]), spectra=[])
              for sid in sorted(wanted)}
    if not wanted:
        return result

    metadata = library.meta
    kept = (np.isin(library.sid, sorted(wanted))
            & (library.lib == source_code) & (library.instr == instrument_code)
            & (metadata['ce_n'].to_numpy() == 1)
            & np.isin(metadata['ce_mean'].to_numpy(), CE_BINS)
            & np.isin(metadata['adduct'].to_numpy(), tuple(ADDUCTS)))
    for index in np.flatnonzero(kept):
        row = metadata.iloc[int(index)]
        first, last = library.off[index:index + 2]
        entry = _spectrum(dict(
            instrument_type='timsTOF', ionization_mode='positive' if library.mode[index] == 1 else 'negative',
            adduct=row['adduct'], precursor_mz=float(library.prec[index]), collision_energy_ev=[float(row['ce_mean'])],
            ms2_mzs=library.mz[first:last].tolist(), ms2_normalized_intensities=library.it[first:last].tolist(),
        ))
        if entry is not None:
            entry['library_spectrum_index'] = int(index)
            result[str(library.sid[index])]['spectra'].append(entry)
    return result


def evaluate(ranking_rows, tape, parent_rows, test_path, identity, rerank, deadline):
    """Return a fixed-slot prediction and a runtime coverage audit without using evaluation labels."""
    query_spectra = _queries(test_path, ranking_rows)
    needed = {}
    measured_groups = defaultdict(set)
    counts = Counter(queries=len(ranking_rows), query_spectra=sum(map(len, query_spectra.values())),
                     queries_with_spectra=sum(map(bool, query_spectra.values())))
    for query, raw in ranking_rows.items():
        ranking = raw.split(';')
        if not 1 <= len(ranking) <= 25 or not all(ranking):
            raise ValueError('P5 input has malformed guess rows')
        gen = tape[query]['gen']
        counts['generated_rows'] += len(gen)
        counts['queries_with_generation'] += bool(gen)
        tail_keys = {identity(s) for s in ranking[2:]} - {None}
        related = defaultdict(set)
        for _, smiles, sid in gen:
            key = identity(smiles)
            if key in tail_keys:
                related[str(sid)].add(key)
        candidates = {sid for sid, keys in related.items() if len(keys) >= 2}
        counts['shared_parent_groups_in_tail'] += len(candidates)
        counts['queries_with_shared_parent'] += bool(candidates)
        for sid in sorted(candidates):
            parent = parent_rows.get(sid)
            if parent is None:
                raise ValueError(f'P5 tape is missing the measured-library parent for SID {sid}')
            measured_groups[query].add(sid)
            needed[sid] = parent
    counts['distinct_parents_requested'] = len(needed)
    parent_data = {}
    for sid, parent in needed.items():
        spectra = list({spectrum['spectrum_id']: spectrum for spectrum in parent['spectra']}.values())
        counts['distinct_parents_with_measured_spectra'] += bool(spectra)
        counts['parent_spectra'] += len(spectra)
        if spectra:
            parent_data[sid] = dict(smiles=parent['smiles'], spectra=spectra)

    predictions = {}
    details = {}
    for query, raw in ranking_rows.items():
        if time.monotonic() > deadline:
            raise TimeoutError('P5-site matching exceeded the stage budget')
        ranks = raw.split(';')
        observed = query_spectra[query]
        parents = {sid: parent_data[sid] for sid in sorted(measured_groups[query]) if sid in parent_data}
        compatible = []
        query_by_adduct = defaultdict(set)
        for row in observed:
            query_by_adduct[row['adduct']].add(row['collision_energy'])
        for parent in parents.values():
            by_adduct = defaultdict(set)
            for row in parent['spectra']:
                by_adduct[row['adduct']].add(row['collision_energy'])
            if any(len(energies & query_by_adduct[adduct]) >= 2 for adduct, energies in by_adduct.items()):
                compatible.append(parent)
        counts['queries_with_compatible_measured_parent'] += bool(compatible)
        if measured_groups[query]:
            order, audit = rerank(ranks, tape[query]['gen'], observed, parents)
            details[query] = audit
            counts['queries_sent_to_site_core'] += 1
            counts['comparable_group_observations'] += len(audit['groups'])
            counts['groups_with_replicated_site'] += audit['counts'].get('unique_replicated_site', 0)
        else:
            order = ranks
        if order[:2] != ranks[:2] or Counter(order) != Counter(ranks):
            raise RuntimeError(f'P5 site rerank changed the top two or candidate membership for {query}')
        changed = [index for index, pair in enumerate(zip(ranks, order), 1) if pair[0] != pair[1]]
        counts['queries_reordered'] += bool(changed)
        counts['slots_reordered'] += len(changed)
        predictions[query] = ';'.join(order)
    return predictions, dict(counts), details
