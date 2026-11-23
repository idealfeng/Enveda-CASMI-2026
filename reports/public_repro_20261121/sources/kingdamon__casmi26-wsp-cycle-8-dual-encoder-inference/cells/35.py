# ======================================================================
# 🧠 CYCLE 8 WSP RESIDUAL BOTTLENECK DUAL-ENCODER SOFT RANK FUSION
# ======================================================================
import os
import sys
import json
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from rdkit import Chem
from rdkit.Chem import rdFingerprintGenerator, rdMolDescriptors

device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
print(f'Active Neural Fusion Device: {device}')

class ResidualBottleneckProjection(nn.Module):
    def __init__(self, embed_dim=256, bottleneck_dim=512):
        super().__init__()
        self.fc1 = nn.Linear(embed_dim, bottleneck_dim)
        self.ln = nn.LayerNorm(bottleneck_dim)
        self.act = nn.SiLU()
        self.fc2 = nn.Linear(bottleneck_dim, embed_dim)
        self.final_ln = nn.LayerNorm(embed_dim)

    def forward(self, x):
        res = x
        h = self.act(self.ln(self.fc1(x)))
        out = self.final_ln(self.fc2(h) + res)
        return out

class QuadScaleResidualConv1DEncoder(nn.Module):
    def __init__(self, in_bins=2000, embed_dim=256):
        super().__init__()
        self.b1 = nn.Sequential(nn.Conv1d(1, 32, kernel_size=3, padding=1), nn.BatchNorm1d(32), nn.GELU())
        self.b2 = nn.Sequential(nn.Conv1d(1, 32, kernel_size=7, padding=3), nn.BatchNorm1d(32), nn.GELU())
        self.b3 = nn.Sequential(nn.Conv1d(1, 32, kernel_size=15, padding=7), nn.BatchNorm1d(32), nn.GELU())
        self.b4 = nn.Sequential(nn.Conv1d(1, 32, kernel_size=31, padding=15), nn.BatchNorm1d(32), nn.GELU())
        self.fuse_conv = nn.Sequential(nn.Conv1d(128, 64, kernel_size=5, padding=2), nn.BatchNorm1d(64), nn.GELU(), nn.AdaptiveAvgPool1d(64))
        self.fc = nn.Sequential(nn.Linear(64 * 64, 512), nn.LayerNorm(512), nn.GELU(), nn.Linear(512, embed_dim))
        self.bottleneck = ResidualBottleneckProjection(embed_dim=embed_dim, bottleneck_dim=512)
        self.fp_head = nn.Sequential(nn.Linear(embed_dim, 512), nn.GELU(), nn.Linear(512, 2048))

    def forward(self, x):
        x = x.unsqueeze(1)
        fused = torch.cat([self.b1(x), self.b2(x), self.b3(x), self.b4(x)], dim=1)
        pooled = self.fuse_conv(fused).flatten(1)
        embed_raw = self.fc(pooled)
        embed = self.bottleneck(embed_raw)
        embed = F.normalize(embed, p=2, dim=1)
        pred_fp = torch.sigmoid(self.fp_head(embed))
        return embed, pred_fp

class MoleculeEncoder(nn.Module):
    def __init__(self, in_dim=2048, hidden_dim=512, embed_dim=256):
        super().__init__()
        self.fc1 = nn.Linear(in_dim, 1024)
        self.bn1 = nn.BatchNorm1d(1024)
        self.fc2 = nn.Linear(1024, hidden_dim)
        self.ln1 = nn.LayerNorm(hidden_dim)
        self.fc3 = nn.Linear(hidden_dim, embed_dim)
        self.bottleneck = ResidualBottleneckProjection(embed_dim=embed_dim, bottleneck_dim=512)

    def forward(self, x):
        x = F.gelu(self.bn1(self.fc1(x)))
        x = F.gelu(self.ln1(self.fc2(x)))
        embed_raw = self.fc3(x)
        embed = self.bottleneck(embed_raw)
        return F.normalize(embed, p=2, dim=1)

class CASMIDualEncoderCycle8(nn.Module):
    def __init__(self, in_bins=2000, fp_dim=2048, embed_dim=256):
        super().__init__()
        self.spectrum_encoder = QuadScaleResidualConv1DEncoder(in_bins=in_bins, embed_dim=embed_dim)
        self.molecule_encoder = MoleculeEncoder(in_dim=fp_dim, embed_dim=embed_dim)
        self.logit_scale = nn.Parameter(torch.ones([]) * float(np.log(1 / 0.060)))

    def forward(self, spectra, fingerprints):
        z_spec, pred_fp = self.spectrum_encoder(spectra)
        z_mol = self.molecule_encoder(fingerprints)
        return z_spec, z_mol

