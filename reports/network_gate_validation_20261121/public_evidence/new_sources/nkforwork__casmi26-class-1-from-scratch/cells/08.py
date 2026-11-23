%%writefile experiments/library/predict.py
"""Rank distinct structures from prepared, unlabeled spectra and export a CASMI submission."""
import argparse
import csv
import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from score import Search, cosine_kernel, keep_best, rank_candidates


class MassFallback:
    def __init__(self, table):
        self.keys = np.asarray(table["identity"].to_pylist(), dtype=str)
        self.smiles = table["normalized_smiles"].to_pylist()
        self.masses = table["mass"].to_numpy()
        self.valid = np.flatnonzero(np.isfinite(self.masses))
        if not len(self.valid):
            raise ValueError("No measured structures with a valid neutral mass in fallback catalog")

    def candidates(self, qmass, precursors, modes):
        finite = np.isfinite(qmass) & (qmass > 0)
        if finite.any():
            mass = float(np.median(qmass[finite]))
            method = "neutral_mass_fallback"
        else:
            guesses = [p - {"positive":1.00727647, "negative":-1.00727647}.get(m, 0.)
                       for p, m in zip(precursors, modes) if np.isfinite(p) and p > 0]
            if guesses:
                mass = float(np.median(guesses))
                method = "precursor_proxy_fallback"
            else:
                mass = float(np.median(self.masses[self.valid]))
                method = "catalog_median_fallback"
        distance = np.abs(self.masses[self.valid] - mass)
        ranked = self.valid[np.lexsort((self.keys[self.valid], distance))]
        seen = set()
        for i in ranked:
            key = self.keys[i]
            if key in seen:
                continue
            seen.add(key)
            yield {"identity":str(key), "normalized_smiles":self.smiles[i], "method":method,
                   "fallback_target_mass":mass, "reference_mass":float(self.masses[i]),
                   "mass_error_da":float(abs(self.masses[i]-mass))}
            if len(seen) == 25:
                return


EVIDENCE = pa.schema([
    ("molecule_id",pa.string()), ("rank",pa.int64()), ("identity",pa.string()),
    ("normalized_smiles",pa.string()), ("method",pa.string()), ("score",pa.float64()),
    ("matched_peaks",pa.int64()), ("query_row_id",pa.int64()), ("reference_row_id",pa.int64()),
    ("ingest_lib",pa.string()), ("query_adduct",pa.string()), ("reference_adduct",pa.string()),
    ("ionization_mode",pa.string()), ("query_mass",pa.float64()), ("reference_mass",pa.float64()),
    ("mass_error_da",pa.float64()), ("fallback_target_mass",pa.float64()),
])


def predict(directory, sample_submission=None):
    directory = Path(directory)
    q = pq.read_table(directory / "queries.parquet")
    r = pq.read_table(directory / "refs.parquet")
    fallback = MassFallback(pq.read_table(directory / "fallback.parquet"))
    grouped = defaultdict(list)
    for i, mol in enumerate(q["molecule_id"].to_pylist()):
        if mol is None:
            raise ValueError("Missing molecule_id")
        grouped[str(mol)].append(i)
    order = list(grouped)
    ordering = "observed_test_order"
    if sample_submission is not None:
        with Path(sample_submission).open(newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != ["molecule_id", "smiles"]:
                raise ValueError(f"Unexpected sample schema: {reader.fieldnames}")
            sample_ids = [row["molecule_id"] for row in reader]
        if set(sample_ids) == set(grouped) and len(sample_ids) == len(grouped):
            order = sample_ids
            ordering = "sample_submission_order"
        else:
            ordering = "observed_test_order_sample_ids_differ"
    precursor = q["precursor_mz"].to_numpy()
    q_adducts = q["adduct"].to_pylist()
    rmeta = {k:r[k].to_pylist() for k in ("normalized_smiles", "mass", "adduct", "ingest_lib")}
    records, trace, submission = [], [], []
    with tempfile.TemporaryDirectory() as scratch:
        search = Search(q, r, cosine_kernel(scratch))
        qlookup = {int(value):i for i, value in enumerate(search.qids)}
        rlookup = {int(value):i for i, value in enumerate(search.rids)}
        for molecule in order:
            queries = grouped[molecule]
            hits, window = {}, set()
            pairs = 0
            for _, key, value in search.pairs(queries):
                pairs += 1
                window.add(key)
                keep_best(hits, key, value)
            emitted = []
            for key in rank_candidates(hits)[:25]:
                score, nq, nr, count = hits[key]
                qi, ri = qlookup[-nq], rlookup[-nr]
                emitted.append({"identity":key, "method":"spectral_cosine", "score":score,
                    "matched_peaks":count, "query_row_id":-nq, "reference_row_id":-nr,
                    "ionization_mode":search.qmode[qi], "query_adduct":q_adducts[qi],
                    "query_mass":search.qmass[qi], "reference_mass":rmeta["mass"][ri],
                    "reference_adduct":rmeta["adduct"][ri], "ingest_lib":rmeta["ingest_lib"][ri],
                    "normalized_smiles":rmeta["normalized_smiles"][ri],
                    "mass_error_da":abs(rmeta["mass"][ri]-search.qmass[qi])})
            masses, modes = search.qmass[queries], search.qmode[queries]
            usable = np.isfinite(masses) & np.isin(modes, ["positive","negative"])
            if emitted:
                reason = "spectral_hit"
            else:
                emitted = list(fallback.candidates(masses, precursor[queries], modes))
                if not usable.any():
                    reason = "no_query_with_known_mass_and_polarity"
                elif not pairs:
                    reason = "empty_same_polarity_mass_window"
                else:
                    reason = "no_positive_peak_match"
            smiles = [h["normalized_smiles"] for h in emitted]
            if not 1 <= len(smiles) <= 25 or any(not s or ";" in s for s in smiles):
                raise ValueError(f"Invalid output SMILES field for {molecule}")
            if len({h["identity"] for h in emitted}) != len(smiles):
                raise ValueError(f"Duplicate candidate identity for {molecule}")
            submission.append((molecule, ";".join(smiles)))
            for rank, hit in enumerate(emitted, 1):
                records.append({"molecule_id":molecule, "rank":rank, **hit})
            trace.append({"molecule_id":molecule, "reason":reason, "queries":len(queries),
                          "unknown_neutral_mass":int((~np.isfinite(masses)).sum()),
                          "unknown_polarity":int((~np.isin(modes,["positive","negative"])).sum()),
                          "window_pairs":pairs, "window_structures":len(window),
                          "positive_structures":len(hits), "submitted":len(emitted)})
    pq.write_table(pa.Table.from_pylist(records, schema=EVIDENCE), directory / "evidence.parquet")
    report = {"ordering":ordering, "molecules":len(order), "query_spectra":len(q), "ref_spectra_in_search":len(r),
              "molecules_by_reason":dict(Counter(row["reason"] for row in trace)), "trace":trace}
    (directory / "coverage.json").write_text(json.dumps(report, indent=2) + "\n")
    with (directory / "submission.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("molecule_id","smiles"))
        writer.writerows(submission)
    return report
