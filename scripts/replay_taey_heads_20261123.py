"""Replay the .498 parent ranking head on the verified historical C2 exports."""

import ast
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import sys
import time
import traceback

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from champion_reference_masks_20261115 import target_identity_match
from build_aprior_repro_20261122 import COMPETITION

NOTEBOOK = REPO / "submission/aprior_repro_20261122/taey0495_aprior/notebook.ipynb"
PIN = "d2f882201f5213e64ac8f56228c74bfd12cafdb091d591a9b7e774ca800fb62a"
PREVIOUS = REPO / "runs/network_followup_20261117/panel_189_class2_r2"
PANEL = REPO / "runs/network_followup_20261118/panel"
ASSETS = REPO / "assets/kaggle"
OUT = REPO / "runs/npx_fr_20261123/taey_head"
REPORT = REPO / "reports/npx_fr_20261123"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def identity_exclusion(path):
    cfg = json.loads((PREVIOUS / "configuration.json").read_text(encoding="utf-8"))
    cfg.update(work_root=str(path.parent), exclusion_keys_file=str(PANEL / "class2_exclusion_keys.json"),
               truth_control_file=str(PANEL / "truth.csv"))
    save(path, cfg)
    return cfg


def copy_reference_train(source, target):
    """Preserve source order while applying the historical C2 physical-row deny list."""
    excluded = pq.read_table(PANEL / "class2_exclusion_rows.parquet",
                             columns=["source_row"]).column(0).to_numpy()
    excluded = np.sort(np.unique(excluded))
    columns = ["adduct", "inchikey14", "normalized_smiles", "precursor_mz",
               "ms2_mzs", "ms2_normalized_intensities"]
    adducts = pa.array(["[M+H]+", "[M-H]-"])
    tmp = target.with_suffix(".tmp")
    position = kept = masked = 0
    with pq.ParquetWriter(tmp, pa.schema([pq.ParquetFile(source).schema_arrow.field(c)
                                         for c in columns])) as writer:
        for batch in pq.ParquetFile(source).iter_batches(columns=columns, batch_size=32768):
            end = position + len(batch)
            start_idx, end_idx = np.searchsorted(excluded, [position, end])
            denied = excluded[start_idx:end_idx] - position
            keep = pc.is_in(batch.column(0), value_set=adducts).to_numpy(zero_copy_only=False).copy()
            masked += int(keep[denied].sum())
            keep[denied] = False
            selected = batch.filter(pa.array(keep))
            kept += len(selected)
            writer.write_batch(selected)
            position = end
    if position != 2539608 or not kept or not masked:
        raise ValueError("Unexpected reference train geometry")
    os.replace(tmp, target)
    return dict(input_rows=position, kept_supported_rows=kept, masked_supported_rows=masked,
                source_sha256=digest(source), masked_sha256=digest(target),
                exclusion_rows_sha256=digest(PANEL / "class2_exclusion_rows.parquet"))


