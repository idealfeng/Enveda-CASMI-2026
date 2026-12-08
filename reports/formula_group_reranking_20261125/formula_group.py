"""Label-free formula-slot reranking using the frozen inner Main ranks."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Evidence:
    main_rank: int | None
    inner_final_rank: int | None
    library_max: float | None


def positive_rank(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return int(number) if math.isfinite(number) and number > 0 and number.is_integer() else None


def finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def collect_evidence(rows, identity, formula):
    """Index exact SMILES and unambiguous official-identity/formula matches."""
    exact = defaultdict(set)
    aliases = defaultdict(set)
    for row in rows:
        molecule_id, smiles = str(row["molecule_id"]), row["smiles"]
        if "processed" in row and not row["processed"]:
            continue
        official, mf = identity(smiles), formula(smiles)
        if row.get("metric_key") not in (None, official):
            raise ValueError("Candidate and frozen identity evidence disagree")
        value = Evidence(positive_rank(row["main_rank"]), positive_rank(row["baseline_rank"]),
                         finite(row["library_max"]))
        exact[(molecule_id, smiles)].add(value)
        if official and mf:
            aliases[(molecule_id, official, mf)].add(value)
    return exact, aliases


def lookup(molecule_id, smiles, exact, aliases, identity, formula):
    key = (molecule_id, smiles)
    if key in exact:
        values = exact[key]
    else:
        values = aliases.get((molecule_id, identity(smiles), formula(smiles)), ())
    return next(iter(values)) if len(values) == 1 else Evidence(None, None, None)


def reorder(candidates, evidence, formula, mode, library_threshold=0.90):
    """Preserve formula slots, stable ties and every position lacking a valid rank."""
    if mode not in {"off", "main_rank", "protected_main_rank"}:
        raise ValueError(f"Unknown formula ranking mode: {mode}")
    if not 1 <= len(candidates) <= 25 or len(evidence) != len(candidates) or not all(candidates):
        raise ValueError("Wrong candidate/evidence geometry")
    protected = (mode == "protected_main_rank"
                 and evidence[0].inner_final_rank == 1
                 and evidence[0].library_max is not None
                 and evidence[0].library_max >= library_threshold)
    formulas = [formula(smiles) for smiles in candidates]
    slots = defaultdict(list)
    for i, (mf, ev) in enumerate(zip(formulas, evidence, strict=True)):
        if mf and ev.main_rank is not None and (i != 0 or not protected):
            slots[mf].append(i)
    result = list(candidates)
    if mode != "off":
        for positions in slots.values():
            ranked = sorted(positions, key=lambda i: evidence[i].main_rank)
            for slot, source in zip(positions, ranked, strict=True):
                result[slot] = candidates[source]
    if Counter(result) != Counter(candidates) or [formula(smiles) for smiles in result] != formulas:
        raise RuntimeError("Formula slots or candidate multiset changed")
    if protected and result[0] != candidates[0]:
        raise RuntimeError("Protected leader moved")
    if any(result[i] != s for i, s in enumerate(candidates) if evidence[i].main_rank is None):
        raise RuntimeError("Missing score moved a candidate")
    return result, {
        "protected_leader": protected,
        "scored_candidates": sum(item.main_rank is not None for item in evidence),
        "sortable_formula_groups": sum(len(positions) >= 2 for positions in slots.values()),
        "candidate_count": len(candidates),
        "changed": result != candidates,
        "head_changed": result[0] != candidates[0],
    }