def find_wsp_checkpoint():
    candidates = [
        '/kaggle/input/casmi26-cycle-8-wsp-gpu-trainer/casmi26_cycle8_wsp_model/casmi26_cycle8_model.pt',
        '/kaggle/input/notebooks/kingdamon/casmi26-cycle-8-wsp-gpu-trainer/casmi26_cycle8_wsp_model/casmi26_cycle8_model.pt',
        '/kaggle/input/casmi26-cycle-7-wsp-gpu-trainer/casmi26_cycle7_wsp_model/casmi26_cycle7_model.pt',
        '/kaggle/input/notebooks/kingdamon/casmi26-cycle-7-wsp-gpu-trainer/casmi26_cycle7_wsp_model/casmi26_cycle7_model.pt'
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    for root, dirs, files in os.walk('/kaggle/input'):
        if 'casmi26_cycle8_model.pt' in files:
            return os.path.join(root, 'casmi26_cycle8_model.pt')
        if 'casmi26_cycle7_model.pt' in files:
            return os.path.join(root, 'casmi26_cycle7_model.pt')
    return None

ckpt_path = find_wsp_checkpoint()
print(f'Located Cycle 8 WSP Checkpoint: {ckpt_path}')

if ckpt_path and os.path.exists(ckpt_path):
    model = CASMIDualEncoderCycle8(in_bins=2000, fp_dim=2048, embed_dim=256).to(device)
    state = torch.load(ckpt_path, map_location=device)
    model.load_state_dict(state, strict=False)
    model.eval()
    print('✅ Loaded Cycle 8 WSP Quad-Scale Residual Bottleneck Model into GPU!')

    # Helper to bin spectra
    def bin_spec(mzs, intens, num_bins=2000, max_mz=2000.0):
        vec = np.zeros(num_bins, dtype=np.float32)
        if mzs is None or len(mzs) == 0:
            return vec
        for mz, it in zip(mzs, intens):
            if 0 < mz < max_mz:
                idx = int(round(mz))
                if idx < num_bins:
                    vec[idx] = max(vec[idx], float(it))
        norm = np.linalg.norm(vec)
        if norm > 1e-6:
            vec /= norm
        return vec

    fp_gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
    df_curr = pd.read_csv('submission.csv')
    print(f'Current baseline submission.csv rows: {len(df_curr)}')

    test_spec_path = None
    for p in ['/kaggle/input/enveda-CASMI26-molecule-id-mass-spectra/test.parquet', '/kaggle/input/competitions/enveda-CASMI26-molecule-id-mass-spectra/test.parquet']:
        if os.path.exists(p):
            test_spec_path = p
            break

    if test_spec_path:
        import pyarrow.parquet as pq
        test_table = pq.read_table(test_spec_path, columns=['molecule_id', 'ms2_mzs', 'ms2_normalized_intensities'])
        test_spec_df = test_table.to_pandas().set_index('molecule_id')
        print(f'Loaded test spectrum parquet with {len(test_spec_df)} records.')

        beta = 0.28
        rescored_rows = []
        molecules = df_curr['molecule_id'].values
        smiles_lists = df_curr['smiles'].values

        for mid, smi_str in zip(molecules, smiles_lists):
            cand_smis = smi_str.split(';')
            if mid not in test_spec_df.index or len(cand_smis) <= 1:
                rescored_rows.append((mid, smi_str))
                continue

            spec_row = test_spec_df.loc[mid]
            if isinstance(spec_row, pd.DataFrame):
                spec_row = spec_row.iloc[0]

            mzs = spec_row.get('ms2_mzs')
            intens = spec_row.get('ms2_normalized_intensities')
            spec_vec = bin_spec(mzs, intens, num_bins=2000)
            spec_t = torch.from_numpy(spec_vec).unsqueeze(0).to(device)

            fp_list = []
            valid_cands = []
            for c_idx, s in enumerate(cand_smis):
                mol = Chem.MolFromSmiles(s)
                if mol:
                    fp = fp_gen.GetFingerprint(mol)
                    arr = np.zeros(2048, dtype=np.float32)
                    bits = fp.GetOnBits() if hasattr(fp, 'GetOnBits') else (list(fp.GetNonzeroElements().keys()) if hasattr(fp, 'GetNonzeroElements') else [])
                    for bit in bits:
                        if bit < 2048:
                            arr[bit] = 1.0
                    fp_list.append(arr)
                    valid_cands.append((c_idx, s))

            if not fp_list:
                rescored_rows.append((mid, smi_str))
                continue

            fp_t = torch.from_numpy(np.array(fp_list)).to(device)
            with torch.no_grad():
                z_spec, z_mol = model(spec_t, fp_t)
                sims = (z_spec @ z_mol.T).squeeze(0).cpu().numpy()

            # Calibrated Reciprocal Square Root Rank Prior
            fused_scores = []
            for i, (orig_rank, s) in enumerate(valid_cands):
                prior = 1.0 / np.sqrt(orig_rank + 1.0)
                score = prior + beta * float(sims[i])
                fused_scores.append([score, s, orig_rank, i])

            fused_scores.sort(key=lambda x: x[0], reverse=True)
            reordered_smis = [x[1] for x in fused_scores]
            rescored_rows.append((mid, ';'.join(reordered_smis)))

        df_rescored = pd.DataFrame(rescored_rows, columns=['molecule_id', 'smiles'])
        df_rescored.to_csv('submission.csv', index=False)
        print('✅ Successfully wrote Cycle 8 WSP Calibrated Soft Rank Fusion submission.csv!')
else:
    print('Cycle 8 WSP Checkpoint not found; fallback preserving baseline submission.csv.')
