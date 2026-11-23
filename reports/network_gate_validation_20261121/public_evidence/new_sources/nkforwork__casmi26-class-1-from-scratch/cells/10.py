%%writefile experiments/ranking/mirror.py
"""Mirror-spectrum overlap for an already selected measured query/reference pair."""
import argparse
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

MIRROR_COLUMNS = ["mirror_overlap", "mirror_query_unmatched", "mirror_ref_unmatched",
                  "mirror_query_peak_coverage", "mirror_ref_peak_coverage", "mirror_matched_peaks",
                  "mirror_usable"]


def overlap(qmz, qi, rmz, ri):
    """Input arrays are fragment peaks sorted by m/z with nonnegative intensities."""
    if not len(qi) or not len(ri):
        return [0., float(len(qi)>0), float(len(ri)>0), 0., 0., 0., 0.]
    qi=qi/qi.sum()
    ri=ri/ri.sum()
    lo=np.searchsorted(rmz,qmz-.015,side="left")
    hi=np.searchsorted(rmz,qmz+.015,side="right")
    pairs=[(-qi[i]*ri[j],i,j) for i in np.flatnonzero(lo<hi) for j in range(lo[i],hi[i])]
    used_q,used_r=set(),set()
    common=0.
    for _,i,j in sorted(pairs):
        if i not in used_q and j not in used_r:
            common+=min(qi[i],ri[j])
            used_q.add(i); used_r.add(j)
    # A plotting routine may invert the reference axis. Both input probability vectors stay positive.
    return [float(min(1.,common)),float(np.clip(1.-sum(qi[i] for i in used_q),0.,1.)),
            float(np.clip(1.-sum(ri[j] for j in used_r),0.,1.)),
            len(used_q)/len(qi), len(used_r)/len(ri), float(len(used_q)), 1.]


def fragment_pair(search, q, r, qprec, rprec):
    qp=slice(search.qoff[q],search.qoff[q+1]); rp=slice(search.roff[r],search.roff[r+1])
    qm,rm=search.qpeak[qp],search.rpeak[rp]
    qstop=np.searchsorted(qm,qprec-1.5)
    rstop=np.searchsorted(rm,rprec-1.5)
    return overlap(qm[:qstop],np.square(search.qweight[qp][:qstop]),
                   rm[:rstop],np.square(search.rweight[rp][:rstop]))


def record(search, q, r, qprec, rprec, query_id, candidate_id):
    values=fragment_pair(search,q,r,qprec,rprec)
    return {"query_id":query_id,"candidate_id":candidate_id,
            "best_query_row":int(search.qids[q]),"best_ref_row":int(search.rids[r]),
            **dict(zip(MIRROR_COLUMNS,values))}


def save(rows,out):
    schema=pa.schema([("query_id",pa.string()),("candidate_id",pa.string()),
                      ("best_query_row",pa.int64()),("best_ref_row",pa.int64())]+
                     [(col,pa.float64()) for col in MIRROR_COLUMNS])
    path=Path(out)
    pq.write_table(pa.Table.from_pylist(rows,schema=schema),path.with_suffix(".partial"),compression="zstd")
    path.with_suffix(".partial").replace(path)
