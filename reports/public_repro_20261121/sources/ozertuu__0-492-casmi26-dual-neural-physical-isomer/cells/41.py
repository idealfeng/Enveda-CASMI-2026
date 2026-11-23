# ===== Sovereign Telemetry Audit & Metric Verification =====
import os, glob, pandas as pd
from pathlib import Path
from rdkit import Chem, RDLogger
RDLogger.DisableLog('rdApp.*')

sub_file = Path('/kaggle/working/submission.csv')
assert sub_file.is_file(), "submission.csv was not generated!"

df_final = pd.read_csv(sub_file, dtype=str, keep_default_na=False)
print("=== SOVEREIGN HEALTH AUDIT ===")
print(f"Total Rows: {len(df_final)}")
print(f"Columns: {list(df_final.columns)}")
assert list(df_final.columns) == ['molecule_id', 'smiles'], "Columns must be exactly ['molecule_id', 'smiles']"

lengths = df_final['smiles'].apply(lambda s: len([x for x in s.split(';') if x]))
print(f"Candidate count min: {lengths.min()}, max: {lengths.max()}, mean: {lengths.mean():.1f}")
assert lengths.min() >= 1, "At least 1 candidate per row required"
assert lengths.max() <= 25, "Maximum 25 candidates per row permitted"

dups = df_final['smiles'].apply(lambda s: len([x for x in s.split(';') if x]) != len(set([x for x in s.split(';') if x]))).sum()
print(f"Rows with intra-list duplicate SMILES: {dups}")
assert dups == 0, "Duplicate SMILES found inside a row!"

print("=== ALL INTEGRITY CHECKS PASSED: READY FOR COMPETITION EVALUATION ===")
