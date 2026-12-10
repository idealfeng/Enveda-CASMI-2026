"""Bind the four scored submissions and compare deployed code with frozen authors."""

from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_as355_pair_20261203 import VISIBLE_ONLY, hidden_code, source_text

MANIFESTS = (
    ("public_high_submit_20261208", "ozertuu_v237", 59598298,
     "public_high_repro_20261208/sources/ozertuu__casmi26-public-lb-0-531-neural-rank-1-swap-on_v237"),
    ("public_e1_submit_20261209", "e1541", 59599743, "public_high_repro_claims_20261209/e1541"),
    ("public_compat_claims_submit_20261209", "rrf535", 59599826, "public_high_repro_claims_20261209/rrf535"),
    ("public_compat_claims_submit_20261209", "dreams536", 59612149, "public_high_repro_claims_20261209/dreams536"),
)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def numeric_mounts(notebook):
    return {(item["sourceType"], item["sourceId"])
            for item in notebook["metadata"].get("kaggle", {}).get("dataSources", [])}


def check_submitted_version(batch_id, name, ref, source_directory):
    manifest_path = ROOT / "submission" / batch_id / "manifest.json"
    manifest = read(manifest_path)
    branch = next(branch for branch in manifest["branches"] if branch["name"] == name)
    state = ROOT / manifest["state_root"] / name
    score_path = state / "score.json"
    score = read(score_path)
    receipt = read(state / "submission.json")
    cloud = read(state / "binding.json")
    if (score["submission_ref"] != ref or receipt["submission_ref"] != ref or score["status"] != "COMPLETE"
            or score["branch_sha256"] != receipt["branch_sha256"] or not score["public_score_available"]
            or score["error_description_present"] or not cloud["checks"]["source_contents"]):
        raise ValueError(f"Official version or score binding failed: {name}")

    stage = ROOT / branch["stage_dir"]
    staged_path = stage / "notebook.ipynb"
    original_path = ROOT / "reports" / source_directory / "source.ipynb"
    notebook_sha = sha(staged_path)
    if notebook_sha != branch["notebook_sha256"] or notebook_sha != receipt["notebook_sha256"]:
        raise ValueError(f"Staged source sha differs: {name}")
    recipe = read(stage / "recipe.json")
    author, deployed = read(original_path), read(staged_path)
    original = author["cells"]
    team = deployed["cells"]
    code = [i for i, c in enumerate(original) if c["cell_type"] == "code"]
    if len(team) != len(original) + 1 or team[-1]["id"] != "public-repro-audit":
        raise ValueError(f"Unexpected staging layout: {name}")
    for position, index in enumerate(code):
        raw = source_text(original[index])
        expected = raw
        if position == 1:
            expected += VISIBLE_ONLY
        elif position > 1:
            expected = hidden_code(raw, f'{recipe["upstream"]}/cell{index}')
        if source_text(team[index]) != expected:
            raise ValueError(f"Executable source differs: {name} cell {index}")
    audit = read(state / "output_audit.json")
    published = numeric_mounts(author)
    pinned = numeric_mounts(deployed)
    if not published <= pinned:
        raise ValueError(f"An author mount was changed: {name}")
    return {
        "branch": name, "submission_ref": ref, "target": score["actual_target"], "version": score["version"],
        "status": score["status"], "public_mrr_at_25": score["public_score"],
        "scored_without_error": not score["error_description_present"], "checked_at_utc": score["checked_at_utc"],
        "score_receipt": score_path.relative_to(ROOT).as_posix(),
        "score_receipt_sha256": sha(score_path),
        "upstream": recipe["upstream"], "upstream_version": recipe["upstream_version"],
        "upstream_frozen_source_sha256": sha(original_path),
        "staged_notebook_sha256": notebook_sha,
        "original_executable_cells_preserved": len(code),
        "visible_only_gate": "not IS_RERUN",
        "staged_image": read(stage / "kernel-metadata.json")["docker_image"],
        "official_author_numeric_mount_count": len(published),
        "staged_numeric_mount_count": len(pinned),
        "compatibility_numeric_ids_added": sorted(pinned - published),
        "visible_validation_scope": audit["scope"],
        "visible_submission_sha256": audit["submission_sha256"],
    }


def main():
    rows = [check_submitted_version(*spec) for spec in MANIFESTS]
    baseline = Decimal(rows[0]["public_mrr_at_25"])
    for row in rows:
        score = Decimal(row["public_mrr_at_25"])
        row["displayed_difference_vs_ozertuu"] = str(score - baseline)
        row["displayed_difference_vs_as355"] = str(score - Decimal("0.521"))
    output = {
        "audit_script_sha256": sha(Path(__file__)),
        "metric": "Kaggle Public MRR@25, displayed score",
        "scope": "official score readbacks and static source/mount comparison",
        "used_hidden_predictions": False,
        "new_kaggle_request": False,
        "results": rows,
    }
    destination = HERE / "official_and_source_audit.json"
    destination.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps([[r["branch"], r["submission_ref"], r["public_mrr_at_25"],
                       r["original_executable_cells_preserved"]] for r in rows]))


if __name__ == "__main__":
    main()
