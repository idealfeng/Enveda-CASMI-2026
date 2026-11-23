%%writefile experiments/ranking/panels.py
"""Prepare independent source-held-out training problems for fixed-candidate reranking."""
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "library"))
from prepare import COLS, RAW_SHA, SHIFTS, VERSION, canonical_content, sha

SOURCES = ("gnps", "massbank", "pluskal_ms2")
SEED = "class1-rerank-training-20261119-v1"
QUERIES_PER_ID = 6
IDENTITIES_PER_SOURCE = 500
SHARD_SIZE = 167


def digest(mz, intensity):
    return canonical_content(mz.values.to_numpy() if mz.is_valid else None,
                             intensity.values.to_numpy() if intensity.is_valid else None)[0]


def content_hashes(table):
    return {h for mz, intensity in zip(table["ms2_mzs"], table["ms2_normalized_intensities"])
            if (h := digest(mz, intensity)) is not None}


def digest_list(values):
    return hashlib.sha256("\n".join(sorted(values)).encode()).hexdigest()




def register_blocked(db, identities):
    db.register("blocked_identity", pa.table({"identity": sorted(identities)}))


def eligible_candidates(db, source, count):
    """Sample by identity before observing whether its correct candidate ranks in the top 25."""
    return db.execute("""
        SELECT DISTINCT m.identity
        FROM measurement AS m JOIN cross_source_mode AS c USING(identity, mode)
        ANTI JOIN blocked_identity USING(identity)
        WHERE m.ingest_lib=? AND m.adduct IN (SELECT adduct FROM shifts)
          AND isfinite(m.precursor_mz) AND m.precursor_mz>0 AND m.num_peaks>0
        ORDER BY sha256(? || m.identity), m.identity LIMIT ?
    """, [source, SEED+source, count*2]).fetchnumpy()["identity"].tolist()


def select_queries(db, source, count, used_content):
    candidates = eligible_candidates(db, source, count)
    db.register("candidate_id", pa.table({"identity": candidates}))
    # Round-robin conditions; hash ordering within the same condition is independent of peaks.
    db.execute("""
        CREATE OR REPLACE TEMP TABLE pool_rows AS
        WITH first_pass AS (
          SELECT m.*, row_number() OVER (
              PARTITION BY m.identity,m.adduct,m.instrument_type,m.ce
              ORDER BY sha256(? || CAST(m.row_id AS VARCHAR)),m.row_id
          ) AS condition_occurrence
          FROM measurement m JOIN candidate_id k USING(identity)
          JOIN cross_source_mode USING(identity,mode)
          WHERE m.ingest_lib=? AND m.adduct IN (SELECT adduct FROM shifts)
            AND isfinite(m.precursor_mz) AND m.precursor_mz>0 AND m.num_peaks>0)
        SELECT row_id, row_number() OVER (
               PARTITION BY identity ORDER BY condition_occurrence,sha256(? || CAST(row_id AS VARCHAR)),row_id
               ) AS position FROM first_pass QUALIFY position<=?
        """, [SEED, source, SEED, QUERIES_PER_ID*3])
    pool = db.execute(f"""
        SELECT {COLS},r.precursor_mz-s.shift_da AS mass, p.position FROM raw r
        JOIN pool_rows p USING(row_id) JOIN forms f ON r.normalized_smiles=f.raw_smiles
        JOIN shifts s ON r.adduct=s.adduct
        ORDER BY sha256(? || f.identity),f.identity,p.position
    """, [SEED+source]).fetch_arrow_table()
    selected = defaultdict(list)
    selected_content = set()
    excluded_counts = Counter()
    for i, (identity, mz, it) in enumerate(zip(pool["identity"].to_pylist(),
                                              pool["ms2_mzs"], pool["ms2_normalized_intensities"])):
        if identity not in selected and len(selected) >= count:
            break
        if len(selected.get(identity, [])) == QUERIES_PER_ID:
            continue
        h = digest(mz, it)
        if h is None or h in used_content or h in selected_content:
            excluded_counts["invalid_or_repeated_query_content"] += 1
            continue
        selected[identity].append(i)
        selected_content.add(h)
    if len(selected) != count:
        raise ValueError(f"{source} has {len(selected)} valid source-held-out queries; requested {count}")
    return pool.drop(["position"]), selected, selected_content, dict(excluded_counts)


def write_shard(db, queries, out, source, audit, eval_ids, fenced_content):
    out.mkdir(parents=True, exist_ok=True)
    db.register("queries", queries)
    register_blocked(db, eval_ids)
    peaks = ["ms2_mzs", "ms2_normalized_intensities"]
    with tempfile.TemporaryDirectory(dir=out) as workdir:
        work = Path(workdir)
        pq.write_table(queries, work/"queries.parquet", compression="zstd")
        # Prune only by the union of observable windows. The per-query scorer reapplies its window.
        db.execute("""CREATE OR REPLACE TEMP TABLE eligible_forms AS
          SELECT f.* FROM forms f ANTI JOIN blocked_identity USING(identity)
          SEMI JOIN queries q ON f.mass BETWEEN q.mass-0.010000001 AND q.mass+0.010000001""")
        batches = db.execute(f"""
            SELECT {COLS}, f.mass, true AS rep FROM raw r JOIN eligible_forms f
            ON f.raw_smiles=r.normalized_smiles
            WHERE r.ingest_lib IS DISTINCT FROM ? AND lower(trim(r.ionization_mode)) IN ('positive','negative')
            """, [source]).fetch_record_batch(1024)
        counts = Counter()
        with pq.ParquetWriter(work/"refs.parquet", batches.schema, compression="zstd") as writer:
            for b in batches:
                keep = []
                for mz, it in zip(b[peaks[0]], b[peaks[1]]):
                    h = digest(mz,it)
                    if h is None:
                        counts["invalid_reference_spectrum"] += 1
                    elif h in fenced_content:
                        counts["duplicate_of_training_or_evaluation_query"] += 1
                    keep.append(h is not None and h not in fenced_content)
                counts["reference_rows_examined"] += len(b)
                counts["reference_rows_retained"] += sum(keep)
                writer.write_batch(b.filter(pa.array(keep)))
        db.read_parquet(str(work/"refs.parquet")).create_view("shard_refs", replace=True)
        blocked = db.execute("""SELECT count(*) FROM shard_refs r WHERE r.ingest_lib=?
              OR EXISTS(SELECT 1 FROM blocked_identity e WHERE r.identity=e.identity)""", [source]).fetchone()[0]
        if blocked:
            raise ValueError("A held-out source or evaluation identity leaked into training reference spectra")
        covered = db.sql("SELECT count(DISTINCT q.identity) FROM queries q SEMI JOIN shard_refs r USING(identity)").fetchone()[0]
        manifest = dict(audit, source=source, molecule_ids=sorted(set(queries["identity"].to_pylist())),
                        query_spectra=len(queries), with_reference_after_fence=covered,
                        counts=dict(counts), source_overlap=0, eval_identity_overlap=0,
                        hashes={p:sha(work/p) for p in ("queries.parquet","refs.parquet")})
        (work/"inputs.json").write_text(json.dumps(manifest,indent=2)+"\n")
        for name in ("queries.parquet","refs.parquet","inputs.json"):
            (work/name).replace(out/name)
    print(f"READY {out} queries={len(queries)} covered={covered} refs={counts['reference_rows_retained']}",flush=True)
