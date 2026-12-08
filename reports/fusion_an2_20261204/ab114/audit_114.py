"""Audit the frozen 114-query cohort using the sealed Analog component tape."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent
sys.path.insert(0, str(PRIOR))
from an2 import choose, raw_identity
from score_analog_component import HOLDOUT, ROOT, keys_from_donor, read, sha, write
from validation import metric

SUBMIT = ROOT / "reports/public_high_submit_20261203"
AUTHOR = PRIOR / "author_tapes/as355"
RUN = ROOT / "runs/fusion_an2_20261204/analog/full115"
COHORT = PRIOR / "isolation/cohort114_candidate.json"
ISOLATION = PRIOR / "isolation/audit_with_exclusions.json"
CHAMPION = ROOT / "submission/public_high_submit_20261203/as355_v2"


def relative(path):
    return path.relative_to(ROOT).as_posix()


def inventory(active_ids):
    champion = read(ROOT / "reports/fusion_design_20261204/evidence/champion_binding.json")["actual"]["as355_v2"]
    score = read(SUBMIT / "as355_v2/score.json")
    if (score["submission_ref"], score["status"], score["public_score"]) != (59325918, "COMPLETE", "0.521"):
        raise ValueError("Formal AS355 submission binding changed")
    for file, key in [("notebook.ipynb", "notebook"), ("recipe.json", "recipe"), ("kernel-metadata.json", "metadata")]:
        if sha(CHAMPION / file) != champion[f"{key}_sha256"]:
            raise ValueError(f"Frozen AS355 {key} fingerprint changed")

    visible = SUBMIT / "as355_v2/outputs"
    visible_receipt = read(visible / "casmi_as355_pair_audit.json")
    if visible_receipt["scope"] != "visible_fast_static" or visible_receipt["hidden_pipeline_done"]:
        raise ValueError("Team visible output scope changed")
    author_receipt = read(AUTHOR / "receipt.json")
    tapes = [
        (visible / "submission.csv", "team_visible_fast_static", visible_receipt["final_sha256"]),
        *[(AUTHOR / filename, "author_v2_visible", author_receipt["files"][filename]["sha256"])
          for filename in ("submission.csv", "submission_pre_icegl2.csv", "submission_before_vt.csv")],
        (ROOT / "reports/public_high_repro_20261203/component_replay/as355_ranked.csv", "local_sodium_component", None),
    ]
    checked = []
    for path, scope, expected_sha in tapes:
        digest = sha(path)
        if expected_sha and expected_sha != digest:
            raise ValueError(f"Frozen tape fingerprint changed: {path}")
        with path.open(encoding="utf-8-sig", newline="") as file:
            ids = [row["molecule_id"] for row in csv.DictReader(file)]
        checked.append(dict(path=relative(path), scope=scope, sha256=digest, rows=len(ids),
                            unique_ids=len(set(ids)), overlap_with_114=len(set(active_ids).intersection(ids))))

    mechanics = read(PRIOR / "an2_mechanical_receipt.json")
    if (not mechanics["source_b_identical_to_executed_gli_cell"]
            or mechanics["replay_sha256"] != sha(PRIOR / "an2.py")
            or mechanics["check_sha256"] != sha(PRIOR / "check_an2.py")):
        raise ValueError("Mechanical verification no longer binds current code")
    return dict(champion=champion, prediction_tapes=checked,
                author_inventory_path=relative(AUTHOR / "receipt.json"),
                author_inventory_sha256=sha(AUTHOR / "receipt.json"),
                author_inventory_count=author_receipt["inventory_size"],
                author_published_fit_names=author_receipt["published_fit_names"],
                mechanics_receipt_sha256=sha(PRIOR / "an2_mechanical_receipt.json"),
                mechanics=mechanics)


def write_csv(path, rows):
    with path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main(out):
    rdkit = metric.assert_official_rdkit()
    old_cohort = read(HOLDOUT / "cohort.json")
    cohort = read(COHORT)
    active_ids = cohort["active_ids"]
    excluded = cohort["excluded_for_near_reference_overlap"]
    if (cohort["previous_cohort_sha256"] != sha(HOLDOUT / "cohort.json")
            or cohort["as355_isolation_audit_sha256"] != sha(ISOLATION)
            or cohort["locked_validation_read"]
            or len(active_ids) != 114 or len(set(active_ids)) != 114 or len(excluded) != 1):
        raise ValueError("114-query cohort binding changed")
    mids, ranks, _, full_picked = keys_from_donor(RUN, old_cohort)
    if len(mids) != 115 or [mid for mid in mids if mid not in excluded] != active_ids:
        raise ValueError("114-query cohort is not the approved subset of the Analog tape")
    assets = inventory(active_ids)

    # Run the original GLI gate on only the retained queries. A is unnecessary
    # for choosing a donor, and needed to determine whether AN2 changes a list.
    analog = read(RUN / "analog_cands.json")
    for record in analog.values():
        record["smiles"] = {}
    with (RUN / "analog_scored_smiles.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            analog[row["molecule_id"]]["smiles"][row["ik14"]] = row["smiles"]
    eligible, picked, states = choose(dict.fromkeys(active_ids, ""), analog)
    if set(picked) != full_picked:
        raise ValueError("Excluding the near duplicate changed the selected queries")
    donor_details = []
    gate_order = {mid: i for i, mid in enumerate(picked, 1)}
    for mid in active_ids:
        best = ranks.get(mid, [])
        nominee = eligible.get(mid)
        if nominee and (not best or metric.identity(nominee.smiles) != best[0][1]
                        or raw_identity(nominee.smiles) != nominee.raw_key):
            raise ValueError(f"Nominee SMILES does not match sealed ranker identities: {mid}")
        donor_details.append(dict(molecule_id=mid, gate=states[mid], selection_rank=gate_order.get(mid),
                                  donor_smiles=nominee.smiles if nominee else None,
                                  donor_raw_key=nominee.raw_key if nominee else None,
                                  donor_official_identity=best[0][1] if nominee else None,
                                  direct=nominee.direct if nominee else None,
                                  analog_prediction=nominee.prediction if nominee else None,
                                  analog_raw_keys=[key for _, key in best],
                                  analog_dedup_keys=list(dict.fromkeys(key for _, key in best if key))))

    out.mkdir(parents=True, exist_ok=False)
    write(out / "asset_inventory.json", assets)
    seal = dict(scope="sealed_component_rescoped_to_114", truth_read=False, rdkit=rdkit,
                python_hash_seed=read(RUN / "inputs.json")["python_hash_seed"],
                cohort_path=relative(COHORT), cohort_sha256=sha(COHORT),
                isolation_audit_sha256=sha(ISOLATION), original_115_cohort_sha256=cohort["previous_cohort_sha256"],
                source_sha256={relative(path): sha(path) for path in (
                    Path(__file__).resolve(), PRIOR / "score_analog_component.py", PRIOR / "an2.py",
                    ROOT / "validation/metric.py",
                )}, donor_run_receipt_sha256=sha(RUN / "receipt.json"), gate_counts=dict(Counter(states.values())),
                selected_ids=list(picked), per_query=donor_details)
    write(out / "predictions_seal.json", seal)

    truth_path = HOLDOUT / "truth.csv"
    truth_sha = sha(truth_path)
    if truth_sha != old_cohort["truth_sha256"]:
        raise ValueError("Nonlocked truth fingerprint changed")
    with truth_path.open(encoding="utf-8", newline="") as file:
        truth = {row["molecule_id"]: row for row in csv.DictReader(file) if row["molecule_id"] in states}
    if set(truth) != set(active_ids):
        raise ValueError("Nonlocked truth is incomplete for the 114-query cohort")

    rows = []
    for donor in donor_details:
        mid = donor["molecule_id"]
        official_keys = donor["analog_dedup_keys"]
        truth_key = truth[mid]["official_identity"]
        donor_rank = official_keys.index(truth_key) + 1 if truth_key in official_keys else None
        row = {key: value for key, value in donor.items() if key not in ("analog_dedup_keys", "analog_raw_keys")}
        row.update(query_source=truth[mid]["query_source"], true_official_identity=truth_key,
                   donor_matches_truth=(donor["donor_official_identity"] == truth_key
                                        if donor["donor_official_identity"] else None),
                   analog_raw_candidates=len(donor["analog_raw_keys"]),
                   analog_unique_official_candidates=len(official_keys),
                   analog_truth_rank=donor_rank,
                   a_b_status="missing_exact_as355_same_cohort",
                   nominee_present_in_a_full_list=None, nominee_rank_a_pre_icegl=None,
                   nominee_rank_a_top25=None, nominee_rank_b_top25=None,
                   applied_an2_action=None, correct_structure_newly_recalled=None,
                   correct_structure_rank_improved=None, a_truth_rank=None, b_truth_rank=None,
                   top1_identity_preserved=None, evicted_at_25_official_identity=None,
                   evicted_a_top25_truth=None, delta_mrr_at_25=None, delta_recall_at_25=None,
                   unique_win=None, harmful_insertion=None)
        rows.append(row)
    selected = sorted((row for row in rows if row["selection_rank"] is not None), key=lambda row: row["selection_rank"])
    write_csv(out / "per_query.csv", rows)
    write_csv(out / "selected_nominees.csv", selected)

    unavailable = dict(mrr_at_25=None, top1_accuracy=None, recall_at_25=None)
    metrics = dict(
        status="blocked_missing_exact_a",
        n=114, joined_formal_predictions=0, truth_sha256=truth_sha,
        predictions_seal_sha256=sha(out / "predictions_seal.json"),
        component=dict(queries_with_candidates=sum(r["analog_raw_candidates"] > 0 for r in rows),
                       raw_candidates=sum(r["analog_raw_candidates"] for r in rows),
                       canonical_candidates=sum(r["analog_unique_official_candidates"] for r in rows),
                       correct_at_25=sum(r["analog_truth_rank"] is not None and r["analog_truth_rank"] <= 25 for r in rows),
                       eligible=len(eligible), nominated=len(selected),
                       nominated_correct=sum(r["donor_matches_truth"] is True for r in selected),
                       nominated_rate=len(selected) / len(rows)),
        a=unavailable, b=unavailable, delta=unavailable,
        actual_insertions=None, unique_wins=None, harmful_insertions=None,
        corrected_top1=None, harmed_top1=None, lost_recall_at_25=None,
        locked_panel_used=False, new_training=False, kaggle_submission=False,
        missing_dependencies=[
            "Exact AS355 V2 A: certified same-114 pre-ICE+GL anchor and final predictions",
            "Either frozen fit state with fit provenance or a complete, provenance-bound AS355 replay tape",
            "Same-run Analog structures/scores plus ICE/GL scores covering both branches",
        ],
        decision="withhold_from_production_pending_exact_paired_evidence",
    )
    write(out / "metrics.json", metrics)
    print(f"Formal A/B unavailable. 114-query component audit: {metrics['component']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    main(parser.parse_args().out)
