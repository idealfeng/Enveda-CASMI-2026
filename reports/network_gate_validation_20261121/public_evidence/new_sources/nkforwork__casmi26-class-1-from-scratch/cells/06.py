%%writefile experiments/library/inference_inputs.py
"""Prepare Class 1 reference and query spectra from a labeled train and an unlabeled test."""
import argparse
import json
import tempfile
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from adducts import SHIFTS


def peak_columns(alias):
    """Replace invalid array pairs with empty spectra, preserving the parent row."""
    mz = f"{alias}.ms2_mzs"
    intensity = f"{alias}.ms2_normalized_intensities"
    paired = f"{mz} IS NOT NULL AND {intensity} IS NOT NULL AND len({mz}) = len({intensity})"
    return (f"CASE WHEN {paired} THEN {mz} ELSE [] END AS ms2_mzs, "
            f"CASE WHEN {paired} THEN {intensity} ELSE [] END AS ms2_normalized_intensities")


def prepare_inference(train, test, forms, out):
    """Write queries, eligible spectra and a mass fallback catalog for predict.py."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as work, duckdb.connect() as db:
        work = Path(work)
        db.execute("SET threads = 2")
        db.execute("SET preserve_insertion_order = false")
        db.execute("SET memory_limit = '1.3GB'")
        db.execute("SET temp_directory = ?", [str(work / "scratch")])
        db.read_parquet(str(train), file_row_number=True).create_view("train_data")
        db.read_parquet(str(test), file_row_number=True).create_view("test_data")
        db.read_parquet(str(forms)).create_view("forms")
        db.register("shifts", pa.table({"adduct": list(SHIFTS), "shift_da": list(SHIFTS.values())}))
        if db.sql("SELECT count(*) FROM test_data WHERE molecule_id IS NULL OR trim(cast(molecule_id AS varchar))=''").fetchone()[0]:
            raise ValueError("Every test spectrum must have a molecule_id")
        db.execute(f"""
            CREATE TEMP TABLE queries AS
            SELECT -1 - t.file_row_number AS row_id, cast(t.molecule_id AS varchar) AS molecule_id,
                   t.adduct, lower(trim(t.ionization_mode)) AS ionization_mode, t.precursor_mz,
                   CASE WHEN isfinite(t.precursor_mz) AND t.precursor_mz > s.shift_da
                        AND t.precursor_mz > 0 AND lower(trim(t.ionization_mode)) IN ('positive','negative')
                        THEN t.precursor_mz - s.shift_da END AS mass,
                   {peak_columns('t')}
            FROM test_data t LEFT JOIN shifts s USING(adduct)
        """)
        db.execute("CREATE TEMP TABLE train_forms AS SELECT normalized_smiles AS raw_smiles, count(*) AS n FROM train_data GROUP BY 1")
        db.execute("""CREATE TEMP TABLE available AS
            SELECT f.raw_smiles, f.identity, f.mass, t.n FROM train_forms t
            JOIN forms f ON f.raw_smiles=t.raw_smiles""")
        unique, complete, entries = db.sql("""
            SELECT count(DISTINCT raw_smiles), count(*) FILTER(WHERE identity IS NOT NULL AND identity<>''
                    AND mass>0 AND isfinite(mass)), count(*) FROM available""").fetchone()
        if unique != entries or complete != entries:
            raise ValueError("Every mapped training SMILES must have one identity and finite positive mass")
        missing_rows, missing_smiles = db.sql("""
            SELECT coalesce(sum(n),0),count(*) FROM train_forms ANTI JOIN available USING(raw_smiles)
        """).fetchone()
        if missing_rows:
            raise ValueError(f"Unmapped training forms: {int(missing_rows)} rows, {missing_smiles} SMILES")
        db.execute("""CREATE TEMP TABLE representatives AS SELECT identity,
                     min(raw_smiles) AS normalized_smiles FROM available GROUP BY identity""")
        db.execute("""CREATE TEMP TABLE eligible AS SELECT a.*, r.normalized_smiles FROM available a
                   JOIN representatives r USING(identity) SEMI JOIN queries q
                   ON a.mass BETWEEN q.mass - 0.01 AND q.mass + 0.01""")
        # Read only enough train scalar columns to build the catalog, then stream matching spectra.
        spectra = db.execute(f"""SELECT t.file_row_number AS row_id, e.identity, e.normalized_smiles,
                   t.adduct, lower(trim(t.ionization_mode)) AS ionization_mode, t.precursor_mz,
                   e.mass, {peak_columns('t')}, t.ingest_lib, t.num_peaks
                   FROM train_data t JOIN eligible e ON e.raw_smiles=t.normalized_smiles""").fetch_record_batch(2048)
        with pq.ParquetWriter(work / "refs.parquet", spectra.schema, compression="zstd") as writer:
            for batch in spectra:
                writer.write_batch(batch)
        db.sql("SELECT * FROM queries ORDER BY row_id DESC").write_parquet(
            str(work / "queries.parquet"), compression="zstd")
        db.sql("""SELECT DISTINCT identity, normalized_smiles, mass FROM available
                  JOIN representatives USING(identity) ORDER BY mass, identity""").write_parquet(
            str(work / "fallback.parquet"), compression="zstd")
        counts = db.sql("""SELECT count(*), count(DISTINCT molecule_id), count(*) FILTER(WHERE mass IS NULL),
                          count(*) FILTER(WHERE len(ms2_mzs)=0) FROM queries""").fetchone()
        report = dict(zip(("query_spectra","query_molecules","query_unknown_mass","query_empty_spectra"), counts))
        report.update(
            unmapped_train_rows=int(missing_rows), unmapped_train_smiles=missing_smiles,
            train_rows=int(db.sql("SELECT sum(n) FROM train_forms").fetchone()[0] or 0),
            train_identities=db.sql("SELECT count(*) FROM representatives").fetchone()[0],
            retained_reference_rows=db.read_parquet(str(work/"refs.parquet")).count("*").fetchone()[0],
        )
        (work/"inputs.json").write_text(json.dumps(report, indent=2)+"\n")
        for name in ("queries.parquet", "refs.parquet", "fallback.parquet", "inputs.json"):
            (work/name).replace(out/name)
        return report
