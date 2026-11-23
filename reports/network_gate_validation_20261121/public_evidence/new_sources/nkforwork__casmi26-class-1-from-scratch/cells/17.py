%%writefile experiments/library/prepare.py
"""Build a source-held-out Class 1 benchmark from the official raw train file."""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from curation.reference_index.content import VERSION, canonical_content

from adducts import SHIFTS

RAW_SHA = "9423f90ec08b941a9646b535bf0606183e86ff0c5a297978f5a70693d41bcd98"
NP = "enveda-np-examples"
COLS = """r.row_id, f.identity, r.adduct, lower(trim(r.ionization_mode)) AS ionization_mode,
          r.precursor_mz, r.ms2_mzs, r.ms2_normalized_intensities, r.num_peaks,
          r.ingest_lib, r.instrument_type, r.collision_energy_ev"""


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
