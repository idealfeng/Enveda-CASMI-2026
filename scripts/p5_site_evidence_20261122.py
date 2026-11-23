"""Check a P5 edit site against aligned spectra of a measured parent and query.

The input is a frozen ranking, the P5 generation tape, and observed spectra.
There are no labels, fitted parameters, or changes to the candidate universe.
"""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
from math import isfinite

from rdkit import Chem
from rdkit.Chem.rdMolDescriptors import CalcExactMolWt, CalcMolFormula

FRAGMENT_TOLERANCE_DA = 0.005  # Existing FR fragment tolerance, fragfeat.py:39.
HYDROGEN_OFFSETS = range(-2, 4)  # Existing FR fragment hydrogen variants.
MAX_PEAKS = 48  # Existing FR fragment cap.
MAX_BONDS = 110  # Existing FR two-cut cap. Abstain above that size.
PROTON_MASS = 1.007276466621
CARRIERS = {'[M+H]+': (1, PROTON_MASS), '[M-H]-': (-1, -PROTON_MASS)}
MIN_DISTINCT_ENERGIES = 2
MAX_EMBEDDINGS = 64  # Work bound. Hitting the limit leaves structural ambiguity unresolved.
MAX_SPECTRUM_PAIRS = 64  # Work bound. Do not discard excess replicates selectively.
SHIFTED, RETAINED = 1, 0
POLARITY = {'positive': 1, '+': 1, '1': 1, 'negative': -1, '-': -1, '-1': -1}


@lru_cache(maxsize=1024)
def _molecule(smiles):
    if not isinstance(smiles, str) or not smiles:
        return None
    mol = Chem.MolFromSmiles(smiles)
    if (mol is None or len(Chem.GetMolFrags(mol)) != 1 or mol.GetNumBonds() > MAX_BONDS
            or any(atom.GetFormalCharge() or atom.GetIsotope() or atom.GetAtomicNum() <= 1
                   for atom in mol.GetAtoms())):
        return None
    Chem.RemoveStereochemistry(mol)
    canonical = Chem.MolToSmiles(mol)
    return canonical, mol, CalcMolFormula(mol), CalcExactMolWt(mol)


def _edit(parent, candidate):
    """Require a connected single attachment or removal and a unique parent atom."""
    adding = parent.GetNumAtoms() < candidate.GetNumAtoms()
    small, large = (parent, candidate) if adding else (candidate, parent)
    if small.GetNumAtoms() == large.GetNumAtoms():
        return None, 'unsupported_edit'
    matches = large.GetSubstructMatches(small, uniquify=False, maxMatches=MAX_EMBEDDINGS)
    if len(matches) == MAX_EMBEDDINGS:
        return None, 'ambiguous_edit'
    all_atoms = set(range(large.GetNumAtoms()))
    sites = set()
    for match in matches:
        mapped = set(match)
        extra = all_atoms - mapped
        attachments = []
        internal_bonds = 0
        for bond in large.GetBonds():
            left, right = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
            if left in extra and right in mapped:
                attachments.append((right, left, str(bond.GetBondType())))
            elif right in extra and left in mapped:
                attachments.append((left, right, str(bond.GetBondType())))
            elif left in mapped and right in mapped:
                internal_bonds += 1
        if len(attachments) != 1 or internal_bonds != small.GetNumBonds():
            continue
        common, branch, bond_type = attachments[0]
        anchor = match.index(common)
        if any(small.GetAtomWithIdx(i).GetIsAromatic() != large.GetAtomWithIdx(j).GetIsAromatic()
               or (i != anchor and small.GetAtomWithIdx(i).GetTotalNumHs() != large.GetAtomWithIdx(j).GetTotalNumHs())
               for i, j in enumerate(match)):
            continue
        group = Chem.MolFragmentToSmiles(large, atomsToUse=sorted(extra), rootedAtAtom=branch,
                                         canonical=True, isomericSmiles=False)
        removed = 0 if adding else sum(1 << i for i in extra)
        sites.add((anchor if adding else common, removed, bond_type, group))
    if len(sites) != 1:
        return None, 'ambiguous_edit' if sites else 'unsupported_edit'
    return next(iter(sites)), None


