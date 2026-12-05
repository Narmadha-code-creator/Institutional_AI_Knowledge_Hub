"""Vector index. FAISS (IndexFlatIP over L2-normalised vectors = cosine) with a NumPy fallback.

Vector ids are the SQLite chunk ids, so the index can be mapped back to document, page,
section and chunk without a second lookup table.
"""
from __future__ import annotations

import functools
import json
import threading
from pathlib import Path

import numpy as np

try:  # pragma: no cover - depends on environment
    import faiss  # type: ignore

    HAVE_FAISS = True
except Exception:  # pragma: no cover
    faiss = None
    HAVE_FAISS = False


class VectorStore:
    def __init__(self, index_dir: Path, dim: int, embedder_name: str):
        self.dir = Path(index_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.dim = dim
        self.embedder_name = embedder_name
        self.backend = "faiss" if HAVE_FAISS else "numpy"
        self.compatible = True  # False => stored index was built by a different embedder; rebuild needed
        self._meta_path = self.dir / "meta.json"
        self._faiss_path = self.dir / "faiss.index"
        self._npz_path = self.dir / "vectors.npz"
        self._lock = threading.RLock()
        self._reset_memory()
        self._load()

    # ------------------------------------------------------------------ internals
    def _reset_memory(self) -> None:
        if HAVE_FAISS:
            self.index = faiss.IndexIDMap2(faiss.IndexFlatIP(self.dim))
        else:
            self._ids = np.zeros((0,), dtype="int64")
            self._vecs = np.zeros((0, self.dim), dtype="float32")

    def _load(self) -> None:
        if not self._meta_path.exists():
            return
        meta = json.loads(self._meta_path.read_text())
        if meta.get("embedder") != self.embedder_name or meta.get("dim") != self.dim or meta.get("backend") != self.backend:
            self.compatible = False
            return
        if HAVE_FAISS and self._faiss_path.exists():
            self.index = faiss.read_index(str(self._faiss_path))
        elif not HAVE_FAISS and self._npz_path.exists():
            data = np.load(self._npz_path)
            self._ids, self._vecs = data["ids"], data["vecs"]

    # ------------------------------------------------------------------ public API
    @property
    def count(self) -> int:
        return int(self.index.ntotal) if HAVE_FAISS else int(len(self._ids))

    def reset(self) -> None:
        self._reset_memory()
        self.compatible = True
        self.save()

    def add(self, ids: list[int], vectors: np.ndarray) -> None:
        if len(ids) == 0:
            return
        vectors = np.ascontiguousarray(vectors, dtype="float32")
        id_arr = np.asarray(ids, dtype="int64")
        if HAVE_FAISS:
            self.index.add_with_ids(vectors, id_arr)
        else:
            self._ids = np.concatenate([self._ids, id_arr])
            self._vecs = np.vstack([self._vecs, vectors])

    def remove(self, ids: list[int]) -> None:
        if len(ids) == 0:
            return
        id_arr = np.asarray(ids, dtype="int64")
        if HAVE_FAISS:
            self.index.remove_ids(id_arr)
        else:
            keep = ~np.isin(self._ids, id_arr)
            self._ids, self._vecs = self._ids[keep], self._vecs[keep]

    def search(self, query_vec: np.ndarray, k: int) -> list[tuple[int, float]]:
        if self.count == 0:
            return []
        k = max(1, min(k, self.count))
        q = np.ascontiguousarray(query_vec.reshape(1, -1), dtype="float32")
        if HAVE_FAISS:
            scores, ids = self.index.search(q, k)
            return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i != -1]
        sims = self._vecs @ q[0]
        top = np.argsort(-sims)[:k]
        return [(int(self._ids[i]), float(sims[i])) for i in top]

    def save(self) -> None:
        if HAVE_FAISS:
            faiss.write_index(self.index, str(self._faiss_path))
        else:
            np.savez(self._npz_path, ids=self._ids, vecs=self._vecs)
        self._meta_path.write_text(
            json.dumps({"embedder": self.embedder_name, "dim": self.dim, "backend": self.backend})
        )


def _locked(fn):
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:  # FastAPI runs sync endpoints in a thread pool
            return fn(self, *args, **kwargs)

    return wrapper


for _name in ("reset", "add", "remove", "search", "save"):
    setattr(VectorStore, _name, _locked(getattr(VectorStore, _name)))
