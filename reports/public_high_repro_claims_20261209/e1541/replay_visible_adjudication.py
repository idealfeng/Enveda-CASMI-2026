"""Replay the frozen V1 E1 adjudicator on the author's visible diagnostic."""

import ast
from collections import Counter
import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
DIAGNOSTIC = HERE.parent.parent / "public_high_repro_20261208/e1/e1_diag.json"
EXPECTED_NOTEBOOK = "e9e44375c5f1fd5bb65db9389ecdca7c04d846b6670de48a3852b42b3baa5495"
EXPECTED_DIAGNOSTIC = "b2040229a09594c25d915451aa67d6457037d4d67367db4c30031d6314555b8d"
VOTING_FUNCTIONS = {
    "_finite_number", "_energy_bins", "_adduct_label", "_condition",
    "_observation", "adjudicate",
}


def read_frozen_json(path, expected_sha256):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError(f"Unexpected SHA256 for {path.name}")
    return json.loads(raw)


def load_adjudicator():
    notebook = read_frozen_json(HERE / "source.ipynb", EXPECTED_NOTEBOOK)
    source = "".join(notebook["cells"][39]["source"])
    parsed = ast.parse(source)
    imports = [node for node in parsed.body if isinstance(node, ast.Import)
               and all(alias.name in {"math", "re", "statistics"} for alias in node.names)]
    functions = [node for node in parsed.body if isinstance(node, ast.FunctionDef)
                 and node.name in VOTING_FUNCTIONS]
    if {node.name for node in functions} != VOTING_FUNCTIONS:
        raise ValueError("Frozen adjudicator functions are incomplete")
    namespace = {}
    exec(compile(ast.Module(body=imports + functions, type_ignores=[]), "E1_V1_cell_39", "exec"), namespace)
    return namespace["adjudicate"]


def main():
    adjudicate = load_adjudicator()
    diagnostic = read_frozen_json(DIAGNOSTIC, EXPECTED_DIAGNOSTIC)
    rows = []
    for entry in diagnostic:
        # The public diagnostic preserves normalized conditions and raw score pairs.
        # An ungrouped observation lacks a usable condition and must stay ungrouped.
        spectra = [
            dict(observation, ionization_mode=group["ionization_mode"],
                 adduct=group["adduct"], collision_energy_ev=group["ce_bin_lowers_ev"])
            for group in entry["groups"] for observation in group["spectra"]
        ] + entry["ungrouped_spectra"]
        ranked, vote = adjudicate(
            entry["top5_before"], spectra, enabled=entry["enabled"],
            min_groups=entry["min_groups"], group_win_frac=entry["group_win_frac"],
        )
        paired = sum(row["b_minus_a"] is not None for row in spectra)
        if (ranked != entry["top5_after"] or len(spectra) != entry["n_spectra"]
                or paired != entry["n_paired_spectra"]
                or vote != {key: entry[key] for key in vote}):
            raise ValueError(f"Adjudication differs for {entry['molecule_id']}")
        rows.append({
            "molecule_id": entry["molecule_id"],
            "spectra": len(spectra),
            "paired_spectra": paired,
            "valid_groups": vote["n_valid_groups"],
            "challenger_winning_groups": vote["n_b_wins"],
            "challenger_win_fraction": vote["b_win_fraction"],
            "reason": vote["reason"],
            "swapped": vote["swapped"],
        })
    result = {
        "scope": "frozen E1 V1 adjudicator on author-visible diagnostics with normalized groups",
        "script_version_id": 379518194,
        "notebook_sha256": EXPECTED_NOTEBOOK,
        "diagnostic_sha256": EXPECTED_DIAGNOSTIC,
        "replay_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "matched_author_rows": len(rows),
        "paired_spectra": sum(row["paired_spectra"] for row in rows),
        "swaps": sum(row["swapped"] for row in rows),
        "reason_counts": dict(Counter(row["reason"] for row in rows)),
        "reran_score_generation": False,
        "labels_used": False,
        "kaggle_submission_performed": False,
        "queries": rows,
    }
    output = HERE / "visible_adjudication_replay.json"
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "queries"}))


if __name__ == "__main__":
    main()
