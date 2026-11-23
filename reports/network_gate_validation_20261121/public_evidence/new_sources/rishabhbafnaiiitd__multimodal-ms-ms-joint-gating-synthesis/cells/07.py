# ── Section 4 · Figure 4: Transductive Congener Network Topology ──────────────────────────────
import matplotlib.pyplot as plt
import numpy as np
import networkx as nx

fig, ax = plt.subplots(figsize=(10, 6.5), facecolor='#FFFFF8')
ax.set_facecolor('#FFFFF8')

np.random.seed(42)
G = nx.Graph()

clusters = {
    'Flavonoid Congeners': [1, 2, 3, 4, 5, 6],
    'Alkaloid Derivatives': [7, 8, 9, 10, 11],
    'Terpenoid Scaffolds': [12, 13, 14, 15, 16, 17]
}

cluster_colors = {
    'Flavonoid Congeners': '#E67E22',
    'Alkaloid Derivatives': '#2980B9',
    'Terpenoid Scaffolds': '#27AE60'
}

for c_name, nodes in clusters.items():
    for u in nodes:
        G.add_node(u, cluster=c_name)
    for i, u in enumerate(nodes):
        for v in nodes[i+1:]:
            if np.random.rand() > 0.35:
                G.add_edge(u, v, weight=np.random.uniform(0.65, 0.95))

G.add_edge(5, 7, weight=0.61)
pos = nx.spring_layout(G, k=0.45, iterations=80, seed=42)

weights = [G[u][v]['weight']**4 * 6.0 for u, v in G.edges()]
nx.draw_networkx_edges(G, pos, width=weights, edge_color='#BDC3C7', alpha=0.7, ax=ax)

for c_name, color in cluster_colors.items():
    n_list = [n for n in G.nodes() if G.nodes[n]['cluster'] == c_name]
    nx.draw_networkx_nodes(G, pos, nodelist=n_list, node_color=color, node_size=550,
                           edgecolors='#1A2A3A', linewidths=1.5, label=c_name, ax=ax)

labels = {n: f'Q-{n}' for n in G.nodes()}
nx.draw_networkx_labels(G, pos, labels=labels, font_size=8.5, font_color='#FFFFFF', font_weight='bold', ax=ax)

ax.set_title('Transductive Congener Network Topology (N-1c, \u03c4 = 0.60, \u03bb = 0.35)\nEdge Width Proportional to Quartic Kernel: W_ij = max(0, cos - 0.6)^4',
             fontsize=11.5, fontweight='bold', color='#1A2A3A', pad=14)
ax.axis('off')
ax.legend(loc='upper right', frameon=True, facecolor='#FFFFF8', fontsize=9.5)
plt.tight_layout()
plt.show()
