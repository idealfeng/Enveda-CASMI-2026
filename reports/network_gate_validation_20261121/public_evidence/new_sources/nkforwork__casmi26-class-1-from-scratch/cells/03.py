%%writefile experiments/library/adducts.py
"""Neutral-mass corrections used by the validation and inference search."""

# Monoisotopic mass increments for the ten singly charged test adducts.
P, WATER = 1.007276466621, 18.010564684
SHIFTS = {"[M+H]+": P, "[M-H]-": -P, "[M+NH4]+": 18.033823,
          "[M+Na]+": 22.989218, "[M+K]+": 38.963158, "[M-H2O+H]+": P-WATER,
          "[M-2H2O+H]+": P-2*WATER, "[M-H2O-H]-": -P-WATER,
          "[M+CH2O2-H]-": 44.998203533, "[M+Cl]-": 34.969402}