@lru_cache(maxsize=128)
def _fragment_table(canonical, sign):
    """Enumerate fragments from one or two removed heavy-atom bonds."""
    mol = _molecule(canonical)[1]
    periodic = Chem.GetPeriodicTable()
    hydrogen = periodic.GetMostCommonIsotopeMass(1)
    weights = [periodic.GetMostCommonIsotopeMass(atom.GetAtomicNum()) + atom.GetTotalNumHs() * hydrogen
               for atom in mol.GetAtoms()]
    neighbours = [[] for _ in weights]
    for bond in mol.GetBonds():
        a, b = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
        neighbours[a].append((b, bond.GetIdx()))
        neighbours[b].append((a, bond.GetIdx()))
    full = (1 << len(weights)) - 1
    fragments = set()
    edges = range(mol.GetNumBonds())
    removed_bonds = [(edge, -1) for edge in edges] + list(combinations(edges, 2))
    for first, second in removed_bonds:
        remaining = full
        while remaining:
            bit = remaining & -remaining
            remaining ^= bit
            stack = [bit.bit_length() - 1]
            component = bit
            while stack:
                node = stack.pop()
                for adjacent, bond in neighbours[node]:
                    bit = 1 << adjacent
                    if bond != first and bond != second and remaining & bit:
                        component |= bit
                        remaining ^= bit
                        stack.append(adjacent)
            if component != full:
                fragments.add(component)
    charged = []
    for fragment in fragments:
        mass = sum(weight for i, weight in enumerate(weights) if fragment & (1 << i))
        charged.extend((mass + sign * PROTON_MASS + adjustment * hydrogen, fragment)
                       for adjustment in HYDROGEN_OFFSETS)
    charged.sort()
    return tuple(mass for mass, _ in charged), tuple(mask for _, mask in charged)


def _precursor_compatible(observed, expected):
    # Reuse the frozen AB precursor window rather than fit a new threshold.
    return abs(observed - expected) <= expected * 10e-6 + 0.002


def _spectra(rows, neutral_mass):
    clean = defaultdict(set)
    rejected = Counter()
    for row in rows:
        adduct = row.get('adduct')
        carrier = CARRIERS.get(adduct)
        if carrier is None or POLARITY.get(str(row.get('polarity')).lower()) != carrier[0]:
            rejected['unsupported_adduct_or_polarity'] += 1
            continue
        try:
            raw_ce = row['collision_energy']
            if isinstance(raw_ce, bool):
                raise ValueError('Boolean collision energy')
            ce = float(raw_ce)
            precursor = float(row['precursor_mz'])
            values = tuple(zip(row['mz'], row['intensity'], strict=True))
        except (TypeError, ValueError, KeyError):
            rejected['missing_or_nonscalar_spectrum_metadata'] += 1
            continue
        if not isfinite(ce) or ce <= 0 or not isfinite(precursor):
            rejected['missing_or_nonscalar_spectrum_metadata'] += 1
            continue
        if not _precursor_compatible(precursor, neutral_mass + carrier[1]):
            rejected['precursor_mass_inconsistent'] += 1
            continue
        try:
            peaks = [(float(mz), float(it)) for mz, it in values]
        except (TypeError, ValueError):
            rejected['invalid_peak_values'] += 1
            continue
        by_mass = {}
        for mz, it in peaks:
            if isfinite(mz) and isfinite(it) and 0 < mz < precursor - FRAGMENT_TOLERANCE_DA and it > 0:
                by_mass[mz] = max(it, by_mass.get(mz, 0.0))
        peaks = tuple(sorted(sorted(by_mass, key=lambda mz: (-by_mass[mz], mz))[:MAX_PEAKS]))
        if len(peaks) < 2:
            rejected['insufficient_fragment_peaks'] += 1
            continue
        if peaks in clean[adduct, ce]:
            rejected['duplicate_peak_pattern_at_condition'] += 1
        clean[adduct, ce].add(peaks)
    return clean, rejected


