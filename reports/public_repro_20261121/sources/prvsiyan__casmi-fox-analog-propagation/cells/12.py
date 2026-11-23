%%writefile foxnet/fragscore.py
"""Untrained bond-cleavage fragment scorer (MetFrag-lite) used by the Fox fragment check.

What it does
    For a candidate structure, cut one or two bonds of its heavy-atom graph (hydrogens stay on their atom) and
    collect the neutral masses of the pieces that fall apart, remembering for each mass the smallest number of cuts
    that produces it. A peak of a measured MS/MS spectrum is "explained" when its m/z equals such a piece plus a
    hydrogen shift (dh * H) plus one of the charge carriers the precursor adduct allows, within an absolute m/z
    tolerance. Each explained peak earns the credit of its cheapest explanation (intact or one cut: w1, two cuts: w2,
    three cuts: w3) and a spectrum's score is the credited share of its weighted intensity. A candidate's score for a
    molecule is the mean over that molecule's spectra.

Whose idea
    Huseyin Emre Aksoy's `frag_rescore.py` (MetFrag-lite re-scorer, Apache 2.0), as embedded in taeyangg4's public
    notebook `taeyangg4/casmi26-lb-0-495-network-fr-p5-tail` (Apache 2.0) and used there by Roman Tamrazov's
    Spectral Parallax fragment check. Two settings are provided: TUNED (w2 0.6, linear intensity, 0.005 Da, hydrogen
    shifts -2..+3) and CLASSIC (all cuts equal, square-root intensity, 0.01 Da, shifts -2..+2).

Reimplemented for the Fox notebook (prvsiyan), Apache 2.0. Scores are designed to be bit-identical to the
reference on the same inputs: the same piece masses (summed in atom order), the same rounding used to merge equal
masses, the same peak order and the same numpy reductions.

Public API
    FragSettings, TUNED, CLASSIC, settings_from(overrides)
    fragment_ladder(smiles, max_cuts=2, pair_bond_cap=100, triple_bond_cap=40) -> list[np.ndarray] | None
    spectrum_scores(spectra, smiles_list, settings=TUNED, store=None) -> (grid n_spectra x n_cand, parsed, usable)
    mean_share(grid, parsed, usable, j, rows=None) -> float | None   (one candidate over a set of spectra)
    score_candidates(spectra, smiles_list, settings=TUNED, store=None) -> list[float | None]
    warm_up() -> bool (True when the compiled kernel is in use)
"""
from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

# ------------------------------------------------------------------------------------------------ physical constants
# Monoisotopic masses for the common organic elements; anything else is taken from RDKit's periodic table.
MONO = {
    'C': 12.0, 'H': 1.00782503207, 'N': 14.0030740048, 'O': 15.9949146196, 'P': 30.97376163, 'S': 31.97207100,
    'F': 18.99840322, 'Cl': 34.96885268, 'Br': 78.9183371, 'I': 126.904473, 'Na': 22.9897692809,
    'K': 38.96370668, 'Si': 27.9769265325, 'B': 11.0093054, 'Se': 79.9165213,
}
HYDROGEN = MONO['H']
ELECTRON = 0.00054857990
H_PLUS = HYDROGEN - ELECTRON
_AMMONIUM = MONO['N'] + 4 * HYDROGEN
_FORMATE = MONO['C'] + 2 * HYDROGEN + 2 * MONO['O']

# What a charged fragment may carry on top of its neutral mass, per precursor adduct.
_POS, _NEG = (H_PLUS,), (-H_PLUS,)
ION_CARRIERS: Dict[str, Tuple[float, ...]] = {
    '[M+H]+': _POS, '[M-H2O+H]+': _POS, '[M-2H2O+H]+': _POS,
    '[M+NH4]+': (H_PLUS, _AMMONIUM - ELECTRON),
    '[M+Na]+': (H_PLUS, MONO['Na'] - ELECTRON),
    '[M+K]+': (H_PLUS, MONO['K'] - ELECTRON),
    '[M-H]-': _NEG, '[M-H2O-H]-': _NEG,
    '[M+CH2O2-H]-': (-H_PLUS, _FORMATE - H_PLUS),
    '[M+Cl]-': (-H_PLUS, MONO['Cl'] + ELECTRON),
}


