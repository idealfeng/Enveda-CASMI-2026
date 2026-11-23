# ── Section 2 · Figure 2: High-Resolution MS/MS Spectral Mirror Plot ─────────────────────────
import matplotlib.pyplot as plt
import numpy as np

fig, ax = plt.subplots(figsize=(14, 5.2), facecolor='#FFFFF8')
ax.set_facecolor('#FFFFF8')

mzs = np.array([91.054, 119.049, 137.023, 153.018, 179.034, 271.060, 287.055, 301.034, 433.076, 449.108])
query_int = np.array([0.18, 0.35, 0.42, 0.88, 0.65, 0.22, 1.00, 0.45, 0.12, 0.08])
ref_int = np.array([0.15, 0.38, 0.40, 0.92, 0.62, 0.20, 1.00, 0.48, 0.10, 0.09])

noise_query_mzs = np.array([165.05, 245.10])
noise_query_int = np.array([0.08, 0.05])
noise_ref_mzs = np.array([211.08, 385.12])
noise_ref_int = np.array([0.06, 0.04])

# Plot head-to-tail spectrum
ax.vlines(mzs, 0, query_int, color='#27AE60', lw=2.4, label='Matched Fragment Peaks (\u00b110 ppm)')
ax.vlines(noise_query_mzs, 0, noise_query_int, color='#7F8C8D', lw=1.5, linestyle=':', label='Unmatched Query Peaks')

ax.vlines(mzs, 0, -ref_int, color='#2980B9', lw=2.4, label='Matched Reference Peaks (ExtLib2)')
ax.vlines(noise_ref_mzs, 0, -noise_ref_int, color='#BDC3C7', lw=1.5, linestyle=':', label='Unmatched Reference Peaks')

for mz, val in zip(mzs[[3, 4, 6, 7]], query_int[[3, 4, 6, 7]]):
    ax.text(mz, val + 0.04, f'{mz:.2f}', ha='center', va='bottom', fontsize=8.5, color='#1A2A3A', fontweight='semibold')

for mz, val in zip(mzs[[3, 4, 6, 7]], ref_int[[3, 4, 6, 7]]):
    ax.text(mz, -val - 0.06, f'{mz:.2f}', ha='center', va='top', fontsize=8.5, color='#1A2A3A', fontweight='semibold')

ax.axhline(0, color='#1A2A3A', lw=1.2)
ax.set_ylim(-1.25, 1.25)
ax.set_xlim(60, 480)
ax.set_xlabel('Mass-to-Charge Ratio ($m/z$)', fontsize=10.5, labelpad=8)
ax.set_ylabel('Normalized Intensity\n[Reference \u2190 \u2500\u2500 0 \u2500\u2500\u2192 Query]', fontsize=10, labelpad=10)
ax.set_title('High-Resolution Tandem MS/MS Mirror Plot: Query Spectrum vs. ExtLib2 Reference Hit\nModified Cosine Similarity: \u03c1 = 0.984 · Matched Peaks: k = 10 · Adduct: [M+H]+',
             fontsize=11.5, fontweight='bold', color='#1A2A3A', pad=12)

ax.text(450, 0.95, 'Query: Unknown timsTOF Acquisition', ha='right', fontsize=9.5, fontweight='bold', color='#27AE60')
ax.text(450, -0.95, 'Reference: Authenticated ExtLib Standard', ha='right', fontsize=9.5, fontweight='bold', color='#2980B9')

ax.legend(loc='upper left', frameon=True, facecolor='#FFFFF8', fontsize=9)
ax.grid(True, linestyle='--', alpha=0.4)
plt.tight_layout()
plt.show()
