"""Audit exact C2 train identities, spectrum membership and historical denominators."""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd


OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
sys.path.insert(0, str(ROOT))
from validation.metric import assert_official_rdkit, identity

HISTORICAL = ROOT / "reports/topology_isomer_audit_20261125"
PANEL = ROOT / "runs/network_followup_20261118/panel"
MODEL_DIR = ROOT / "assets/kaggle/sanpier/casmi-spectrum-model-v1/v1/casmi_spectrum_model_v1"
V80 = ROOT / "assets/kaggle/popwenman/casmi26-scorer-train-v80/v1/casmi_spectrum_model_ours_v80"
ASSEMBLY = ROOT / "assets/kaggle/dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/v9"
EVID = ROOT / "runs/npx_fr_20261123/taey_head/working/frozen_candidate_evidence.parquet"
EXPORT = ROOT / "runs/network_followup_20261117/panel_189_class2_r2/kaggle/working/p2s_code/export_evidence.py"


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    assert_official_rdkit()
    manifest = load(PANEL / "manifest.json")
    truth = pd.read_csv(PANEL / "truth.csv", dtype=str).set_index("molecule_id")
    queries = pd.read_parquet(PANEL / "queries.parquet",
                              columns=["molecule_id", "spectrum_id", "source_row", "spectrum_sha256"])
    duplicates = pd.read_parquet(PANEL / "query_duplicate_exclusion_rows.parquet")
    if (len(truth) != 189 or set(truth.index) != set(queries.molecule_id)
            or set(truth.index) != set(manifest["active_ids"])
            or manifest["final_locked_evaluated"]):
        raise ValueError("Unexpected nonlocked C2 cohort")
    official_train = Path(manifest["train"]["path"])
    train_pin = sha(official_train)
    if train_pin != manifest["train"]["sha256"]:
        raise ValueError("Changed source train snapshot")
    train = pd.read_parquet(official_train, columns=["normalized_smiles", "inchikey14", "ingest_lib"])
    rows = train.iloc[queries.source_row.to_numpy()].reset_index(drop=True)
    orig = truth.loc[queries.molecule_id].reset_index(drop=True)
    exact_smiles = rows.normalized_smiles.eq(orig.smiles)
    aliases = {smiles: identity(smiles) for smiles in rows.loc[~exact_smiles, "normalized_smiles"].unique()}
    resolved_identity = exact_smiles | rows.normalized_smiles.map(aliases).eq(orig.official_identity)
    exact_rows = set(zip(duplicates.source_row, duplicates.spectrum_sha256))
    exact = resolved_identity & rows.ingest_lib.eq(orig.query_source)
    if not exact.all() or not all(row in exact_rows for row in zip(queries.source_row, queries.spectrum_sha256)):
        raise ValueError("Unexpected train evidence")
    if not all(identity(smiles) == official for smiles, official in zip(truth.smiles, truth.official_identity)):
        raise ValueError("Official validation identities disagree")

    split_path = MODEL_DIR / "spectrum_split_manifest.parquet"
    split = pd.read_parquet(split_path)
    if set(split.source) != {0} or split.groupby("key").split.nunique().max() != 1:
        raise ValueError("Unexpected Saner source or split")
    by_key = split.drop_duplicates("key").set_index("key").split.to_dict()
    source_keys = (pd.DataFrame({"molecule_id": queries.molecule_id, "raw_key": rows.inchikey14})
                   .groupby("molecule_id").raw_key.agg(lambda group: sorted(set(group))))
    final = []
    for mid, item in truth.iterrows():
        raw_keys = source_keys[mid]
        official = item.official_identity
        canonical_split = by_key.get(official, "unmatched")
        final.append({
            "molecule_id": mid, "source": item.query_source, "official_identity": official,
            "spectra": int(queries.molecule_id.eq(mid).sum()),
            "official_train_identity_exact": True, "official_train_exact_spectra": True,
            "saner_canonical_original_split": canonical_split,
            "saner_raw_original_splits": "|".join(sorted({by_key.get(k, "unmatched") for k in raw_keys})),
            "full_stack_independent": False,
        })
    with (OUT / "training_exposure.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(final[0]))
        writer.writeheader()
        writer.writerows(final)
    data_audit = load(MODEL_DIR / "data_audit.json")
    checkpoint_paths = {
        "saner_full_refit": MODEL_DIR / "final_model.pt",
        "v80_full_refit": V80 / "final_model.pt",
        "historical_full1": ASSEMBLY / "casmi26-fpnet-full1/fpnet_full1.pt",
        "inner_fpnet_fallback": ASSEMBLY / "casmi26-v4b-models/fpnet_0.pt",
        "inner_v4b_ranker": ASSEMBLY / "casmi26-v4b-models/ranker_v4b.pkl",
    }
    historical = {p: load(HISTORICAL / p) for p in (
        "rank2_score_matrix_metrics.json", "ice_glacier_discrimination_metrics.json",
        "pairwise_feasibility_metrics.json")}
    duplicate_audit = load(PANEL / "spectrum_duplicate_audit.json")
    if duplicate_audit["exact_duplicate_rows"] != len(queries):
        raise ValueError("Original exact peak-array audit coverage changed")
    fingerprint_paths = [PANEL / n for n in ("manifest.json", "truth.csv", "queries.parquet",
                         "query_duplicate_exclusion_rows.parquet", "spectrum_duplicate_audit.json")]
    fingerprint_paths.extend([EVID, EXPORT, split_path, MODEL_DIR / "data_audit.json",
                             MODEL_DIR / "training_result.json", V80 / "training_result.json"])
    dump(OUT / "independence_audit.json", {
        "status": "audited",
        "scope": "189 historical C2 queries, 0.498-derived artifacts for denominator audit only",
        "independent_c2_queries": 0,
        "queries": len(truth),
        "spectra": len(queries),
        "exact_train_spectra": int(exact.sum()),
        "exact_train_identities": len(truth),
        "exact_train_smiles_spectra": int(exact_smiles.sum()),
        "official_identity_alias_spectra": int((~exact_smiles & resolved_identity).sum()),
        "exact_spectrum_definition": duplicate_audit["definition"],
        "additional_near_duplicate_scan_c2": "not needed for exclusion: all are exact train spectra",
        "official_train_spectrum_id_column": False,
        "c2_spectrum_id": "synthetic train_row_... identifiers; exact content and source-row match instead",
        "saner_manifest_source_sha256": data_audit["sources"][0]["sha256"],
        "saner_manifest_nonempty_original_spectrum_id": int(split.original_spectrum_id.fillna("").ne("").sum()),
        "saner_canonical_original_splits": dict(Counter(row["saner_canonical_original_split"] for row in final)),
        "saner_raw_original_splits": dict(Counter(row["saner_raw_original_splits"] for row in final)),
        "fit_declarations": {
            "saner": load(MODEL_DIR / "training_result.json")["final_model_training"],
            "v80": load(V80 / "training_result.json")["final_model_training"],
            "fpnet_full1": "author declares full official train and all training folds",
            "fpnet_fallback": "Pinned V7 mount list does not supply the separate full1 dataset. Embedded Engine-1 falls back to fpnet_0.pt; its sample membership is unavailable.",
            "v4b": "exact per-identity fit/validation membership unavailable in pinned manifest",
        },
        "signal_origin": "inner BASE rank after Engine-1 LightGBM/V1FE/FPNet, pool popularity and applicable physical reranks; distinct from outer Neural KIT neural_score.",
        "official_train_sha256": train_pin,
        "model_fingerprints": {name: {"file": path.relative_to(ROOT).as_posix(), "sha256": sha(path)}
                               for name, path in checkpoint_paths.items()},
        "files": {p.relative_to(ROOT).as_posix(): sha(p) for p in fingerprint_paths},
        "historical_denominators": historical,
        "train_and_snapshot_overlaps_only": True,
        "locked_validation_data_opened": False,
    })
    print(f"Audited {len(truth)} exact train identities and {len(queries)} exact-source spectra")


if __name__ == "__main__":
    main()
