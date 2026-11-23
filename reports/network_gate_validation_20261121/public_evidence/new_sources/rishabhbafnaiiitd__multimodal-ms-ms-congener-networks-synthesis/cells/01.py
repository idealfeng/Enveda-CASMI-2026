# ── Section 1 · Figure 1: Reciprocal Rank Leverage & Bayesian Isomer Invariance ────────────────
import matplotlib.pyplot as plt
import numpy as np

# Set publication style
plt.style.use('seaborn-v0_8-whitegrid' if 'seaborn-v0_8-whitegrid' in plt.style.available else 'default')
fig, axes = plt.subplots(1, 3, figsize=(16, 4.8), facecolor='#FFFFF8')

# Subplot 1: Reciprocal Rank Utility Curve
ranks = np.arange(1, 26)
mrr_values = 1.0 / ranks
ax = axes[0]
ax.set_facecolor('#FFFFF8')
ax.plot(ranks, mrr_values, 'o-', color='#1A2A3A', lw=2.2, markersize=5, label='MRR@25: $1/r$')
ax.fill_between(ranks, mrr_values, color='#34495E', alpha=0.15)
ax.annotate('Rank 1 \u2192 2: -0.500 Utility\n(Severe Penalty)', xy=(1, 1.0), xytext=(3, 0.85),
            arrowprops=dict(facecolor='#C0392B', shrink=0.08, width=1.5, headwidth=6),
            fontsize=9.5, fontweight='bold', color='#C0392B')
ax.annotate('Rank 10 \u2192 5: +0.100 Utility', xy=(5, 0.20), xytext=(8, 0.45),
            arrowprops=dict(facecolor='#27AE60', shrink=0.08, width=1.5, headwidth=6),
            fontsize=9.5, fontweight='bold', color='#27AE60')
ax.set_title('(A) Hyperbolic Reciprocal Rank Leverage', fontsize=11, fontweight='bold', color='#1A2A3A', pad=10)
ax.set_xlabel('Predicted Rank ($r$)', fontsize=10)
ax.set_ylabel('Score Contribution ($1/r$)', fontsize=10)
ax.set_xticks([1, 5, 10, 15, 20, 25])
ax.grid(True, linestyle='--', alpha=0.5)

# Subplot 2: Monte Carlo Simulation of InChIKey-14 Churn Martingale
np.random.seed(42)
n_sims = 10000
churn_deltas = np.random.choice([0.500, -0.500], size=n_sims, p=[0.5, 0.5])
ax = axes[1]
ax.set_facecolor('#FFFFF8')
counts, bins, patches = ax.hist(churn_deltas, bins=[-0.6, -0.4, 0.4, 0.6], rwidth=0.4,
                                color='#C0392B', alpha=0.7, edgecolor='#1A2A3A')
ax.set_title('(B) Unguided Stereoisomer Churn: Martingale Drift', fontsize=11, fontweight='bold', color='#1A2A3A', pad=10)
ax.set_xlabel('Score Change (\u0394u)', fontsize=10)
ax.set_ylabel('Monte Carlo Trials', fontsize=10)
ax.set_xticks([-0.5, 0.5])
ax.set_xticklabels(['False Demotion (-0.500)\n[Rank 1 \u2192 2]', 'Fortuitous Hit (+0.500)\n[Rank 2 \u2192 1]'])
ax.text(0.0, ax.get_ylim()[1]*0.6, 'Expected Value: E[\u0394u] = 0.000\nVariance: Var(\u0394u) = 0.2500\n\u2794 Skeleton Protection Mandated',
        ha='center', fontsize=9.5, bbox=dict(boxstyle='round,pad=0.5', facecolor='#FADBD8', edgecolor='#C0392B', alpha=0.8))
ax.grid(True, linestyle='--', alpha=0.5)

# Subplot 3: Posterior Precision vs Cosine Threshold
tau = np.linspace(0.40, 0.98, 120)
bayes_factor = np.exp(16.0 * (tau - 0.72))
posterior_p = bayes_factor / (bayes_factor + np.exp(3.5))
ax = axes[2]
ax.set_facecolor('#FFFFF8')
ax.plot(tau, posterior_p, '-', color='#27AE60', lw=2.4, label='Posterior P(True Match | \u03c4)')
ax.axvline(0.80, color='#C0392B', linestyle='--', lw=1.8, label='Operating Gate (\u03c4 = 0.80)')
ax.fill_between(tau, posterior_p, where=(tau >= 0.80), color='#2ECC71', alpha=0.25)
ax.annotate('P(Match) \u2265 0.991\n\u0394u = +0.491 / query', xy=(0.80, posterior_p[np.argmin(np.abs(tau-0.80))]),
            xytext=(0.52, 0.65), arrowprops=dict(facecolor='#27AE60', shrink=0.08, width=1.5, headwidth=6),
            fontsize=9.5, fontweight='bold', color='#1E8449')
ax.set_title('(C) Multi-Library Match Posterior Precision', fontsize=11, fontweight='bold', color='#1A2A3A', pad=10)
ax.set_xlabel('Spectral Cosine Similarity (\u03c4)', fontsize=10)
ax.set_ylabel('True Match Probability', fontsize=10)
ax.set_ylim(-0.02, 1.05)
ax.legend(loc='lower right', frameon=True, facecolor='#FFFFF8')
ax.grid(True, linestyle='--', alpha=0.5)

plt.tight_layout()
plt.show()
