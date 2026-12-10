"""Stage the public Cosmorin V1 with its native CUDA smoke and scoring recipe."""

from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kaggle_batch as batch
from build_as355_pair_20261203 import VISIBLE_TEST_SIGNATURE, source_text

BATCH_ID = HERE.name
BRANCH = "iter17_keep1"
TITLE = "CASMI26 Cosmorin Iter17 Repro 1210"
TARGET = "stormseye/casmi26-cosmorin-iter17-repro-1210"
UPSTREAM = "cosmorin/how-to-reach-silver-casmi26-0-532-reproduction"
SOURCE_SHA = "e58fb9d70c2f6f2dc2e55a8eb0d6714a119aa55827c8b84a2b5e0d9cae820f88"
ITER17_CELL = 41
AUDIT_FILE = "casmi_cosmorin_cuda_smoke.json"
COMMIT_PRINT = '        print("[neon17_cell39] commit dry run:", _j.dumps(_aud, default=str), flush=True)'
COMMIT_OBSERVATION = '\n        globals()["_casmi_cosmorin_selftest"] = dict(_aud.get("commit_selftest") or {})'
CHECKS = (
    "official_visible_input", "official_submission_schema", "base_e160_applied",
    "iter17_cuda_written", "all_eight_self_scorers", "cached_e160_scores_used",
    "no_rank1_changes", "model_and_feature_load_valid", "actual_tail_rerank",
)

AUDIT = r'''
if not IS_RERUN:
    import csv as _iter17_csv
    import hashlib as _iter17_hash
    import json as _iter17_json
    from pathlib import Path as _Iter17Path

    _iter17_root = _Iter17Path(ROOT)
    _iter17_file = _iter17_root / "submission.csv"
    _iter17_forward = _iter17_json.loads(
        (_iter17_root / "e160_0524_strat_k1_6p_h1n1_audit.json").read_text(encoding="utf-8")
    )
    _iter17_test = globals().get("_casmi_cosmorin_selftest", {})
    with _iter17_file.open(encoding="utf-8-sig", newline="") as _iter17_stream:
        _iter17_reader = _iter17_csv.DictReader(_iter17_stream)
        _iter17_fields = _iter17_reader.fieldnames
        _iter17_rows = list(_iter17_reader)
    _iter17_checks = {
        "official_visible_input": TEST_SIGNATURE == __SIGNATURE__ and RUN_PIPELINE,
        "official_submission_schema": (
            _iter17_fields == ["molecule_id", "smiles"]
            and len(_iter17_rows) == len(SAMPLE_IDS) == 400
            and [row["molecule_id"] for row in _iter17_rows] == list(SAMPLE_IDS)
            and all(1 <= len(row["smiles"].split(";")) <= 25 for row in _iter17_rows)
        ),
        "base_e160_applied": _iter17_forward.get("status") == "applied"
            and _iter17_forward.get("n_5p_reranked", 0) > 0,
        "iter17_cuda_written": _iter17_test.get("status") == "written"
            and str(_iter17_test.get("device", "")).startswith("cuda"),
        "all_eight_self_scorers": _iter17_test.get("all_eight_self_ok") is True,
        "cached_e160_scores_used": (_iter17_test.get("n_jn4_full4") or 0) >= 1,
        "no_rank1_changes": _iter17_test.get("r1_moved") == 0,
        "model_and_feature_load_valid": (
            _iter17_test.get("fragdiff_bridge_ckpt") == "fragdiff_bridge_v1.pt"
            and _iter17_test.get("graph_fail") == 0
            and (_iter17_test.get("fp_stats") or {}).get("rdkit_fail") == 0
        ),
        "actual_tail_rerank": (_iter17_test.get("reranked") or 0) > 0,
    }
    _iter17_receipt = {
        "status": "passed" if all(_iter17_checks.values()) else "failed",
        "scope": "native_visible_smoke_and_iter17_cuda_selftest",
        "upstream_source_sha256": __SOURCE_SHA__,
        "checks": _iter17_checks,
        "e160": _iter17_forward,
        "commit_selftest": _iter17_test,
        "final_sha256": _iter17_hash.sha256(_iter17_file.read_bytes()).hexdigest(),
    }
    (_iter17_root / __AUDIT_FILE__).write_text(
        _iter17_json.dumps(_iter17_receipt, indent=2, default=str) + "\n", encoding="utf-8"
    )
'''


