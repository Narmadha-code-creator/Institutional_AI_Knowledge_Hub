
"""Service facade used by both the FastAPI backend and the Streamlit dashboard."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pandas as pd

from . import auth, evaluation
from .config import Settings
from .db import Database
from .embeddings import make_embedder
from .ingestion import SUPPORTED, ExtractionError, chunk_units, extract_units, file_sha256
from .qa import QAEngine
from .vector_store import VectorStore


class HubError(Exception):
    """User-facing error (bad input, missing permission, ...)."""


class HubService:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or Settings()
        self.s.data_dir.mkdir(parents=True, exist_ok=True)
        self.s.upload_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(self.s.db_path)
        self.embedder = make_embedder(self.s)
        self.store = VectorStore(self.s.index_dir, self.embedder.dim, self.embedder.name)
        self.qa = QAEngine(self.s, self.db, self.embedder, self.store)
        self._ensure_admin()
        self._ensure_index_in_sync()

    # ------------------------------------------------------------------ users / auth
    def _ensure_admin(self) -> None:
        """Create the configured admin if missing; optionally reset its password.

        Password reset is controlled by HUB_RESET_ADMIN_PASSWORD. Keep that
        setting false except during a deliberate, temporary recovery.
        """
        admin = self.db.one(
            "SELECT id FROM users WHERE username=?",
            (self.s.admin_user,),
        )

        reset_enabled = (
            str(getattr(self.s, "reset_admin_password", "false"))
            .strip()
            .lower()
            in ("1", "true", "yes")
        )

        if admin and reset_enabled:
            password_hash, salt = auth.hash_password(self.s.admin_password)
            self.db.execute(
                """
                UPDATE users
                SET password_hash=?, salt=?, role='admin'
                WHERE username=?
                """,
                (password_hash, salt, self.s.admin_user),
            )
            self.audit(
                "system",
                "reset_admin_password",
                f"Admin password reset for {self.s.admin_user}",
            )
            return

        if not admin:
            self.create_user(
                self.s.admin_user,
                self.s.admin_password,
                "admin",
                actor="system",
            )

    def create_user(self, username: str, password: str, role: str, actor: str = "admin") -> None:
        username = username.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            raise HubError("Username must be 3-32 characters (letters, digits, _ . -).")
        if len(password) < 6:
            raise HubError("Password must be at least 6 characters.")
        if role not in auth.ROLES:
            raise HubError(f"Role must be one of {auth.ROLES}.")
        if self.db.one("SELECT id FROM users WHERE username=?", (username,)):
            raise HubError("That username already exists.")
        h, salt = auth.hash_password(password)
        self.db.execute("INSERT INTO users(username,password_hash,salt,role) VALUES (?,?,?,?)", (username, h, salt, role))
        self.audit(actor, "create_user", f"{username} ({role})")

    def authenticate(self, username: str, password: str) -> dict | None:
        row = self.db.one("SELECT * FROM users WHERE username=?", (username.strip(),))
        if row and auth.verify_password(password, row["password_hash"], row["salt"]):
            self.audit(username, "login", "")
            return {"username": row["username"], "role": row["role"]}
        self.audit(username or "?", "login_failed", "")
        return None

    def change_password(self, username: str, old: str, new: str) -> None:
        row = self.db.one("SELECT * FROM users WHERE username=?", (username,))
        if not row or not auth.verify_password(old, row["password_hash"], row["salt"]):
            raise HubError("Current password is incorrect.")
        if len(new) < 6:
            raise HubError("New password must be at least 6 characters.")
        h, salt = auth.hash_password(new)
        self.db.execute("UPDATE users SET password_hash=?, salt=? WHERE username=?", (h, salt, username))
        self.audit(username, "change_password", "")

    def list_users(self) -> list[dict]:
        return self.db.query("SELECT id, username, role, created_at FROM users ORDER BY id")

    def set_role(self, username: str, role: str, actor: dict) -> None:
        self._require_admin(actor)
        if role not in auth.ROLES:
            raise HubError("Invalid role.")
        if username == actor["username"]:
            raise HubError("You cannot change your own role.")
        self.db.execute("UPDATE users SET role=? WHERE username=?", (role, username))
        self.audit(actor["username"], "set_role", f"{username} -> {role}")

    def delete_user(self, username: str, actor: dict) -> None:
        self._require_admin(actor)
        if username == actor["username"]:
            raise HubError("You cannot delete your own account.")
        self.db.execute("DELETE FROM users WHERE username=?", (username,))
        self.audit(actor["username"], "delete_user", username)

    def issue_token(self, user: dict) -> str:
        return auth.make_token(user["username"], user["role"], self.s.secret_key, self.s.token_hours)

    def user_from_token(self, token: str) -> dict | None:
        parsed = auth.parse_token(token, self.s.secret_key)
        if not parsed:
            return None
        row = self.db.one("SELECT username, role FROM users WHERE username=?", (parsed["username"],))
        return dict(row) if row else None  # always trust the DB role, not the token

    @staticmethod
    def _require_admin(user: dict) -> None:
        if user.get("role") != "admin":
            raise HubError("Administrator permission required.")

    def audit(self, username: str, action: str, detail: str = "") -> None:
        self.db.execute("INSERT INTO audit_log(username,action,detail) VALUES (?,?,?)", (username, action, detail))

    def audit_log(self, limit: int = 200) -> list[dict]:
        return self.db.query("SELECT ts, username, action, detail FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------------ documents
    def _ensure_index_in_sync(self) -> None:
        n_db = self.db.one("SELECT COUNT(*) AS n FROM chunks c JOIN documents d ON d.id=c.doc_id WHERE d.status='indexed'")["n"]
        if n_db and (not self.store.compatible or self.store.count != n_db):
            self.reindex_all(actor="system")

    def ingest_bytes(self, data: bytes, filename: str, category: str, min_role: str, actor: dict, confidential: bool = False) -> dict:
        self._require_admin(actor)
        filename = Path(filename).name
        ext = Path(filename).suffix.lower()
        if ext not in SUPPORTED:
            raise HubError(f"'{filename}': unsupported type. Use PDF, DOCX or TXT.")
        if not data:
            raise HubError(f"'{filename}' is empty.")
        if len(data) > self.s.max_upload_mb * 1024 * 1024:
            raise HubError(f"'{filename}' exceeds the {self.s.max_upload_mb} MB limit.")
        if min_role not in auth.ROLES:
            raise HubError("Invalid access level.")
        digest = file_sha256(data)
        dup = self.db.one("SELECT name FROM documents WHERE file_hash=? AND status='indexed'", (digest,))
        if dup:
            return {"name": filename, "status": "duplicate", "error": f"Identical to already indexed '{dup['name']}'."}
        same_name = self.db.one("SELECT id FROM documents WHERE name=? AND status='indexed'", (filename,))
        if same_name:  # a new version of an existing file replaces the old one
            self.delete_document(same_name["id"], actor)

        safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
        path = self.s.upload_dir / f"{digest[:8]}_{safe}"
        path.write_bytes(data)
        doc_id = self.db.execute(
            "INSERT INTO documents(name,category,min_role,confidential,file_hash,file_path,status,uploaded_by) VALUES (?,?,?,?,?,?,'processing',?)",
            (filename, category.strip() or "General", min_role, int(confidential), digest, str(path), actor["username"]),
        )
        try:
            units, meta = extract_units(path)
            chunks = chunk_units(units, self.s.chunk_words, self.s.chunk_overlap)
            ids: list[int] = []
            with self.db.conn() as c:
                for ch in chunks:
                    cur = c.execute(
                        "INSERT INTO chunks(doc_id,chunk_index,page,section,text) VALUES (?,?,?,?,?)",
                        (doc_id, ch.index, ch.page, ch.section, ch.text),
                    )
                    ids.append(int(cur.lastrowid))
            vectors = self.embedder.encode([ch.text for ch in chunks])
            self.store.add(ids, vectors)
            self.store.save()
            self.db.execute("UPDATE documents SET status='indexed', n_chunks=?, pages=? WHERE id=?",
                            (len(chunks), meta.get("pages"), doc_id))
            self.audit(actor["username"], "ingest", f"{filename}: {len(chunks)} chunks")
            return {"name": filename, "status": "indexed", "chunks": len(chunks), "doc_id": doc_id}
        except Exception as exc:  # keep a visible error record instead of crashing the batch
            self._drop_chunks(doc_id)
            self.db.execute("UPDATE documents SET status='error', error=?, n_chunks=0 WHERE id=?", (str(exc)[:500], doc_id))
            self.audit(actor["username"], "ingest_failed", f"{filename}: {exc}")
            return {"name": filename, "status": "error", "error": str(exc)}

    def _drop_chunks(self, doc_id: int) -> None:
        ids = [r["id"] for r in self.db.query("SELECT id FROM chunks WHERE doc_id=?", (doc_id,))]
        if ids:
            self.store.remove(ids)
            self.store.save()
        self.db.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))

    def delete_document(self, doc_id: int, actor: dict) -> None:
        self._require_admin(actor)
        doc = self.db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
        if not doc:
            raise HubError("Document not found.")
        self._drop_chunks(doc_id)
        self.db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        if doc.get("file_path"):
            Path(doc["file_path"]).unlink(missing_ok=True)
        self.audit(actor["username"], "delete_document", doc["name"])

    def update_document_access(self, doc_id: int, category: str, min_role: str, actor: dict, confidential: bool = False) -> None:
        self._require_admin(actor)
        if min_role not in auth.ROLES:
            raise HubError("Invalid access level.")
        self.db.execute("UPDATE documents SET category=?, min_role=?, confidential=? WHERE id=?",
                        (category.strip() or "General", min_role, int(confidential), doc_id))
        self.audit(actor["username"], "update_access", f"doc {doc_id}: {category} / {min_role} / confidential={confidential}")

    def reindex_all(self, actor: str | dict = "admin") -> int:
        """Re-embed every stored chunk (needed after switching the embedding model)."""
        name = actor["username"] if isinstance(actor, dict) else actor
        if isinstance(actor, dict):
            self._require_admin(actor)
        self.store.reset()
        rows = self.db.query("""SELECT c.id, c.text FROM chunks c JOIN documents d ON d.id=c.doc_id
                                WHERE d.status='indexed' ORDER BY c.id""")
        for i in range(0, len(rows), 256):
            batch = rows[i : i + 256]
            self.store.add([r["id"] for r in batch], self.embedder.encode([r["text"] for r in batch]))
        self.store.save()
        self.audit(name, "reindex", f"{len(rows)} chunks with {self.embedder.name}")
        return len(rows)

    def list_documents(self) -> list[dict]:
        return self.db.query("""SELECT id, name, category, min_role, confidential, pages, n_chunks, status, error, uploaded_by, uploaded_at
                                FROM documents ORDER BY id DESC""")

    def categories(self) -> list[str]:
        return [r["category"] for r in self.db.query("SELECT DISTINCT category FROM documents WHERE status='indexed' ORDER BY 1")]

    # ------------------------------------------------------------------ question answering
    def ask(self, question: str, user: dict, category: str | None = None, k: int | None = None, as_role: str | None = None) -> dict:
        question = question.strip()
        if not question:
            raise HubError("Please enter a question.")
        if len(question) > 1000:
            raise HubError("Question is too long (max 1000 characters).")
        role = as_role if (as_role in auth.ROLES and user["role"] == "admin") else user["role"]  # admins may test as another role
        res = self.qa.answer(question, role, category, k)
        self.db.execute(
            "INSERT INTO query_log(username,question,abstained,latency_ms,top_score,n_sources) VALUES (?,?,?,?,?,?)",
            (user["username"], question, int(res["abstained"]), res["latency_ms"], res["top_score"], len(res["sources"])),
        )
        return res

    # ------------------------------------------------------------------ test questions & evaluation
    def add_test_question(self, question: str, expected_doc: str, expected_keywords: str, answerable: bool, actor: dict) -> None:
        self._require_admin(actor)
        if not question.strip():
            raise HubError("Question is empty.")
        self.db.execute(
            """INSERT INTO test_questions(question,expected_doc,expected_keywords,answerable) VALUES (?,?,?,?)
               ON CONFLICT(question) DO UPDATE SET expected_doc=excluded.expected_doc,
               expected_keywords=excluded.expected_keywords, answerable=excluded.answerable""",
            (question.strip(), expected_doc.strip(), expected_keywords.strip(), int(answerable)),
        )

    def load_test_questions_csv(self, data: bytes, actor: dict) -> int:
        """CSV columns: question, expected_doc, expected_keywords (a|b), answerable (1/0)."""
        self._require_admin(actor)
        import io

        df = pd.read_csv(io.BytesIO(data)).fillna("")
        if "question" not in df.columns:
            raise HubError("CSV needs a 'question' column (plus expected_doc, expected_keywords, answerable).")
        for _, r in df.iterrows():
            self.add_test_question(str(r["question"]), str(r.get("expected_doc", "")), str(r.get("expected_keywords", "")),
                                   str(r.get("answerable", 1)).strip().lower() not in ("0", "false", "no", ""), actor)
        self.audit(actor["username"], "load_test_questions", f"{len(df)} rows")
        return len(df)

    def list_test_questions(self) -> list[dict]:
        return self.db.query("SELECT * FROM test_questions ORDER BY id")

    def delete_test_question(self, qid: int, actor: dict) -> None:
        self._require_admin(actor)
        self.db.execute("DELETE FROM test_questions WHERE id=?", (qid,))

    def run_evaluation(self, actor: dict, k: int | None = None) -> dict:
        self._require_admin(actor)
        k = k or self.s.top_k
        questions = self.list_test_questions()
        if not questions:
            raise HubError("No test questions loaded yet.")
        rows = []
        for q in questions:
            res = self.qa.answer(q["question"], "admin", None, k)  # evaluate against the full collection
            sc = evaluation.score_question(q, res)
            rows.append({
                "question": q["question"], "expected_doc": q["expected_doc"], "expected_keywords": q["expected_keywords"],
                "answerable": q["answerable"], "answer": res["answer"], "abstained": int(res["abstained"]),
                "top_sources": json.dumps([{"doc": h["document"], "loc": h["location"], "score": h["score"]} for h in res["sources"]]),
                "latency_ms": res["latency_ms"], **sc,
            })
        summary = evaluation.summarise(rows, k)
        n_docs = self.db.one("SELECT COUNT(*) AS n FROM documents WHERE status='indexed'")["n"]
        run_id = self.db.execute(
            """INSERT INTO eval_runs(run_by,k,n_questions,n_answerable,recall_at_k,precision_at_k,faithfulness_proxy,
               relevance_proxy,citation_proxy,abstention_rate,answer_rate,avg_latency_ms,p95_latency_ms,embedder,llm,n_chunks,n_docs)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (actor["username"], k, summary["n_questions"], summary["n_answerable"], summary["recall_at_k"],
             summary["precision_at_k"], summary["faithfulness_proxy"], summary["relevance_proxy"], summary["citation_proxy"],
             summary["abstention_rate"], summary["answer_rate"], summary["avg_latency_ms"], summary["p95_latency_ms"],
             self.embedder.name, self.qa.generator.label(), self.store.count, n_docs),
        )
        cols = ["question", "expected_doc", "expected_keywords", "answerable", "answer", "abstained", "top_sources",
                "recall_hit", "precision", "faithfulness", "relevance", "citation_ok", "behaviour_ok", "latency_ms"]
        self.db.executemany(
            f"INSERT INTO eval_results(run_id,{','.join(cols)}) VALUES (?,{','.join('?' * len(cols))})",
            [(run_id, *[r[c] for c in cols]) for r in rows],
        )
        self.audit(actor["username"], "run_evaluation", f"run {run_id}, K={k}")
        return {"run_id": run_id, **summary}

    def list_eval_runs(self) -> list[dict]:
        return self.db.query("SELECT * FROM eval_runs ORDER BY id DESC")

    def get_eval_run(self, run_id: int) -> dict | None:
        return self.db.one("SELECT * FROM eval_runs WHERE id=?", (run_id,))

    def get_eval_results(self, run_id: int) -> list[dict]:
        return self.db.query("SELECT * FROM eval_results WHERE run_id=? ORDER BY id", (run_id,))

    def save_human_review(self, result_id: int, faithful: int | None, citation: int | None) -> None:
        self.db.execute("UPDATE eval_results SET human_faithfulness=?, human_citation=? WHERE id=?", (faithful, citation, result_id))

    def export_eval_csv(self, run_id: int) -> bytes:
        return evaluation.results_to_csv(self.get_eval_results(run_id))

    def export_eval_pdf(self, run_id: int) -> bytes:
        run = self.get_eval_run(run_id)
        if not run:
            raise HubError("Run not found.")
        return evaluation.build_pdf_report(run, self.get_eval_results(run_id))

    def compare_runs(self, run_a: int, run_b: int) -> dict:
        """Regression check between two runs (a = baseline, b = new). Lists questions whose outcome changed."""
        ra, rb = self.get_eval_run(run_a), self.get_eval_run(run_b)
        if not ra or not rb:
            raise HubError("Run not found.")
        keys = ["recall_at_k", "precision_at_k", "faithfulness_proxy", "relevance_proxy", "citation_proxy",
                "answer_rate", "abstention_rate", "avg_latency_ms"]
        metrics = [{"metric": k, "baseline": ra[k], "new": rb[k],
                    "delta": None if ra[k] is None or rb[k] is None else round(rb[k] - ra[k], 4)} for k in keys]

        def status(r: dict) -> str:
            ok = r["behaviour_ok"] == 1 and (r["recall_hit"] in (None, 1))
            return "pass" if ok else "fail"

        a = {r["question"]: status(r) for r in self.get_eval_results(run_a)}
        changed = []
        for r in self.get_eval_results(run_b):
            before = a.get(r["question"])
            now = status(r)
            if before and before != now:
                changed.append({"question": r["question"], "baseline": before, "new": now,
                                "kind": "regression" if now == "fail" else "improvement"})
        return {"metrics": metrics, "changed": changed}

    def config_info(self) -> dict:
        return {"top_k": self.s.top_k, "min_score": self.qa.min_score, "mode": "local",
                "backend": self.stats()["backend"], "remote_llm": self.qa.generator.is_remote(),
                "remote_allowed": self.s.remote_allowed}

    # ------------------------------------------------------------------ dashboard statistics
    def stats(self) -> dict:
        one = lambda sql: self.db.one(sql) or {}  # noqa: E731
        last = self.db.one("SELECT * FROM eval_runs ORDER BY id DESC LIMIT 1")
        q = one("SELECT COUNT(*) n, AVG(latency_ms) lat, SUM(abstained) ab FROM query_log")
        return {
            "documents": one("SELECT COUNT(*) n FROM documents WHERE status='indexed'")["n"],
            "failed_documents": one("SELECT COUNT(*) n FROM documents WHERE status='error'")["n"],
            "chunks": self.store.count,
            "queries": q["n"] or 0,
            "avg_latency_ms": round(q["lat"], 1) if q["lat"] else None,
            "abstained": int(q["ab"] or 0),
            "test_questions": one("SELECT COUNT(*) n FROM test_questions")["n"],
            "tested_total": one("SELECT COUNT(*) n FROM eval_results")["n"],
            "eval_runs": one("SELECT COUNT(*) n FROM eval_runs")["n"],
            "last_run": last,
            "by_category": self.db.query("SELECT category, COUNT(*) AS documents, SUM(n_chunks) AS chunks FROM documents WHERE status='indexed' GROUP BY category"),
            "chunks_per_doc": self.db.query("SELECT name, n_chunks FROM documents WHERE status='indexed' ORDER BY n_chunks DESC"),
            "queries_per_day": self.db.query("SELECT substr(ts,1,10) AS day, COUNT(*) AS queries, ROUND(AVG(latency_ms),1) AS avg_ms FROM query_log GROUP BY day ORDER BY day"),
            "backend": {"vector_store": self.store.backend, "embedder": self.embedder.name, "answer_mode": self.qa.generator.label()},
        }

    # ------------------------------------------------------------------ demo data
    def seed_samples(self, actor: dict | None = None) -> list[dict]:
        actor = actor or {"username": "system", "role": "admin"}
        manifest_path = self.s.sample_dir / "manifest.json"
        if not manifest_path.exists():
            raise HubError("Sample documents missing. Run: python scripts/make_sample_docs.py")
        results = []
        for item in json.loads(manifest_path.read_text()):
            f = self.s.sample_dir / item["file"]
            results.append(self.ingest_bytes(f.read_bytes(), item["file"], item["category"], item["min_role"], actor,
                                             bool(item.get("confidential", False))))
        tq = self.s.sample_dir / "test_questions.csv"
        if tq.exists():
            self.load_test_questions_csv(tq.read_bytes(), actor)
        return results
