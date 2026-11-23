# ── Section 5 · Figure 5: Complete 7-Stage Architectural Pipeline Flowchart ──────────────────
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(15.5, 7.2), facecolor='#FFFFF8')
ax.set_facecolor('#FFFFF8')
ax.set_xlim(0, 100)
ax.set_ylim(0, 100)
ax.axis('off')

stages = [
    (5, 70, 24, 20, 'Stage 1: timsTOF Calibration',
     '\u2022 Precursor m/z drift: -1.5 ppm\n\u2022 Window: \u00b13.0 ppm acceptance\n\u2022 10 Ionization Adduct Channels', '#2C3E50'),
    (38, 70, 24, 20, 'Stage 2: Dual Neural Backbone',
     '\u2022 25% Hypersphere: casmi-v1\n\u2022 75% Fragment Rel: v80\n\u2022 Isotropic Priors (0.12/0.12/0.12)', '#16A085'),
    (71, 70, 24, 20, 'Stage 3: Isomer Reranking',
     '\u2022 romanrozen v8 Isomer Scorer\n\u2022 Heavy-atom bond cleavage\n\u2022 In-list formula adjudication', '#2980B9'),
    (5, 25, 24, 20, 'Stage 4: Congener Network',
     '\u2022 N-1c Transductive Graph\n\u2022 Shared fragment cosine \u2265 0.60\n\u2022 Quartic Kernel (w^4), \u03bb = 0.35', '#8E44AD'),
    (38, 25, 24, 20, 'Stage 5: FR 3-25 & P5 Tail',
     '\u2022 FRNet learned fragment scorer\n\u2022 Ranks 1-2 locked byte-for-byte\n\u2022 P5 Engine 1 Tail Analogs', '#D35400'),
    (71, 25, 24, 20, 'Stage 6: Multi-Library Overlay',
     '\u2022 5 Reference ExtLibs + Train\n\u2022 High-gate: \u03c1 \u2265 0.80, k \u2265 4\n\u2022 InChIKey-14 Skeleton Protect', '#27AE60')
]

for x, y, w, h, title, desc, col in stages:
    box = FancyBboxPatch((x, y), w, h, boxstyle='round,pad=1.2', facecolor=col, edgecolor='#1A2A3A', alpha=0.92, lw=1.5)
    ax.add_patch(box)
    ax.text(x + w/2, y + h - 4.5, title, ha='center', va='center', fontsize=10, fontweight='bold', color='#FFFFFF')
    ax.text(x + 2, y + h/2 - 2.5, desc, ha='left', va='center', fontsize=8.5, color='#F2F4F4', linespacing=1.4)

arrow_kw = dict(arrowstyle='->', lw=2.2, color='#1A2A3A')
ax.annotate('', xy=(38, 80), xytext=(29, 80), arrowprops=arrow_kw)
ax.annotate('', xy=(71, 80), xytext=(62, 80), arrowprops=arrow_kw)
ax.annotate('', xy=(83, 45), xytext=(83, 70), arrowprops=arrow_kw)
ax.annotate('', xy=(62, 35), xytext=(71, 35), arrowprops=arrow_kw)
ax.annotate('', xy=(29, 35), xytext=(38, 35), arrowprops=arrow_kw)

out_box = FancyBboxPatch((35, 2), 30, 12, boxstyle='round,pad=0.8', facecolor='#F39C12', edgecolor='#1A2A3A', lw=1.5)
ax.add_patch(out_box)
ax.text(50, 8, 'Verified Submission File\n400 molecules · 25 unique candidates/row · 0 nulls',
        ha='center', va='center', fontsize=9.5, fontweight='bold', color='#FFFFFF')
ax.annotate('', xy=(50, 14), xytext=(50, 25), arrowprops=arrow_kw)

ax.set_title('End-to-End 7-Stage Dual-Neural, Transductive Congener Network & Multi-Library Synthesis Architecture',
             fontsize=12, fontweight='bold', color='#1A2A3A', pad=14)
plt.tight_layout()
plt.show()
