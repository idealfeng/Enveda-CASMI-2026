%%writefile experiments/ranking/extract.py
"""Extract measured-spectrum evidence only for the frozen Class 1 top 25."""
import argparse
import csv
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"library"))
import mirror
from score import MASS_WINDOW, FRAGMENT_WINDOW, Search, cosine_kernel

KERNEL_CHANNELS = ("entropy", "fragment_cosine", "rare_fragment_coverage", "precise_cosine",
                   "modified_cosine", "matched_signal", "strong_fragment_count",
                   "fragment_dot", "physical_cosine")
CHANNELS = ("cosine", *KERNEL_CHANNELS, "same_adduct", "same_adduct_physical")
AGGREGATES = ("max", "mean", "top2", "relative_mean")
FEATURE_COLUMNS = [f"{key}_{stat}" for key in CHANNELS for stat in AGGREGATES] + [
    "matched_peaks", "mass_error_ppm", "source_support", "query_support", "second_source_score",
    "reference_sources", "reference_spectra", "query_count", "measured_adducts",
    "fraction_query_wins", "runner_up_gap", "physical_vote_fraction", "lead_query_peak_count",
]

def evidence_kernel(folder):
    lib_path = Path(folder)/"fragments.so"
    subprocess.run([os.environ.get("CXX","c++"),"-std=c++17","-O3","-shared","-fPIC",
                    str(HERE/"fragments.cpp"),"-o",str(lib_path)],check=True)
    fn = ctypes.CDLL(str(lib_path)).fixed_features
    d = np.ctypeslib.ndpointer("float64", ndim=1,flags="C_CONTIGUOUS")
    i = np.ctypeslib.ndpointer("int64",ndim=1,flags="C_CONTIGUOUS")
    fn.argtypes = [d,d,ctypes.c_int64,ctypes.c_double,d,d,i,i,i,ctypes.c_int64,
                   ctypes.c_int64,d,d]
    fn.restype = None
    return fn


