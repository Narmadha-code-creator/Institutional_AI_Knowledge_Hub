"""Build the project deliverables (Section 20): evaluation report, user guide, technical documentation,
final report and demo presentation.

    python scripts/build_docs.py

It evaluates the bundled SYNTHETIC sample collection in a temporary data directory (your own database is not
touched) using your configured embedder / answer mode, runs the unit tests, and writes everything to docs/.
Re-run it after installing the real stack so the report shows Sentence Transformers + FAISS results.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from docx import Document  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Inches, Pt, RGBColor  # noqa: E402

from hub import planning  # noqa: E402
from hub.config import Settings  # noqa: E402
from hub.service import HubService  # noqa: E402

DOCS = ROOT / "docs"
FIG = DOCS / "figures"
NAVY, TEAL, AMBER = RGBColor(0x1F, 0x3A, 0x5F), RGBColor(0x2A, 0x7F, 0x8E), RGBColor(0xE0, 0xA0, 0x30)
ADMIN = {"username": "builder", "role": "admin"}
AUTHOR = "Narmadha S D"
COLLEGE = "Sri Sairam Engineering College · Department of Information Technology · 2nd Year · AI/ML"


# ============================================================================ data collection
def collect() -> dict:
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "data" / "sample_docs", tmp / "sample_docs")
    svc = HubService(Settings(data_dir=tmp))
    svc.seed_samples(ADMIN)
    out = svc.run_evaluation(ADMIN)
    run = svc.get_eval_run(out["run_id"])
    results = svc.get_eval_results(out["run_id"])
    (DOCS / "Evaluation_Report.pdf").write_bytes(svc.export_eval_pdf(run["id"]))
    (DOCS / "Evaluation_Results.csv").write_bytes(svc.export_eval_csv(run["id"]))
    docs = svc.list_documents()
    backend = svc.stats()["backend"]
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    res = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
    tests = {"total": res.testsRun, "failed": len(res.failures) + len(res.errors), "skipped": len(res.skipped)}
    shutil.rmtree(tmp, ignore_errors=True)
    return {"run": run, "results": results, "docs": docs, "tests": tests, "backend": backend}


def pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


# ============================================================================ docx helpers
class Doc:
    def __init__(self, title: str, subtitle: str):
        self.d = Document()
        sec = self.d.sections[0]
        sec.left_margin = sec.right_margin = Inches(1)
        sec.top_margin = sec.bottom_margin = Inches(0.9)
        st = self.d.styles
        st["Normal"].font.name = "Calibri"
        st["Normal"].font.size = Pt(11)
        st["Normal"].paragraph_format.space_after = Pt(6)
        for name, size, color in (("Heading 1", 18, NAVY), ("Heading 2", 14, TEAL), ("Heading 3", 12, NAVY)):
            s = st[name]
            s.font.name, s.font.size, s.font.bold = "Calibri", Pt(size), True
            s.font.color.rgb = color
            s.paragraph_format.space_before = Pt(14 if name == "Heading 1" else 10)
            s.paragraph_format.space_after = Pt(6)
            s.paragraph_format.keep_with_next = True
        self._footer(title)
        self._cover(title, subtitle)

    def _footer(self, title: str) -> None:
        p = self.d.sections[0].footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(f"Institutional AI Knowledge Hub · {title} · page ")
        r.font.size = Pt(8)
        r.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), "PAGE")
        run = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.text = "1"
        run.append(t)
        fld.append(run)
        p._p.append(fld)

    def _cover(self, title: str, subtitle: str) -> None:
        for _ in range(5):
            self.d.add_paragraph()
        p = self.d.add_paragraph()
        r = p.add_run("PROJECT 5.6")
        r.font.size, r.font.bold, r.font.color.rgb = Pt(12), True, TEAL
        p = self.d.add_paragraph()
        r = p.add_run("Institutional AI Knowledge Hub")
        r.font.size, r.font.bold, r.font.color.rgb = Pt(30), True, NAVY
        p = self.d.add_paragraph()
        r = p.add_run(title)
        r.font.size, r.font.color.rgb = Pt(20), TEAL
        p = self.d.add_paragraph()
        r = p.add_run(subtitle)
        r.font.size, r.font.italic = Pt(12), True
        for _ in range(4):
            self.d.add_paragraph()
        for line, bold in ((f"Proposed and developed by {AUTHOR}", True), (COLLEGE, False),
                           ("Retrieval-Based Institutional Knowledge Assistant (RAG)", False)):
            p = self.d.add_paragraph()
            r = p.add_run(line)
            r.font.bold, r.font.size = bold, Pt(11)
        self.d.add_page_break()

    def h1(self, t):
        self.d.add_heading(t, 1)

    def h2(self, t):
        self.d.add_heading(t, 2)

    def h3(self, t):
        self.d.add_heading(t, 3)

    def p(self, text, bold=False, italic=False):
        para = self.d.add_paragraph()
        self._runs(para, text, bold, italic)
        return para

    @staticmethod
    def _runs(para, text, bold=False, italic=False):
        """Supports **bold** and `code` inline markers."""
        import re

        for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text):
            if not part:
                continue
            if part.startswith("**"):
                r = para.add_run(part[2:-2])
                r.bold = True
            elif part.startswith("`"):
                r = para.add_run(part[1:-1])
                r.font.name = "Consolas"
                r.font.size = Pt(9.5)
            else:
                r = para.add_run(part)
                r.bold = bold
            r.italic = italic

    def bullets(self, items, style="List Bullet"):
        for it in items:
            self._runs(self.d.add_paragraph(style=style), it)

    def numbered(self, items):
        self.bullets(items, "List Number")

    def code(self, text):
        for line in text.strip("\n").splitlines():
            para = self.d.add_paragraph()
            para.paragraph_format.space_after = Pt(0)
            para.paragraph_format.left_indent = Inches(0.2)
            r = para.add_run(line or " ")
            r.font.name, r.font.size = "Consolas", Pt(9)
            ppr = para._p.get_or_add_pPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:fill"), "F1F3F5")
            ppr.append(shd)
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    def note(self, text, fill="FFF4D6"):
        t = self.d.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        c = t.rows[0].cells[0]
        self._shade(c, fill)
        c.paragraphs[0].paragraph_format.space_after = Pt(2)
        self._runs(c.paragraphs[0], text)
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    @staticmethod
    def _shade(cell, fill):
        tcpr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), fill)
        tcpr.append(shd)

    def table(self, header, rows, widths=None, font=9.5):
        t = self.d.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(header):
            c = t.rows[0].cells[i]
            self._shade(c, "1F3A5F")
            c.paragraphs[0].paragraph_format.space_after = Pt(0)
            r = c.paragraphs[0].add_run(h)
            r.bold, r.font.size, r.font.color.rgb = True, Pt(font), RGBColor(255, 255, 255)
        for ri, row in enumerate(rows):
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cells[i].paragraphs[0].paragraph_format.space_after = Pt(0)
                self._runs(cells[i].paragraphs[0], str(v))
                for r in cells[i].paragraphs[0].runs:
                    r.font.size = Pt(font)
                if ri % 2:
                    self._shade(cells[i], "F3F6F9")
        if widths:
            t.autofit = False
            for i, w in enumerate(widths):
                t.columns[i].width = Inches(w)
            for row in t.rows:
                for i, w in enumerate(widths):
                    row.cells[i].width = Inches(w)
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    def image(self, name, width=6.3, caption=None):
        self.d.add_picture(str(FIG / name), width=Inches(width))
        self.d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        if caption:
            p = self.d.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(caption)
            r.italic, r.font.size, r.font.color.rgb = True, Pt(9), RGBColor(0x55, 0x5B, 0x66)

    def pagebreak(self):
        self.d.add_page_break()

    def save(self, name):
        self.d.save(str(DOCS / name))


def results_note(data) -> str:
    emb = data["run"]["embedder"]
    if emb.startswith("hashing"):
        return ("**Baseline measurement.** These figures were produced with the development lexical embedder "
                f"(`{emb}`) because Sentence Transformers was not available when this document was built. "
                "Run `python scripts/build_docs.py` on a machine with `requirements.txt` installed to regenerate every "
                "number with the real embedding model.")
    return f"Measured with embedder `{emb}` and answer mode `{data['run']['llm']}` on the synthetic sample collection."


ENV_ROWS = [
    ("HUB_MODE", "api", "Dashboard connects through the FastAPI service (`api`) or runs in-process (`local`)"),
    ("HUB_API_URL", "http://localhost:8000", "Where the dashboard finds the API"),
    ("HUB_ADMIN_USER / HUB_ADMIN_PASSWORD", "admin / admin123", "First administrator, created on first start. Change the password."),
    ("HUB_SECRET_KEY", "change-me-in-production", "Signs login tokens. Set a long random value."),
    ("HUB_EMBED_BACKEND", "auto", "`auto` (Sentence Transformers, dev fallback if missing), `sbert` (strict), `hashing` (dev/test only)"),
    ("HUB_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2", "Embedding model"),
    ("HUB_CHUNK_WORDS / HUB_CHUNK_OVERLAP", "150 / 30", "Chunk size and overlap in words"),
    ("HUB_TOP_K / HUB_MIN_SCORE", "4 / (model default 0.30)", "Passages retrieved; similarity below which the assistant abstains"),
    ("HUB_LLM_BACKEND", "extractive", "`extractive` (no model), `ollama` (local LLM) or `endpoint` (approved OpenAI-compatible endpoint)"),
    ("OLLAMA_URL / OLLAMA_MODEL", "http://localhost:11434 / llama3.2:3b", "Ollama settings"),
    ("HUB_LLM_ENDPOINT / HUB_LLM_MODEL / HUB_LLM_API_KEY", "(empty)", "Approved model endpoint, its model name and key"),
    ("HUB_ALLOW_REMOTE_LLM", "false", "Must be `true` before any non-local model is called; confidential passages are never sent"),
    ("HUB_DATA_DIR", "./data", "Where the database, uploads and FAISS index live"),
    ("HUB_MAX_UPLOAD_MB", "25", "Upload size limit"),
]


# ============================================================================ USER GUIDE
def build_user_guide(data) -> None:
    g = Doc("User Guide", "How to install, run and use the knowledge assistant")
    g.h1("1. What the Hub does")
    g.p("The Institutional AI Knowledge Hub answers questions in plain language using **only** the approved documents that an "
        "administrator has added (regulations, handbooks, manuals, circulars). Every answer shows the document, the page or "
        "section and the exact passage it came from. If the documents do not contain the answer, the Hub says so instead of guessing.")
    g.note("**Good to know.** “Training” in the dashboard means adding documents, extracting their text, creating embeddings and indexing them. "
           "No new language model is trained.")

    g.h1("2. Install and start")
    g.h2("2.1 Requirements")
    g.bullets(["Windows 10/11 (macOS/Linux also work), Python 3.10 or newer, about 2 GB free disk space and 8 GB RAM recommended.",
               "Internet only for the first install (packages and the ~90 MB embedding model). Afterwards everything runs offline.",
               "VS Code is optional but recommended."])
    g.h2("2.2 One-click start (Windows)")
    g.numbered(["Unzip the project folder.", "Open `.env` and review the values (section 2.3). Defaults work for a first run.",
                "Double-click `run_windows.bat`. It creates a virtual environment, installs the packages, creates the sample documents, "
                "indexes them, starts the API and opens the dashboard at http://localhost:8501."])
    g.h2("2.3 Environment variables (`.env`)")
    g.table(["Variable", "Default", "Meaning"], ENV_ROWS, [2.2, 1.7, 2.6], 8.5)
    g.p("Only `HUB_ADMIN_PASSWORD` and `HUB_SECRET_KEY` need changing for normal use. The `HUB_LLM_*` values are needed only if you want an "
        "LLM to phrase the answers instead of the built-in extractive mode.")
    g.h2("2.4 Manual start (any operating system)")
    g.code("python -m venv .venv\n.venv\\Scripts\\activate          # Linux/macOS: source .venv/bin/activate\npip install -r requirements.txt\n"
           "python scripts/make_sample_docs.py\npython scripts/seed_demo.py\nuvicorn api.main:app --port 8000      # terminal 1\nstreamlit run app/streamlit_app.py     # terminal 2")

    g.h1("3. Roles")
    g.table(["Role", "Can do"], [
        ("student", "Ask questions and read answers from documents whose minimum role is ‘student’."),
        ("staff", "Everything a student can, plus answers from ‘staff’ documents."),
        ("admin", "Everything, plus upload/delete documents, run tests, view evaluations, manage users and permissions, read the audit log."),
    ], [1.2, 5.3])

    g.h1("4. Using the dashboard")
    g.h2("4.1 Sign in")
    g.p("Open http://localhost:8501 and sign in. The first administrator is created from `HUB_ADMIN_USER` / `HUB_ADMIN_PASSWORD`. "
        "Change the password in **Administration → Users → Change my password**.")
    g.h2("4.2 AI Assistant (everyone)")
    g.numbered(["Choose a category (or ‘All’) and how many passages (K) to retrieve.", "Type a question, for example “What is the minimum attendance required?”.",
                "Read the answer. Numbers like [1] point to the source passages listed underneath; ✅ marks the passages that were actually cited.",
                "Open a source to read the passage with its document name and page or section. A 🔒 means the document is confidential or restricted."])
    g.p("If you see “I could not find a supported answer in the approved documents”, the evidence is not in the knowledge base. Try rewording, "
        "or ask an administrator whether the right document has been added.")
    g.h2("4.3 Knowledge / Ingestion (admin)")
    g.numbered(["Drag PDF, DOCX or TXT files into the uploader.", "Set a **category** (used for filtering) and the **minimum role** that may see answers from these files.",
                "Tick **Confidential** for anything that must never reach an external model.", "Press **Process & index**. Each file shows indexed, duplicate or error with the reason.",
                "Use **Load sample documents** for the synthetic demo set and **Rebuild index** after changing the embedding model."])
    g.p("Scanned PDFs without a text layer cannot be read (OCR is out of scope) and are reported as errors. Uploading the same file twice is detected "
        "as a duplicate; uploading a changed file with the same name replaces the old version.")
    g.h2("4.4 Testing Laboratory (admin)")
    g.bullets(["**Single question:** ask a test question as any role, optionally enter expected keywords, and see the answer, retrieval vs generation time, "
               "the top similarity against the threshold, the retrieved passages and a pass/fail check of the expected result.",
               "**Predefined question set:** load a CSV (`question, expected_doc, expected_keywords, answerable`), add or delete questions, then press **Run all test questions**."])
    g.h2("4.5 Evaluation & Reports (admin)")
    g.bullets(["Select a run to see documents processed, indexed chunks, Recall@K, Precision@K, answer relevance, faithfulness, citation correctness, abstention rate and response time.",
               "Faithfulness, relevance and citation values are **automatic proxies**. Use the human-review table to mark each answer Supported/Unsupported and each citation correct/incorrect, then press **Save human review**.",
               "Use **Regression check** to compare two runs and see which questions improved or regressed.", "Download the CSV or PDF report."])
    g.h2("4.6 Planning & Analytics (admin)")
    g.p("Interactive versions of the proposal’s Figures 1–4: the 8-week roadmap, effort split between the two workstreams, the chunk-size vs index-size calculator "
        "(enter your own word count and overlap) and the risk matrix with the control used for each risk.")
    g.h2("4.7 Administration (admin)")
    g.bullets(["**Users:** create users, change roles, delete users, change your password.", "**Document permissions:** category, minimum role and confidential flag per document.",
               "**Audit log:** logins, uploads, deletions, role changes, evaluation runs."])

    g.h1("5. Ten-minute demonstration script")
    g.numbered(["Sign in as admin → **Overview** (empty KPIs).", "**Knowledge / Ingestion → Load sample documents**; show the library table and statuses.",
                "**AI Assistant:** “What is the revaluation fee per paper?” → open the cited passage (page and section).",
                "Ask “Who won the cricket world cup in 2011?” → the Hub refuses (no evidence).",
                "Administration: create a student user, sign in as that student and ask the staff-leave question → refused; sign back in as admin and test as ‘staff’ in the Testing Laboratory → answered.",
                "**Testing Laboratory → Run all test questions**; open **Evaluation & Reports**, show metrics and the human-review table.",
                "**Planning & Analytics:** walk through the four figures.", "Close with the confidentiality design (section 6)."])

    g.h1("6. Confidentiality and good practice")
    g.bullets(["Use only institution-approved, openly licensed or synthetic documents until permission is confirmed.",
               "Keep `HUB_LLM_BACKEND=extractive` or a local Ollama model for confidential material. A remote endpoint is blocked unless `HUB_ALLOW_REMOTE_LLM=true`, "
               "and passages from confidential or restricted documents are never sent to it.",
               "Local operation reduces data transfer but does not replace access control, secure storage and retention rules.",
               "Treat reported percentages as measurements on a fixed test set, not guarantees. Always keep a human in the loop for decisions based on an answer."])

    g.h1("7. Troubleshooting")
    g.table(["Symptom", "Cause / fix"], [
        ("Dashboard says the API is not reachable", "Start it: `uvicorn api.main:app --port 8000`, or set `HUB_MODE=local`."),
        ("Sidebar warns about the ‘hashing’ embedder", "Sentence Transformers is not installed. Run `pip install -r requirements.txt`."),
        ("PDF shows error ‘No extractable text’", "The PDF is a scan. Provide a text-based version or OCR it first."),
        ("Everything is refused", "Check that documents are indexed and visible to your role; lower `HUB_MIN_SCORE` slightly or use ‘Rebuild index’."),
        ("Slow answers", "Use the extractive mode or a smaller Ollama model; keep the collection small on a laptop."),
        ("Ollama / endpoint answers fall back to ‘extractive (… unavailable)’", "The model server is not running or the endpoint, model or key is wrong."),
        ("Forgot the admin password", "Delete `data/hub.sqlite3`, set `HUB_ADMIN_PASSWORD`, restart and re-index (uploads are kept in `data/uploads`)."),
    ], [2.4, 4.1])
    g.save("User_Guide.docx")


# ============================================================================ TECHNICAL DOCUMENTATION
def build_technical(data) -> None:
    t = Doc("Technical Documentation", "Architecture, data model, API, configuration and testing")
    t.h1("1. Overview")
    t.p("The system is a Retrieval-Augmented Generation (RAG) assistant: documents are split into chunks, embedded with Sentence Transformers, "
        "stored in a FAISS index and retrieved by cosine similarity. A grounded answer is produced from the retrieved passages only, with citations, "
        "abstention when evidence is missing and a role-based access layer. A Streamlit dashboard talks to a FastAPI service which wraps one service layer.")
    t.image("architecture.png", 6.4, "Figure 1. System architecture")
    t.h1("2. Repository layout")
    t.table(["Path", "Responsibility"], [
        ("`hub/ingestion.py`", "Extraction (PyMuPDF, python-docx, text), header/footer and page-number cleaning, heading detection, overlapping chunker"),
        ("`hub/embeddings.py`", "`SBertEmbedder` (Sentence Transformers) and `HashingEmbedder` (dev/test fallback)"),
        ("`hub/vector_store.py`", "FAISS `IndexIDMap2(IndexFlatIP)` with NumPy fallback; thread-safe; persisted in `data/index`"),
        ("`hub/qa.py`", "Question embedding, top-K retrieval, role/category filter, similarity threshold, abstention, citations"),
        ("`hub/generator.py`", "Extractive, Ollama and approved-endpoint answer generation; confidentiality guard"),
        ("`hub/evaluation.py`", "Metric calculation, CSV and PDF reports"),
        ("`hub/service.py`", "Service facade: users, documents, Q&A, test questions, evaluation, statistics"),
        ("`hub/backend.py`", "`ApiBackend` (HTTP) and `LocalBackend` (in-process) used by the dashboard"),
        ("`hub/db.py`, `hub/auth.py`", "SQLite schema; PBKDF2 password hashing, signed tokens, roles"),
        ("`hub/planning.py`", "Roadmap, effort split, risk register and chunk-count formula (Figures 1–4)"),
        ("`api/main.py`", "FastAPI endpoints"),
        ("`app/streamlit_app.py`", "Dashboard with seven modules"),
        ("`scripts/`", "Sample data, demo seeding, CLI evaluation, figure and document builders"),
        ("`tests/`", "Automated unit, integration, security and API-contract tests"),
    ], [2.0, 4.5], 9)

    t.h1("3. Processing pipeline")
    t.h2("3.1 Ingestion")
    t.numbered(["Validate type (PDF, DOCX, TXT/MD), size (`HUB_MAX_UPLOAD_MB`) and emptiness; compute SHA-256 to detect duplicates.",
                "Extract text. PDFs keep page numbers; DOCX keeps heading styles and table rows in order; text files use heading heuristics.",
                "Clean: drop lines repeated on ≥60% of pages (running headers/footers) and bare page numbers; re-join hyphenated line breaks; collapse whitespace.",
                "Group lines into units that never cross a page or heading, so every chunk has one page and one section.",
                "Chunk each unit into overlapping word windows: chunks = ceil((N − overlap) / (size − overlap)). Each chunk is prefixed by its section title for better retrieval.",
                "Store chunks and metadata in SQLite, embed them and add them to FAISS using the chunk id as vector id. Failures are recorded on the document row (status `error` + message)."])
    t.h2("3.2 Retrieval and answering")
    t.numbered(["Embed the question with the same model (L2-normalised, so inner product = cosine similarity).",
                "Fetch the top `max(8K, 40)` candidates, join metadata, drop documents the user’s role may not see, apply the category filter, keep K.",
                "Abstain if no passage reaches the similarity threshold (`HUB_MIN_SCORE`, default 0.30 for MiniLM).",
                "Generate: extractive mode selects the sentences covering most of the question terms; LLM modes receive numbered passages and must answer `NOT_FOUND` when evidence is missing.",
                "Parse `[n]` citations; return answer, sources, cited indices, timings and the mode used."])
    t.h2("3.3 Confidentiality guard")
    t.p("A remote model (any `endpoint` backend, or Ollama on a non-local host) is used only when `HUB_ALLOW_REMOTE_LLM=true`. Even then, if any retrieved passage belongs "
        "to a document flagged confidential or with a minimum role above `student`, generation falls back to local extractive mode. The mode used is returned with every answer "
        "and shown in the dashboard. This is covered by automated tests that assert no HTTP call is made.")

    t.h1("4. Data model (SQLite)")
    t.table(["Table", "Main columns"], [
        ("users", "username, password_hash, salt, role"),
        ("documents", "name, category, min_role, confidential, file_hash, pages, n_chunks, status, error, uploaded_by"),
        ("chunks", "doc_id, chunk_index, page, section, text (id = FAISS vector id)"),
        ("test_questions", "question, expected_doc, expected_keywords, answerable"),
        ("eval_runs", "k, counts, recall, precision, faithfulness/relevance/citation proxies, abstention/answer rate, avg/P95 latency, embedder, llm, n_chunks, n_docs"),
        ("eval_results", "per-question answer, abstained, top sources, recall hit, precision, proxies, latency, human_faithfulness, human_citation"),
        ("query_log / audit_log", "who asked what (latency, abstained, top score) / who did what"),
    ], [1.7, 4.8], 9)

    t.h1("5. REST API")
    t.p("Interactive documentation is served at `/docs`. All routes except `/health` and `/auth/login` need `Authorization: Bearer <token>`. 400 = invalid input, 401 = not signed in, 403 = admin only.")
    t.table(["Method & path", "Role", "Purpose"], [
        ("GET /health", "public", "Liveness, document/chunk counts, embedder"),
        ("POST /auth/login · POST /auth/password", "any", "Obtain a token · change own password"),
        ("GET /config · GET /stats", "any", "Runtime configuration · dashboard KPIs"),
        ("POST /ask", "any", "Question → answer, sources, citations, timings (`as_role` for admins)"),
        ("GET /documents · GET /categories", "any", "Document library · categories"),
        ("POST /documents/upload · /reindex · /seed", "admin", "Ingest a file · rebuild index · load samples"),
        ("PATCH /documents/{id} · DELETE /documents/{id}", "admin", "Edit category/role/confidential · delete with vectors"),
        ("GET/POST /test-questions · POST /test-questions/upload · DELETE /test-questions/{id}", "admin", "Manage the fixed test set"),
        ("POST /evaluation/run · GET /evaluation/runs · GET /evaluation/runs/{id}", "admin", "Run and read evaluations"),
        ("GET /evaluation/runs/{id}/report.csv|.pdf · GET /evaluation/compare", "admin", "Exports · regression comparison"),
        ("PUT /evaluation/results/{id}/review", "admin", "Store human review"),
        ("GET/POST /users · PUT /users/{u}/role · DELETE /users/{u} · GET /audit", "admin", "Administration"),
    ], [3.3, 0.8, 2.4], 8.5)

    t.h1("6. Configuration")
    t.table(["Variable", "Default", "Meaning"], ENV_ROWS, [2.2, 1.7, 2.6], 8.5)

    t.h1("7. Evaluation method")
    t.table(["Metric", "Definition"], [
        ("Document count / indexed chunks", "Documents with status `indexed`; vectors in the index"),
        ("Recall@K", "Answerable question has at least one retrieved passage that is from the expected document and contains an expected keyword"),
        ("Precision@K", "Relevant retrieved passages ÷ retrieved passages"),
        ("Answer faithfulness (proxy)", "Share of answer words found in the retrieved context. Confirm by human review."),
        ("Answer relevance (proxy)", "Share of expected keywords present in the answer"),
        ("Citation correctness (proxy)", "At least one cited passage is a relevant one. Confirm by human review."),
        ("Abstention / answer rate", "Unanswerable questions refused ÷ unanswerable · answerable questions answered ÷ answerable"),
        ("Response time", "Retrieval + generation, mean and P95 on the test machine"),
    ], [2.0, 4.5], 9)

    t.h1("8. Security design")
    t.bullets(["Passwords: PBKDF2-HMAC-SHA256 (200,000 iterations, per-user salt). Tokens: HMAC-signed with expiry; the role is re-read from the database on every request.",
               "Authorisation is enforced in the service layer (admin operations) and in retrieval (role filter), not only in the UI.",
               "Uploads: type, size and duplicate checks; stored under hashed names; filenames sanitised.",
               "Audit log for logins, ingestion, deletion, role changes and evaluations. Query log for usage analytics.",
               "No document text leaves the machine unless a remote model is explicitly enabled; confidential passages never do (section 3.3)."])

    r = data["tests"]
    t.h1("9. Testing")
    t.p(f"The automated suite (`python -m unittest discover -s tests -v`) contains **{r['total']} tests**; at build time **{r['total'] - r['failed'] - r['skipped']} passed, "
        f"{r['failed']} failed, {r['skipped']} skipped**.")
    t.table(["Strategy item (proposal §19)", "Where it is tested"], [
        ("Ingestion: file types, empty files, unreadable PDFs, duplicates, extraction errors", "`ExtractionTests`, `PipelineTests.test_duplicate_and_bad_upload`, `test_unreadable_file_recorded_as_error`"),
        ("No-evidence behaviour", "`test_abstains_without_evidence`; unanswerable questions in the evaluation set"),
        ("Retrieval", "`test_grounded_answer_with_citation`, Recall@K ≥ 0.9 check in `test_evaluation_run_and_exports`"),
        ("Security / permissions / confidential data", "`test_role_permissions`, `test_only_admin_can_ingest`, `GeneratorSecurityTests` (no HTTP call for confidential text)"),
        ("Answers and citations", "Citation target assertion; automatic proxies plus human-review storage"),
        ("Performance", "Latency recorded per question and per run (mean, P95)"),
        ("Regression", "`compare_runs` and `test_regression_compare`"),
        ("API contract", "`ApiContractTests` verifies every dashboard call maps to a defined route"),
    ], [3.3, 3.2], 9)
    t.note("PDF extraction through PyMuPDF and the live FastAPI/Streamlit processes depend on packages installed from `requirements.txt`; run the suite and the demo on your machine after installation.")

    t.h1("10. Extending the system")
    t.bullets(["**Different embedding model:** set `HUB_EMBED_MODEL`, restart, press *Rebuild index* (done automatically when a mismatch is detected).",
               "**Approved model endpoint:** set `HUB_LLM_BACKEND=endpoint`, `HUB_LLM_ENDPOINT`, `HUB_LLM_MODEL`, `HUB_LLM_API_KEY` and `HUB_ALLOW_REMOTE_LLM=true` after confirming data-handling rules.",
               "**New file type:** add an extractor returning `(page, line, is_heading)` entries in `hub/ingestion.py`.",
               "**Larger collections:** replace `IndexFlatIP` with an IVF or HNSW FAISS index in `hub/vector_store.py`."])
    t.h1("11. Hardware and performance notes")
    t.p("A standard Windows laptop is sufficient for the sample collection: MiniLM embeddings run on CPU, FAISS flat search is exact and fast at this scale, and the extractive "
        "mode needs no model. Local LLM speed depends on RAM, CPU and model size; start with a small model. Figure 3 in the final report estimates indexing cost for different chunk sizes.")
    t.save("Technical_Documentation.docx")


# ============================================================================ FINAL REPORT
WEEK_IMPL = {
    1: "Requirements, architecture and sample dataset: `scripts/make_sample_docs.py`, repository, this report",
    2: "`hub/ingestion.py` (PDF/DOCX/TXT extraction, cleaning, chunking, metadata)",
    3: "`hub/embeddings.py`, `hub/vector_store.py`, `hub/db.py` (embeddings, FAISS index, metadata map)",
    4: "`hub/qa.py`, `hub/generator.py` (top-K retrieval, grounded answers, citations)",
    5: "`app/streamlit_app.py`, `api/main.py`, `hub/backend.py` (dashboard connected through FastAPI)",
    6: "`hub/evaluation.py`, `tests/`, test-question set, latency logging, evaluation report",
    7: "Similarity threshold and abstention, roles/permissions, confidential guard, error handling, regression comparison",
    8: "Final tests, `docs/` (user guide, technical documentation, this report), demo deck, demo dataset",
}


def build_report(data) -> None:
    run, results = data["run"], data["results"]
    r = Doc("Final Project Report", "Design, implementation, testing and evaluation")
    r.h1("Abstract")
    r.p("Institutions keep important rules and procedures spread across academic regulations, handbooks, manuals and circulars, and finding one answer means opening several files. "
        "This project implements a Retrieval-Augmented Generation (RAG) assistant that lets users ask questions in natural language and receive answers grounded in approved documents, "
        "with the document, page or section and passage shown for every answer. Documents in PDF, DOCX and TXT form are extracted, cleaned and split into overlapping chunks, embedded with "
        "Sentence Transformers and indexed in FAISS. A Streamlit dashboard, connected through a FastAPI service, provides ingestion, a question-answering interface, a testing laboratory, "
        "evaluation with human review, planning analytics and administration. The system abstains when evidence is insufficient and keeps confidential text away from external models.")
    r.p("**Keywords:** RAG, NLP, Sentence Transformers, FAISS, semantic search, institutional documents, source citations.")

    r.h1("1. Introduction and problem statement")
    r.p("Users must open several files, search manually and interpret sections before finding an answer. A general chatbot may also give unsupported information if it is not restricted to approved sources. "
        "The Hub retrieves evidence from a managed collection and presents answers with traceable references. It is not a replacement for the institution’s official records system, does not approve or change policies, "
        "and does not guarantee that every generated answer is correct.")

    r.h1("2. Objectives and how they were met")
    r.table(["#", "Objective (proposal §4)", "Implementation"], [
        (1, "Ingestion for approved PDF, DOCX, TXT", "`hub/ingestion.py`, upload in dashboard and `POST /documents/upload`"),
        (2, "Extract, clean and split text into chunks", "Header/footer removal, hyphen re-joining, heading detection, overlapping chunker"),
        (3, "Semantic embeddings with Sentence Transformers", "`hub/embeddings.py` (all-MiniLM-L6-v2 by default)"),
        (4, "Store and search vectors with FAISS", "`hub/vector_store.py`, ids mapped to SQLite chunks"),
        (5, "Answer using retrieved context", "`hub/qa.py`, `hub/generator.py` (evidence-only; extractive, Ollama or approved endpoint)"),
        (6, "Show source document, page or section", "Citations `[n]`, source expanders with document, page/section, similarity"),
        (7, "Dashboard for ingestion, questions, test results", "Seven Streamlit modules"),
        (8, "Evaluate retrieval and answer quality", "`hub/evaluation.py`, fixed test set, human review, CSV/PDF export"),
    ], [0.4, 2.8, 3.3], 9)

    r.h1("3. Design")
    r.image("architecture.png", 6.4, "Figure 1. Architecture: indexing, question answering and evaluation")
    r.p("**Design principles.** Grounded responses (answers use retrieved passages only); traceability (document, page/section, chunk id); abstention (a clear no-answer response when evidence is insufficient); "
        "confidentiality (no transmission of confidential documents to external services); measurable testing (fixed questions with recorded retrieval, answer and latency results).")
    r.table(["Layer", "Responsibility", "Component"], [
        ("User interface", "Upload, ask, inspect citations and metrics", "Streamlit"), ("API", "Connect interface to backend services", "FastAPI"),
        ("Document pipeline", "Extract, clean, chunk, attach metadata", "Python, PyMuPDF, python-docx"), ("Embedding", "Vectors for text and questions", "Sentence Transformers"),
        ("Retrieval", "Find semantically similar chunks", "FAISS"), ("Answer generation", "Response grounded in retrieved passages", "Extractive / Ollama / approved endpoint"),
        ("Persistence", "Metadata, users, test history", "SQLite, FAISS index files"),
    ], [1.4, 2.7, 2.4], 9)

    r.h1("4. Implementation by week")
    r.p("The eight-week roadmap of the proposal and what implements each deliverable:")
    r.table(["Week", "Planned deliverable", "Implemented in"], [(wk, dv, WEEK_IMPL[wk]) for wk, _, dv in planning.ROADMAP], [0.5, 2.6, 3.4], 8.5)
    r.image("fig1_roadmap.png", 6.2, "Figure 2. Planned roadmap (from the proposal)")
    r.image("fig2_effort.png", 6.2, "Figure 3. Planned effort split between Workstream A (AI/Backend) and B (Dashboard/Testing/Docs). Planning estimate, not measured data.")

    r.h1("5. Dashboard")
    r.table(["Module", "What it provides"], [
        ("Overview", "KPI cards (documents, chunks, questions asked, test questions executed, refusals, response time), charts, latest evaluation, recent activity"),
        ("Knowledge / Ingestion", "Upload, categorise, set minimum role and confidential flag, process, index; file list with status and error details; rebuild index"),
        ("AI Assistant", "Chat with answers, citations, passages, timings and answer mode"),
        ("Testing Laboratory", "Single question as any role with expected-result check; predefined set run"),
        ("Evaluation & Reports", "Metrics, charts, run trend, regression comparison, human review, CSV/PDF export"),
        ("Planning & Analytics", "Interactive Figures 1–4 and chunk-size calculator"),
        ("Administration", "Users and roles, document permissions, audit log"),
    ], [1.7, 4.8], 9)

    r.h1("6. Evaluation")
    r.note(results_note(data))
    r.p(f"The fixed test set has **{run['n_questions']} questions** ({run['n_answerable']} answerable from the documents, {run['n_questions'] - run['n_answerable']} deliberately unanswerable) over a synthetic collection of "
        f"**{run['n_docs']} documents / {run['n_chunks']} chunks**. K = {run['k']}. Answer mode: `{run['llm']}`.")
    r.table(["Metric", "Value", "Notes"], [
        ("Documents processed / indexed chunks", f"{run['n_docs']} / {run['n_chunks']}", "Sample collection"),
        ("Recall@K", pct(run["recall_at_k"]), "Relevant passage among top K (answerable questions)"),
        ("Precision@K", pct(run["precision_at_k"]), "Low by construction: one fact usually lives in one of K passages"),
        ("Answer relevance (proxy)", pct(run["relevance_proxy"]), "Expected keywords present in the answer"),
        ("Answer faithfulness (proxy)", pct(run["faithfulness_proxy"]), "Human review required"),
        ("Citation correctness (proxy)", pct(run["citation_proxy"]), "Human review required"),
        ("Answer rate", pct(run["answer_rate"]), "Answerable questions that received an answer"),
        ("Abstention rate", pct(run["abstention_rate"]), "Unanswerable questions correctly refused"),
        ("Response time (mean / P95)", f"{run['avg_latency_ms']} / {run['p95_latency_ms']} ms", "Retrieval + generation, this machine"),
    ], [2.3, 1.3, 2.9], 9)
    rows = []
    for i, x in enumerate(results, 1):
        outcome = "refused" if x["abstained"] else "answered"
        ok = "✔" if x["behaviour_ok"] == 1 else "✘"
        rows.append((i, x["question"], x["expected_doc"] or "—", f"{outcome} {ok}", "—" if x["recall_hit"] is None else x["recall_hit"], f"{x['latency_ms']:.1f}"))
    r.h3("Per-question results")
    r.table(["#", "Question", "Expected document", "Outcome", "Recall", "ms"], rows, [0.3, 3.0, 1.5, 0.9, 0.5, 0.4], 8)
    wrong = [x for x in results if x["behaviour_ok"] != 1]
    if wrong:
        r.p("**Observed weaknesses.** " + "; ".join(f"“{x['question']}” was {'answered' if not x['answerable'] else 'refused'} although it should not have been" for x in wrong) +
            ". With the extractive answer mode a loosely related sentence can be returned when topic words overlap. A semantic embedder, a higher `HUB_MIN_SCORE`, or an LLM answer mode with the evidence-only prompt reduces this; keep such questions in the test set to measure it.")
    r.p("Figures describe this test set only. They are measurements, not guarantees, and faithfulness and citation scores must be confirmed with the dashboard’s human-review table before they are reported as final.")

    r.h1("7. Testing strategy and results")
    tr = data["tests"]
    r.p(f"{tr['total']} automated tests ran at build time: {tr['total'] - tr['failed'] - tr['skipped']} passed, {tr['failed']} failed, {tr['skipped']} skipped.")
    r.table(["Strategy (proposal §19)", "Coverage"], [
        ("Ingestion", "Supported types, empty files, unreadable PDF, duplicates, extraction errors recorded with a visible reason"),
        ("No-evidence", "Unanswerable questions must be refused (test and evaluation set)"),
        ("Retrieval", "Expected passage must be within the top K (Recall@K, Precision@K)"),
        ("Security", "Role filtering, admin-only operations, confidential passages never sent to a remote model"),
        ("Answers", "Expected keywords present; support checked in retrieved text; human review"),
        ("Performance", "Response time recorded on a fixed dataset and machine"),
        ("Citations", "Cited passage belongs to the expected document and contains the expected fact"),
    ], [1.6, 4.9], 9)

    r.h1("8. Chunk size and index size")
    r.image("fig3_chunks.png", 4.4, "Figure 4. Chunks produced for a 50,000-word collection with 50-word overlap (calculation, not a measurement)")
    r.p("Smaller chunks give finer retrieval but a larger index and more embeddings to compute; larger chunks reduce index size but may mix topics. The default of 150 words with 30-word overlap "
        "suits section-sized policy text; tune size and overlap against the test set (weeks 6–7).")

    r.h1("9. Risks and controls")
    r.image("fig4_risk.png", 3.9, "Figure 5. Qualitative risk matrix (planning judgement)")
    r.table(["#", "Risk", "L", "I", "Control in the system"], [(a, b, c, d, e) for a, b, c, d, e in planning.RISKS], [0.3, 1.7, 0.3, 0.3, 3.9], 9)

    r.h1("10. Data and confidentiality boundary")
    r.p("Development used synthetic documents. Before using institution-approved or confidential documents, permission must be obtained and the storage of files, embeddings, logs and generated answers confirmed. "
        "Local operation reduces external data transfer but does not replace access controls, secure storage, retention rules or institutional approval.")

    r.h1("11. Outcome, limitations and future work")
    r.p("An administrator can add approved documents, process and index them and see their status. A user can ask a question and receive an evidence-based answer with source references. "
        "A tester can run a defined question set and inspect retrieval quality, answer support, citation correctness and response time through the dashboard.")
    r.bullets(["Scanned PDFs need OCR (out of scope); tables in PDFs are read as plain text.", "Access control is basic (three roles, per-document minimum role).",
               "Extractive answers do not paraphrase; an LLM mode improves fluency but must be run locally or on an approved endpoint.",
               "Future work: reranking, hybrid keyword + vector search, OCR, SSO integration, larger FAISS index types, feedback-driven tuning."])
    r.p("Before deployment, confirm document permissions, model choice, hardware capacity and evaluation criteria with the mentor or team lead. Do not claim measured accuracy beyond the tested collection.")
    r.save("Final_Report.docx")


# ============================================================================ DEMO PRESENTATION
def build_deck(data) -> None:
    from pptx import Presentation
    from pptx.dml.color import RGBColor as C
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches as I, Pt as P

    run = data["run"]
    NV, TL, AM, LT, WH, DK, GR = C(0x1F, 0x3A, 0x5F), C(0x2A, 0x7F, 0x8E), C(0xE0, 0xA0, 0x30), C(0xF4, 0xF7, 0xFA), C(255, 255, 255), C(0x22, 0x2B, 0x38), C(0x6B, 0x72, 0x80)
    prs = Presentation()
    prs.slide_width, prs.slide_height = I(13.333), I(7.5)
    blank = prs.slide_layouts[6]

    def slide(bg=LT, notes=""):
        s = prs.slides.add_slide(blank)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = bg
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def text(s, x, y, w, h, t, size=18, bold=False, color=DK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, italic=False):
        tb = s.shapes.add_textbox(I(x), I(y), I(w), I(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        lines = t if isinstance(t, list) else [t]
        for i, line in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            r = p.add_run()
            r.text = line
            r.font.size, r.font.bold, r.font.italic, r.font.color.rgb, r.font.name = P(size), bold, italic, color, "Calibri"
            if i:
                p.space_before = P(6)
        return tb

    def card(s, x, y, w, h, title, body, fill=WH, tcol=NV, bcol=DK, accent=TL, tsize=18, bsize=16):
        shp = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, I(x), I(y), I(w), I(h))
        shp.adjustments[0] = 0.06
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
        shp.line.color.rgb = C(0xDD, 0xE3, 0xEA)
        dot = s.shapes.add_shape(MSO_SHAPE.OVAL, I(x + 0.22), I(y + 0.22), I(0.32), I(0.32))
        dot.fill.solid()
        dot.fill.fore_color.rgb = accent
        dot.line.fill.background()
        text(s, x + 0.68, y + 0.2, w - 0.85, 0.5, title, tsize, True, tcol)
        text(s, x + 0.25, y + 0.78, w - 0.5, h - 0.9, body, bsize, False, bcol)

    def title(s, t, sub=None, color=NV):
        text(s, 0.6, 0.4, 12.1, 0.8, t, 30, True, color)
        if sub:
            text(s, 0.6, 1.15, 12.1, 0.5, sub, 15, False, GR, italic=True)

    def stat(s, x, y, w, big, label, fill=NV):
        shp = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, I(x), I(y), I(w), I(1.75))
        shp.adjustments[0] = 0.08
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
        shp.line.fill.background()
        text(s, x, y + 0.2, w, 0.9, big, 40, True, WH, PP_ALIGN.CENTER)
        text(s, x + 0.15, y + 1.12, w - 0.3, 0.55, label, 13, False, C(0xDC, 0xE8, 0xF0), PP_ALIGN.CENTER)

    # 1 title
    s = slide(NV, "Introduce the project: a retrieval-based assistant that answers from approved institutional documents and always shows its sources.")
    text(s, 0.8, 1.6, 11.5, 0.5, "PROJECT 5.6", 16, True, AM)
    text(s, 0.8, 2.1, 11.5, 1.2, "Institutional AI Knowledge Hub", 54, True, WH)
    text(s, 0.8, 3.45, 11.5, 0.8, "Retrieval-based assistant: grounded answers, page-level citations, abstention when evidence is missing", 22, False, C(0xCA, 0xDC, 0xFC))
    text(s, 0.8, 5.6, 11.5, 0.9, [f"{AUTHOR}", "Sri Sairam Engineering College · Information Technology · AI/ML"], 16, False, WH)

    # 2 problem
    s = slide(notes="Information is scattered; a general chatbot can invent answers. We need evidence from a managed collection.")
    title(s, "Finding one rule means opening many files", "Institutional information is spread across regulations, handbooks, manuals and circulars")
    card(s, 0.6, 2.0, 3.9, 2.4, "Scattered", "Policies sit in different files and formats. Users search manually and interpret sections.")
    card(s, 4.7, 2.0, 3.9, 2.4, "Unsupported answers", "A general chatbot may answer confidently without any approved source.", accent=AM)
    card(s, 8.8, 2.0, 3.9, 2.4, "No traceability", "Without references nobody can check where an answer came from.", accent=NV)
    text(s, 0.6, 5.0, 12.1, 1.0, "Goal: ask in natural language, get an answer supported by the institution’s own approved documents, with the page or section shown.", 20, True, TL)

    # 3 architecture
    s = slide(notes="Walk the two rows: indexing by the administrator, question answering by any user. FastAPI sits between dashboard and service.")
    title(s, "Retrieval-Augmented Generation, end to end")
    s.shapes.add_picture(str(FIG / "architecture.png"), I(1.2), I(1.4), width=I(10.9))

    # 4 workflow
    s = slide(notes="The ten steps of the proposal, all implemented.")
    title(s, "Ten steps from upload to evaluation")
    steps = ["Upload approved documents", "Extract text + page metadata", "Clean and chunk with overlap", "Embed chunks (Sentence Transformers)", "Index vectors in FAISS",
             "Embed the question", "Retrieve top-K (role filter)", "Generate from evidence only", "Cite sources or abstain", "Evaluate and log"]
    for i, st_ in enumerate(steps):
        x, y = 0.6 + (i % 5) * 2.48, 1.6 + (i // 5) * 2.4
        shp = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, I(x), I(y), I(2.3), I(2.0))
        shp.adjustments[0] = 0.07
        shp.fill.solid()
        shp.fill.fore_color.rgb = WH
        shp.line.color.rgb = C(0xDD, 0xE3, 0xEA)
        text(s, x + 0.2, y + 0.15, 1.0, 0.6, str(i + 1), 30, True, TL if i < 5 else AM)
        text(s, x + 0.2, y + 0.85, 1.95, 1.1, st_, 15, False, DK)

    # 5 stack
    s = slide(notes="Core stack from the internship brief plus supporting libraries.")
    title(s, "Technology stack")
    stack = [("Python", "Ingestion, retrieval, evaluation"), ("Sentence Transformers", "Semantic embeddings (all-MiniLM-L6-v2)"), ("FAISS", "Fast similarity search"),
             ("FastAPI", "Backend endpoints"), ("Streamlit", "Dashboard"), ("SQLite", "Metadata, users, test history")]
    for i, (a, b) in enumerate(stack):
        card(s, 0.6 + (i % 3) * 4.15, 1.6 + (i // 3) * 2.5, 3.95, 2.2, a, b, accent=[TL, AM, NV][i % 3])
    text(s, 0.6, 6.7, 12, 0.4, "Supporting: PyMuPDF · python-docx · Plotly · Pandas · ReportLab · optional Ollama or approved model endpoint", 13, False, GR)

    # 6 dashboard
    s = slide(notes="Seven modules; the first six are the ones in the proposal, plus Planning & Analytics for Figures 1-4.")
    title(s, "Dashboard modules")
    mods = [("Overview", "KPIs, charts, activity"), ("Knowledge / Ingestion", "Upload, index, status, errors"), ("AI Assistant", "Answers with citations"),
            ("Testing Laboratory", "Single and predefined tests"), ("Evaluation & Reports", "Metrics, human review, CSV/PDF"), ("Administration", "Users, permissions, audit log")]
    for i, (a, b) in enumerate(mods):
        card(s, 0.6 + (i % 3) * 4.15, 1.5 + (i // 3) * 2.35, 3.95, 2.1, a, b, accent=[TL, AM, NV][i % 3])
    text(s, 0.6, 6.4, 12, 0.5, "+ Planning & Analytics: interactive roadmap, effort split, chunk-size calculator and risk matrix", 15, True, TL)

    # 7 demo flow
    s = slide(NV, "Live demo: load samples, ask, check a citation, ask something unanswerable, switch roles, run the test set.")
    title(s, "Live demonstration", color=WH)
    demo = ["Load the synthetic sample documents", "Ask: “What is the revaluation fee per paper?”", "Open the cited passage: document, page, section",
            "Ask an unanswerable question: the Hub refuses", "Staff-only document: student refused, staff answered", "Run the test set and open the evaluation report"]
    for i, d in enumerate(demo):
        y = 1.55 + i * 0.9
        o = s.shapes.add_shape(MSO_SHAPE.OVAL, I(0.8), I(y), I(0.55), I(0.55))
        o.fill.solid()
        o.fill.fore_color.rgb = AM
        o.line.fill.background()
        text(s, 0.8, y + 0.08, 0.55, 0.4, str(i + 1), 18, True, NV, PP_ALIGN.CENTER)
        text(s, 1.7, y + 0.06, 10.5, 0.6, d, 21, False, WH)

    # 8 trust
    s = slide(notes="These four principles are enforced in code, not just policy.")
    title(s, "Built to be trusted")
    tr = [("Grounded", "Answers come from retrieved passages only."), ("Traceable", "Document, page or section and chunk shown for every answer."),
          ("Abstains", "Below the similarity threshold or without evidence it says so."), ("Confidential", "Local by default; confidential passages never reach an external model; roles and audit log.")]
    for i, (a, b) in enumerate(tr):
        card(s, 0.6 + (i % 2) * 6.15, 1.5 + (i // 2) * 2.7, 5.95, 2.4, a, b, accent=[TL, AM][i % 2], bsize=15)

    # 9 evaluation
    s = slide(notes="Numbers come from the fixed synthetic test set. State clearly they are measurements on that set, not guarantees; faithfulness and citation are proxies pending human review.")
    title(s, "Measured, not claimed", f"{run['n_questions']} fixed test questions · {run['n_docs']} documents · {run['n_chunks']} chunks · K = {run['k']}")
    stat(s, 0.6, 1.9, 2.85, pct(run["recall_at_k"]), "Recall@K", NV)
    stat(s, 3.65, 1.9, 2.85, pct(run["abstention_rate"]), "unanswerable questions refused", TL)
    stat(s, 6.7, 1.9, 2.85, pct(run["answer_rate"]), "answerable questions answered", NV)
    stat(s, 9.75, 1.9, 2.95, f"{run['avg_latency_ms']} ms", "mean response time", TL)
    text(s, 0.6, 4.1, 12.1, 1.2, ["Also tracked: Precision@K · answer relevance · faithfulness · citation correctness · P95 latency · document and chunk counts",
                                  "Human review table confirms the automatic faithfulness and citation proxies"], 16, False, DK)
    note = ("Baseline from the development lexical embedder; rebuild with the real stack: python scripts/build_docs.py" if run["embedder"].startswith("hashing")
            else f"Embedder: {run['embedder']} · answer mode: {run['llm']}")
    text(s, 0.6, 6.3, 12.1, 0.6, note + ". Results describe this test set only.", 13, False, GR, italic=True)

    # 10 roadmap
    s = slide(notes="Eight weeks; every deliverable is implemented.")
    title(s, "Eight-week roadmap, delivered")
    s.shapes.add_picture(str(FIG / "fig1_roadmap.png"), I(0.6), I(1.4), width=I(8.2))
    text(s, 9.1, 1.6, 3.8, 4.5, ["Workstream A: AI / backend", "Workstream B: dashboard, testing, documentation", "Solo project, executed as two workstreams with agreed module interfaces."], 17, False, DK)

    # 11 risks
    s = slide(notes="Each risk has a concrete control in the system.")
    title(s, "Risks and the controls built in")
    s.shapes.add_picture(str(FIG / "fig4_risk.png"), I(0.6), I(1.4), height=I(5.4))
    for i, (rid, name, l, im, ctrl) in enumerate(planning.RISKS):
        text(s, 6.4, 1.55 + i * 1.0, 6.4, 0.4, f"{rid}. {name}", 16, True, NV)
        text(s, 6.4, 1.95 + i * 1.0, 6.4, 0.5, ctrl, 13, False, DK)

    # 12 outcome
    s = slide(NV, "Close: working end-to-end system. Next: real documents with permission, local LLM, human review of faithfulness and citations.")
    title(s, "Outcome and next steps", color=WH)
    text(s, 0.8, 1.6, 5.8, 0.5, "Delivered", 22, True, AM)
    text(s, 0.8, 2.3, 5.8, 4.0, ["Ingestion → FAISS → grounded answers with citations", "Dashboard through FastAPI, roles, audit log", "Evaluation with human review and regression check",
                                 "User guide, technical documentation, final report"], 18, False, WH)
    text(s, 7.0, 1.6, 5.6, 0.5, "Next", 22, True, AM)
    text(s, 7.0, 2.3, 5.6, 4.0, ["Add approved institutional documents (with permission)", "Run with Sentence Transformers and a local LLM", "Human-review faithfulness and citations", "OCR, reranking and hybrid search"], 18, False, C(0xCA, 0xDC, 0xFC))
    text(s, 0.8, 6.4, 11.5, 0.5, "Thank you · Questions?", 24, True, AM)

    prs.save(str(DOCS / "Demo_Presentation.pptx"))


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    import make_figures

    make_figures.main()
    data = collect()
    build_user_guide(data)
    build_technical(data)
    build_report(data)
    build_deck(data)
    (DOCS / "build_info.json").write_text(json.dumps({"embedder": data["run"]["embedder"], "answer_mode": data["run"]["llm"],
                                                      "tests": data["tests"]}, indent=2))
    print("Built docs in", DOCS, "| embedder:", data["run"]["embedder"], "| tests:", data["tests"])


if __name__ == "__main__":
    main()
