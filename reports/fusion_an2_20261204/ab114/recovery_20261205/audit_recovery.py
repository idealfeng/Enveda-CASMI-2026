"""Audit the inputs required to recover exact AS355 V2 A without running the notebook."""

import argparse
import ast
import base64
import csv
import hashlib
import lzma
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from audit_114 import AUTHOR, CHAMPION, COHORT, PRIOR, ROOT, RUN, SUBMIT, inventory, relative
from score_analog_component import HOLDOUT, read, sha, write
from an2 import raw_identity
from validation import metric

PUBLIC = ROOT / "reports/public_high_repro_20261203"
UPSTREAM_OUTPUT = "kozykappa__casmi26-lb-0-521-isomer-fusion-as355__2"


def decode(source):
    """Unwrap the frozen file's literal source and base85/lzma wrapper without exec."""
    while True:
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call) or not node.args or not isinstance(node.args[0], ast.Constant):
                continue
            payload = node.args[0].value
            if isinstance(node.func, ast.Name) and node.func.id == "compile" and isinstance(payload, str):
                source = payload
                break
            if isinstance(node.func, ast.Attribute) and node.func.attr == "b85decode":
                source = lzma.decompress(base64.b85decode(payload)).decode("utf-8")
                break
        else:
            return source


def source_evidence(notebook):
    stages = {
        2: ("mode", ("IS_RERUN =", "RUN_PIPELINE =")),
        20: ("aprior", ("enveda-180", "def ap_train", ".fit(", "models, info = ap_train", "aprior_audit", "submission_before")),
        22: ("npx", ("enveda-180", "enveda-np-examples", "def npx_train", ".fit(", "model, feats, table, info", "table |=", "gate_ok", "npx_audit")),
        23: ("npf", ("enveda-np-examples", "def npf_train", "ratio =", ".fit(", "gate_ok", "npf_audit")),
        32: ("analog", ("ac.library_from_parquet", "top_smiles=f.smiles", "dumped[mid]", "analog_audit.csv", "analog_cands.json")),
        35: ("overlay", ("def apply_overlay", "apply_overlay('formula_consensus", "evidence-diagnostics", "os.replace")),
        36: ("ice_gl", ("ICEGL_GL_POLICY = 'AS355'", "ice_candidates(", "rerank_multi(", "submission_pre_icegl2", "_FW.update(status=", "fallback, submission unchanged")),
    }
    records = {}
    for cell, (stage, markers) in stages.items():
        source = decode("".join(notebook["cells"][cell]["source"]))
        lines = {line: value.strip() for line, value in enumerate(source.splitlines(), 1)
                 if any(marker in value for marker in markers)}
        if not lines:
            raise ValueError(f"Expected source evidence is missing for {stage}")
        record = dict(cell_index=cell, decoded_sha256=hashlib.sha256(source.encode()).hexdigest(), lines=lines)
        if stage in ("aprior", "npx", "npf"):
            calls = {n.func.attr for n in ast.walk(ast.parse(source))
                     if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
            record.update(fit_call_present="fit" in calls, model_save_load_calls=sorted(
                calls.intersection({"save_model", "model_from_string", "model_to_string", "load_model"})
            ))
        records[stage] = record
    return records


def additional_tapes(ids):
    duplicate_scopes = ("public_outputs", "direct_outputs")
    filenames = ("submission.csv", "submission_pre_icegl2.csv")
    tapes = [PUBLIC / "discovery_sources" / source / UPSTREAM_OUTPUT / file
             for source in duplicate_scopes for file in filenames]
    tapes.extend([
        PUBLIC / "public_visible_replay/AS355.csv",
        ROOT / "runs/public_high_repro_20261203/public_visible_repeat/AS355.csv",
        PUBLIC / "component_replay/overlay.csv",
    ])
    results = []
    for path in tapes:
        with path.open(encoding="utf-8-sig", newline="") as file:
            mids = [row["molecule_id"] for row in csv.DictReader(file)]
        results.append(dict(path=relative(path), sha256=sha(path), rows=len(mids), overlap_with_114=len(ids.intersection(mids))))
    return results


def check_analog_audit(ids):
    """Check whether the published audit can reconstruct nominees on its own cohort only."""
    csv_path = AUTHOR / "analog_audit.csv"
    json_path = AUTHOR / "analog_cands.json"
    receipt = read(AUTHOR / "receipt.json")
    for path in (csv_path, json_path):
        if receipt["files"][path.name]["sha256"] != sha(path):
            raise ValueError("Pinned author Analog artifact changed")
    with csv_path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        columns = reader.fieldnames
        audit = {row["molecule_id"]: row for row in reader}
    scores = read(json_path)
    joined = 0
    bound = 0
    for mid, record in scores.items():
        if mid not in audit or not record["cands"]:
            continue
        joined += 1
        row = audit[mid]
        key, prediction = max(record["cands"].items(), key=lambda item: item[1])
        if (row["top_smiles"] and raw_identity(row["top_smiles"]) == key
                and abs(float(row["top_pred"]) - prediction) <= 1e-12
                and abs(float(row["direct"]) - record["direct"]) <= 1e-12):
            bound += 1
    return dict(scope="author_v2_visible_interface_check", csv_columns=columns, audit_ids=len(audit),
                score_dump_ids=len(scores), joined_nonempty=joined, bound_top_smiles_and_scores=bound,
                audit_overlap_with_114=len(ids.intersection(audit)), score_dump_overlap_with_114=len(ids.intersection(scores)),
                csv_sha256=sha(csv_path), json_sha256=sha(json_path))


def main(out):
    rdkit = metric.assert_official_rdkit()
    ids = set(read(COHORT)["active_ids"])
    prior_metrics = HERE.parent / "result/metrics.json"
    if len(ids) != 114 or read(prior_metrics)["joined_formal_predictions"] != 0:
        raise ValueError("Expected the frozen 114-query cohort and blocked prior comparison")
    existing = inventory(ids)
    extra = additional_tapes(ids)
    if any(tape["overlap_with_114"] for tape in existing["prediction_tapes"] + extra):
        raise ValueError("A known tape now intersects the cohort. Review its provenance before replay.")

    receipts = [
        SUBMIT / "official_final_readback.json",
        *(SUBMIT / "as355_v2" / file for file in ("cloud.json", "binding.json", "output_audit.json", "submission.json", "score.json")),
        *(AUTHOR / f"{stage}_audit.json" for stage in ("aprior", "npx", "npf")),
        AUTHOR / "receipt.json", PRIOR / "isolation/audit_with_exclusions.json", PRIOR / "vt_parent_asset.json",
        RUN / "inputs.json", RUN / "receipt.json", HERE.parent / "result/asset_inventory.json",
        HERE.parent / "result/predictions_seal.json", prior_metrics, HERE.parent / "tail_mechanics.json",
    ]
    visible_fits = {}
    for stage, size_field in [("aprior", "train_molecules"), ("npx", "train"), ("npf", "train")]:
        row = read(AUTHOR / f"{stage}_audit.json")
        visible_fits[stage] = dict(status=row["status"], fitted_rows=row[size_field], gate_ok=row.get("gate_ok"),
                                   changed_lists=row["changed_lists"], top1_changed=row.get("top1_changed"))
    notebook = CHAMPION / "notebook.ipynb"
    notebook_data = read(notebook)
    source_outputs = sum(len(cell.get("outputs", [])) + len(cell.get("attachments", {}))
                         for cell in notebook_data["cells"])
    from pyarrow import parquet
    spectra = HOLDOUT / "test.parquet"
    spectrum_ids = parquet.read_table(spectra, columns=["molecule_id"])["molecule_id"].to_pylist()
    if ids - set(spectrum_ids):
        raise ValueError("The nonlocked spectrum source does not cover the approved cohort")
    write(out, dict(
        status="stopped_before_formal_ab_exact_a_unavailable", baseline_ref=59325918, public_score="0.521",
        cohort_sha256=sha(COHORT), query_count=len(ids), rdkit=rdkit,
        nonlocked_source_spectra_sha256=sha(spectra), cohort_spectrum_count=sum(mid in ids for mid in spectrum_ids),
        notebook_sha256=sha(notebook), notebook_outputs_and_attachments=source_outputs,
        auditor_sha256=sha(Path(__file__)),
        receipt_inputs={relative(path): sha(path) for path in receipts},
        runtime_source=source_evidence(notebook_data), visible_fit_audits=visible_fits,
        original_tapes=existing["prediction_tapes"], additional_tapes=extra,
        author_inventory_count=existing["author_inventory_count"],
        author_published_fit_names=existing["author_published_fit_names"],
        analog_top_smiles_check=check_analog_audit(ids),
        exact_a_recovered=False, overlay_a_recovered=False, champion_notebook_executed=False, b_executed=False,
        locked_panel_opened=False, truth_opened=False, new_fit=False, kaggle_submission=False,
        paired_metrics=read(prior_metrics)["delta"],
        unique_wins=None, harmful_insertions=None,
    ))
    print("Recovery stopped before formal A/B: exact A and post-Overlay list are unavailable.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    main(parser.parse_args().out)
