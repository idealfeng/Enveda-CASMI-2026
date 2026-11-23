%%writefile experiments/tutorial/fit_train.py
"""Build Class 1 structure forms and fit the ECFP reranker from competition train only."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
for name in ("library", "ranking"):
    sys.path.insert(0, str(HERE.parent / name))


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def form_block(rows):
    from rdkit import Chem
    from rdkit.Chem import Descriptors
    result = []
    for smiles, identity, n_keys in rows:
        molecule = Chem.MolFromSmiles(smiles)
        if molecule is None:
            raise ValueError("Unparseable normalized_smiles in the competition training library")
        if n_keys != 1 or len(identity or "") != 14:
            identity = Chem.MolToInchiKey(molecule)[:14]
        if len(identity) != 14:
            raise ValueError("Training structure has no usable connectivity ID")
        result.append((smiles, identity, Descriptors.ExactMolWt(molecule)))
    return result


def build_train_forms(train, forms, workers=None):
    """One structure form per distinct labeled SMILES in the supplied train parquet."""
    train, forms = Path(train), Path(forms)
    forms.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as db:
        data = db.execute("""SELECT normalized_smiles, min(nullif(inchikey14,'')),
            count(DISTINCT nullif(inchikey14,'')) FROM read_parquet(?)
            WHERE normalized_smiles IS NOT NULL GROUP BY normalized_smiles ORDER BY 1""",
                          [str(train)]).fetchall()
    if not data:
        raise ValueError("Empty training structure library")
    schema = pa.schema([("raw_smiles", pa.string()), ("identity", pa.string()), ("mass", pa.float64())])
    jobs = workers or min(4, os.cpu_count() or 1)
    with tempfile.TemporaryDirectory(dir=forms.parent) as temp:
        part = Path(temp) / "forms.parquet"
        with ProcessPoolExecutor(max_workers=jobs) as pool, pq.ParquetWriter(part, schema, compression="zstd") as writer:
            blocks = (data[i:i + 1024] for i in range(0, len(data), 1024))
            for rows in pool.map(form_block, blocks):
                writer.write_table(pa.Table.from_arrays([pa.array(c) for c in zip(*rows)], schema=schema))
        part.replace(forms)
    return dict(smiles=len(data), source="Unique normalized SMILES and supplied identity in competition train",
                recomputed_identity=sum(n != 1 or len(key or "") != 14 for _, key, n in data))


def fit_train(train, forms, work, model, n=500, *, shard_size=167, exclude_ids=(), exclude_content=()):
    """Fit from three source-held-out auxiliary panels. All reference rows use the given train."""
    import panels
    import chemistry
    import extract
    import mi
    import rank
    from prepare import SHIFTS

    if n <= 0 or shard_size <= 0:
        raise ValueError("Expected positive panel and shard sizes")
    train, forms, work, model = map(Path, (train, forms, work, model))
    work.mkdir(parents=True, exist_ok=True)
    model.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    features = list(extract.FEATURE_COLUMNS) + list(rank.CHEMISTRY) + list(mi.GRAPH)
    tables, summaries = [], []
    with tempfile.TemporaryDirectory(dir=work) as temp, duckdb.connect(config={"threads": 2, "memory_limit": "1GB"}) as db:
        stage = Path(temp)
        db.execute("SET preserve_insertion_order=false")
        db.execute("SET temp_directory=?", [str(stage / "sql")])
        db.read_parquet(str(train), file_row_number=True).project("*,file_row_number AS row_id").create_view("raw")
        db.read_parquet(str(forms)).create_view("forms")
        db.register("shifts", pa.table({"adduct":list(SHIFTS), "shift_da":list(SHIFTS.values())}))
        db.execute("""CREATE TEMP TABLE measurement AS SELECT r.row_id,f.identity,r.ingest_lib,
            lower(trim(r.ionization_mode)) AS mode,r.adduct,r.precursor_mz,r.num_peaks,r.instrument_type,
            CAST(r.collision_energy_ev AS VARCHAR) AS ce FROM raw r JOIN forms f ON r.normalized_smiles=f.raw_smiles""")
        db.execute("""CREATE TEMP TABLE cross_source_mode AS SELECT identity,mode FROM measurement
            WHERE mode IN ('positive','negative') AND num_peaks>0 GROUP BY identity,mode HAVING count(DISTINCT ingest_lib)>1""")
        # Preserve the November 19 reference exclusions for the two train-derived benchmark sources.
        holdout = db.execute("""WITH np AS (SELECT DISTINCT identity FROM measurement WHERE ingest_lib='enveda-np-examples'),
            rk AS (SELECT DISTINCT m.identity FROM measurement m ANTI JOIN np USING(identity) WHERE ingest_lib='riken'
                ORDER BY sha256('class1-replication-20261119-' || identity),identity LIMIT 250)
            SELECT identity FROM np UNION SELECT identity FROM rk""").fetchall()
        blocked = {r[0] for r in holdout} | set(exclude_ids)
        # The existing panels.register_blocked creates a VARCHAR table from a nonempty collection.
        # An empty string never matches a 14-character library identity.
        blocked.add("")
        used = set(blocked)
        content = set(exclude_content)
        db.register("held_id", pa.table({"identity":pa.array(sorted(blocked), type=pa.string())}))
        held = db.execute("""SELECT r.ms2_mzs,r.ms2_normalized_intensities FROM raw r
            JOIN forms f ON r.normalized_smiles=f.raw_smiles SEMI JOIN held_id h USING(identity)
            WHERE r.ingest_lib IN ('enveda-np-examples','riken')""").fetch_record_batch(1024)
        for batch in held:
            content.update(panels.content_hashes(pa.Table.from_batches([batch])))
        selected_shards = []
        all_training_ids = []
        for source in panels.SOURCES:
            panels.register_blocked(db, used)
            pool, groups, unique, _ = panels.select_queries(db, source, n, content)
            used.update(groups)
            all_training_ids.extend(groups)
            content.update(unique)
            ids = list(groups)
            for first in range(0, len(ids), shard_size):
                positions = [i for key in ids[first:first + shard_size] for i in groups[key]]
                selected_shards.append((source, pool.take(pa.array(positions)).sort_by([("row_id", "ascending")])))
        for index, (source, queries) in enumerate(selected_shards):
            with tempfile.TemporaryDirectory(prefix=f"{source}_{index}_", dir=stage) as name:
                shard = Path(name)
                panels.write_shard(db, queries, shard, source, {}, blocked, content)
                extract.run(shard, shard / "features.parquet")
                chemistry.extract(shard, forms)
                mi.extract(shard, forms)
                table, _ = rank.source_panel([shard], features, True, True)
                tables.append(table)
                info = json.loads((shard / "inputs.json").read_text())
                summaries.append(dict(source=source, molecules=len(info["molecule_ids"]), scans=len(queries),
                                      candidates=len(table), reference_rows=info["counts"]["reference_rows_retained"]))
    with threadpool_limits(limits=2):
        # Each shard contains whole, disjoint query groups; source order matches the frozen fit.
        fitted = rank.fit_models(pa.concat_tables(tables), features, {"conditional_logit", "histogram_boosting"})
    fitted.update(method="ensemble", alpha=1., uses_chemistry=True, uses_mi=True,
                  train_ids_sha256=hashlib.sha256("\n".join(sorted(all_training_ids)).encode()).hexdigest())
    rank.save(model, fitted)
    receipt = dict(training_source="competition train only", train_sha256=sha(train), forms_sha256=sha(forms),
                   model_sha256=sha(model), molecules=len(all_training_ids), features=len(features), shards=summaries,
                   held_identities=len(blocked)-1, seconds=round(time.monotonic()-started, 2))
    rank.save(work/"train_fit_receipt.json", receipt)
    return receipt
