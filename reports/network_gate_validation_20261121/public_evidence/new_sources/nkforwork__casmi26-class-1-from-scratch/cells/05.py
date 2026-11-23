%%writefile experiments/library/score.py
"""Compare a peak-rich representative per structure/adduct with all measured references."""
import argparse
import csv
import ctypes
import json
import os
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

MASS_WINDOW = 0.01
FRAGMENT_WINDOW = 0.015
ARMS = ("single", "multiple")


def prepare_peaks(table):
    """Pack finite positive peaks and normalize the square-root intensity vector."""
    offsets = [0]
    masses, weights = [], []
    for mzs, intensities in zip(table["ms2_mzs"], table["ms2_normalized_intensities"]):
        if not mzs.is_valid or not intensities.is_valid:
            masses.append(np.empty(0)); weights.append(np.empty(0))
            offsets.append(offsets[-1])
            continue
        mz = mzs.values.to_numpy().astype("float64", copy=False)
        intensity = intensities.values.to_numpy().astype("float64", copy=False)
        if len(mz) != len(intensity):
            raise ValueError("Unequal peak and intensity array lengths")
        keep = np.isfinite(mz) & np.isfinite(intensity) & (mz > 0) & (intensity > 0)
        mz, intensity = mz[keep], intensity[keep]
        order = np.argsort(mz, kind="stable")
        weight = np.sqrt(intensity[order])
        if len(weight):
            weight /= np.linalg.norm(weight)
        masses.append(mz[order])
        weights.append(weight)
        offsets.append(offsets[-1] + len(weight))
    return (np.concatenate(masses) if masses else np.empty(0),
            np.concatenate(weights) if weights else np.empty(0), np.array(offsets, dtype=np.int64))


def cosine_kernel(directory):
    path = Path(directory) / "cosine.so"
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O3", "-fPIC", "-shared",
                    str(Path(__file__).with_name("cosine.cpp")), "-o", str(path)], check=True)
    fn = ctypes.CDLL(str(path)).score_window
    f64 = np.ctypeslib.ndpointer("float64", ndim=1, flags="C_CONTIGUOUS")
    i64 = np.ctypeslib.ndpointer("int64", ndim=1, flags="C_CONTIGUOUS")
    fn.argtypes = [f64, f64, ctypes.c_int64, f64, f64, i64, i64, ctypes.c_int64, ctypes.c_double, f64, i64]
    fn.restype = None
    return fn


class Search:
    """Same-polarity mass lookup and maximum direct cosine over observed pairs."""
    def __init__(self, queries, refs, kernel):
        self.kernel = kernel
        self.qpeak, self.qweight, self.qoff = prepare_peaks(queries)
        self.rpeak, self.rweight, self.roff = prepare_peaks(refs)
        self.qids, self.rids = (t["row_id"].to_numpy().astype(np.int64) for t in (queries, refs))
        if (len(set(self.qids)) != len(self.qids) or len(set(self.rids)) != len(self.rids)
                or not set(self.qids).isdisjoint(self.rids)):
            raise ValueError("Expected unique, disjoint source row IDs")
        self.rkey = refs["identity"].to_pylist()
        self.qmass, rmass = (t["mass"].to_numpy() for t in (queries, refs))
        self.qmode, rmode = (np.asarray(t["ionization_mode"].to_pylist(), dtype=object) for t in (queries, refs))
        self.by_mode = {}
        self.masses = {}
        for mode in ("positive", "negative"):
            rows = np.flatnonzero((rmode == mode) & np.isfinite(rmass))
            self.by_mode[mode] = rows[np.argsort(rmass[rows], kind="stable")]
            self.masses[mode] = rmass[self.by_mode[mode]]

    def pairs(self, query_rows):
        for q in query_rows:
            mode, mass = self.qmode[q], self.qmass[q]
            if mode not in self.by_mode or not np.isfinite(mass):
                continue
            index = self.masses[mode]
            lo = np.searchsorted(index, mass - MASS_WINDOW, side="left")
            hi = np.searchsorted(index, mass + MASS_WINDOW, side="right")
            rows = self.by_mode[mode][lo:hi]
            peaks = slice(self.qoff[q], self.qoff[q+1])
            mz, weight = self.qpeak[peaks], self.qweight[peaks]
            scores, counts = np.empty(len(rows)), np.empty(len(rows), dtype=np.int64)
            self.kernel(mz, weight, len(mz), self.rpeak, self.rweight, self.roff, rows, len(rows),
                        FRAGMENT_WINDOW, scores, counts)
            for r, score, count in zip(rows, scores, counts):
                yield r, self.rkey[r], (float(score), -int(self.qids[q]), -int(self.rids[r]), int(count))


def keep_best(hits, ident, value):
    if value[0] > 0 and (ident not in hits or value > hits[ident]):
        hits[ident] = value


def rank_candidates(hits):
    return sorted(hits, key=lambda ident: (-hits[ident][0], ident))
