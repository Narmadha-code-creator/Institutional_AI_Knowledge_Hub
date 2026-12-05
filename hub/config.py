"""Central configuration. Values come from environment variables or a local .env file."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("HUB_DATA_DIR", str(ROOT / "data"))))
    # Embeddings: "auto" (Sentence Transformers, falls back to hashing), "sbert", or "hashing" (dev/test only)
    embed_backend: str = field(default_factory=lambda: _env("HUB_EMBED_BACKEND", "auto"))
    embed_model: str = field(default_factory=lambda: _env("HUB_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
    chunk_words: int = field(default_factory=lambda: int(_env("HUB_CHUNK_WORDS", "150")))
    chunk_overlap: int = field(default_factory=lambda: int(_env("HUB_CHUNK_OVERLAP", "30")))
    top_k: int = field(default_factory=lambda: int(_env("HUB_TOP_K", "4")))
    # Minimum cosine similarity for the best passage; below it the assistant abstains.
    # Empty = use the embedder's own default.
    min_score: str = field(default_factory=lambda: _env("HUB_MIN_SCORE", ""))
    # Answer generation: "extractive" (no model, always local) or "ollama" (local LLM)
    llm_backend: str = field(default_factory=lambda: _env("HUB_LLM_BACKEND", "extractive"))
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: _env("OLLAMA_MODEL", "llama3.2:3b"))
    # "endpoint" = OpenAI-compatible approved model endpoint (Groq, Azure OpenAI, a private server, ...)
    llm_endpoint: str = field(default_factory=lambda: _env("HUB_LLM_ENDPOINT", ""))
    llm_api_key: str = field(default_factory=lambda: _env("HUB_LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: _env("HUB_LLM_MODEL", ""))
    # Remote (non-local) model endpoints are refused unless this is explicitly "true"
    allow_remote_llm: str = field(default_factory=lambda: _env("HUB_ALLOW_REMOTE_LLM", "false"))
    mode: str = field(default_factory=lambda: _env("HUB_MODE", "api"))  # dashboard talks to: "api" or "local"
    api_url: str = field(default_factory=lambda: _env("HUB_API_URL", "http://localhost:8000"))
    secret_key: str = field(default_factory=lambda: _env("HUB_SECRET_KEY", "change-me-in-production"))
    token_hours: int = field(default_factory=lambda: int(_env("HUB_TOKEN_HOURS", "12")))
    max_upload_mb: int = field(default_factory=lambda: int(_env("HUB_MAX_UPLOAD_MB", "25")))
    admin_user: str = field(default_factory=lambda: _env("HUB_ADMIN_USER", "admin"))
    admin_password: str = field(default_factory=lambda: _env("HUB_ADMIN_PASSWORD", "admin123"))

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)

    @property
    def remote_allowed(self) -> bool:
        return self.allow_remote_llm.strip().lower() in ("1", "true", "yes")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "hub.sqlite3"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def sample_dir(self) -> Path:
        return self.data_dir / "sample_docs"
