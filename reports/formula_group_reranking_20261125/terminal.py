"""Terminal adapter shared by the frozen notebook copy and the local evaluator."""

import csv
import os
from pathlib import Path

import pyarrow.parquet as pq


def read_answer(path):
    answers = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["molecule_id", "smiles"]:
            raise ValueError("Unexpected answer columns")
        for row in reader:
            mid, text = row["molecule_id"], row["smiles"]
            candidates = text.split(";")
            if not mid or mid in answers or not 1 <= len(candidates) <= 25 or not all(candidates):
                raise ValueError("Unusable answer row")
            answers[mid] = candidates
    if not answers:
        raise ValueError("Empty answer")
    return answers


def write_answer(path, answers):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".formula_group.tmp")
    with tmp.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["molecule_id", "smiles"])
        writer.writerows((mid, ";".join(values)) for mid, values in answers.items())
    os.replace(tmp, path)


def prepare_rank_inputs(answer, evidence_path, identity, formula, collect_evidence, lookup):
    columns = ["molecule_id", "smiles", "metric_key", "baseline_rank",
               "processed", "library_max", "main_rank"]
    previous = pq.read_table(evidence_path, columns=columns).to_pylist()
    processed = {str(row["molecule_id"]) for row in previous if row["processed"]}
    if processed != set(answer):
        raise ValueError("A and Main evidence belong to different/partial query runs")
    exact, aliases = collect_evidence(previous, identity, formula)
    output = {}
    for mid, candidates in answer.items():
        if any(not identity(s) or not formula(s) for s in candidates):
            raise ValueError("Invalid official candidate in frozen A")
        output[mid] = [lookup(mid, smiles, exact, aliases, identity, formula) for smiles in candidates]
    return output


def apply_terminal(answer_path, evidence_path, mode, identity, formula, collect_evidence, lookup,
                   reorder, library_threshold):
    if mode == "off":
        return {"mode": "off", "wrote_output": False}
    answer = read_answer(answer_path)
    inputs = prepare_rank_inputs(answer, evidence_path, identity, formula, collect_evidence, lookup)
    result, per_query = {}, {}
    for mid, candidates in answer.items():
        result[mid], per_query[mid] = reorder(candidates, inputs[mid], formula, mode, library_threshold)
    if sum(row["scored_candidates"] for row in per_query.values()) == 0:
        raise ValueError("Frozen Main scores are absent")
    write_answer(answer_path, result)
    return {
        "mode": mode, "wrote_output": True, "queries": len(result),
        "changed_lists": sum(row["changed"] for row in per_query.values()),
        "changed_leaders": sum(row["head_changed"] for row in per_query.values()),
        "protected_leaders": sum(row["protected_leader"] for row in per_query.values()),
    }
