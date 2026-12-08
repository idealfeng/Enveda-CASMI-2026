"""Check AN2 predictions against the frozen public GLI cell without labels."""

import contextlib
import csv
import io
import json
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from an2 import ROOT, SOURCE_CELL, SOURCE_SHA256, raw_identity, read_submission, replay, sha, write_replay
from validation import metric

SOURCE = ROOT / "reports/public_high_repro_20261203/sources/koushikrudra__lb-0-521-casmi-overlay-gli_v1/source.ipynb"


def row(smiles, score, direct=0.10):
    key = raw_identity(smiles)
    return {"direct": direct, "cands": {key: score}, "smiles": {key: smiles}}


def save_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["molecule_id", "smiles"])
        writer.writerows(rows.items())


def reference(work):
    assert sha(SOURCE) == SOURCE_SHA256
    notebook = json.loads(SOURCE.read_text(encoding="utf-8"))
    source = "".join(notebook["cells"][SOURCE_CELL]["source"])
    prefix, separator, _ = source.partition("\nif AN2_ON:")
    assert separator
    replace = "os.replace(sub_path + '.an2_tmp', sub_path)"
    assert prefix.count(replace) == 1
    # Adapt only the final CSV write for the Windows workspace sandbox.
    prefix = prefix.replace(replace, "_copyfile(sub_path + '.an2_tmp', sub_path)")
    scope = {"_copyfile": copyfile}
    original_path = list(sys.path)
    original_module = sys.modules.get("analog_core")
    sys.modules["analog_core"] = SimpleNamespace(ik14=raw_identity)
    try:
        exec(compile(prefix, str(SOURCE), "exec"), scope)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            scope["_an2"](str(work), live=True)
    finally:
        sys.path[:] = original_path
        if original_module is None:
            del sys.modules["analog_core"]
        else:
            sys.modules["analog_core"] = original_module
    return read_submission(work / "submission.csv"), json.loads(buffer.getvalue().split("[an2] applied:", 1)[1])


def main():
    alias = "CC(O)=C"
    keto = "CC(C)=O"
    assert raw_identity(alias) != raw_identity(keto) and metric.identity(alias) == metric.identity(keto)
    rows = {
        "alias": f"C;CC;{keto}",
        "evict": ";".join("C" * n for n in range(1, 26)),
        "move": "C;CO;COC",
        "already": "C;CCO;CO",
        "duplicate": "C;CC;CC",
        "tie_a": "C;CO",
        "tie_z": "C;CO",
        "low1": "C;CO",
        "low2": "C;CO",
        "at_floor": "C;CO",
        "rerun_shield": "C;CO",
        "below_floor": "C;CO",
        "missing_smiles": "C;CO",
        "absent": "C;CO",
        "empty": "C;CO",
    }
    analog = {
        "alias": row(alias, 0.9),
        "evict": row("O", 0.8),
        "move": row("COC", 0.7),
        "already": row("OCC", 0.6),
        "duplicate": row("CO", 0.5),
        "tie_a": row("CCC", 0.5),
        "tie_z": row("CCC", 0.5),
        "low1": row("CCC", 0.0),
        "low2": row("CCC", -0.1),
        "at_floor": row("CCC", -0.5),
        "rerun_shield": row("CCC", 0.95, direct=0.80),
        "below_floor": row("CCC", -0.5001),
        "missing_smiles": {"direct": 0.1, "cands": {"fake": 1.0}, "smiles": {}},
        "empty": {"direct": 0.1, "cands": {}, "smiles": {}},
    }
    result = replay(rows, analog)
    audit = {record["molecule_id"]: record for record in result.per_query}
    assert result.summary["eligible"] == 10 and result.summary["chosen"] == 5
    assert audit["tie_z"]["gate"] == "chosen" and audit["tie_a"]["gate"] == "eligible_outside_top_share"
    assert audit["at_floor"]["nominee"]["prediction"] == -0.5
    assert audit["rerun_shield"]["gate"] == "direct_match_shield"
    assert audit["missing_smiles"]["gate"] == "no_smiles_for_top_analog"
    assert result.b["alias"] == f"C;{alias};CC;{keto}"
    assert result.b0["alias"] == f"C;{keto};CC"
    assert audit["alias"]["b"]["action"] == "inserted" and audit["alias"]["b0"]["action"] == "moved"
    assert result.b["move"] == "C;COC;CO" and result.b["already"] == rows["already"]
    assert result.b0["evict"].split(";")[1] == "O" and len(result.b0["evict"].split(";")) == 25
    assert audit["evict"]["b0"]["evicted_smiles"] == "C" * 25
    assert result.a0["duplicate"] == "C;CC"
    assert replay({"one": "C;CC"}, {"one": row("CO", 1.0)}).summary["chosen"] == 0

    mismatch = {"a": row("CCC", 0.5), "z": row("CO", 0.9)}
    mismatch["z"]["smiles"] = {raw_identity("CO"): "O"}
    result_mismatch = replay({"a": "C;CC", "z": "C;CC"}, mismatch)
    assert result_mismatch.b["z"] == "C;O;CC"
    assert result_mismatch.b0["z"] == "C;CC"
    assert result_mismatch.summary["selected_donor_raw_identity_mismatch"] == 1

    parent = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="an2_check_", dir=parent) as generated:
        work = Path(generated).resolve()
        assert work.is_relative_to(parent) and work != parent
        source, analog_path = work / "submission.csv", work / "analog_cands.json"
        save_rows(source, rows)
        analog_path.write_text(json.dumps(analog), encoding="utf-8")
        upstream, upstream_audit = reference(work)
        assert list(upstream) == list(result.b) and upstream == result.b
        assert upstream_audit["chosen"] == result.summary["chosen"]
        assert upstream_audit["eligible"] == result.summary["eligible"]
        assert upstream_audit["changed"] == result.summary["b_differs_from_a"]
        source_a = work / "submission_pre_an2.csv"
        seal = write_replay(result, work / "sealed", submission=source_a, analog=analog_path, scope="mechanical_fixture")
        assert not seal["labels_read"]
        assert seal["inputs"]["submission"]["sha256"] == seal["artifacts_sha256"]["a.csv"]
        assert all(sha(work / "sealed" / fn) == digest for fn, digest in seal["artifacts_sha256"].items())

    receipt = {
        "scope": "synthetic mechanics fixture before ICE+GL",
        "labels_read": False,
        "fixture_rows": len(rows),
        "source_b_identical_to_executed_gli_cell": True,
        "reference_io_adapter": "copy published temporary output over fixture CSV in the Windows sandbox",
        "tested": ["inverse lexical tie break", "finite hidden gates", "ties-to-even top share",
                   "raw/official tautomer alias", "rank-two move", "rank-25 eviction",
                   "direct-match shield", "stable canonical dedup", "donor identity mismatch",
                   "leader unchanged", "SHA256 seal"],
        "gli_source_sha256": SOURCE_SHA256,
        "gli_source_cell": SOURCE_CELL,
        "replay_sha256": sha(parent / "an2.py"),
        "check_sha256": sha(Path(__file__)),
        "rdkit_version": metric.assert_official_rdkit(),
        "summary": result.summary,
    }
    (parent / "an2_mechanical_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
