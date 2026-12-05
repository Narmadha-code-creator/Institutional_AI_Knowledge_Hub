"""Figures 1-4 of the proposal (re-created from hub/planning.py) plus an architecture diagram. Output: docs/figures/*.png"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import planning  # noqa: E402

OUT = ROOT / "docs" / "figures"
NAVY, TEAL, AMBER, GREY = "#1F3A5F", "#2A7F8E", "#E0A030", "#6B7280"
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False, "axes.spines.right": False})


def gantt():
    fig, ax = plt.subplots(figsize=(9, 4.2))
    for i, (wk, task, _) in enumerate(planning.ROADMAP):
        ax.barh(i, 1, left=wk - 1, color=TEAL if wk % 2 else NAVY, height=0.62)
        ax.text(wk - 0.5, i, f"Wk {wk}", ha="center", va="center", color="white", fontsize=8, fontweight="bold")
    ax.set_yticks(range(8), [t for _, t, _ in planning.ROADMAP], fontsize=8)
    ax.invert_yaxis()
    ax.set_xticks([i + 0.5 for i in range(8)], [f"W{i}" for i in range(1, 9)])
    ax.set_xlim(0, 8)
    ax.grid(axis="x", alpha=0.25)
    ax.set_title("8-week development roadmap (planned schedule)", color=NAVY, fontweight="bold", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / "fig1_roadmap.png", dpi=200)
    plt.close(fig)


def effort():
    fig, ax = plt.subplots(figsize=(9, 4))
    w = [f"W{i}" for i in range(1, 9)]
    ax.bar(w, planning.EFFORT_A, color=NAVY, label="Workstream A: AI / Backend")
    ax.bar(w, planning.EFFORT_B, bottom=planning.EFFORT_A, color=AMBER, label="Workstream B: Dashboard / Testing / Docs")
    for i, (a, b) in enumerate(zip(planning.EFFORT_A, planning.EFFORT_B)):
        ax.text(i, a / 2, f"{a}%", ha="center", va="center", color="white", fontsize=8)
        ax.text(i, a + b / 2, f"{b}%", ha="center", va="center", color="#333", fontsize=8)
    ax.set_ylabel("Share of weekly effort (%)")
    ax.set_ylim(0, 100)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2, frameon=False, fontsize=8)
    ax.set_title("Indicative effort split between the two workstreams (planning estimate)", color=NAVY, fontweight="bold", fontsize=11)
    fig.tight_layout()
    fig.savefig(OUT / "fig2_effort.png", dpi=200)
    plt.close(fig)


def chunks():
    sizes = planning.CHUNK_SIZES
    counts = [planning.chunk_count(50_000, s, 50) for s in sizes]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(sizes, counts, "o-", color=TEAL)
    for s, c in zip(sizes, counts):
        ax.annotate(str(c), (s, c), textcoords="offset points", xytext=(6, 6), fontsize=8)
    ax.set_xlabel("Chunk size (words)")
    ax.set_ylabel("Chunks to embed + index")
    ax.grid(alpha=0.25)
    ax.set_title("Chunk size vs index size\n(50,000 words, 50-word overlap)", color=NAVY, fontweight="bold", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "fig3_chunks.png", dpi=200)
    plt.close(fig)


def risk():
    fig, ax = plt.subplots(figsize=(5.4, 4.4))
    col = {"low": "#CFE6D6", "medium": "#F6E3B0", "high": "#F1BDBD"}
    for l in range(1, 6):
        for i in range(1, 6):
            ax.add_patch(Rectangle((l - 0.5, i - 0.5), 1, 1, color=col[planning.risk_level(l, i)], ec="white", lw=1.5))
    for rid, _, l, i, _ in planning.RISKS:
        ax.scatter([l], [i], s=420, color=NAVY, zorder=3)
        ax.text(l, i, str(rid), color="white", ha="center", va="center", fontweight="bold", fontsize=9, zorder=4)
    ax.set_xlim(0.5, 5.5)
    ax.set_ylim(0.5, 5.5)
    ax.set_xlabel("Likelihood (1 low - 5 high)")
    ax.set_ylabel("Impact (1 low - 5 high)")
    ax.set_title("Risk matrix (qualitative)", color=NAVY, fontweight="bold", fontsize=10)
    fig.text(0.02, 0.01, "1 PDF extraction  2 Weak retrieval  3 Unsupported answers  4 Confidential data  5 Laptop performance", fontsize=6.5, color=GREY)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(OUT / "fig4_risk.png", dpi=200)
    plt.close(fig)


def box(ax, x, y, w, h, text, fill, color="white", fs=8.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fill, ec="none"))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", color=color, fontsize=fs, fontweight="bold", wrap=True)


def arrow(ax, x1, y1, x2, y2):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=12, color=GREY, lw=1.4))


def architecture():
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5)
    ax.axis("off")
    box(ax, 0.2, 4.25, 9.6, 0.5, "Streamlit dashboard  ⇄  FastAPI  ⇄  service layer (roles, audit log, SQLite)", NAVY, fs=9)
    ax.text(0.2, 3.85, "INDEXING (administrator)", color=TEAL, fontweight="bold", fontsize=8.5)
    ing = ["Upload\nPDF / DOCX / TXT", "Extract text\n+ page / section", "Clean\n+ chunk (overlap)", "Embed (Sentence\nTransformers)", "Index\nFAISS + SQLite"]
    for i, t in enumerate(ing):
        x = 0.2 + i * 1.95
        box(ax, x, 2.75, 1.65, 0.85, t, TEAL, fs=8)
        if i:
            arrow(ax, x - 0.3, 3.17, x, 3.17)
    ax.text(0.2, 2.35, "QUESTION ANSWERING (any signed-in user)", color=AMBER, fontweight="bold", fontsize=8.5)
    qa = ["Question", "Embed\nquestion", "FAISS top-K\n+ role filter", "Grounded answer\n(evidence only)", "Citations\n+ abstention"]
    for i, t in enumerate(qa):
        x = 0.2 + i * 1.95
        box(ax, x, 1.25, 1.65, 0.85, t, AMBER, color="#222", fs=8)
        if i:
            arrow(ax, x - 0.3, 1.67, x, 1.67)
    box(ax, 0.2, 0.2, 9.6, 0.6, "Evaluation & logging: Recall@K · Precision@K · faithfulness · relevance · citations · latency · human review", GREY, fs=8.5)
    arrow(ax, 8.9, 1.2, 8.9, 0.85)
    fig.savefig(OUT / "architecture.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in (gantt, effort, chunks, risk, architecture):
        fn()
    print("figures written to", OUT)


if __name__ == "__main__":
    main()
