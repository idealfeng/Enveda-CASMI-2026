%%writefile experiments/ranking/mi.py
"""ECFP4 neighborhood comparisons for a fixed candidate list, plus measured mirror evidence."""
import argparse
from functools import lru_cache
from itertools import groupby
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from rdkit import Chem, DataStructs
from rdkit.Chem import rdFingerprintGenerator

GRAPH = ["ecfp_rival_similarity","ecfp_neighbor_support","ecfp_top3_affinity",
         "ecfp_isolated_environments","ecfp_bits_per_atom","ecfp_local_competition"]
MIRROR = ["mirror_overlap","mirror_query_unmatched","mirror_ref_unmatched","mirror_query_peak_coverage",
          "mirror_ref_peak_coverage","mirror_matched_peaks","mirror_usable"]
FINGERPRINT = rdFingerprintGenerator.GetMorganGenerator(radius=2,fpSize=2048,includeChirality=False)


@lru_cache(maxsize=32768)
def fingerprint(smiles):
    mol=Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError("Invalid SMILES in verified candidate catalog")
    Chem.RemoveStereochemistry(mol)
    bits=FINGERPRINT.GetFingerprint(mol)
    return bits,tuple(bits.GetOnBits()),mol.GetNumHeavyAtoms()


def graph_features(structures, physical, cosine):
    # All evidence supplied here belongs to proposed candidates. Each rival statistic
    # excludes the candidate itself; the unknown spectrum's true structure is unused.
    count=len(structures)
    fingerprints=[fingerprint(s) for s in structures]
    bit_vectors=[entry[0] for entry in fingerprints]
    freq=np.zeros(2048)
    for _,bits,_ in fingerprints:
        freq[list(bits)] += 1
    sims=np.array([DataStructs.BulkTanimotoSimilarity(v,bit_vectors) for v in bit_vectors])
    signal=.5*np.asarray(physical)+.5*np.asarray(cosine)
    result=[]
    for i,(_,bits,atoms) in enumerate(fingerprints):
        rivals=np.flatnonzero(np.arange(count)!=i)
        rare=np.mean(freq[list(bits)]==1) if bits and len(rivals) else 0.
        if len(rivals):
            ordered=rivals[np.argsort(-signal[rivals],kind="stable")]
            closest=sims[i,rivals]
            top=ordered[:3]
            weights=signal[top]
            affinity=float(np.average(sims[i,top],weights=weights)) if weights.sum()>0 else 0.
            support=float(np.max(closest*signal[rivals]))
            margin=float(signal[i]-support)
            leading=float(sims[i,ordered[0]])  # Highest-scoring rival by measured evidence.
        else:
            leading=support=affinity=margin=0.
        result.append(dict(zip(GRAPH,(leading,support,affinity,float(rare),len(bits)/max(1,atoms),margin))))
    return result


def extract(directory,forms):
    lookup={}
    data=pq.read_table(directory/"features.parquet",columns=["query_id","candidate_id","baseline_rank","physical_cosine_mean","cosine_max"])
    data=data.sort_by([("query_id","ascending"),("baseline_rank","ascending")])
    need=set(data["candidate_id"].to_pylist())
    form=pq.read_table(forms,columns=["identity","raw_smiles"])
    for i,s in zip(form["identity"].to_pylist(),form["raw_smiles"].to_pylist()):
        if i in need and (i not in lookup or s<lookup[i]):
            lookup[i]=s
    mirror_table=pq.read_table(directory/"mirror.parquet",columns=["query_id","candidate_id",*MIRROR])
    mirrors={(r["query_id"],r["candidate_id"]):r for r in mirror_table.to_pylist()}
    if len(mirrors)!=len(mirror_table) or len(mirrors)!=len(data):
        raise ValueError("Mirror records must match the original candidate set")
    if need.difference(lookup):
        raise ValueError("A fixed candidate has no catalog structure")
    out=[]
    for qid,items in groupby(data.to_pylist(),lambda r:r["query_id"]):
        group=list(items)
        ids=[r["candidate_id"] for r in group]
        features=graph_features([lookup[i] for i in ids],[r["physical_cosine_mean"] for r in group],[r["cosine_max"] for r in group])
        for i,g in zip(ids,features):
            out.append(dict(**mirrors.pop((qid,i)),**g))
    if mirrors:
        raise ValueError("Unexpected mirror data")
    schema=pa.schema([("query_id",pa.string()),("candidate_id",pa.string())]+[(name,pa.float64()) for name in GRAPH+MIRROR])
    target=directory/"mi.parquet"
    partial=target.with_suffix(".partial")
    pq.write_table(pa.Table.from_pylist(out,schema=schema),partial,compression="zstd")
    partial.replace(target)
    print(f"MI {directory.name}: {len(out)} fixed candidates",flush=True)
