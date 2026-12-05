"""Tiny text helpers shared by the embedder, the extractive generator and the evaluator."""
from __future__ import annotations

import re

STOPWORDS = frozenset(
    """a an the of to in on for and or is are was were be been being at by with from as it its this that these those
    what which who whom how when where why do does did can could should would may might will shall i you we they he she
    them their our your my me not no than then there here if into about per any all each also have has had much many
    tell please""".split()
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def stem(word: str) -> str:
    """Very light suffix stripping so 'borrowed'/'borrow' and 'fees'/'fee' match."""
    if word.isdigit():
        return word
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def tokenize(text: str, keep_stopwords: bool = False) -> list[str]:
    words = _TOKEN_RE.findall(text.lower())
    if not keep_stopwords:
        words = [w for w in words if w not in STOPWORDS]
    return [stem(w) for w in words]


_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[(\"'])")
_ABBREV_RE = re.compile(r"\b(Rs|No|Dr|Mr|Mrs|Ms|Prof|approx|vs|etc|e\.g|i\.e|Fig|Sec)\.", re.I)


def split_sentences(text: str) -> list[str]:
    """Sentence split that does not break after abbreviations such as 'Rs.' or 'No.'."""
    protected = _ABBREV_RE.sub(lambda m: m.group(0)[:-1] + "\u2024", text)  # one-dot leader as placeholder
    return [s.replace("\u2024", ".").strip() for s in _SENT_RE.split(protected) if s.strip()]
