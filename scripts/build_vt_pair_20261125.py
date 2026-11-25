"""Freeze two private Kaggle code submissions from the same public VT source."""

import ast
import hashlib
import json
from pathlib import Path

import kaggle_batch as batch
from build_taey_repro_20261121 import read, save, sha, text


ROOT = batch.ROOT
ROUND = "vt_public_pair_20261125"
SOURCE_DIR = ROOT / "reports/public_high_audit_20261125/notebooks/ishan509"
SOURCE_NAME = "casmi26-lb-0-509-47-7m-virtual-natural-products.ipynb"
OUT = ROOT / "submission" / ROUND
REPORT = ROOT / "reports" / ROUND
PARENT = ROOT / "submission/public_high_repro_20261123/goodpjw505_v7_gnps_filter"
VT_FILES = ROOT / "runs/vt_preflight_20261125/c2_full/configuration.json"
SOURCE_SHA = "5f2557c2ddd8a134f272ae06f52bc32b9751dfbc4510ebf708950e9cd9814f0e"
CODE_SHA = "047be71dbf05a19c90a950de235f6d90af268c31a79c301057d85ba43e889338"
EXTRA_SOURCES = [
    "bgunshui/casmi26-scorer-v2-model/1",
    "ishankarnick/casmi-scorer-x1full/1",
    "ishankarnick/casmi26-vt0/1",
    "ishankarnick/casmi26-vtlp/2",
]
ARMS = {"vt_original": ("CASMI26 VT 509 public reproduction 1125", 1),
        "vt_top2": ("CASMI26 VT 509 protect top two 1125", 3)}
SMOKE_AUDIT = "vt_pair_audit.json"
MARKER = "    _vt_overlay(_vt_rerun)\n"
OBSERVED = MARKER + "    _vt_pair_overlay_returned = True\n"

AUDIT = r'''
import hashlib as _vt_hashlib
import json as _vt_json
from pathlib import Path as _VTPath
import pandas as _vt_pd
import rdkit as _vt_rdkit

_vt_contract = __CONTRACT__
_vt_work = _VTPath(ROOT)
_vt_final = _vt_pd.read_csv(_vt_work / "submission.csv", dtype=str, keep_default_na=False)
_vt_before = _vt_pd.read_csv(_vt_work / "submission_before_vt.csv", dtype=str, keep_default_na=False)
_vt_records = _vt_json.loads((_vt_work / "vt_lists.json").read_text())
_vt_heads = lambda frame: frame.smiles.str.split(";").str[:2]
_vt_neural = sum(bool(row.get("sn")) for row in _vt_records.values())
_vt_rule = dict(_vt_contract["rule"])

def _vt_pair_bind(pattern, expected):
    path = _VTPath(_vt_find(pattern))
    if path.stat().st_size != expected["bytes"]:
        return False
    # The cloud code version uses the same pinned read-only inputs in the hidden run.
    # Rehash all files in the visible run, and the smaller assets in both.
    if not _vt_rerun or expected["bytes"] < 32_000_000:
        with path.open("rb") as f:
            return _vt_hashlib.file_digest(f, "sha256").hexdigest() == expected["sha256"]
    return True

_vt_checks = {
    "official_csv": list(_vt_final) == list(_vt_before) == ["molecule_id", "smiles"]
        and _vt_final.molecule_id.tolist() == _vt_before.molecule_id.tolist() == SAMPLE_IDS
        and len(SAMPLE_IDS) == len(set(SAMPLE_IDS))
        and all(1 <= len(s.split(";")) <= 25 and all(s.split(";")) for s in _vt_final.smiles),
    "official_rdkit": _vt_rdkit.__version__ == "2026.03.3",
    "actual_vt_execution": globals().get("_vt_pair_overlay_returned") is True
        and bool(_vt_records) and 0 < _vt_neural <= len(_vt_records)
        and set(_vt_records) <= set(SAMPLE_IDS),
    "bound_vt_config": VT_RULE == _vt_rule and VT_CFG == _vt_contract["config"],
    "bound_input_files": all(_vt_pair_bind(pattern, expected)
                            for pattern, expected in _vt_contract["assets"].items()),
    "expected_run_scope": bool(PIPELINE_DONE) if _vt_rerun
        else (not PIPELINE_DONE and len(_vt_records) == VT_SMOKE_N),
    "requested_top2": _vt_rule["pmin"] == 1 or _vt_heads(_vt_final).equals(_vt_heads(_vt_before)),
}
_vt_receipt = dict(
    status="passed" if all(_vt_checks.values()) else "failed", checks=_vt_checks,
    branch=_vt_contract["branch"], version=1, upstream_source_sha256=_vt_contract["source_sha256"],
    mode="hidden_rerun" if _vt_rerun else "visible_vt_smoke",
    query_rows=len(_vt_final), vt_returned=len(_vt_records), vt_neural_scored=_vt_neural,
    changed_lists=int((_vt_before.smiles != _vt_final.smiles).sum()),
    final_sha256=_vt_hashlib.sha256((_vt_work / "submission.csv").read_bytes()).hexdigest())
(_vt_work / "vt_pair_audit.json").write_text(_vt_json.dumps(_vt_receipt, indent=2) + "\n", encoding="utf-8")
if _vt_receipt["status"] != "passed":
    raise RuntimeError("VT cloud verification failed: " + repr(_vt_checks))
'''


