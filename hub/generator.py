"""Answer generation grounded in retrieved passages.

Backends
  extractive - selects the best-supporting sentences from the passages. No model, fully local,
               can only repeat what the documents say.
  ollama     - local LLM through Ollama (a remote Ollama host counts as remote).
  endpoint   - any OpenAI-compatible "approved model endpoint" (HUB_LLM_ENDPOINT / HUB_LLM_API_KEY / HUB_LLM_MODEL).

Confidentiality guard: a remote backend is used only when HUB_ALLOW_REMOTE_LLM=true AND none of the
retrieved passages belongs to a confidential / restricted document. Otherwise the answer is produced
locally in extractive mode, so confidential text is never sent to an external service.
"""
from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

from .config import Settings
from .textutils import split_sentences, tokenize

log = logging.getLogger(__name__)

NOT_FOUND = "NOT_FOUND"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

PROMPT = """You are an institutional knowledge assistant. Answer the QUESTION using ONLY the numbered PASSAGES.
Rules:
- Use only facts stated in the passages. Do not use outside knowledge.
- Cite the passages you used like [1] or [2][3] after each claim.
- Be concise (1-4 sentences).
- If the passages do not contain the answer, reply with exactly: {nf}

PASSAGES:
{passages}

QUESTION: {question}

ANSWER:"""


class Generator:
    def __init__(self, settings: Settings):
        self.s = settings

    # ------------------------------------------------------------------ info
    def is_remote(self) -> bool:
        if self.s.llm_backend == "endpoint":
            return True
        if self.s.llm_backend == "ollama":
            return (urlparse(self.s.ollama_url).hostname or "") not in LOCAL_HOSTS
        return False

    def label(self) -> str:
        if self.s.llm_backend == "ollama":
            return f"ollama:{self.s.ollama_model}"
        if self.s.llm_backend == "endpoint":
            return f"endpoint:{self.s.llm_model or 'unset'}"
        return "extractive"

    # ------------------------------------------------------------------ main entry
    def generate(self, question: str, hits: list[dict]) -> tuple[str, str]:
        """Return (answer text or NOT_FOUND, mode description)."""
        backend = self.s.llm_backend
        if backend not in ("ollama", "endpoint"):
            return self._extractive(question, hits), "extractive"
        if self.is_remote() and not self.s.remote_allowed:
            return self._extractive(question, hits), "extractive (remote model disabled: set HUB_ALLOW_REMOTE_LLM=true to allow)"
        if self.is_remote() and any(h.get("confidential") for h in hits):
            return self._extractive(question, hits), "extractive (confidential passages kept local)"
        try:
            text = self._ollama(question, hits) if backend == "ollama" else self._endpoint(question, hits)
            return text, self.label()
        except Exception as exc:
            log.warning("%s unavailable (%s); using extractive answer.", backend, exc)
            return self._extractive(question, hits), f"extractive ({backend} unavailable)"

    # ------------------------------------------------------------------ remote / LLM backends
    @staticmethod
    def _build_prompt(question: str, hits: list[dict]) -> str:
        passages = "\n\n".join(f"[{i}] ({h['document']}, {h['location']}) {h['text']}" for i, h in enumerate(hits, 1))
        return PROMPT.format(nf=NOT_FOUND, passages=passages, question=question)

    @staticmethod
    def _clean(text: str) -> str:
        text = (text or "").strip()
        return NOT_FOUND if (not text or NOT_FOUND in text) else text

    def _ollama(self, question: str, hits: list[dict]) -> str:
        import requests

        resp = requests.post(
            f"{self.s.ollama_url.rstrip('/')}/api/generate",
            json={"model": self.s.ollama_model, "prompt": self._build_prompt(question, hits), "stream": False,
                  "options": {"temperature": 0.1}},
            timeout=180,
        )
        resp.raise_for_status()
        return self._clean(resp.json().get("response", ""))

    def _endpoint(self, question: str, hits: list[dict]) -> str:
        import requests

        if not (self.s.llm_endpoint and self.s.llm_model):
            raise RuntimeError("HUB_LLM_ENDPOINT and HUB_LLM_MODEL must be set")
        headers = {"Content-Type": "application/json"}
        if self.s.llm_api_key:
            headers["Authorization"] = f"Bearer {self.s.llm_api_key}"
        resp = requests.post(
            f"{self.s.llm_endpoint.rstrip('/')}/chat/completions",
            headers=headers,
            json={"model": self.s.llm_model, "temperature": 0.1,
                  "messages": [{"role": "user", "content": self._build_prompt(question, hits)}]},
            timeout=120,
        )
        resp.raise_for_status()
        return self._clean(resp.json()["choices"][0]["message"]["content"])

    # ------------------------------------------------------------------ extractive
    def _extractive(self, question: str, hits: list[dict]) -> str:
        q_tokens = set(tokenize(question))
        if not q_tokens:
            return NOT_FOUND
        scored: list[tuple[float, int, int, str]] = []  # (coverage, passage_no, sentence_pos, sentence)
        for pno, h in enumerate(hits, 1):
            for pos, sent in enumerate(split_sentences(h["text"])):
                coverage = len(q_tokens & set(tokenize(sent))) / len(q_tokens)
                if coverage > 0:
                    scored.append((coverage, pno, pos, sent))
        if not scored:
            return NOT_FOUND
        scored.sort(key=lambda t: (-t[0], t[1], t[2]))  # best coverage first; ties -> higher-ranked passage
        best = scored[0][0]
        needed = 0.34 if len(q_tokens) > 2 else 0.5
        if best < needed:
            return NOT_FOUND  # best sentence covers too little of the question
        chosen = [t for t in scored if t[0] >= best - 0.15][:3]
        chosen.sort(key=lambda t: (t[1], t[2]))
        return " ".join(self._fmt(sent, pno) for _, pno, _, sent in chosen)

    @staticmethod
    def _fmt(sentence: str, pno: int) -> str:
        return f"{re.sub(r'[ \t\r\n]+', ' ', sentence).strip()} [{pno}]"