class FixedCandidates:
    def __init__(self, q, r, temp):
        self.search = Search(q, r, cosine_kernel(temp))
        self.evidence = evidence_kernel(temp)
        # The sorted ordinal is the baseline's lexical official-key tiebreaker.
        self.keys, self.ref_key = np.unique(self.search.rkey,return_inverse=True)
        self.ref_key = self.ref_key.astype(np.int64)
        libs = [x or "" for x in r["ingest_lib"].to_pylist()]
        self.lib_names, self.ref_lib = np.unique(libs,return_inverse=True)
        self.ref_adduct = np.asarray(r["adduct"].to_pylist(),dtype=object)
        self.q_adduct = np.asarray(q["adduct"].to_pylist(),dtype=object)
        self.rmass = r["mass"].to_numpy()
        self.rprec = np.asarray(r["precursor_mz"].to_numpy(),dtype=np.float64)
        self.qprec = np.asarray(q["precursor_mz"].to_numpy(),dtype=np.float64)

    def window(self, q):
        s = self.search
        mass, mode = s.qmass[q], s.qmode[q]
        if mode not in s.by_mode or not np.isfinite(mass):
            return np.empty(0,dtype=np.int64)
        masses = s.masses[mode]
        lo = np.searchsorted(masses,mass-MASS_WINDOW,"left")
        hi = np.searchsorted(masses,mass+MASS_WINDOW,"right")
        return s.by_mode[mode][lo:hi]

    def features(self, qrows, query_id=None, mirror_rows=None):
        s = self.search
        global_scores = np.zeros(len(self.keys))
        windows = []
        for q in qrows:
            refs = self.window(q)
            part = slice(s.qoff[q],s.qoff[q+1])
            scores = np.zeros(len(refs))
            counts = np.empty(len(refs),dtype=np.int64)
            s.kernel(s.qpeak[part], s.qweight[part], part.stop-part.start, s.rpeak,
                     s.rweight, s.roff, refs, len(refs), FRAGMENT_WINDOW, scores, counts)
            np.maximum.at(global_scores,self.ref_key[refs],scores)
            windows.append((refs,scores,counts))
        candidates = np.flatnonzero(global_scores>0)
        candidates = candidates[np.argsort(-global_scores[candidates],kind="stable")[:25]]
        nc = len(candidates)
        if not nc:
            return []
        local = np.full(len(self.keys),-1,dtype=np.int64)
        local[candidates] = np.arange(nc)
        best = np.zeros((len(qrows),nc,len(CHANNELS)))
        per_source = np.zeros((nc,len(self.lib_names)))
        best_peaks = np.zeros(nc)
        lead_query_peaks = np.zeros(nc)
        min_error = np.full((len(qrows),nc),np.inf)
        unique_refs = [set() for _ in candidates]
        winner_pairs = [None] * nc
        # Only measured evidence for frozen candidates enters this second pass.
        for qi,(q,(all_refs,all_scores,all_counts)) in enumerate(zip(qrows,windows)):
            cands = local[self.ref_key[all_refs]]
            keep = cands>=0
            refs, ix, scores, counts = all_refs[keep], cands[keep], all_scores[keep], all_counts[keep]
            if not len(refs):
                continue
            part=slice(s.qoff[q],s.qoff[q+1])
            extra=np.empty((len(refs),len(KERNEL_CHANNELS)))
            self.evidence(s.qpeak[part],s.qweight[part],part.stop-part.start,self.qprec[q],
                          s.rpeak,s.rweight,s.roff,refs,ix,len(refs),nc,self.rprec,extra.ravel())
            same = self.ref_adduct[refs]==self.q_adduct[q]
            values = np.column_stack((scores,extra,scores*same,extra[:,-1]*same))
            np.maximum.at(best[qi],ix,values)
            np.maximum.at(per_source,(ix,self.ref_lib[refs]),scores)
            tied = scores==global_scores[candidates[ix]]
            if mirror_rows is not None:
                for offset in np.flatnonzero(tied):
                    c, r = ix[offset], refs[offset]
                    pair = (int(s.qids[q]), int(s.rids[r]), q, r)
                    if winner_pairs[c] is None or pair < winner_pairs[c]:
                        winner_pairs[c] = pair
            np.maximum.at(best_peaks,ix[tied],counts[tied])
            np.maximum.at(lead_query_peaks,ix[tied],part.stop-part.start)
            np.minimum.at(min_error[qi],ix,np.abs(self.rmass[refs]-s.qmass[q])*1.e6/s.qmass[q])
            for c in np.unique(ix):
                unique_refs[c].update(refs[ix==c].tolist())

        mx=best.max(axis=0)
        means=best.mean(axis=0)
        top2=np.sort(best,axis=0)[-min(2,len(qrows)):].mean(axis=0)
        per_query_max=best.max(axis=1,keepdims=True)
        rel=np.divide(best,per_query_max,out=np.zeros_like(best),where=per_query_max>0).mean(axis=0)
        physical_column=CHANNELS.index("physical_cosine")
        rows=[]
        for c, candidate in enumerate(candidates):
            item={"candidate_id":str(self.keys[candidate]),"baseline_rank":c+1}
            for t,channel in enumerate(CHANNELS):
                for agg,matrix in zip(AGGREGATES,(mx,means,top2,rel)):
                    item[f"{channel}_{agg}"]=float(matrix[c,t])
            assert item["cosine_max"]==global_scores[candidate]
            valid_ppm=min_error[:,c][np.isfinite(min_error[:,c])]
            pp=per_source[c]
            positive=best[:,c,0] > 0
            physical=best[:,c,physical_column]
            others=np.delete(mx[:,0],c)
            ids=np.fromiter(unique_refs[c],dtype=np.int64)
            item.update(matched_peaks=float(np.log1p(best_peaks[c])), mass_error_ppm=float(np.median(valid_ppm)),
                        source_support=float(np.count_nonzero(pp>=.7)),
                        query_support=float(np.mean(best[:,c,0]>=.7)),
                        second_source_score=float(np.sort(pp)[-2]) if len(pp)>=2 else 0.,
                        reference_sources=float(len(np.unique(self.ref_lib[ids]))),
                        reference_spectra=float(np.log1p(len(ids))),query_count=float(np.log1p(len(qrows))),
                        measured_adducts=float(len(set(self.ref_adduct[ids]))),
                        fraction_query_wins=float(np.mean(positive & (best[:,c,0]>=per_query_max[:,0,0]-1.e-12))),
                        runner_up_gap=float(mx[c,0]-(others.max() if len(others) else 0.)),
                        physical_vote_fraction=float(np.mean((physical>0) & (physical>=per_query_max[:,0,physical_column]-1.e-12))),
                        lead_query_peak_count=float(np.log1p(lead_query_peaks[c])))
            if mirror_rows is not None:
                _,_,q,r=winner_pairs[c]
                mirror_rows.append(mirror.record(s,q,r,self.qprec[q],self.rprec[r],query_id,item["candidate_id"]))
            rows.append(item)
        return rows