def carriers_for(adduct, mode) -> Tuple[float, ...]:
    """Charge carriers for an adduct; unknown adducts fall back on their sign, then on the ion mode."""
    known = ION_CARRIERS.get(adduct)
    if known is not None:
        return known
    if isinstance(adduct, str):
        if adduct.endswith('-'):
            return _NEG
        if adduct.endswith('+'):
            return _POS
    return _POS if (mode or 1) > 0 else _NEG


# ------------------------------------------------------------------------------------------------ settings
@dataclass(frozen=True)
class FragSettings:
    """Scoring knobs. Only max_cuts and the two bond caps change the fragment ladder; the rest change scoring."""
    w1: float = 1.0                 # credit when the peak is the intact molecule or a one-cut piece
    w2: float = 0.6                 # credit when two cuts are needed
    w3: float = 0.3                 # credit when three cuts are needed (only with max_cuts = 3)
    intensity: object = 'linear'    # 'linear', 'sqrt' or a numeric power applied to the intensities
    mz_power: float = 0.0           # optional extra peak weight (mz / precursor) ** mz_power
    tol: float = 0.005              # absolute m/z window in Da
    h_shifts: Tuple[int, ...] = (-2, -1, 0, 1, 2, 3)
    max_cuts: int = 2
    pair_bond_cap: int = 100        # molecules with more bonds only get one-cut pieces
    triple_bond_cap: int = 40       # molecules with more bonds never get three-cut pieces

    def credits(self) -> List[float]:
        """Credit per cut count 0..max_cuts (cut count 0 is the intact molecule, always 1)."""
        return [1.0, float(self.w1), float(self.w2), float(self.w3)][: int(self.max_cuts) + 1]

    def ladder_key(self) -> Tuple[int, int, int]:
        return int(self.max_cuts), int(self.pair_bond_cap), int(self.triple_bond_cap)


# Names used by the reference configuration dictionaries, so variants written against it keep working.
_ALIASES = {'max_breaks': 'max_cuts', 'max_bonds_2': 'pair_bond_cap', 'max_bonds_3': 'triple_bond_cap'}
_FIELD_NAMES = {f.name for f in fields(FragSettings)}


def settings_from(overrides=None, base: Optional[FragSettings] = None) -> FragSettings:
    """TUNED (or `base`) with overrides from a dict or another FragSettings; unknown names raise KeyError."""
    start = TUNED if base is None else base
    if overrides is None:
        return start
    if isinstance(overrides, FragSettings):
        chosen = overrides
    else:
        changes = {}
        for name, value in dict(overrides).items():
            name = _ALIASES.get(name, name)
            if name not in _FIELD_NAMES:
                raise KeyError(f'fragscore: unknown setting {name!r}')
            changes[name] = value
        chosen = replace(start, **changes)
    chosen = replace(chosen, h_shifts=tuple(int(d) for d in chosen.h_shifts))
    if int(chosen.max_cuts) not in (1, 2, 3):
        raise ValueError('fragscore: max_cuts must be 1, 2 or 3')
    return chosen


TUNED = FragSettings()
CLASSIC = FragSettings(w2=1.0, intensity='sqrt', tol=0.01, h_shifts=(-2, -1, 0, 1, 2))


# ------------------------------------------------------------------------------------------------ cut enumeration
def _root(link, node):
    """Representative of `node`'s set (full path compression; the representative itself never changes)."""
    top = node
    while link[top] != top:
        top = link[top]
    while link[node] != top:
        nxt = link[node]
        link[node] = top
        node = nxt
    return top


