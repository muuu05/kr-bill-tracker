
"""V-06: Similar bill cluster visualizations."""

import csv
import math
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.patches import Circle

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "outputs/a06/bill_clusters.csv"
OUTPUT = ROOT / "outputs/v06"
OUTPUT.mkdir(parents=True, exist_ok=True)

COLORS = {
    "C001": "#3B5BDB",  # Blue
    "C002": "#0CA678",  # Teal
    "C003": "#7950F2",  # Purple
    "C004": "#F08C00",  # Orange
    "C005": "#E64980",  # Pink
}

clusters = defaultdict(list)

with INPUT.open(encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        clusters[row["cluster_id"]].append(row)

multi = {
    cid: bills
    for cid, bills in sorted(clusters.items())
    if len(bills) >= 2
}

ids = list(multi)
sizes = [len(multi[cid]) for cid in ids]

plt.rcParams.update({
    "font.family": "Malgun Gothic",
    "axes.unicode_minus": False,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})

# 1. Horizontal bar chart
fig, ax = plt.subplots(figsize=(10, 5.5))

bars = ax.barh(
    ids[::-1],
    sizes[::-1],
    color=[COLORS[cid] for cid in ids[::-1]],
    height=0.58,
)

for bar in bars:
    width = bar.get_width()
    ax.text(
        width + 0.4,
        bar.get_y() + bar.get_height() / 2,
        f"{int(width)}건",
        va="center",
        fontsize=11,
        fontweight="bold",
    )

ax.set_xlim(0, max(sizes) * 1.22)
ax.set_xlabel("법안 수", fontsize=11)
ax.set_title(
    "유사 법안 군집별 규모 비교",
    fontsize=17,
    fontweight="bold",
    loc="left",
    pad=20,
)
ax.grid(axis="x", alpha=0.15)
ax.set_axisbelow(True)

fig.tight_layout()
fig.savefig(OUTPUT / "cluster_sizes.png", dpi=220, bbox_inches="tight")
plt.close(fig)

# 2. Cluster membership network
# Edges indicate membership, NOT pairwise cosine similarity.
graph = nx.Graph()

centers = {
    "C001": (0.0, 0.0),
    "C002": (6.0, 3.0),
    "C003": (6.0, 0.0),
    "C004": (6.0, -3.0),
    "C005": (3.0, -5.0),
}

positions = {}
node_colors = []

for cid, bills in multi.items():
    center = centers[cid]
    hub = f"cluster:{cid}"
    graph.add_node(hub)
    positions[hub] = center

    count = len(bills)
    radius = 2.35 if count >= 20 else 1.05 if count >= 4 else 0.75

    for i, bill in enumerate(bills):
        node = f"bill:{bill['bill_id']}"
        graph.add_node(node)
        graph.add_edge(hub, node)

        angle = 2 * math.pi * i / count
        positions[node] = (
            center[0] + radius * math.cos(angle),
            center[1] + radius * math.sin(angle),
        )

fig, ax = plt.subplots(figsize=(14, 11))

for cid, bills in multi.items():
    center = centers[cid]
    color = COLORS[cid]
    hub = f"cluster:{cid}"
    nodes = [f"bill:{bill['bill_id']}" for bill in bills]

    radius = 2.35 if len(bills) >= 20 else 1.05 if len(bills) >= 4 else 0.75

    ax.add_patch(Circle(
        center,
        radius + 0.35,
        facecolor=color,
        alpha=0.055,
        edgecolor="none",
        zorder=0,
    ))

    nx.draw_networkx_edges(
        graph,
        positions,
        edgelist=[(hub, node) for node in nodes],
        edge_color=color,
        alpha=0.22,
        width=1.2,
        ax=ax,
    )

    nx.draw_networkx_nodes(
        graph,
        positions,
        nodelist=nodes,
        node_color=color,
        node_size=105,
        edgecolors="white",
        linewidths=0.8,
        ax=ax,
    )

    nx.draw_networkx_nodes(
        graph,
        positions,
        nodelist=[hub],
        node_color=color,
        node_size=1700,
        edgecolors="white",
        linewidths=2,
        ax=ax,
    )

    ax.text(
        center[0],
        center[1],
        cid,
        ha="center",
        va="center",
        fontsize=10,
        color="white",
        fontweight="bold",
        zorder=10,
    )

    ax.text(
        center[0],
        center[1] - radius - 0.55,
        f"{len(bills)}건",
        ha="center",
        fontsize=11,
        fontweight="bold",
        color=color,
    )

ax.set_title(
    "유사 법안 군집 소속 관계",
    fontsize=20,
    fontweight="bold",
    loc="left",
    pad=24,
)

ax.text(
    0.0,
    1.01,
    "큰 원: 군집 |  작은 원: 개별 법안  |  선: 군집 소속 관계",
    transform=ax.transAxes,
    fontsize=10,
    color="#666666",
)

ax.set_aspect("equal")
ax.autoscale_view()
ax.margins(0.13)
ax.axis("off")

fig.savefig(
    OUTPUT / "cluster_network.png",
    dpi=220,
    bbox_inches="tight",
)
plt.close(fig)

print(f"Total clusters: {len(clusters)}")
print(f"Multi-bill clusters: {len(multi)}")
print(f"Bills in multi-bill clusters: {sum(sizes)}")
print(f"Saved to: {OUTPUT}")
