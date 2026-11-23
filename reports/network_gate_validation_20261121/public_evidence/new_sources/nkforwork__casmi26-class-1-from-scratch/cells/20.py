%%writefile experiments/tutorial/validate_train.py
"""Evaluate retrieval and reranking on two held-out sources within competition train."""
from collections import defaultdict
import json
from pathlib import Path
import tempfile

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from fit_train import HERE
import chemistry
import extract
import mi
import panels
import rank
from prepare import COLS, SHIFTS


def evaluate_train(train, forms, fitted, work, count=80):
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    result = []
    with tempfile.TemporaryDirectory(dir=work) as tmp, duckdb.connect() as db:
        tmp = Path(tmp)
        db.execute("SET threads=2")
        db.execute("SET memory_limit='1.3GB'")
        db.execute("SET temp_directory=?", [str(tmp/"scratch")])
        db.read_parquet(str(train), file_row_number=True).project("*, file_row_number AS row_id").create_view("raw")
        db.read_parquet(str(forms)).create_view("forms")
        db.register("shifts", pa.table({"adduct": list(SHIFTS), "shift_da": list(SHIFTS.values())}))
        db.execute("""CREATE TEMP TABLE source_ids AS SELECT DISTINCT r.ingest_lib, f.identity
                   FROM raw r JOIN forms f ON r.normalized_smiles=f.raw_smiles
                   WHERE ingest_lib IN ('enveda-np-examples','riken')""")
        db.execute("""CREATE TEMP TABLE held AS
            WITH np AS (SELECT * FROM source_ids WHERE ingest_lib='enveda-np-examples'),
            rk AS (SELECT * FROM source_ids ANTI JOIN np USING(identity) WHERE ingest_lib='riken'
                   ORDER BY sha256('class1-replication-20261119-' || identity), identity LIMIT 250)
            SELECT * FROM np UNION ALL SELECT * FROM rk""")
        # Query identities and library choice are fixed before inspecting matches or ranks.
        db.execute("""CREATE TEMP TABLE selected AS SELECT * FROM held QUALIFY row_number() OVER
                   (PARTITION BY ingest_lib ORDER BY sha256('public-class1-eval-' || identity),identity)<=?""", [count])
        model = json.loads(Path(fitted).read_text())
        groups, blocked_content = {}, set()
        for source in ("enveda-np-examples", "riken"):
            query = db.execute(f"""SELECT {COLS}, r.precursor_mz-s.shift_da AS mass
                FROM raw r JOIN forms f ON r.normalized_smiles=f.raw_smiles
                JOIN selected h ON h.ingest_lib=r.ingest_lib AND h.identity=f.identity
                LEFT JOIN shifts s ON r.adduct=s.adduct WHERE h.ingest_lib=? ORDER BY r.row_id""",
                [source]).fetch_arrow_table()
            if len(query):
                groups[source] = query
                blocked_content.update(panels.content_hashes(query))
        for source, queries in groups.items():
            with tempfile.TemporaryDirectory(dir=tmp) as stage:
                shard = Path(stage)
                # Class 1 allows other sources to contain this structure as an independent reference.
                panels.write_shard(db, queries, shard, source, {}, {""}, blocked_content)
                extract.run(shard, shard/"features.parquet")
                chemistry.extract(shard, forms)
                mi.extract(shard, forms)
                features, identities = rank.source_panel([shard], model["features"], True, True)
                base = rank.truth_ranks(features, features["baseline_rank"].to_numpy(), identities)
                pred = rank.predict(pq.read_table(shard/"features.parquet"), model,
                                    pq.read_table(shard/"chemistry.parquet"), pq.read_table(shard/"mi.parquet"))
                final = rank.truth_ranks(pred, pred["rank"].to_numpy(), identities)
                result.append(dict(source=source, queries=len(identities), scans=len(queries),
                                   reference_rows=json.loads((shard/"inputs.json").read_text())["counts"]["reference_rows_retained"],
                                   cosine=rank.metrics(base), reranked=rank.metrics(final),
                                   top1_gained=int(np.sum((base!=1)&(final==1))),
                                   top1_lost=int(np.sum((base==1)&(final!=1)))))
    return result
