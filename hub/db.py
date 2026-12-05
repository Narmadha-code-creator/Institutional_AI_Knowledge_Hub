"""SQLite persistence: documents, chunks, users, test questions, evaluation history, audit log."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'General',
    min_role TEXT NOT NULL DEFAULT 'student',
    confidential INTEGER NOT NULL DEFAULT 0,
    file_hash TEXT NOT NULL,
    file_path TEXT,
    pages INTEGER,
    n_chunks INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'processing',
    error TEXT,
    uploaded_by TEXT,
    uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    page INTEGER,
    section TEXT,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS test_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT UNIQUE NOT NULL,
    expected_doc TEXT,
    expected_keywords TEXT,
    answerable INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS eval_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT DEFAULT CURRENT_TIMESTAMP,
    run_by TEXT,
    k INTEGER, n_questions INTEGER, n_answerable INTEGER,
    recall_at_k REAL, precision_at_k REAL, faithfulness_proxy REAL, relevance_proxy REAL,
    citation_proxy REAL, abstention_rate REAL, answer_rate REAL,
    avg_latency_ms REAL, p95_latency_ms REAL,
    embedder TEXT, llm TEXT, n_chunks INTEGER, n_docs INTEGER
);
CREATE TABLE IF NOT EXISTS eval_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
    question TEXT, expected_doc TEXT, expected_keywords TEXT, answerable INTEGER,
    answer TEXT, abstained INTEGER, top_sources TEXT,
    recall_hit INTEGER, precision REAL, faithfulness REAL, relevance REAL,
    citation_ok INTEGER, behaviour_ok INTEGER, latency_ms REAL,
    human_faithfulness INTEGER, human_citation INTEGER
);
CREATE TABLE IF NOT EXISTS query_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT DEFAULT CURRENT_TIMESTAMP,
    username TEXT, question TEXT, abstained INTEGER, latency_ms REAL, top_score REAL, n_sources INTEGER
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT DEFAULT CURRENT_TIMESTAMP,
    username TEXT, action TEXT, detail TEXT
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)
            cols = [r["name"] for r in c.execute("PRAGMA table_info(documents)").fetchall()]
            if "confidential" not in cols:  # migrate databases created by older versions
                c.execute("ALTER TABLE documents ADD COLUMN confidential INTEGER NOT NULL DEFAULT 0")

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def query(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def one(self, sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple | list = ()) -> int:
        with self.conn() as c:
            return int(c.execute(sql, params).lastrowid or 0)

    def executemany(self, sql: str, rows: list[tuple]) -> None:
        with self.conn() as c:
            c.executemany(sql, rows)