def _disposition(fragment, edit):
    site, removed, _, _ = edit
    contains_anchor = bool(fragment & (1 << site))
    if not removed:
        return SHIFTED if contains_anchor else RETAINED
    if contains_anchor and fragment & removed == removed:
        return SHIFTED
    if not contains_anchor and not fragment & removed:
        return RETAINED
    return None  # Partial removed groups and isolated removed groups do not make a prediction.


def _diagnostic_peaks(parent_peaks, fragment_masses, masks, edits):
    for mz in parent_peaks:
        lo = bisect_left(fragment_masses, mz - FRAGMENT_TOLERANCE_DA)
        hi = bisect_right(fragment_masses, mz + FRAGMENT_TOLERANCE_DA)
        profiles = {tuple(_disposition(mask, edit) for edit in edits) for mask in masks[lo:hi]}
        if len(profiles) != 1:
            continue
        profile = next(iter(profiles))
        if set(profile) == {SHIFTED, RETAINED}:
            yield mz, profile


def _peak_match(peaks, mass):
    return peaks[bisect_left(peaks, mass - FRAGMENT_TOLERANCE_DA):
                 bisect_right(peaks, mass + FRAGMENT_TOLERANCE_DA)]


def _condition_votes(reference, query, fragment_masses, masks, edits, shift):
    evidence = defaultdict(list)
    for mz, profile in _diagnostic_peaks(reference, fragment_masses, masks, edits):
        retained = _peak_match(query, mz)
        shifted = _peak_match(query, mz + shift)
        if len(retained) == 1 and not shifted:
            evidence[retained[0]].append((RETAINED, profile, mz))
        if len(shifted) == 1 and not retained:
            evidence[shifted[0]].append((SHIFTED, profile, mz))
    # A query peak must not be counted for more than one parent peak.
    return [votes[0] for votes in evidence.values() if len(votes) == 1]


def _vote_groups(query_rows, parent_rows, parent_data, candidate_mass, edits):
    query, query_rejected = _spectra(query_rows, candidate_mass)
    parent, parent_rejected = _spectra(parent_rows, parent_data[3])
    shift = candidate_mass - parent_data[3]
    compatible = sorted(query.keys() & parent.keys())
    audit = dict(compatible_conditions=[list(condition) for condition in compatible],
                 query_spectra_rejected=dict(query_rejected), parent_spectra_rejected=dict(parent_rejected),
                 shift_da=shift, conditions=[])
    if not any(n >= MIN_DISTINCT_ENERGIES for n in Counter(adduct for adduct, _ in compatible).values()):
        return None, 'insufficient_compatible_conditions', audit
    if sum(len(query[key]) * len(parent[key]) for key in compatible) > MAX_SPECTRUM_PAIRS:
        return None, 'too_many_spectrum_pairs', audit

    replicating = defaultdict(set)
    unanimous = set()
    contradicted = False
    all_candidates = set(range(len(edits)))
    for adduct, ce in compatible:
        masses, masks = _fragment_table(parent_data[0], CARRIERS[adduct][0])
        current = []
        for ref in sorted(parent[adduct, ce]):
            for obs in sorted(query[adduct, ce]):
                votes = _condition_votes(ref, obs, masses, masks, edits, shift)
                compatible_sites = set(all_candidates)
                for state, profile, _ in votes:
                    compatible_sites.intersection_update(i for i, expected in enumerate(profile) if state == expected)
                if not compatible_sites:
                    contradicted = True
                current.append((compatible_sites, votes, ref, obs))

        allowed = set.intersection(*(sites for sites, _, _, _ in current))
        if not allowed:
            contradicted = True
        if len(allowed) == 1:
            winner = next(iter(allowed))
            unanimous.add(winner)
            for sites, votes, ref, obs in current:
                if sites == {winner} and {state for state, _, _ in votes} == {SHIFTED, RETAINED}:
                    replicating[adduct, winner].add((ce, ref, obs))
        audit['conditions'].append(dict(adduct=adduct, collision_energy=ce, candidate_indices=sorted(allowed),
                                        shifted=sum(state == SHIFTED for _, votes, _, _ in current for state, _, _ in votes),
                                        retained=sum(state == RETAINED for _, votes, _, _ in current for state, _, _ in votes)))
    if contradicted or len(unanimous) > 1:
        return None, 'conflicting_site_evidence', audit
    for (adduct, winner), episodes in replicating.items():
        if (len({ce for ce, _, _ in episodes}) >= MIN_DISTINCT_ENERGIES
                and len({ref for _, ref, _ in episodes}) >= MIN_DISTINCT_ENERGIES
                and len({obs for _, _, obs in episodes}) >= MIN_DISTINCT_ENERGIES):
            audit['supporting_adduct'] = adduct
            audit['supporting_energies_ev'] = sorted({ce for ce, _, _ in episodes})
            return winner, 'unique_replicated_site', audit
    return None, 'insufficient_replicated_site_evidence', audit


