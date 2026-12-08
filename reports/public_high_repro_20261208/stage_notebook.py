"""Stage an exact public hidden recipe with an audited, visible-only fast path."""

import argparse
import ast
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import kaggle_batch as batch
from build_as355_pair_20261203 import AUDIT, CHECKS, VISIBLE_ONLY, VISIBLE_TEST_SIGNATURE, hidden_code, source_text

OBSERVER = "casmi_public_rerun_audit.json"


def stage(source, pins, batch_id, name, title, settings_cell, session_cell, shown_score):
    scope = ROOT / "submission" / batch_id
    destination = scope / name
    state = ROOT / "reports" / batch_id
    manifest_path = scope / "manifest.json"
    if manifest_path.exists() or destination.exists():
        raise FileExistsError("The previous frozen branch must be preserved")
    origin = batch.read(source.with_name("metadata.json"))
    source_sha = batch.sha(source)
    if (source_sha != origin["source_sha256"]
            or origin["enable_internet"] is not False
            or origin["enable_gpu"] is not True
            or origin["machine_shape"] != "NvidiaTeslaT4"
            or origin["model_data_sources"]):
        raise ValueError("Unexpected upstream binding")
    book = batch.read(source)
    recap = batch.read(pins)
    if recap["upstream_sha256"] != source_sha or not recap["exact_set"]:
        raise ValueError("Dataset versions must be bound to this source")
    expected = origin["mount_ids"]
    if not expected or book["metadata"]["kaggle"]["dataSources"] != expected:
        raise ValueError("Missing author's numeric version pins")
    mounted_ids = {r["source_id"] for r in recap["datasets"]}
    kernel_ids = {v for r in recap["kernels"] for v in r["kernel_version_ids"]}
    if mounted_ids != {v["sourceId"] for v in expected if v["sourceType"] == "datasetVersion"}:
        raise ValueError("Different dataset IDs")
    if kernel_ids != {v["sourceId"] for v in expected if v["sourceType"] == "kernelVersion"}:
        raise ValueError("Different kernel IDs")
    if {v["sourceId"] for v in expected if v["sourceType"] == "competition"} != {143318}:
        raise ValueError("Different competition input")
    pin_map = {r["pin"].rsplit("/", 1)[0]: r["pin"] for r in recap["datasets"]}
    kernel_map = {r["pin"].rsplit("/", 1)[0]: r["pin"] for r in recap["kernels"]}
    datasets = [pin_map[r] for r in origin["dataset_data_sources"]]
    kernels = [kernel_map[r] for r in origin["kernel_data_sources"]]

    target = "stormseye/" + title.lower().replace(" ", "-")
    recipe = dict(branch=name, policy="original_public_pipeline", upstream=origin["ref"],
                  upstream_version=origin["current_version_number"], upstream_source_sha256=source_sha,
                  upstream_reported_public=shown_score, source_ids=expected, dataset_sources=datasets,
                  kernel_sources=kernels, visible_signature=VISIBLE_TEST_SIGNATURE,
                  mounts_pin_recap=pins.relative_to(ROOT).as_posix(),
                  builder_sha256=batch.sha(Path(__file__)), baseline_ref=59325918, baseline_public=0.521,
                  adaptation="Run the official sample copy on visible commit. Keep all author code in scoring rerun.")
    original_codes = {i: source_text(cell) for i, cell in enumerate(book["cells"]) if cell["cell_type"] == "code"}
    if list(original_codes)[:2] != [settings_cell, session_cell]:
        raise ValueError("Unexpected notebook initialization layout")
    if "COMMIT_MODE = 'smoke'" not in original_codes[settings_cell]:
        raise ValueError("Unexpected author's commit branch")
    for i, raw in original_codes.items():
        cell = book["cells"][i]
        cell.update(outputs=[], execution_count=None, metadata={})
        if i == session_cell:
            cell["source"] = raw + VISIBLE_ONLY
        elif i > session_cell:
            cell["source"] = hidden_code(raw, f"{origin['ref']}/cell{i}")
            guard = ast.parse(cell["source"]).body[0]
            if guard.test.id != "RUN_PIPELINE" or guard.body[0].value.args[0].args[0].value != raw:
                raise ValueError(f"Hidden source differs for cell {i}")
        compile(source_text(cell), f"{origin['ref']}/cell{i}", "exec")
    audit = AUDIT.replace("__RECIPE__", repr(recipe)).replace("casmi_as355_pair_audit.json", OBSERVER)
    compile(audit, "observer", "exec")
    book["cells"].append(dict(id="public-repro-audit", cell_type="code", source=audit,
                              execution_count=None, outputs=[], metadata={}))
    book["metadata"].pop("papermill", None)
    metadata = dict(id=target, title=title, code_file="notebook.ipynb", language="python", kernel_type="notebook",
                    is_private=True, enable_gpu=True, enable_internet=False, machine_shape=origin["machine_shape"],
                    docker_image=origin["docker_image"], docker_image_pinning_type="original",
                    competition_sources=[batch.COMPETITION], dataset_sources=datasets, kernel_sources=kernels)
    destination.mkdir(parents=True, exist_ok=False)
    batch.save(destination / "notebook.ipynb", book)
    batch.save(destination / "kernel-metadata.json", metadata)
    batch.save(destination / "recipe.json", recipe)
    notebook_sha = batch.sha(destination / "notebook.ipynb")
    review = destination / "static_review.json"
    batch.save(review, dict(status="passed", target=target, version=1, notebook_sha256=notebook_sha,
                            checks=dict(upstream_sha=True, original_scoring_cells=True, numeric_mount_ids=True,
                                        no_existing_branch_touched=True, original_image=True)))
    branch = dict(name=name, target=target, description=title, version=1, validation_mode="fast_static",
                  stage_dir=destination.relative_to(ROOT).as_posix(), notebook_sha256=notebook_sha,
                  metadata_sha256=batch.sha(destination / "kernel-metadata.json"),
                  static_review_path=review.relative_to(ROOT).as_posix(),
                  required_runtime_audits=[dict(name=OBSERVER, required_true_checks=list(CHECKS),
                      expected_fields=dict(scope="visible_fast_static", branch=name, version=1,
                                           upstream_source_sha256=source_sha))])
    manifest = dict(schema_version=1, competition=batch.COMPETITION, batch_id=batch_id,
                    state_root=state.relative_to(ROOT).as_posix(), max_submissions=1,
                    baseline_public_score=0.521, branches=[branch])
    batch.local_preflight(manifest, branch)
    batch.claim(manifest_path, manifest)
    print(manifest_path.relative_to(ROOT), notebook_sha, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("pins", type=Path)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--settings-cell", required=True, type=int)
    parser.add_argument("--session-cell", required=True, type=int)
    parser.add_argument("--shown-score", required=True, type=float)
    args = parser.parse_args()
    stage(batch.inside(args.source), batch.inside(args.pins), args.batch, args.name, args.title,
          args.settings_cell, args.session_cell, args.shown_score)