def execute(scipy_parent=None):
    from rdkit import __version__ as rdkit_version
    if scipy_parent is not None:
        sys.path.append(str(scipy_parent))
    try:
        import scipy.sparse
    finally:
        if scipy_parent is not None:
            sys.path.remove(str(scipy_parent))

    if digest(NOTEBOOK) != PIN or rdkit_version != "2026.03.3":
        raise ValueError("Frozen notebook or RDKit mismatch")
    work, inputs = OUT / "working", OUT / "input"
    comp = inputs / "enveda-CASMI26-molecule-id-mass-spectra"
    (work / "variants").mkdir(parents=True, exist_ok=True)
    comp.mkdir(parents=True, exist_ok=True)
    config = OUT / "c2_mask.json"
    cfg = identity_exclusion(config)
    original = PREVIOUS / "kaggle/working"
    physical = original / "champion_stage_observer/outer/cell_019_after"
    diagnostics = json.loads((physical / "spectral_parallax_report.json").read_text(encoding="utf-8"))
    if (digest(physical / "submission.csv") != diagnostics["submission_sha256"] or
            digest(original / "variants/submission_V2.csv") != diagnostics["control_sha256"]):
        raise ValueError("Cached physical inputs differ from original receipts")
    paths = {"submission.csv": physical / "submission.csv"}
    paths.update({name: original / name for name in (
        "submission_baseline0465.csv", "frozen_candidate_evidence.parquet",
        "effective_query_spectra.parquet", "neural_candidate_features.parquet",
        "outsider_neural_features.parquet", "variants/submission_V2.csv",
        "variants/submission_CUSTOM.csv")})
    for name, source in paths.items():
        copyfile(source, work / name)
    bindings = {}
    for candidate, names in (
        ("dmitriigluzdov/casmi26-pubchem-popularity-prior/v13", ("pool_popularity.csv",)),
        ("taeyangg4/casmi26-extlib-gnps-full/v1", ("ext_meta.parquet", "ext_mz.npy", "ext_in.npy")),
        ("samartalwar/casmi-2026-spectral-library-massbankharmonized/v1", ("spectra.parquet",)),
    ):
        bound = inputs / Path(candidate).parent.name
        bound.mkdir(exist_ok=True)
        for name in names:
            source, dest = ASSETS / candidate / name, bound / name
            if not dest.exists():
                os.link(source, dest)
            if not os.path.samefile(source, dest):
                raise ValueError(f"Unexpected input binding {dest}")
            bindings[candidate + "/" + name] = digest(source)
    test = PREVIOUS / "kaggle/input" / comp.name / "test.parquet"
    if digest(test) != cfg["query_test_sha256"]:
        raise ValueError("Unexpected C2 query spectra")
    if not (comp / "test.parquet").exists():
        os.link(test, comp / "test.parquet")
    scope = dict(ROOT=work, INPUT=inputs, COMP=comp, SAMPLE_IDS=cfg["active_ids"],
                 np=np, pd=pd, re=re, Path=Path, NB_T0=time.time(), IS_RERUN=True,
                 PARALLAX_DIAGNOSTICS=diagnostics)
    book = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    stages, sources = {}, {}

    def cell(index):
        source = "".join(book["cells"][index]["source"])
        sources[str(index)] = hashlib.sha256(source.encode()).hexdigest()
        return source

    def run(index):
        print(f"Starting frozen .498 outer cell {index}", flush=True)
        exec(compile(cell(index), f"frozen .498 cell {index}", "exec"), scope)
        if index in (22, 24, 26):
            stages[str(index)] = digest(work / "submission.csv")
            copyfile(work / "submission.csv", work / f"after_{index:02}.csv")

    for index in (6, 14):
        run(index)
    scope["PIPELINE_DONE"] = True
    for index in (21, 22, 24):
        run(index)
    if (scope["MASS_REPORT"]["status"], scope["MERGE_REPORT"]["status"],
            scope["MASS_LEAD_REPORT"]["status"]) != ("on", "applied", "ran"):
        raise ValueError("Required MASS/PXM stage did not apply")
    training_binding = OUT / "network_training_binding.json"
    if training_binding.exists():
        train = json.loads(training_binding.read_text())
        if (digest(comp / "train.parquet") != train["masked_sha256"] or
                digest(PANEL / "class2_exclusion_rows.parquet") != train["exclusion_rows_sha256"]):
            raise ValueError("C2 network reference cache differs from receipt")
    else:
        train = copy_reference_train(REPO / COMPETITION / "train.parquet", comp / "train.parquet")
        save(training_binding, train)
    run(26)
    if scope["_nnet_audit"]["status"] not in {"applied", "unchanged"}:
        raise ValueError(f"Network fell back: {scope['_nnet_audit']}")

    # The original AB scoring function is unchanged. Apply the C2 reference
    # mask at each input iterator without affecting GNPS array alignment.
    original_ab = cell(27)
    ab = next(node for node in ast.parse(original_ab).body if isinstance(node, ast.FunctionDef))
    ab = "\n".join(original_ab.splitlines()[ab.lineno - 1:ab.end_lineno])
    mask_calls = {
        "key = str(row.get('inchikey14', ''))":
            "key = str(row.get('inchikey14', ''))\n                    if _exclude_ab(smi, 'GNPS'):\n                        continue",
        "smi = str(row.smiles)":
            "smi = str(row.smiles)\n                    if _exclude_ab(smi, 'MassBank'):\n                        continue",
    }
    excluded = {"GNPS": 0, "MassBank": 0}

    def exclude_ab(smiles, source):
        deny = target_identity_match(smiles, str(config))
        excluded[source] += int(deny)
        return deny

    for old, new in mask_calls.items():
        if ab.count(old) != 1:
            raise ValueError("Unexpected AB reference loop")
        ab = ab.replace(old, new)
    scope["_exclude_ab"] = exclude_ab
    (OUT / "cell27_c2.py").write_text(ab + "\n", encoding="utf-8")
    exec(compile(ab, "frozen .498 AB plus C2 references", "exec"), scope)
    scope["_apex_extlib_overlay"](work.as_posix(), inputs.as_posix())
    for name in ("apex_extlib_audit.json", "taey_gnps_filter.json"):
        if not (work / name).is_file():
            raise ValueError(f"AB failed to emit {name}")
    pre_fr = REPORT / "taey_head/pre_fr.csv"
    pre_fr.parent.mkdir(parents=True, exist_ok=True)
    copyfile(work / "submission.csv", pre_fr)
    stages["27"] = digest(pre_fr)
    save(REPORT / "taey_head/receipt.json", dict(
        status="passed", scope="cached-inner C2 .498 parent head through AB",
        notebook_sha256=PIN, cell_sha256=sources, stage_csv_sha256=stages,
        code_sha256=digest(Path(__file__)), query_spectra_sha256=digest(test),
        rdkit_version=rdkit_version, scipy_version=scipy.__version__,
        historical_input_sha256={name: digest(source) for name, source in paths.items()},
        pinned_input_assets_sha256=bindings, network_train=train,
        ab_masked_reference_counts=excluded, masked_ab_source_sha256=digest(OUT / "cell27_c2.py"),
        mass=scope["MASS_REPORT"], pxm=scope["MERGE_REPORT"],
        mass_lead=scope["MASS_LEAD_REPORT"], network=scope["_nnet_audit"],
        gnps_filter=json.loads((work / "taey_gnps_filter.json").read_text()),
        ab=json.loads((work / "apex_extlib_audit.json").read_text())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scipy-parent", type=Path)
    args = parser.parse_args()
    try:
        execute(args.scipy_parent)
    except Exception:
        save(REPORT / "taey_head/failure.json", dict(status="failed", error=traceback.format_exc(),
                                                   code_sha256=digest(Path(__file__))))
        raise
