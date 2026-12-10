"""Measure Neutral Loss vote coverage on the original V1 visible output."""

import hashlib
import json
from pathlib import Path

import pandas as pd


HERE = Path(__file__).resolve().parent
VISIBLE = HERE / "author_visible"


def main():
    receipt = json.loads((VISIBLE / "receipt.json").read_text(encoding="utf-8"))
    if receipt["script_version_id"] != 379236208:
        raise ValueError("Expected the author's V1 run")
    names = ("frozen_candidate_evidence.parquet", "neutral_loss_scores.parquet")
    for name in names:
        if hashlib.sha256((VISIBLE / name).read_bytes()).hexdigest() != receipt["outputs"][name]["sha256"]:
            raise ValueError(f"Output SHA256 differs for {name}")
    candidates, loss = (pd.read_parquet(VISIBLE / name) for name in names)
    joined = candidates.merge(
        loss, on=["molecule_id", "smiles"], how="outer", validate="1:1", indicator=True
    )
    if joined["_merge"].ne("both").any():
        raise ValueError("Candidate and Neutral Loss row keys differ")
    joined["has_vote"] = joined["loss_rank"].gt(0)
    if joined["has_vote"].ne(joined["loss_cosine"].gt(0)).any():
        raise ValueError("Positive vote ranks and scores differ")
    rows = []
    for molecule_id, group in joined[joined["processed"]].groupby("molecule_id", sort=True):
        row = {
            "molecule_id": molecule_id,
            "candidates": len(group),
            "candidates_with_vote": int(group["has_vote"].sum()),
            "query_library_max": float(group["library_max"].max()),
        }
        rows.append(row)
    result = {
        "scope": "author-visible coverage of the exact V1 Neutral Loss outputs",
        "script_version_id": receipt["script_version_id"],
        "sources": {name: receipt["outputs"][name] for name in names},
        "audit_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "matched_candidate_rows": len(joined),
        "processed_queries": len(rows),
        "processed_candidates": sum(row["candidates"] for row in rows),
        "processed_candidates_with_vote": sum(row["candidates_with_vote"] for row in rows),
        "processed_queries_with_vote": sum(row["candidates_with_vote"] > 0 for row in rows),
        "processed_queries_with_library_max_1": sum(row["query_library_max"] == 1.0 for row in rows),
        "unprocessed_queries": joined.loc[~joined["processed"], "molecule_id"].nunique(),
        "unprocessed_candidates_with_vote": int(joined.loc[~joined["processed"], "has_vote"].sum()),
        "labels_used": False,
        "reran_score_generation": False,
        "paired_ranking_ablation": False,
        "queries": rows,
    }
    output = HERE / "visible_vote_audit.json"
    output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key not in {"queries", "sources"}}))


if __name__ == "__main__":
    main()
