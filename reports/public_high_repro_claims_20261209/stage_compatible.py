"""Freeze a public notebook under explicitly selected compatibility mounts."""

import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "public_high_repro_20261208"))
from stage_notebook import batch, stage


def build(source_dir, pins_file, batch_id, branch, title, settings, session, title_score):
    source_dir = batch.inside(source_dir)
    source = source_dir / "source.ipynb"
    metadata = batch.read(source_dir / "metadata.json")
    original_sha = batch.sha(source)
    if metadata["source_sha256"] != original_sha:
        raise ValueError("Archived source fingerprint changed")
    selected = batch.read(batch.inside(pins_file))
    if selected["upstream_sha256"] != original_sha:
        raise ValueError("Mount plan must bind the exact downloaded source")
    data_refs = {row["pin"].rsplit("/", 1)[0] for row in selected["datasets"]}
    kernel_refs = {row["pin"].rsplit("/", 1)[0] for row in selected["kernels"]}
    if (data_refs != set(metadata["dataset_data_sources"])
            or kernel_refs != set(metadata["kernel_data_sources"])):
        raise ValueError("The compatibility plan must cover every original mount")
    pin_ids = [("competition", 143318)]
    pin_ids.extend(("datasetVersion", row["source_id"]) for row in selected["datasets"])
    pin_ids.extend(("kernelVersion", id_) for row in selected["kernels"] for id_ in row["kernel_version_ids"])
    if any(type(id_) is not int or id_ < 1 for _, id_ in pin_ids):
        raise ValueError("Invalid installed version ID")
    source_ids = [{"sourceType": type_, "sourceId": id_} for type_, id_ in pin_ids]
    author_ids = {(row["sourceType"], row["sourceId"]) for row in metadata["mount_ids"]}
    if not author_ids <= set(pin_ids):
        raise ValueError("Compatibility plan would replace a known author pin")

    notebook = batch.read(source)
    adapted = source_dir / "compatibility_source"
    adapted.mkdir(exist_ok=False)
    new_source = adapted / "source.ipynb"
    notebook["metadata"].setdefault("kaggle", {})["dataSources"] = source_ids
    batch.claim(new_source, notebook)
    if batch.read(new_source)["cells"] != batch.read(source)["cells"]:
        raise ValueError("Source adaptation altered an author cell")
    adapted_sha = batch.sha(new_source)
    batch.claim(adapted / "metadata.json", dict(metadata, source_sha256=adapted_sha, mount_ids=source_ids))
    normalized = adapted / "mount_pins.json"
    batch.claim(normalized, dict(selected, source=metadata["ref"], upstream_sha256=adapted_sha,
                                 expected_source_ids=source_ids, exact_set=True))
    batch.claim(adapted / "source_binding.json", dict(
        scope="exact_executable_cells_compatible_mounts",
        author_sha256=original_sha,
        compatibility_source_sha256=adapted_sha,
        author_mount_ids=metadata["mount_ids"],
        selected_mount_ids=source_ids,
        additional_ids=[row for row in source_ids if row not in metadata["mount_ids"]],
        cells_identical=True,
        reverse_binding="Replace only notebook.metadata.kaggle.dataSources with the archived original.",
        title_score=title_score, title_score_verified=False,
    ))
    stage(new_source, normalized, batch_id, branch, title, settings, session, title_score)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("pins", type=Path)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--settings", required=True, type=int)
    parser.add_argument("--session", required=True, type=int)
    parser.add_argument("--score", required=True, type=float)
    args = parser.parse_args()
    build(args.source, args.pins, args.batch, args.name, args.title, args.settings, args.session, args.score)