def stage(source_path, pins_path):
    archive = batch.read(source_path)
    origin = batch.read(source_path.with_name("metadata.json"))
    pins = batch.read(pins_path)
    if batch.sha(source_path) != SOURCE_SHA or origin["ref"] != UPSTREAM or origin["current_version_number"] != 1:
        raise ValueError("Expected the official public Cosmorin V1 source")
    if pins["upstream_sha256"] != SOURCE_SHA:
        raise ValueError("Mount fingerprint does not bind the public V1 source")
    if set(origin["dataset_data_sources"]) != {row["pin"].rsplit("/", 1)[0] for row in pins["datasets"]}:
        raise ValueError("Pinned dataset set differs")
    if set(origin["kernel_data_sources"]) != {row["pin"].rsplit("/", 1)[0] for row in pins["kernels"]}:
        raise ValueError("Pinned kernel set differs")
    if origin["enable_gpu"] is not True or origin["enable_internet"] is not False or origin["machine_shape"] != "NvidiaTeslaT4":
        raise ValueError("Expected the original offline T4")

    code = [c for c in archive["cells"] if c["cell_type"] == "code"]
    if len(code) != 41 or "COMMIT_MODE = 'smoke'" not in source_text(code[0]):
        raise ValueError("Unexpected native visible recipe")
    for cell in code:
        cell.update(outputs=[], execution_count=None, metadata={})
    iter17 = archive["cells"][ITER17_CELL]
    original = source_text(iter17)
    if original.count(COMMIT_PRINT) != 1 or "if not globals().get(\"IS_RERUN\"):" not in original:
        raise ValueError("The expected visible self-test hook is missing")
    iter17["source"] = original.replace(COMMIT_PRINT, COMMIT_PRINT + COMMIT_OBSERVATION, 1)
    report_code = (AUDIT.replace("__SIGNATURE__", repr(VISIBLE_TEST_SIGNATURE))
                   .replace("__SOURCE_SHA__", repr(SOURCE_SHA)).replace("__AUDIT_FILE__", repr(AUDIT_FILE)))
    archive["cells"].append(dict(cell_type="code", id="iter17-smoke-receipt",
                                 metadata={}, execution_count=None, outputs=[], source=report_code))
    archive["metadata"].pop("papermill", None)
    archive["metadata"].setdefault("kaggle", {})["dataSources"] = pins["expected_source_ids"]
    metadata = {
        "id": TARGET, "title": TITLE, "code_file": "notebook.ipynb", "language": "python", "kernel_type": "notebook",
        "is_private": True, "enable_gpu": True, "enable_internet": False, "machine_shape": origin["machine_shape"],
        "docker_image": origin["docker_image"], "docker_image_pinning_type": "original",
        "competition_sources": [batch.COMPETITION],
        "dataset_sources": [row["pin"] for row in pins["datasets"]],
        "kernel_sources": [row["pin"] for row in pins["kernels"]],
    }
    stage_root = ROOT / "submission" / BATCH_ID
    directory = stage_root / BRANCH
    directory.mkdir(parents=True, exist_ok=False)
    batch.save(directory / "notebook.ipynb", archive)
    batch.save(directory / "kernel-metadata.json", metadata)
    recipe = dict(
        upstream=UPSTREAM, upstream_source_version=1, upstream_script_version_id=380606354,
        upstream_sha256=SOURCE_SHA, author_scored_ref=59614013, author_verified_public_score=0.532,
        frozen_parent_ref=59598298, baseline_public_score=0.531, source_vs_scored_binding="author_reported",
        mount_receipt=pins_path.relative_to(ROOT).as_posix(), mount_receipt_sha256=batch.sha(pins_path),
        stage_builder_sha256=batch.sha(Path(__file__)),
        changes="Only capture the native visible self-test and emit a visible-only audit.",
    )
    batch.save(directory / "recipe.json", recipe)
    branch = dict(
        name=BRANCH, target=TARGET, description=TITLE, version=1, validation_mode="smoke",
        stage_dir=directory.relative_to(ROOT).as_posix(), notebook_sha256=batch.sha(directory / "notebook.ipynb"),
        metadata_sha256=batch.sha(directory / "kernel-metadata.json"),
        required_runtime_audits=[dict(name=AUDIT_FILE, required_true_checks=list(CHECKS),
            expected_fields=dict(scope="native_visible_smoke_and_iter17_cuda_selftest",
                                 upstream_source_sha256=SOURCE_SHA))],
    )
    manifest = dict(schema_version=1, competition=batch.COMPETITION, batch_id=BATCH_ID,
                    state_root=HERE.relative_to(ROOT).as_posix(), max_submissions=1,
                    baseline_public_score=0.531, branches=[branch])
    batch.local_preflight(manifest, branch)
    batch.claim(stage_root / "manifest.json", manifest)
    print(stage_root / "manifest.json")


if __name__ == "__main__":
    stage(batch.inside(Path(sys.argv[1])), batch.inside(Path(sys.argv[2])))
