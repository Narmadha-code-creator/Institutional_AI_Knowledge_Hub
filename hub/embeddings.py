"""Embedding backends.

* SBertEmbedder  - Sentence Transformers (the real thing; used by default when installed).
* HashingEmbedder - dependency-light lexical vectors. Development / CI fallback ONLY, so the
  pipeline can be exercised without downloading a model. It is not a semantic model.
"""
from __future__ import annotations

import logging

import numpy as np

from .config import Settings
from .textutils import tokenize

log = logging.getLogger(__name__)


class Embedder:
    name: str = "base"
    dim: int = 0
    default_min_score: float = 0.3

    def encode(self, texts: list[str]) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError


class SBertEmbedder(Embedder):
    default_min_score = 0.30

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # imported lazily

        self.model = SentenceTransformer(model_name)
        self.name = f"sbert:{model_name}"
        self.dim = int(self.model.get_sentence_embedding_dimension())

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype="float32")
        vecs = self.model.encode(
            texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True
        )
        return np.asarray(vecs, dtype="float32")


class HashingEmbedder(Embedder):
    default_min_score = 0.12

    def __init__(self, n_features: int = 4096):
        from sklearn.feature_extraction.text import HashingVectorizer

        def analyzer(doc: str) -> list[str]:
            toks = tokenize(doc)
            return toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]

        self.vec = HashingVectorizer(
            n_features=n_features, analyzer=analyzer, alternate_sign=False, norm=None
        )
        self.name = f"hashing:{n_features}"
        self.dim = n_features

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype="float32")
        mat = self.vec.transform(texts).toarray().astype("float32")
        mat = np.log1p(mat)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return mat / norms


def make_embedder(settings: Settings) -> Embedder:
    backend = settings.embed_backend.lower()
    if backend == "hashing":
        return HashingEmbedder()
    try:
        return SBertEmbedder(settings.embed_model)
    except Exception as exc:  # ImportError, offline model download failure, ...
        if backend == "sbert":
            raise
        log.warning(
            "Sentence Transformers unavailable (%s). Falling back to the lexical hashing embedder - "
            "install requirements.txt for real semantic search.",
            exc,
        )
        return HashingEmbedder()