def rerank_p5_sites(ranking, generated, query_spectra, parents):
    """Reorder only eligible P5 candidates occupying the same tail group slots.

    ``generated`` contains ``(engine_key, smiles, parent_sid)`` triples. Each
    parent is ``{'smiles': ..., 'spectra': [...]}`` indexed by its P5 SID. Query
    and parent spectra use ``mz``, ``intensity``, ``precursor_mz``, ``adduct``,
    ``polarity`` and scalar, native-eV ``collision_energy``.
    """
    output = list(ranking)
    counts = Counter()
    records = []
    audit = dict(status='unchanged', counts=counts, groups=records, min_distinct_energies=MIN_DISTINCT_ENERGIES,
                 fragment_tolerance_da=FRAGMENT_TOLERANCE_DA, max_fragment_peaks=MAX_PEAKS)
    if len(output) < 4:
        counts['insufficient_tail_candidates'] += 1
        return output, audit
    tail = {}
    for slot, smiles in enumerate(output):
        molecule = _molecule(smiles)
        if molecule is None:
            continue
        canonical = molecule[0]
        if canonical in tail:
            tail[canonical] = (None, None)
            continue
        tail[canonical] = (slot, molecule)
    origins = defaultdict(set)
    for _, smiles, sid in generated:
        molecule = _molecule(smiles)
        if molecule is not None and molecule[0] in tail:
            origins[molecule[0]].add(str(sid))
    parent_map = {str(sid): parent for sid, parent in parents.items()}
    grouped = defaultdict(list)
    parent_data = {}
    for canonical, sids in sorted(origins.items()):
        slot, molecule = tail[canonical]
        if slot is None:
            counts['duplicate_candidate_graph'] += 1
            continue
        if slot < 2:
            continue
        if len(sids) != 1:
            counts['ambiguous_parent_provenance'] += 1
            continue
        sid = next(iter(sids))
        parent = parent_map.get(sid)
        if parent is None:
            counts['missing_parent_tape'] += 1
            continue
        data = _molecule(parent.get('smiles'))
        if data is None:
            counts['unsupported_parent_structure'] += 1
            continue
        # Fragment atom masks are built from the canonical parent representation.
        data = _molecule(data[0])
        parent_data[sid] = data
        edit, reason = _edit(data[1], molecule[1])
        if reason:
            counts[reason] += 1
            continue
        if abs(molecule[3] - data[3]) <= 2 * FRAGMENT_TOLERANCE_DA:
            counts['unresolvable_mass_shift'] += 1
            continue
        grouped[sid, molecule[2], *edit[2:]].append((slot, edit, molecule[3]))

    if not grouped:
        counts['no_comparable_generated_candidates'] += 1
    for (sid, formula, _, _), members in sorted(grouped.items()):
        slots, edits, exact_masses = zip(*sorted(members))
        if len(slots) < 2:
            counts['no_edit_competitors'] += 1
            continue
        if len({edit[0] for edit in edits}) != len(edits):
            counts['ambiguous_competitor_sites'] += 1
            continue
        winner, reason, evidence = _vote_groups(query_spectra, parent_map[sid].get('spectra', []),
                                                parent_data[sid], exact_masses[0], edits)
        counts[reason] += 1
        record = dict(parent_sid=sid, formula=formula, slots_before=[slot + 1 for slot in slots],
                      candidate_anchor_atoms=[edit[0] for edit in edits], reason=reason, **evidence)
        records.append(record)
        if winner is not None:
            record['winner_original_rank'] = slots[winner] + 1
            if winner:
                source_slots = [slots[winner], *slots[:winner], *slots[winner + 1:]]
                for target, source in zip(slots, source_slots):
                    output[target] = ranking[source]
                counts['groups_reordered'] += 1
            else:
                counts['winner_already_first_in_group'] += 1

    if output[:2] != list(ranking[:2]) or Counter(output) != Counter(ranking):
        raise ValueError('P5 site stage violated its protected ranks or candidate multiset')
    audit['status'] = 'reordered' if output != list(ranking) else 'unchanged'
    return output, audit


