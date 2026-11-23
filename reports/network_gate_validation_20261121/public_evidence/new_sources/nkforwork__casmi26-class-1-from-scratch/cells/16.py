%%writefile curation/reference_index/content.py
"""Conservative peak identity v1; never a statement of chemical equivalence."""
import hashlib
import numpy as np

VERSION = 'exp025-positive-sort-milli-maxnorm-v1'


def canonical_content(mzs, intensities):
    if mzs is None or intensities is None:
        return None, 'null_array'
    if len(mzs) != len(intensities):
        return None, 'length_mismatch'
    a = np.asarray(mzs, dtype=float)
    p = np.asarray(intensities, dtype=float)
    ok = np.isfinite(a) & np.isfinite(p) & (a > 0) & (p > 0)
    a, p = a[ok], p[ok]
    if not len(a):
        return None, 'no_positive_finite_peaks'
    # Do not allow an overflowing cast to generate a spurious shared hash.
    if np.any(a * 1000 >= np.iinfo(np.int64).max):
        return None, 'mass_quantization_overflow'
    ix = np.argsort(a, kind='stable')
    a, p = a[ix], p[ix]
    payload = (np.rint(a * 1000).astype('<i8').tobytes()
               + np.rint(p / p.max() * 1000).astype('<i8').tobytes())
    return hashlib.sha256(payload).hexdigest(), 'computed'
