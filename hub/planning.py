"""Planning data from the proposal (Sections 18, 21, 24, 25) - single source for the dashboard, report and slides."""
from __future__ import annotations

import math

# Figure 1 - roadmap (Section 18)
ROADMAP = [
    (1, "Study RAG, requirements, sample data", "Requirements, architecture sketch, sample dataset and repository"),
    (2, "PDF/DOCX extraction, cleaning, chunking", "Working document-ingestion pipeline"),
    (3, "Embeddings + FAISS index + metadata map", "Searchable vector index and retrieval demo"),
    (4, "Retrieval, answer generation, citations", "End-to-end Q&A prototype"),
    (5, "Streamlit dashboard + FastAPI integration", "Integrated dashboard prototype"),
    (6, "Test set, evaluation, latency logging", "Testing laboratory and first evaluation report"),
    (7, "Retrieval tuning, no-answer, auth, errors", "Hardened system and regression results"),
    (8, "Final tests, docs, user guide, demo", "Final application, report and demonstration"),
]

# Figure 2 - planned weekly effort split, % (Workstream A AI/Backend, Workstream B Dashboard/Testing/Docs)
EFFORT_A = [60, 85, 85, 80, 30, 35, 55, 40]
EFFORT_B = [100 - a for a in EFFORT_A]

# Figure 4 - qualitative risk matrix (Section 21): id, name, likelihood, impact, control
RISKS = [
    (1, "Poor PDF extraction", 3, 3, "Extraction checks, header/footer cleaning, error status per document"),
    (2, "Weak retrieval", 3, 4, "Tune chunk size/overlap and K against the fixed test set"),
    (3, "Unsupported answers", 2, 5, "Evidence-only answers, similarity threshold, abstention"),
    (4, "Confidential-data exposure", 1, 5, "Local processing, confidential guard, roles, audit log"),
    (5, "Limited laptop performance", 4, 3, "Small embedding model, small test collection, extractive mode"),
]


def risk_level(likelihood: int, impact: int) -> str:
    score = likelihood * impact
    return "high" if score >= 15 else "medium" if score >= 8 else "low"


def chunk_count(n_words: int, size: int, overlap: int) -> int:
    """Figure 3: chunks = ceil((N - overlap) / (size - overlap)); one chunk if the text fits in a single window."""
    if size <= overlap:
        raise ValueError("chunk size must be larger than overlap")
    if n_words <= size:
        return 1
    return math.ceil((n_words - overlap) / (size - overlap))


CHUNK_SIZES = [100, 150, 200, 300, 400, 500, 700]