def run(directory, output, baseline=None):
    start=time.monotonic()
    q=pq.read_table(directory/"queries.parquet")
    r=pq.read_table(directory/"refs.parquet")
    # A labeled holdout supplies its official ID as a grouping key. No query ID is a feature.
    group_col="molecule_id" if "molecule_id" in q.column_names else "identity"
    groups=defaultdict(list)
    for i,key in enumerate(q[group_col].to_pylist()):
        groups[str(key)].append(i)
    old=None
    if baseline:
        with baseline.open() as f:
            old={row["identity"]:row for row in csv.DictReader(f)}
        if set(groups)!=set(old):
            raise ValueError("The held-out query identity set differs from the frozen search")
    records,query_records,mirror_rows=[],[],[]
    with tempfile.TemporaryDirectory() as temp:
        engine=FixedCandidates(q,r,temp)
        print("indexed",len(q),"queries",len(r),"references",round(time.monotonic()-start,2),"s",flush=True)
        for n,(key,idx) in enumerate(sorted(groups.items()),1):
            result=engine.features(idx,key,mirror_rows)
            for row in result:
                row["query_id"]=key
            if old:
                truth_rank=next((row["baseline_rank"] for row in result if row["candidate_id"]==key),0)
                expected=int(old[key]["multiple_rank"])
                winner=result[0]["candidate_id"] if result else ""
                if truth_rank!=(expected if expected<=25 else 0) or winner!=old[key]["multiple_winner"]:
                    raise ValueError(f"Frozen baseline mismatch for {key}")
            records.extend(result)
            query_records.append(dict(query_id=key,candidate_count=len(result),query_spectra=len(idx)))
            if n%100==0:
                print(n,len(groups),round(time.monotonic()-start,2),"s",flush=True)
    schema=pa.schema([("query_id",pa.string()),("candidate_id",pa.string()),("baseline_rank",pa.int32())]+
                     [(k,pa.float64()) for k in FEATURE_COLUMNS])
    table=pa.Table.from_pylist(records,schema=schema)
    if any(not np.isfinite(table[col].to_numpy()).all() for col in FEATURE_COLUMNS):
        raise ValueError("Non-finite candidate evidence")
    output.parent.mkdir(parents=True,exist_ok=True)
    pq.write_table(table,output.with_suffix(".partial"),compression="zstd")
    mirror.save(mirror_rows,output.parent/"mirror.parquet")
    output.with_suffix(".partial").replace(output)
    pq.write_table(pa.Table.from_pylist(query_records),output.with_name(output.stem+"_queries.parquet"))
    meta={"queries":len(groups),"comparisons":len(records),"feature_columns":FEATURE_COLUMNS,
          "candidate_order_sha256":hashlib.sha256(json.dumps([(r["query_id"],r["candidate_id"]) for r in records]).encode()).hexdigest(),
          "frozen_heldout_winners_and_truth_ranks_verified":bool(old),"seconds":round(time.monotonic()-start,2)}
    source_paths=[HERE/"extract.py",HERE/"fragments.cpp",HERE/"mirror.py",HERE.parent/"library/score.py",
                  HERE.parent/"library/cosine.cpp"]
    meta["source_sha256"]={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in source_paths}
    if (directory/"inputs.json").is_file():
        meta["input_manifest_sha256"]=hashlib.sha256((directory/"inputs.json").read_bytes()).hexdigest()
    meta["features_sha256"]=hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".json").write_text(json.dumps(meta,indent=2)+"\n")
    print("completed",len(groups),len(records),meta["seconds"],flush=True)