def _pieces_after_cut(n_atoms, atom_mass, bond_from, bond_to, cut, link, tally, masses, cuts, filled, n_cut):
    """Join the atoms over the bonds that survive `cut`; when more than one piece is left, append every piece's
    mass (summed in atom order) with the cut count. Pieces come out in the order of their representative atom."""
    for a in range(n_atoms):
        link[a] = a
        tally[a] = 0.0
    groups = n_atoms
    for b in range(bond_from.shape[0]):
        if cut[b]:
            continue
        left = _root(link, bond_from[b])
        right = _root(link, bond_to[b])
        if left != right:
            link[left] = right          # the second endpoint's representative absorbs the first one's
            groups -= 1
    if groups < 2:
        return filled
    for a in range(n_atoms):
        tally[_root(link, a)] += atom_mass[a]
    for a in range(n_atoms):
        if link[a] == a:
            masses[filled] = tally[a]
            cuts[filled] = n_cut
            filled += 1
    return filled


def _walk_cuts(n_atoms, atom_mass, bond_from, bond_to, depth, start_pieces):
    """Every set of 1..depth bonds, in lexicographic depth-first order ((0), (0,1), (0,1,2), ... (0,2), ...),
    with the pieces each cut leaves behind."""
    nb = bond_from.shape[0]
    singles = nb
    doubles = nb * (nb - 1) // 2 if depth >= 2 else 0
    triples = nb * (nb - 1) * (nb - 2) // 6 if depth >= 3 else 0
    room = start_pieces + singles * (start_pieces + 1) + doubles * (start_pieces + 2) + triples * (start_pieces + 3)
    masses = np.empty(room, np.float64)
    cuts = np.empty(room, np.int8)
    link = np.empty(n_atoms, np.int64)
    tally = np.empty(n_atoms, np.float64)
    cut = np.zeros(nb, np.bool_)
    filled = 0
    for p in range(nb):
        cut[p] = True
        filled = _pieces_after_cut(n_atoms, atom_mass, bond_from, bond_to, cut, link, tally, masses, cuts, filled, 1)
        q = p + 1
        while depth >= 2 and q < nb:
            cut[q] = True
            filled = _pieces_after_cut(n_atoms, atom_mass, bond_from, bond_to, cut, link, tally, masses, cuts,
                                       filled, 2)
            r = q + 1
            while depth >= 3 and r < nb:
                cut[r] = True
                filled = _pieces_after_cut(n_atoms, atom_mass, bond_from, bond_to, cut, link, tally, masses, cuts,
                                           filled, 3)
                cut[r] = False
                r += 1
            cut[q] = False
            q += 1
        cut[p] = False
    return masses[:filled], cuts[:filled]


def _compile(func):
    """numba-compile `func`, with an on-disk cache when the module folder (or NUMBA_CACHE_DIR) allows one."""
    from numba import njit
    try:
        return njit(nogil=True, cache=True)(func)
    except Exception:
        return njit(nogil=True)(func)


try:  # compiled kernels when numba is available (it is on the Kaggle image); same source either way
    _root = _compile(_root)
    _pieces_after_cut = _compile(_pieces_after_cut)
    _walk_cuts = _compile(_walk_cuts)
    COMPILED = True
except Exception:  # pragma: no cover - pure Python fallback, about two orders of magnitude slower
    COMPILED = False


# ------------------------------------------------------------------------------------------------ structures
def _parse(smiles):
    from rdkit import Chem, RDLogger
    RDLogger.DisableLog('rdApp.*')
    if not (isinstance(smiles, str) and smiles):
        return None
    try:
        mol = Chem.MolFromSmiles(smiles)
    except Exception:
        return None
    if mol is None or mol.GetNumAtoms() == 0:
        return None
    return mol