def asset_pins():
    files = {name.replace("\\", "/"): pin for name, pin in read(VT_FILES)["input_sha256"].items()}
    groups = [
        ("/vt0/", ""),
        ("/vtlp/vt_lp_e1.npy", ""),
        ("/x1full/", "casmi-scorer-x1full/**/"),
        ("/casmi26-scorer-v2-model/", "casmi26-scorer-v2-model/**/"),
        ("/casmi26-v3-models/fpnet_", "casmi26-v3-models/**/"),
        ("/fold-safe-fpnet/", ""),
        ("/casmi26-fold-safe-fpnet/", ""),
        ("/casmi26-v2-pool/", "casmi26-v2-pool/**/"),
    ]
    assets = {}
    for marker, prefix in groups:
        for name, pin in files.items():
            if marker not in name:
                continue
            pattern = prefix + Path(name).name
            assets[pattern] = {"sha256": pin, "bytes": (ROOT / name).stat().st_size}
    expected = {"vt_mass.npy", "vt_off.npy", "vt_smiles.npy", "vt_lp_e1.npy", "fpnet_fold0.pt",
                "casmi-scorer-x1full/**/final_model.pt", "casmi26-scorer-v2-model/**/final_model.pt"}
    if not expected <= set(assets):
        raise ValueError("Incomplete C2 asset bindings")
    return assets


