"""Label-free replay of the GLI AN2 insertion before the frozen ICE+GL tail."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from shutil import copyfile
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from validation import metric

SOURCE_SHA256 = "35996eb7b49110b3516f6f1819933074bd963af0ca3c30ae1210c7552f86c4cf"
SOURCE_CELL = 36
DIRECT_THRESHOLD = 0.80
PREDICTION_FLOOR = -0.5
TOP_SHARE = 0.5
INSERT_RANK = 2
MAX_RANK = 25


@dataclass(frozen=True)
class Nomination:
    prediction: float
    molecule_id: str
    raw_key: str
    smiles: str
    direct: float


@dataclass(frozen=True)
class ArmChange:
    action: str
    original_rank: int | None = None
    evicted_smiles: str | None = None
    evicted_official_key: str | None = None


@dataclass(frozen=True)
class Replay:
    a: dict[str, str]
    b: dict[str, str]
    a0: dict[str, str]
    b0: dict[str, str]
    per_query: list[dict]
    summary: dict


@lru_cache(maxsize=100_000)
def raw_identity(smiles: str) -> str | None:
    """Match the structure key emitted by the upstream Analog module."""
    from rdkit import Chem, rdBase

    with rdBase.BlockLogs():
        molecule = Chem.MolFromSmiles(smiles)
        return Chem.MolToInchiKey(molecule)[:14] if molecule is not None else None


def read_submission(path: Path) -> dict[str, str]:
    rows: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["molecule_id", "smiles"]:
            raise ValueError(f"Unexpected prediction columns in {path}")
        for row in reader:
            mid, guesses = row["molecule_id"], row["smiles"]
            if not mid or mid in rows or not guesses or None in row:
                raise ValueError(f"Malformed, empty, or duplicate row in {path}")
            rows[mid] = guesses
    if not rows:
        raise ValueError(f"Empty submission in {path}")
    return rows


def choose(
    rows: Mapping[str, str], analog: Mapping[str, dict]
) -> tuple[dict[str, Nomination], dict[str, Nomination], dict[str, str]]:
    """Recreate the published hidden gate and cohort-wide selection."""
    eligible: list[Nomination] = []
    states = {}
    for mid in rows:
        record = analog.get(mid)
        if not record:
            states[mid] = "no_analog_record"
            continue
        direct = record.get("direct")
        if direct is None:
            states[mid] = "missing_direct_score"
            continue
        direct = float(direct)
        if not math.isfinite(direct):
            raise ValueError(f"Nonfinite direct score for {mid}")
        if direct >= DIRECT_THRESHOLD:
            states[mid] = "direct_match_shield"
            continue
        candidates = record.get("cands")
        if not candidates:
            states[mid] = "no_analog_candidate"
            continue
        if any(not isinstance(p, (int, float)) or not math.isfinite(p) for p in candidates.values()):
            raise ValueError(f"Invalid Analog prediction for {mid}")
        key, pred = max(candidates.items(), key=lambda item: item[1])
        smiles = (record.get("smiles") or {}).get(key)
        if smiles is None:
            states[mid] = "no_smiles_for_top_analog"
            continue
        if not isinstance(key, str) or not isinstance(smiles, str):
            raise ValueError(f"Invalid Analog candidate identity for {mid}")
        if pred < PREDICTION_FLOOR:
            states[mid] = "below_prediction_floor"
            continue
        states[mid] = "eligible_outside_top_share"
        eligible.append(Nomination(float(pred), mid, key, smiles, direct))
    eligible.sort(key=lambda n: (n.prediction, n.molecule_id, n.raw_key, n.smiles), reverse=True)
    nominations = {n.molecule_id: n for n in eligible}
    selected = {n.molecule_id: n for n in eligible[:round(TOP_SHARE * len(eligible))]}
    states.update(dict.fromkeys(selected, "chosen"))
    return nominations, selected, states


def deduplicate(guesses: str) -> tuple[str, int]:
    """Stable canonical deduplication. Unresolved guesses still occupy their slots."""
    kept = []
    keys = set()
    tokens = guesses.split(";")
    for smiles in tokens:
        key = metric.identity(smiles.strip())
        if key is not None:
            if key in keys:
                continue
            keys.add(key)
        kept.append(smiles)
    removed = len(tokens) - len(kept)
    return (";".join(kept) if removed else guesses), removed


def insert(guesses: str, nomination: Nomination | None, *, official: bool) -> tuple[str, ArmChange]:
    """Preserve the leader and move or insert at most one candidate at rank two."""
    if nomination is None:
        return guesses, ArmChange("not_chosen")
    smiles = nomination.smiles
    if not smiles.strip() or ";" in smiles:
        return guesses, ArmChange("invalid_donor_smiles")
    if official and raw_identity(smiles) != nomination.raw_key:
        return guesses, ArmChange("donor_raw_identity_mismatch")
    key = metric.identity(smiles.strip()) if official else nomination.raw_key
    if not key:
        return guesses, ArmChange("unresolved_donor_identity")
    candidates = guesses.split(";")
    keys = [metric.identity(candidate.strip()) if official else raw_identity(candidate) for candidate in candidates]
    existing = keys.index(key) if key in keys else None
    rank = existing + 1 if existing is not None else None
    if rank is not None and rank <= INSERT_RANK:
        return guesses, ArmChange("already_top_two", rank)
    if existing is not None:
        smiles = candidates.pop(existing)
    candidates.insert(INSERT_RANK - 1, smiles)
    kept = candidates[:MAX_RANK]
    if not all(kept) or len(set(kept)) != len(kept):
        return guesses, ArmChange("upstream_duplicate_smiles_fallback", rank)
    evicted = candidates[MAX_RANK] if len(candidates) > MAX_RANK else None
    return ";".join(kept), ArmChange(
        "moved" if existing is not None else "inserted",
        rank,
        evicted,
        metric.identity(evicted) if evicted else None,
    )


def replay(rows: Mapping[str, str], analog: Mapping[str, dict]) -> Replay:
    """Return raw A/B, matched official-identity A0/B0 and label-free audit rows."""
    metric.assert_official_rdkit()
    for mid, guesses in rows.items():
        tokens = guesses.split(";")
        if not mid or not 1 <= len(tokens) <= MAX_RANK or any(not token.strip() for token in tokens):
            raise ValueError(f"Invalid source prediction for {mid!r}")
    nominations, selected, states = choose(rows, analog)
    b, a0, b0 = {}, {}, {}
    details = []
    for mid, guesses in rows.items():
        nomination = selected.get(mid)
        a0[mid], removed = deduplicate(guesses)
        b[mid], source_change = insert(guesses, nomination, official=False)
        b0[mid], safe_change = insert(a0[mid], nomination, official=True)
        if b[mid].split(";")[0] != guesses.split(";")[0] or b0[mid].split(";")[0] != a0[mid].split(";")[0]:
            raise AssertionError(f"AN2 changed the input leader for {mid}")
        nominee = nominations.get(mid)
        canonical = metric.identity(nominee.smiles) if nominee else None
        details.append({
            "molecule_id": mid,
            "gate": states[mid],
            "nominee": asdict(nominee) if nominee else None,
            "nominee_official_key": canonical,
            "raw_key_matches_nominee_smiles": raw_identity(nominee.smiles) == nominee.raw_key if nominee else None,
            "base_duplicate_official_slots_removed": removed,
            "b": asdict(source_change),
            "b0": asdict(safe_change),
        })
    summary = {
        "queries": len(rows),
        "eligible": len(nominations),
        "chosen": len(selected),
        "gate_counts": dict(Counter(states.values())),
        "a0_differs_from_a": sum(a0[mid] != value for mid, value in rows.items()),
        "b_differs_from_a": sum(b[mid] != value for mid, value in rows.items()),
        "b0_differs_from_a0": sum(b0[mid] != value for mid, value in a0.items()),
        "chosen_actions_differ": sum(row["b"]["action"] != row["b0"]["action"] for row in details),
        "selected_donor_raw_identity_mismatch": sum(row["gate"] == "chosen" and row["raw_key_matches_nominee_smiles"] is False for row in details),
        "b_actions": dict(Counter(row["b"]["action"] for row in details)),
        "b0_actions": dict(Counter(row["b0"]["action"] for row in details)),
        "input_leaders_preserved": True,
    }
    return Replay(dict(rows), b, a0, b0, details, summary)


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_replay(result: Replay, out: Path, *, submission: Path, analog: Path, scope: str) -> dict:
    if read_submission(submission) != result.a:
        raise ValueError("Source prediction file does not match the A arm")
    out.mkdir(parents=True, exist_ok=False)
    artifacts = {}
    copyfile(submission, out / "a.csv")
    artifacts["a.csv"] = sha(out / "a.csv")
    for arm in ("b", "a0", "b0"):
        path = out / f"{arm}.csv"
        with path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["molecule_id", "smiles"])
            writer.writerows(getattr(result, arm).items())
        artifacts[path.name] = sha(path)
    audit = out / "decisions.json"
    audit.write_text(json.dumps(result.per_query, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    artifacts[audit.name] = sha(audit)
    receipt = {
        "scope": scope,
        "stage": "pre_ICE_GL",
        "labels_read": False,
        "original_gli_source_sha256": SOURCE_SHA256,
        "original_gli_source_cell": SOURCE_CELL,
        "rdkit_version": metric.assert_official_rdkit(),
        "inputs": {"submission": {"path": str(submission), "sha256": sha(submission)},
                   "analog_candidates": {"path": str(analog), "sha256": sha(analog)}},
        "source_sha256": sha(Path(__file__)),
        "artifacts_sha256": artifacts,
        "summary": result.summary,
    }
    with (out / "sealed_predictions.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission", type=Path, required=True)
    parser.add_argument("--analog", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scope", required=True)
    args = parser.parse_args()
    rows = read_submission(args.submission)
    candidates = json.loads(args.analog.read_text(encoding="utf-8-sig"))
    result = replay(rows, candidates)
    receipt = write_replay(result, args.out, submission=args.submission, analog=args.analog, scope=args.scope)
    print(json.dumps(receipt["summary"], indent=2))


if __name__ == "__main__":
    main()