def heavy_atom_graph(smiles):
    """(per-atom mass including its hydrogens, bond start atoms, bond end atoms, mol) or None when unparsable."""
    mol = _parse(smiles)
    if mol is None:
        return None
    from rdkit import Chem
    table = Chem.GetPeriodicTable()
    atom_mass = np.empty(mol.GetNumAtoms(), np.float64)
    for atom in mol.GetAtoms():
        symbol = atom.GetSymbol()
        base = MONO.get(symbol)
        if base is None:
            base = table.GetMostCommonIsotopeMass(symbol)
        atom_mass[atom.GetIdx()] = base + atom.GetTotalNumHs() * HYDROGEN
    bonds = list(mol.GetBonds())
    bond_from = np.array([b.GetBeginAtomIdx() for b in bonds], np.int64)
    bond_to = np.array([b.GetEndAtomIdx() for b in bonds], np.int64)
    return atom_mass, bond_from, bond_to, mol


def fragment_ladder(smiles, max_cuts=2, pair_bond_cap=100, triple_bond_cap=40):
    """Sorted neutral piece masses grouped by the fewest cuts that make them: [0 cuts, 1 cut, ..., max_cuts].

    The 0-cut entry is the intact molecule (and, for salts and mixtures, each of its disconnected parts).
    Masses that agree to 5 decimals count as one and are kept at their cheapest cut count. None when the SMILES
    does not parse.
    """
    graph = heavy_atom_graph(smiles)
    if graph is None:
        return None
    from rdkit import Chem
    atom_mass, bond_from, bond_to, mol = graph
    parts = Chem.GetMolFrags(mol)
    n_bonds = len(bond_from)
    wanted = int(max_cuts)
    depth = wanted
    if depth >= 3 and n_bonds > triple_bond_cap:
        depth = 2
    if depth >= 2 and n_bonds > pair_bond_cap:
        depth = 1
    intact = np.array([atom_mass.sum()])
    if len(parts) > 1:
        part_sums = [atom_mass[list(members)].sum() for members in parts]
        intact = np.unique(np.concatenate([[atom_mass.sum()], part_sums]))
    if n_bonds == 0:
        return [intact] + [np.zeros(0) for _ in range(wanted)]
    cut_mass, cut_count = _walk_cuts(len(atom_mass), atom_mass, bond_from, bond_to, depth, len(parts))
    all_mass = np.concatenate([intact, cut_mass])
    all_cuts = np.concatenate([np.zeros(len(intact), np.int8), cut_count])
    rounded = np.round(all_mass, 5)
    # cheapest explanation first among equal rounded masses, then first produced
    order = np.lexsort((np.arange(len(all_mass)), all_cuts, rounded))
    rounded, all_mass, all_cuts = rounded[order], all_mass[order], all_cuts[order]
    keep = np.concatenate([[True], rounded[1:] != rounded[:-1]]) if len(rounded) else np.zeros(0, bool)
    all_mass, all_cuts = all_mass[keep], all_cuts[keep]
    return [np.sort(all_mass[all_cuts == level]) for level in range(wanted + 1)]


def ladder_for(smiles, settings: FragSettings, store: Optional[dict] = None):
    """fragment_ladder for the enumeration part of `settings`, memoised in `store` (None results included)."""
    key = (smiles,) + settings.ladder_key()
    if store is not None and key in store:
        return store[key]
    try:
        ladder = fragment_ladder(smiles, *settings.ladder_key())
    except Exception:
        ladder = None
    if store is not None:
        store[key] = ladder
    return ladder


# ------------------------------------------------------------------------------------------------ spectra
class _PeakTable:
    """One spectrum prepared for one setting: normalised peak weights and the neutral-mass window per
    (carrier, hydrogen shift, peak)."""
    __slots__ = ('share', 'low', 'high', 'n_shift', 'n_peak')

    def __init__(self, share, low, high, n_shift, n_peak):
        self.share, self.low, self.high, self.n_shift, self.n_peak = share, low, high, n_shift, n_peak