def build():
    if OUT.exists():
        raise FileExistsError("Preserve frozen batch; use its manifest")
    path = SOURCE_DIR / SOURCE_NAME
    if sha(path) != SOURCE_SHA:
        raise ValueError("Public source bytes changed")
    source = read(path)
    original_cells = source["cells"]
    original_code = [text(c) for c in original_cells if c["cell_type"] == "code"]
    original_vt = text(original_cells[49])
    assignment = {node.targets[0].id: node.value for node in ast.parse(original_vt).body
                  if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}
    rule, config = [ast.literal_eval(assignment[key]) for key in ("VT_RULE", "VT_CFG")]
    if rule["pmin"] != 1 or original_vt.count(MARKER) != 1 or original_vt.count("'pmin': 1") != 1:
        raise ValueError("Unexpected VT rule or execution path")
    if "str.contains('NIST', case=False)" not in text(original_cells[29]):
        raise ValueError("Public AB no longer has its provenance exclusion")
    metadata = read(SOURCE_DIR / "kernel-metadata.json")
    parent = read(PARENT / "kernel-metadata.json")
    deps = parent["dataset_sources"][:-2] + EXTRA_SOURCES + parent["dataset_sources"][-2:]
    if [ref.rsplit("/", 1)[0] for ref in deps] != metadata["dataset_sources"]:
        raise ValueError("Public dataset list differs")
    if [ref.rsplit("/", 1)[0] for ref in parent["kernel_sources"]] != metadata["kernel_sources"]:
        raise ValueError("Public notebook output attachments differ")
    assets = asset_pins()
    branches = []
    normalized_code = []
    for name, (title, minimum_position) in ARMS.items():
        target = "stormseye/" + title.lower().replace(" ", "-")
        contract = dict(branch=name, rule=dict(rule, pmin=minimum_position), config=config,
                        assets=assets, source_sha256=SOURCE_SHA)
        book = dict(source, cells=[dict(cell) for cell in original_cells])
        for cell in book["cells"]:
            if cell["cell_type"] == "code":
                cell.update(outputs=[], execution_count=None, metadata={})
        vt = original_vt.replace(MARKER, OBSERVED).replace("'pmin': 1", f"'pmin': {minimum_position}")
        book["cells"][49]["source"] = vt
        observer = AUDIT.replace("__CONTRACT__", repr(contract))
        book["cells"].append(dict(cell_type="code", source=observer, execution_count=None,
                                  outputs=[], metadata={}))
        for cell in book["cells"]:
            if cell["cell_type"] == "code":
                compile(text(cell), str(path), "exec")
        public_rec = [text(c) for c in book["cells"][:-1] if c["cell_type"] == "code"]
        public_rec[-1] = vt.replace(OBSERVED, MARKER).replace(f"'pmin': {minimum_position}", "'pmin': 1")
        if original_code != public_rec:
            raise ValueError("Non-VT executable source changed")
        normalized_code.append([text(c) for c in book["cells"][:-1] if c["cell_type"] == "code"])
        payload = json.dumps(book, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(payload) > 1_048_576:
            raise ValueError("Notebook payload exceeds one MiB")
        stage = OUT / name
        stage.mkdir(parents=True, exist_ok=False)
        (stage / "notebook.ipynb").write_bytes(payload)
        kernel = dict(parent, id=target, title=title, dataset_sources=deps,
                      docker_image=metadata["docker_image"], machine_shape=metadata["machine_shape"])
        save(stage / "kernel-metadata.json", kernel)
        save(stage / "recipe.json", dict(contract, claimed_author_public=0.509, author_submission=58766113,
             source_code_digest=CODE_SHA, source_version=3, equivalent_scored_code_version=1,
             builder_sha256=sha(Path(__file__)), dataset_sources=deps, kernel_sources=parent["kernel_sources"],
             image=metadata["docker_image"], comparison_team_ref=58783014,
             run_scope="Public fast visible path plus actual 12-query VT inference. Full hidden rerun.",
             branch_difference="Original VT pmin 1 versus protected pmin 3. Shared observation only."))
        review = dict(status="passed", target=target, version=1, notebook_sha256=sha(stage / "notebook.ipynb"),
                      checks=dict(public_source_pin=True, code_compiles=True, exact_upstream_restored=True,
                                  native_nist_exclusion=True, bound_mount_list=True))
        save(stage / "static_review.json", review)
        fields = dict(branch=name, version=1, upstream_source_sha256=SOURCE_SHA, mode="visible_vt_smoke")
        checks = ["official_csv", "official_rdkit", "actual_vt_execution", "bound_vt_config",
                  "bound_input_files", "expected_run_scope", "requested_top2"]
        branches.append(dict(name=name, target=target, version=1, description=title,
             stage_dir=stage.relative_to(ROOT).as_posix(), notebook_sha256=review["notebook_sha256"],
             metadata_sha256=sha(stage / "kernel-metadata.json"), validation_mode="smoke",
             static_review_path=(stage / "static_review.json").relative_to(ROOT).as_posix(),
             required_runtime_audits=[dict(name=SMOKE_AUDIT, expected_fields=fields, required_true_checks=checks)]))
    left, right = normalized_code
    if left[:-1] != right[:-1] or left[-1].replace("'pmin': 1", "'pmin': 3") != right[-1]:
        raise ValueError("Pair changed more than pmin")
    manifest = dict(schema_version=1, competition=batch.COMPETITION, batch_id=ROUND,
                    state_root=REPORT.relative_to(ROOT).as_posix(), max_submissions=2,
                    baseline_public_score=.505, branches=branches)
    save(OUT / "manifest.json", manifest)
    for branch in batch.load_manifest(OUT / "manifest.json")["branches"]:
        batch.local_preflight(manifest, branch)
    batch.save(REPORT / "local_preflight.json",
               dict(status="passed", manifest_sha256=sha(OUT / "manifest.json"),
                    branch_count=2, source_sha256=SOURCE_SHA))


if __name__ == "__main__":
    build()
