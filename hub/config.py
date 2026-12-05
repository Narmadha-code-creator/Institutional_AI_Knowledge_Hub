
"""Central configuration for Institutional AI Knowledge Hub.

Configuration priority:
1. Streamlit Cloud Secrets
2. Environment variables
3. Local .env file (loaded into environment variables)
4. Default values
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Load local .env without overriding existing environment variables."""

    env_file = ROOT / ".env"

    if not env_file.exists():
        return

    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)

        os.environ.setdefault(
            key.strip(),
            value.strip().strip('"').strip("'")
        )


_load_dotenv()


def _env(name: str, default: str) -> str:
    """Read Streamlit Secrets first, then environment variables."""

    # 1. Streamlit Cloud Secrets
    try:
        import streamlit as st

        value = st.secrets.get(name)

        if value is not None:
            return str(value)

    except Exception:
        pass

    # 2. Environment variables / local .env
    value = os.environ.get(name)

    if value is not None:
        return value

    # 3. Default configuration
    return default


@dataclass
class Settings:

    # ---------------- STORAGE ----------------

    data_dir: Path = field(
        default_factory=lambda: Path(
            _env("HUB_DATA_DIR", str(ROOT / "data"))
        )
    )

    # ---------------- EMBEDDINGS ----------------

    embed_backend: str = field(
        default_factory=lambda: _env(
            "HUB_EMBED_BACKEND", "auto"
        )
    )

    embed_model: str = field(
        default_factory=lambda: _env(
            "HUB_EMBED_MODEL",
            "sentence-transformers/all-MiniLM-L6-v2"
        )
    )

    # ---------------- DOCUMENT CHUNKING ----------------

    chunk_words: int = field(
        default_factory=lambda: int(
            _env("HUB_CHUNK_WORDS", "150")
        )
    )

    chunk_overlap: int = field(
        default_factory=lambda: int(
            _env("HUB_CHUNK_OVERLAP", "30")
        )
    )

    top_k: int = field(
        default_factory=lambda: int(
            _env("HUB_TOP_K", "4")
        )
    )

    min_score: str = field(
        default_factory=lambda: _env(
            "HUB_MIN_SCORE", ""
        )
    )

    # ---------------- AI ANSWER GENERATION ----------------

    llm_backend: str = field(
        default_factory=lambda: _env(
            "HUB_LLM_BACKEND", "extractive"
        )
    )

    ollama_url: str = field(
        default_factory=lambda: _env(
            "OLLAMA_URL",
            "http://localhost:11434"
        )
    )

    ollama_model: str = field(
        default_factory=lambda: _env(
            "OLLAMA_MODEL", "llama3.2:3b"
        )
    )

    # ---------------- EXTERNAL LLM ----------------

    llm_endpoint: str = field(
        default_factory=lambda: _env(
            "HUB_LLM_ENDPOINT", ""
        )
    )

    llm_api_key: str = field(
        default_factory=lambda: _env(
            "HUB_LLM_API_KEY", ""
        )
    )

    llm_model: str = field(
        default_factory=lambda: _env(
            "HUB_LLM_MODEL", ""
        )
    )

    allow_remote_llm: str = field(
        default_factory=lambda: _env(
            "HUB_ALLOW_REMOTE_LLM", "false"
        )
    )

    # ---------------- APPLICATION MODE ----------------

    mode: str = field(
        default_factory=lambda: _env(
            "HUB_MODE", "api"
        )
    )

    # ---------------- BACKEND API ----------------

    api_url: str = field(
        default_factory=lambda: _env(
            "HUB_API_URL",
            "http://localhost:8000"
        )
    )

    # ---------------- SECURITY ----------------

    secret_key: str = field(
        default_factory=lambda: _env(
            "HUB_SECRET_KEY",
            "change-me-in-production"
        )
    )

    token_hours: int = field(
        default_factory=lambda: int(
            _env("HUB_TOKEN_HOURS", "12")
        )
    )

    max_upload_mb: int = field(
        default_factory=lambda: int(
            _env("HUB_MAX_UPLOAD_MB", "25")
        )
    )

    # ---------------- ADMIN ACCOUNT ----------------

    admin_user: str = field(
        default_factory=lambda: _env(
            "HUB_ADMIN_USER", "admin"
        )
    )

    admin_password: str = field(
        default_factory=lambda: _env(
            "HUB_ADMIN_PASSWORD", "admin123"
        )
    )

    # Explicitly enable only during a controlled password reset.
    reset_admin_password: str = field(
        default_factory=lambda: _env(
            "HUB_RESET_ADMIN_PASSWORD", "false"
        )
    )

    # ---------------- INITIALIZATION ----------------

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)

    # ---------------- HELPERS ----------------

    @property
    def remote_allowed(self) -> bool:
        return self.allow_remote_llm.strip().lower() in (
            "1", "true", "yes"
        )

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