def _peak_table(spectrum: dict, settings: FragSettings) -> Optional[_PeakTable]:
    mz = np.asarray(spectrum.get('mz', ()), np.float64).ravel()
    inten = np.asarray(spectrum.get('it', ()), np.float64).ravel()
    n = min(len(mz), len(inten))
    mz, inten = mz[:n], inten[:n]
    usable = np.isfinite(mz) & np.isfinite(inten) & (inten > 0)
    mz, inten = mz[usable], inten[usable]
    if len(mz) == 0:
        return None
    style = settings.intensity
    if style == 'linear':
        weight = inten
    elif style == 'sqrt':
        weight = np.sqrt(inten)
    else:
        weight = inten ** float(style)
    if settings.mz_power:
        precursor = float(spectrum.get('prec') or mz.max())
        weight = weight * (mz / precursor) ** float(settings.mz_power)
    total = weight.sum()
    if not total > 0:
        return None
    offsets = np.array([c + d * HYDROGEN for c in carriers_for(spectrum.get('adduct'), spectrum.get('mode'))
                        for d in settings.h_shifts])
    neutral = (mz[None, :] - offsets[:, None]).ravel()
    tol = float(settings.tol)
    return _PeakTable(weight / total, neutral - tol, neutral + tol, len(offsets), len(mz))


def _explained(ladder, credits, table: _PeakTable) -> float:
    """Credited intensity share of one spectrum for one candidate's ladder."""
    credit = np.zeros(table.n_peak)
    for masses, value in zip(ladder, credits):
        if value <= 0 or len(masses) == 0:
            continue
        inside = np.searchsorted(masses, table.high, 'right') > np.searchsorted(masses, table.low, 'left')
        matched = inside.reshape(table.n_shift, table.n_peak).any(axis=0)
        credit = np.where(matched & (value > credit), value, credit)
    return float(table.share @ credit)


def spectrum_scores(spectra: Sequence[dict], smiles_list: Iterable[str], settings=None,
                    store: Optional[dict] = None):
    """Per-spectrum scores for every candidate.

    Returns (grid, parsed, usable): grid has one row per input spectrum and one column per candidate (NaN for
    unparsable candidates and for spectra without usable peaks), parsed marks candidates whose SMILES gave a
    fragment ladder, usable marks spectra that count in a mean.
    """
    settings = settings_from(settings)
    store = {} if store is None else store
    credits = settings.credits()
    tables = [_peak_table(s, settings) for s in (spectra or [])]
    usable = np.array([t is not None for t in tables], bool)
    smiles_list = list(smiles_list)
    grid = np.full((len(tables), len(smiles_list)), np.nan)
    parsed = np.zeros(len(smiles_list), bool)
    for j, smiles in enumerate(smiles_list):
        ladder = ladder_for(smiles, settings, store)
        if ladder is None:
            continue
        parsed[j] = True
        for i, table in enumerate(tables):
            if table is not None:
                grid[i, j] = _explained(ladder, credits, table)
    return grid, parsed, usable


def mean_share(grid: np.ndarray, parsed: np.ndarray, usable: np.ndarray, j: int, rows=None) -> Optional[float]:
    """One candidate's score over a set of spectra (all by default): None if unparsable, 0.0 with no usable
    spectra, else the mean of its per-spectrum shares (taken on a contiguous copy, like a mean over a list)."""
    if not parsed[j]:
        return None
    picked = np.arange(grid.shape[0]) if rows is None else np.asarray(rows, int)
    picked = picked[usable[picked]]
    if len(picked) == 0:
        return 0.0
    return float(np.mean(np.array(grid[picked, j], dtype=np.float64)))


def score_candidates(spectra: Sequence[dict], smiles_list: Iterable[str], settings=None,
                     store: Optional[dict] = None) -> List[Optional[float]]:
    """Mean credited share over the molecule's spectra, per candidate (None: unparsable; 0.0: no usable spectra).

    `spectra`: dicts {mz, it (base peak 1), adduct, prec, mode (+1/-1)}. `store` memoises fragment ladders.
    """
    grid, parsed, usable = spectrum_scores(spectra, smiles_list, settings, store)
    return [mean_share(grid, parsed, usable, j) for j in range(len(parsed))]


def warm_up() -> bool:
    """Compile the cut kernel once so the first real molecule is not charged for it."""
    fragment_ladder('CCOC(=O)c1ccccc1O')
    return COMPILED