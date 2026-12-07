"""Generate the two figures for rag-studio.tex (requires matplotlib).

Figure 1 uses ONLY the frozen BEIR SciFact artifact values
(benchmarks/results/scifact-results.json). Figure 2 is a schematic of the
implemented system layers. Run: python paper/make_figures.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

OUT = Path(__file__).parent / "figures"
OUT.mkdir(exist_ok=True)

# ---------------------------------------------------------------- SciFact chart
methods = ["BM25", "Dense\n(bge-small)", "Hybrid\nRRF, k=60"]
ndcg = [0.6481, 0.7215, 0.7029]
ndcg_lo = [0.603, 0.679, 0.658]
ndcg_hi = [0.694, 0.765, 0.748]
recall100 = [0.8659, 0.9550, 0.9650]

fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.9))
ax = axes[0]
bars = ax.bar(methods, ndcg, color=["#8da9c4", "#2e6da4", "#4c956c"], width=0.62)
ax.errorbar(
    methods,
    ndcg,
    yerr=[[v - lo for v, lo in zip(ndcg, ndcg_lo)], [hi - v for v, hi in zip(ndcg, ndcg_hi)]],
    fmt="none",
    ecolor="#333333",
    capsize=4,
    linewidth=1.1,
)
for bar, v in zip(bars, ndcg, strict=True):
    ax.text(bar.get_x() + bar.get_width() / 2, v + 0.018, f"{v:.4f}", ha="center", fontsize=8)
ax.set_ylabel("nDCG@10 (95% bootstrap CI)")
ax.set_ylim(0, 0.88)
ax.set_title("(a) BEIR SciFact nDCG@10", fontsize=10)
ax.tick_params(labelsize=8.5)
ax.spines[["top", "right"]].set_visible(False)

ax = axes[1]
bars = ax.bar(methods, recall100, color=["#8da9c4", "#2e6da4", "#4c956c"], width=0.62)
for bar, v in zip(bars, recall100, strict=True):
    ax.text(bar.get_x() + bar.get_width() / 2, v + 0.015, f"{v:.4f}", ha="center", fontsize=8)
ax.set_ylabel("Recall@100")
ax.set_ylim(0, 1.12)
ax.set_title("(b) BEIR SciFact Recall@100", fontsize=10)
ax.tick_params(labelsize=8.5)
ax.spines[["top", "right"]].set_visible(False)

fig.tight_layout()
fig.savefig(OUT / "scifact.pdf")
fig.savefig(OUT / "scifact.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- architecture
fig, ax = plt.subplots(figsize=(7.4, 4.4))
ax.set_xlim(0, 10)
ax.set_ylim(0, 6)
ax.axis("off")


def box(x, y, w, h, title, body="", fc="#eef3f8", ec="#2e6da4"):
    ax.add_patch(
        FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.06", fc=fc, ec=ec, lw=1.1)
    )
    ax.text(x + w / 2, y + h - 0.32, title, ha="center", va="center", fontsize=9, weight="bold")
    if body:
        ax.text(x + w / 2, y + h / 2 - 0.22, body, ha="center", va="center", fontsize=7.8)


def arrow(x1, y1, x2, y2):
    ax.add_patch(
        FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=12, color="#333333")
    )


box(2.6, 5.05, 4.8, 0.85, "React SPA (apps/web)", "chat · pipelines · eval lab · insights · graph")
box(
    0.4,
    3.55,
    9.2,
    1.15,
    "FastAPI platform (src/rag_studio)",
    "auth/workspaces · providers · ingestion · retrieval+RAG · traces\n"
    "evaluation lab · agents · knowledge graph · knowledge intelligence · developer APIs",
    fc="#e8f3ec",
    ec="#4c956c",
)
box(
    0.4,
    2.15,
    4.4,
    1.05,
    "PostgreSQL + pgvector (Docker)",
    "29-table schema · jobs · traces\nSQLite + local_exact (local dev)",
)
box(
    5.2,
    2.15,
    4.4,
    1.05,
    "Vector adapters",
    "local_exact · pgvector · Qdrant · FAISS",
)
box(
    1.4,
    0.45,
    7.2,
    1.3,
    "Frozen measured core (src/grounded)",
    "immutable historical evidence — BM25 · dense · RRF fusion · chunking\ncitation validation · evaluation metrics · claim-level evidence map",
    fc="#fdf3e7",
    ec="#c97b2d",
)
arrow(5.0, 5.05, 5.0, 4.72)
arrow(4.2, 3.55, 2.4, 3.22)
arrow(5.8, 3.55, 7.2, 3.22)
arrow(5.0, 2.15, 5.0, 1.78)
ax.text(
    5.0,
    1.92,
    "imports (read-only)",
    ha="center",
    fontsize=7.5,
    style="italic",
    bbox=dict(fc="white", ec="none", pad=1),
)
fig.savefig(OUT / "architecture.pdf", bbox_inches="tight")
fig.savefig(OUT / "architecture.png", dpi=200, bbox_inches="tight")
plt.close(fig)

print(f"figures written to {OUT}")
