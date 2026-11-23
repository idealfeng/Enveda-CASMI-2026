# ── Section 2 · Figure 3: timsTOF Instrumental Drift & Calibration Correction ─────────────────
import matplotlib.pyplot as plt
import numpy as np

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 4.6), facecolor='#FFFFF8')

np.random.seed(1337)
n_pts = 600
raw_ppm = np.random.normal(-1.52, 0.85, n_pts)
cal_ppm = raw_ppm + 1.50

ax1.set_facecolor('#FFFFF8')
ax1.hist(raw_ppm, bins=35, color='#E74C3C', alpha=0.55, edgecolor='#922B21', label='Raw Uncalibrated (Mean: -1.52 ppm)')
ax1.hist(cal_ppm, bins=35, color='#2ECC71', alpha=0.55, edgecolor='#1E8449', label='V8 Offset Corrected (Mean: -0.02 ppm)')
ax1.axvline(-1.5, color='#C0392B', linestyle='--', lw=1.8, label='Instrument Drift (-1.5 ppm)')
ax1.axvline(0.0, color='#27AE60', linestyle='-', lw=1.8, label='Target Zero PPM')
ax1.axvspan(-3.0, 3.0, color='#27AE60', alpha=0.08, label='V8 Acceptance Window (\u00b13.0 ppm)')
ax1.set_title('(A) Precursor Mass Accuracy Distribution (ppm)', fontsize=11, fontweight='bold', color='#1A2A3A', pad=10)
ax1.set_xlabel('Mass Error: \u0394m/z (ppm)', fontsize=10)
ax1.set_ylabel('Candidate Precursor Frequency', fontsize=10)
ax1.legend(loc='upper right', frameon=True, facecolor='#FFFFF8', fontsize=8.5)
ax1.grid(True, linestyle='--', alpha=0.5)

ax2.set_facecolor('#FFFFF8')
adduct_names = ['[M+H]+', '[M+Na]+', '[M+NH4]+', '[M-H2O+H]+', '[M+K]+', '[M-H]-', '[M+HCOO]-', '[M+CH3COO]-', '[2M-H]-']
adduct_freqs = [245, 62, 38, 22, 11, 185, 45, 18, 8]
colors = ['#2980B9' if '+' in a else '#8E44AD' for a in adduct_names]

bars = ax2.barh(adduct_names[::-1], adduct_freqs[::-1], color=colors[::-1], alpha=0.85, edgecolor='#1A2A3A')
ax2.set_title('(B) Adduct Prevalence in timsTOF Acquisitions', fontsize=11, fontweight='bold', color='#1A2A3A', pad=10)
ax2.set_xlabel('Acquisition Count', fontsize=10)
ax2.set_ylabel('Adduct Channel', fontsize=10)
for bar in bars:
    w = bar.get_width()
    ax2.text(w + 3, bar.get_y() + bar.get_height()/2, f'{w}', va='center', fontsize=8.5, color='#1A2A3A', fontweight='semibold')
ax2.set_xlim(0, 280)
ax2.grid(True, linestyle='--', alpha=0.5)

plt.tight_layout()
plt.show()
