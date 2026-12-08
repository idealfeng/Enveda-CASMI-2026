"""Offline contract tests using a synthetic ranking fixture and exact V7 rollback."""

import csv
import json
from pathlib import Path
from shutil import copyfile
import sys
import tempfile
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from formula_group import collect_evidence, lookup, reorder
from reproduce import config, sha
from terminal import apply_terminal, read_answer
from validation.metric import assert_official_rdkit, identity, molecular_formula


def main():
    assert_official_rdkit()
    parent = ROOT / config()["parent"]["notebook"]
    variant = HERE / "v7_formula_group_off.ipynb"
    book = json.loads(variant.read_text(encoding="utf-8"))
    original = json.loads(parent.read_text(encoding="utf-8"))
    appended = book["cells"][-1]["source"]
    if book["cells"][:-1] != original["cells"]:
        raise ValueError("Parent notebook changed")
    compiled = compile(appended, "formula_group_appendix", "exec")
    visible = (ROOT / "reports/public_high_repro_20261123/goodpjw505_v7_gnps_filter"
               / "outputs/submission.csv")
    with tempfile.TemporaryDirectory(dir=HERE, prefix="contract_fixture_") as tmp:
        tmp = Path(tmp)
        target = tmp / "submission.csv"
        copyfile(visible, target)
        with patch.dict("os.environ", {"CASMI_FORMULA_GROUP_MODE": "off"}):
            exec(compiled, {"ROOT": tmp})
        if sha(visible) != sha(target):
            raise RuntimeError("Disabled policy altered genuine visible V7 bytes")
        enabled_requires_full_parent = False
        try:
            with patch.dict("os.environ", {"CASMI_FORMULA_GROUP_MODE": "main_rank"}):
                exec(compiled, {"ROOT": tmp, "PIPELINE_DONE": False, "IS_RERUN": False})
        except RuntimeError as err:
            enabled_requires_full_parent = "full V7 parent" in str(err)
        if not enabled_requires_full_parent:
            raise RuntimeError("Expected refusal on visible/partial parent")

        # One tested alias (OCC→CCO), one unavailable score (CCN), a stable tie
        # and two different formula groups with interleaved slots.
        candidates = ["CCO", "CN(C)C", "COC", "CCN", "CCCN", "CC(C)N", "CCC", "CCNC"]
        items = [("OCC", 5), ("CN(C)C", 6), ("COC", 2), ("CCN", 0),
                 ("CCCN", 1), ("CC(C)N", 1), ("CCC", 9), ("CCNC", 0)]
        rows = [{"molecule_id": "fixture", "smiles": s, "metric_key": identity(s),
                 "baseline_rank": i, "processed": True, "library_max": .95, "main_rank": rank}
                for i, (s, rank) in enumerate(items, 1)]
        with target.open("w", encoding="utf-8", newline="") as handle:
            csv.writer(handle).writerows([("molecule_id", "smiles"), ("fixture", ";".join(candidates))])
        initial = target.read_bytes()
        evidence = tmp / "frozen_candidate_evidence.parquet"
        pq.write_table(pa.Table.from_pylist(rows), evidence)
        expected = {
            "main_rank": ["COC", "CCCN", "CCO", "CCN", "CC(C)N", "CN(C)C", "CCC", "CCNC"],
            "protected_main_rank": ["CCO", "CCCN", "COC", "CCN", "CC(C)N", "CN(C)C", "CCC", "CCNC"],
        }
        for mode, answer in expected.items():
            target.write_bytes(initial)
            with patch.dict("os.environ", {"CASMI_FORMULA_GROUP_MODE": mode}):
                exec(compiled, {"ROOT": tmp, "PIPELINE_DONE": True, "IS_RERUN": True})
            if read_answer(target)["fixture"] != answer:
                raise ValueError(f"Slot/tie/alias test failed for {mode}")
        if sha(parent) != config()["parent"]["notebook_sha256"]:
            raise ValueError("Parent fingerprint changed")
    result = {
        "status": "passed", "scope": "mechanical fixtures and rollback on genuine V7 visible CSV",
        "checks": {
            "parent_cells_unchanged": True, "off_preserves_visible_csv_bytes": True,
            "enabled_rejects_partial_parent": True, "formula_slots_and_candidates_preserved": True,
            "stable_missing_and_ties": True, "unambiguous_formula_alias_join": True,
            "leader_guard": True,
        },
        "source_sha256": sha(parent), "extension_sha256": sha(variant),
        "visible_csv_sha256": sha(visible), "test_sha256": sha(Path(__file__)),
        "real_full_production_comparison": False, "used_validation_labels": False,
    }
    (HERE / "mechanical_verification.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Formula slots, alias/tie/missing fallback, protected leader and exact V7 rollback passed")


if __name__ == "__main__":
    main()
