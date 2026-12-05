"""Question answering: embed -> FAISS top-K -> permission/category filter -> grounded answer + citations."""
from __future__ import annotations

import re
import time

from .auth import can_access
from .config import Settings
from .db import Database
from .embeddings import Embedder
from .generator import NOT_FOUND, Generator
from .vector_store import VectorStore

NO_ANSWER_TEXT = "I could not find a supported answer in the approved documents."


def location_label(page: int | None, section: str | None) -> str:
    parts = []
    if page:
        parts.append(f"page {page}")
    if section:
        parts.append(f"section '{section}'")
    return ", ".join(parts) if parts else "document"


class QAEngine:
    def __init__(self, settings: Settings, db: Database, embedder: Embedder, store: VectorStore):
        self.s, self.db, self.embedder, self.store = settings, db, embedder, store
        self.generator = Generator(settings)
        self.min_score = float(settings.min_score) if settings.min_score else embedder.default_min_score

    def retrieve(self, question: str, user_role: str = "student", category: str | None = None, k: int | None = None) -> list[dict]:
        k = k or self.s.top_k
        if self.store.count == 0 or not question.strip():
            return []
        qvec = self.embedder.encode([question])[0]
        # over-fetch so permission / category filtering still leaves K results
        candidates = self.store.search(qvec, max(k * 8, 40))
        if not candidates:
            return []
        ids = [cid for cid, _ in candidates]
        marks = ",".join("?" * len(ids))
        rows = self.db.query(
            f"""SELECT c.id AS chunk_id, c.chunk_index, c.page, c.section, c.text,
                       d.id AS doc_id, d.name AS document, d.category, d.min_role, d.confidential
                FROM chunks c JOIN documents d ON d.id = c.doc_id
                WHERE c.id IN ({marks}) AND d.status = 'indexed'""",
            ids,
        )
        by_id = {r["chunk_id"]: r for r in rows}
        hits: list[dict] = []
        for cid, score in candidates:
            r = by_id.get(cid)
            if not r or not can_access(user_role, r["min_role"]):
                continue
            if category and category != "All" and r["category"] != category:
                continue
            r = dict(r, score=round(float(score), 4), location=location_label(r["page"], r["section"]))
            r["confidential"] = bool(r["confidential"]) or r["min_role"] != "student"
            hits.append(r)
            if len(hits) >= k:
                break
        return hits

    def answer(self, question: str, user_role: str = "student", category: str | None = None, k: int | None = None) -> dict:
        t0 = time.perf_counter()
        hits = self.retrieve(question, user_role, category, k)
        t1 = time.perf_counter()
        base = {
            "question": question,
            "sources": hits,
            "cited": [],
            "retrieval_ms": round((t1 - t0) * 1000, 1),
            "generation_ms": 0.0,
            "mode": "none",
            "top_score": hits[0]["score"] if hits else 0.0,
            "threshold": self.min_score,
        }
        if not hits or hits[0]["score"] < self.min_score:
            return {**base, "answer": NO_ANSWER_TEXT, "abstained": True, "latency_ms": base["retrieval_ms"],
                    "reason": "no passage above the similarity threshold" if hits else "no accessible documents matched"}
        text, mode = self.generator.generate(question, hits)
        t2 = time.perf_counter()
        base["generation_ms"] = round((t2 - t1) * 1000, 1)
        base["mode"] = mode
        total = round((t2 - t0) * 1000, 1)
        if text.strip() == NOT_FOUND:
            return {**base, "answer": NO_ANSWER_TEXT, "abstained": True, "latency_ms": total,
                    "reason": "retrieved passages do not contain the answer"}
        cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text) if 1 <= int(n) <= len(hits)})
        if not cited:  # model forgot to cite: attribute to the top passage rather than leave it unreferenced
            cited = [1]
        return {**base, "answer": text, "abstained": False, "cited": cited, "latency_ms": total, "reason": ""}
