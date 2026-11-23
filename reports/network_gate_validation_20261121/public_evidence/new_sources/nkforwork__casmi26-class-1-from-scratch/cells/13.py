%%writefile experiments/ranking/chemistry.py
"""Score a frozen candidate set by the fragments its structures can explain.

The neutral component-mass definition follows the local R003/EXP046 index.
One/two graph cuts and fixed hydrogen shifts are fragment mass hypotheses.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from numba import njit
from rdkit import Chem

PROTON = 1.007276466621
H = 1.007825032
CARRIERS = {
    "[M+H]+": (PROTON,), "[M-H]-": (-PROTON,),
    "[M-H2O+H]+": (PROTON,), "[M-2H2O+H]+": (PROTON,),
    "[M-H2O-H]-": (-PROTON,), "[M+NH4]+": (PROTON, 18.033823),
    "[M+Na]+": (PROTON, 22.989218), "[M+K]+": (PROTON, 38.963158),
    "[M+CH2O2-H]-": (-PROTON, 44.998203533), "[M+Cl]-": (-PROTON, 34.969402)
}
NAMES = ("theory_linear_mean","theory_sqrt_mean","theory_linear_best",
         "theory_specific_mean","theory_chance_adjusted","theory_resolved_fraction")


@njit(cache=True)
def component_masses(masses, edges):
    """Get each proper component of a single/double bond cut using the original atom masses."""
    count, bonds = len(masses), len(edges)
    degree = np.zeros(count, dtype=np.int64)
    for a,b in edges:
        degree[a] += 1
        degree[b] += 1
    offsets = np.zeros(count+1, dtype=np.int64)
    offsets[1:] = np.cumsum(degree)
    cursor = offsets[:-1].copy()
    neighbors = np.empty(2*bonds, dtype=np.int64)
    edge_ids = np.empty(2*bonds, dtype=np.int64)
    for i, (a,b) in enumerate(edges):
        neighbors[cursor[a]], neighbors[cursor[b]] = b,a
        edge_ids[cursor[a]], edge_ids[cursor[b]] = i,i
        cursor[a] += 1
        cursor[b] += 1
    mass_nano = np.rint(masses*1e9).astype(np.int64)
    result = []
    cut_count = []
    queue = np.empty(count, dtype=np.int64)
    seen = np.empty(count, dtype=np.bool_)
    for first in range(bonds):
        # The first iteration represents a single cut. Very large molecules
        # use single cuts to bound the double-cut enumeration cost.
        limit = bonds if bonds <= 100 else first+1
        for j in range(first, limit):
            second = -1 if j == first else j
            seen[:] = False
            for start in range(count):
                if seen[start]:
                    continue
                queue[0],seen[start] = start,True
                head,tail,total = 0,1,0
                while head < tail:
                    atom = queue[head]
                    head += 1
                    total += mass_nano[atom]
                    for k in range(offsets[atom],offsets[atom+1]):
                        v = neighbors[k]
                        if edge_ids[k] != first and edge_ids[k] != second and not seen[v]:
                            queue[tail], seen[v] = v,True
                            tail += 1
                if tail < count:
                    micro = total // 1000
                    rem = total % 1000
                    result.append(micro + int(rem > 500 or (rem == 500 and micro%2 == 1)))
                    cut_count.append(1 if second == -1 else 2)
    return np.asarray(result,np.int64), np.asarray(cut_count,np.int8)


EMPTY = (np.empty(0), np.empty(0))


@lru_cache(maxsize=16384)
def neutral_fragments(smiles):
    mol = Chem.MolFromSmiles(smiles)
    if mol is None or len(Chem.GetMolFrags(mol)) != 1 or any(
            a.GetFormalCharge() or a.GetNumRadicalElectrons() for a in mol.GetAtoms()):
        return EMPTY
    pt = Chem.GetPeriodicTable()
    masses = [(pt.GetMassForIsotope(a.GetAtomicNum(),a.GetIsotope()) if a.GetIsotope() else
               pt.GetMostCommonIsotopeMass(a.GetAtomicNum())) + a.GetTotalNumHs()*H for a in mol.GetAtoms()]
    edges = [(b.GetBeginAtomIdx(),b.GetEndAtomIdx()) for b in mol.GetBonds()]
    raw,cuts = component_masses(np.array(masses), np.array(edges,dtype=np.int64).reshape(-1,2))
    if not len(raw):
        return EMPTY
    order = np.lexsort((cuts,raw))
    ix = order[np.r_[True,np.diff(raw[order])!=0]]
    return raw[ix]*1.e-6, np.where(cuts[ix]==1,1.,.5)


@lru_cache(maxsize=512)
def ion_hypotheses(smiles, adduct):
    mass, credit = neutral_fragments(smiles)
    if not len(mass) or adduct not in CARRIERS:
        return EMPTY
    ions,weights = [],[]
    for carrier in CARRIERS[adduct]:
        for shift in (-2,-1,0,1,2):
            ions.append(mass + carrier + H*shift)
            weights.append(credit * .5**abs(shift))
    mz, w = np.concatenate(ions), np.concatenate(weights)
    order = np.argsort(mz)
    return mz[order], w[order]


@njit(cache=True)
def match(peaks, masses, credits):
    out = np.zeros(len(peaks))
    for i,peak in enumerate(peaks):
        k = np.searchsorted(masses,peak-.01)
        while k < len(masses) and masses[k] <= peak+.01:
            out[i] = max(out[i],credits[k])
            k += 1
    return out


def single_measurement(row, candidates):
    mz = np.asarray(row["ms2_mzs"], float)
    it = np.asarray(row["ms2_normalized_intensities"], float)
    keep = np.isfinite(mz) & np.isfinite(it) & (it>0) & (mz>0) & (mz<row["precursor_mz"]-1.5)
    mz,it = mz[keep], it[keep]
    if len(it):
        ix = np.flatnonzero(it>=.002*it.max())
        ix = ix[np.argsort(-it[ix],kind="stable")[:128]]
        mz,it = mz[ix],it[ix]
    if not len(it) or row["adduct"] not in CARRIERS:
        return None
    weights = it / it.sum()
    sqrt = np.sqrt(it)
    sqrt /= sqrt.sum()
    matched = np.zeros((len(candidates),len(it)))
    null_linear = np.zeros(len(candidates))
    resolved = np.zeros(len(candidates))
    for i,smiles in enumerate(candidates):
        masses,credits = ion_hypotheses(smiles,row["adduct"])
        if len(masses):
            resolved[i] = 1.
            matched[i] = match(mz,masses,credits)
            blank = (match(mz+.5,masses,credits)+match(mz-.5,masses,credits))/2
            null_linear[i] = blank @ weights
    freq = (matched>0).sum(axis=0)
    rarity = weights * (1+np.log((1+len(candidates))/(1+freq)))
    linear = matched @ weights
    return np.column_stack((linear, matched@sqrt, linear,
            matched@(rarity/rarity.sum()), linear-null_linear, resolved))


def features_for_group(queries,candidates):
    out = np.zeros((len(candidates),len(NAMES)))
    best = np.zeros(len(candidates))
    for row in queries:
        values = single_measurement(row,candidates)
        if values is not None:
            out += values
            np.maximum(best,values[:,2],out=best)
    out /= max(1,len(queries))
    out[:,2] = best
    return out


def extract(directory, forms):
    candidates = pq.read_table(directory/"features.parquet",columns=["query_id","candidate_id"]).to_pylist()
    by_candidate = defaultdict(list)
    for row in candidates:
        by_candidate[row["query_id"]].append(row["candidate_id"])
    need = {r["candidate_id"] for r in candidates}
    rep = {}
    table = pq.read_table(forms,columns=["raw_smiles","identity"])
    for key,smi in zip(table["identity"].to_pylist(),table["raw_smiles"].to_pylist()):
        if key in need and (key not in rep or smi<rep[key]):
            rep[key]=smi
    assert set(rep)==need
    path = directory/"queries.parquet"
    qcol = "molecule_id" if "molecule_id" in pq.ParquetFile(path).schema_arrow.names else "identity"
    fields=[qcol,"adduct","precursor_mz","ms2_mzs","ms2_normalized_intensities"]
    queries = defaultdict(list)
    for row in pq.read_table(path,columns=fields).to_pylist():
        queries[row[qcol]].append(row)
    records = []
    for key,ids in by_candidate.items():
        if len(set(ids))!=len(ids) or not queries[key]:
            raise ValueError("Missing query or duplicate fixed candidate")
        values=features_for_group(queries[key],[rep[i] for i in ids])
        for ident,vals in zip(ids,values):
            records.append(dict(query_id=key,candidate_id=ident,**dict(zip(NAMES,vals))))
    schema=pa.schema([("query_id",pa.string()),("candidate_id",pa.string())]+[(n,pa.float64()) for n in NAMES])
    target=directory/"chemistry.parquet"
    partial=target.with_suffix(".partial")
    pq.write_table(pa.Table.from_pylist(records,schema=schema),partial)
    partial.replace(target)
    print(f"Chemistry {directory.name}: {len(records)} frozen candidates",flush=True)