def smoke_test():
    """Run synthetic site supervision, protected slots, and abstention controls."""
    parent = 'CCOCCN'
    left = 'OCCOCCN'
    right = 'CCOCC(N)O'
    ranking = ['C', 'CC', 'CCOCC(O)N', 'CCC', left]
    generated = [('right', right, 1), ('left', left, 1)]
    parent_precursor = _molecule(parent)[3] + PROTON_MASS
    query_precursor = _molecule(left)[3] + PROTON_MASS
    shift = query_precursor - parent_precursor

    def spectrum(peaks, precursor, energy):
        return dict(mz=list(peaks), intensity=[1.0] * len(peaks), precursor_mz=precursor,
                    adduct='[M+H]+', polarity='positive', collision_energy=energy)

    # Each pair includes one fragment from the left end and one from the right.
    # The synthetic query shifts only the left fragment at both energies.
    peak_pairs = ((45.057300658621, 49.064791342621), (64.075690374621, 63.080441406621))
    ref = [spectrum(peaks, parent_precursor, ce) for peaks, ce in zip(peak_pairs, (20, 40))]
    query = [spectrum((stay, move + shift), query_precursor, ce)
             for (stay, move), ce in zip(peak_pairs, (20, 40))]
    parent_data = {1: dict(smiles=parent, spectra=ref)}
    result, audit = rerank_p5_sites(ranking, generated, query, parent_data)

    one_condition, one = rerank_p5_sites(ranking, generated, query[:1], parent_data)
    stay, move = peak_pairs[1]
    conflict_query = [query[0], spectrum((stay + shift, move), query_precursor, 40)]
    conflict, disputed = rerank_p5_sites(ranking, generated, conflict_query, parent_data)
    duplicate_ref = {1: dict(smiles=parent, spectra=[ref[0], dict(ref[0], collision_energy=40)])}
    duplicate_query = [query[0], dict(query[0], collision_energy=40)]
    duplicate, repeated = rerank_p5_sites(ranking, generated, duplicate_query, duplicate_ref)
    another_parent, ambiguous = rerank_p5_sites(ranking, [*generated, ('same-left', left, 2)],
                                                query, parent_data)
    symmetric_parent = _molecule('CCCCC')[1]
    symmetric_site, symmetry = _edit(symmetric_parent, _molecule('OCCCCC')[1])
    checks = dict(reorders_same_group=result == ['C', 'CC', left, 'CCC', ranking[2]],
                  retained_protected_slots=result[:2] == ranking[:2] and result[3] == ranking[3],
                  preserves_candidate_multiset=Counter(result) == Counter(ranking),
                  repeated_shift_and_retention=audit['counts']['groups_reordered'] == 1,
                  energy_abstention=one_condition == ranking and one['counts']['insufficient_compatible_conditions'] == 1,
                  conflict_abstention=conflict == ranking and disputed['counts']['conflicting_site_evidence'] == 1,
                  no_duplicate_replication=duplicate == ranking
                  and repeated['counts']['insufficient_replicated_site_evidence'] == 1,
                  provenance_abstention=another_parent == ranking and ambiguous['counts']['ambiguous_parent_provenance'] == 1,
                  symmetric_site_abstention=symmetric_site is None and symmetry == 'ambiguous_edit')
    if not all(checks.values()):
        raise AssertionError(checks)
    return dict(status='passed', fixture_scope='synthetic_two_energies', checks=checks,
                audit=audit, conflict=disputed['groups'], single_energy=one['groups'])
