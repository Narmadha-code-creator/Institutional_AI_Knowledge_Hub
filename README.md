# Institutional AI Knowledge Hub (Project 5.6)

Retrieval-based assistant that answers questions **only from approved institutional documents** and shows the
document, page/section and passage behind every answer. If the evidence is not there, it says so.

Proposed by Narmadha S D · Sri Sairam Engineering College · IT · AI/ML

```
PDF/DOCX/TXT ─► extract ─► clean ─► chunk (overlap) ─► Sentence-Transformer embeddings ─► FAISS + SQLite metadata
                                                                                              │
question ─► embedding ─► FAISS top-K ─► permission/category filter ─► grounded answer ─► citations ─► log / evaluation
```

## Quick start

**Requirements:** Python 3.10+, ~8 GB RAM recommended, internet for the first install only.

```bat
run_windows.bat            :: Linux/macOS:  ./run_linux_mac.sh
```
It creates a virtual environment, installs `requirements.txt`, creates the **synthetic** sample documents, indexes them,
(first run) builds the reports and presentation with the real embedding model, starts the **FastAPI** service on port 8000 and
opens the **Streamlit** dashboard on port 8501 (which talks to the API). Sign in as `admin` / `admin123` and change the password.

The only thing you need to edit is **`.env`** (already created from `.env.example`):

| Variable | When you need it |
|---|---|
| `HUB_ADMIN_PASSWORD`, `HUB_SECRET_KEY` | Always change before real use |
| `HUB_LLM_BACKEND=ollama` + `OLLAMA_MODEL` | Local LLM answers (install Ollama first) |
| `HUB_LLM_BACKEND=endpoint` + `HUB_LLM_ENDPOINT`, `HUB_LLM_MODEL`, `HUB_LLM_API_KEY`, `HUB_ALLOW_REMOTE_LLM=true` | Approved model endpoint (e.g. Groq) - only after confirming data rules |
| `HUB_MODE=local` | Run without the API (single process) |

Everything else works with the defaults. Manual steps:
```bash
python -m venv .venv && .venv\Scripts\activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python scripts/make_sample_docs.py && python scripts/seed_demo.py
uvicorn api.main:app --port 8000                       # terminal 1  (docs: http://localhost:8000/docs)
streamlit run app/streamlit_app.py                     # terminal 2
```

## Deliverables (proposal Section 20)

| # | Deliverable | Where |
|---|---|---|
| 1 | Ingestion and indexing pipeline | `hub/ingestion.py`, `hub/embeddings.py`, `hub/vector_store.py` |
| 2 | Searchable knowledge base (Sentence Transformers + FAISS) | `data/index/`, `data/hub.sqlite3` (created on first run) |
| 3 | Q&A assistant with passages and citations | `hub/qa.py`, `hub/generator.py` |
| 4 | Dashboard: documents, question testing, result visualisation | `app/streamlit_app.py` (7 modules), `api/main.py` |
| 5 | Test-question set and evaluation report | `data/sample_docs/test_questions.csv`, `docs/Evaluation_Report.pdf`, `docs/Evaluation_Results.csv` |
| 6 | Source code, setup, technical documentation, final demonstration | this repository, `docs/Technical_Documentation.docx`, `docs/User_Guide.docx`, `docs/Final_Report.docx`, `docs/Demo_Presentation.pptx` |

`python scripts/build_docs.py` regenerates all of `docs/` (figures, reports, deck) from a fresh evaluation using your configured embedder.
The shipped copies were built with the development lexical embedder, so rebuild them once Sentence Transformers is installed (`run_windows.bat` does this on first run).

## Project layout

| Path | Purpose |
|---|---|
| `hub/ingestion.py` | PDF (PyMuPDF), DOCX (python-docx), TXT extraction; header/footer + page-number cleaning; overlapping chunker with page/section metadata |
| `hub/embeddings.py` | Sentence Transformers embedder (+ dev-only hashing fallback) |
| `hub/vector_store.py` | FAISS `IndexIDMap2(IndexFlatIP)`; vector id = SQLite chunk id (NumPy fallback if FAISS missing) |
| `hub/qa.py`, `hub/generator.py` | Retrieval, role/category filtering, abstention, grounded answer (extractive or Ollama) |
| `hub/evaluation.py` | Recall@K, Precision@K, faithfulness/relevance/citation proxies, latency, CSV + PDF report |
| `hub/service.py` | One service layer used by the API and the dashboard |
| `hub/db.py`, `hub/auth.py` | SQLite schema; PBKDF2 passwords, signed tokens, roles `student < staff < admin` |
| `api/main.py` | FastAPI endpoints (login, upload, ask, evaluation, users, audit) |
| `hub/backend.py`, `hub/planning.py` | Dashboard -> API client; roadmap, effort, risk and chunk-formula data (Figures 1-4) |
| `app/streamlit_app.py` | Seven modules: Overview, Knowledge/Ingestion, AI Assistant, Testing Laboratory, Evaluation & Reports, Planning & Analytics, Administration |
| `scripts/` | Sample documents, demo seeding, CLI evaluation, figure and document builders |
| `docs/` | User guide, technical documentation, final report, demo deck, evaluation report, figures |
| `tests/` | 40 unit, integration, security and API-contract tests |

## How it maps to the proposal

* **Objectives 1-4** – ingestion for PDF/DOCX/TXT, cleaning, chunking, Sentence Transformers embeddings, FAISS search.
* **Objectives 5-6** – answers use retrieved passages only; each answer lists document, page/section and chunk, and marks which passages were cited.
* **Objective 7** – dashboard modules as specified in Section 15.
* **Objective 8** – fixed test set (`data/sample_docs/test_questions.csv`) + the metrics of Section 16.
* **Design principles** – grounded answers, traceability, **abstention** (below a similarity threshold, or when the passages don't contain the answer), confidentiality (everything runs locally by default; no document text leaves the machine unless *you* point `OLLAMA_URL` elsewhere), measurable testing.
* "Training" in the dashboard = ingest → embed → index. No language model is trained.

## Answer generation

* `HUB_LLM_BACKEND=extractive` (default): picks the best-supporting sentences from the retrieved passages. No model, fully local, cannot invent facts.
* `HUB_LLM_BACKEND=endpoint`: any OpenAI-compatible approved endpoint. Blocked unless `HUB_ALLOW_REMOTE_LLM=true`; passages from confidential or restricted documents are never sent (the answer is then produced locally).
* `HUB_LLM_BACKEND=ollama`: install [Ollama](https://ollama.com), `ollama pull llama3.2:3b`; the model is prompted to use numbered passages only, cite `[n]`, and reply `NOT_FOUND` otherwise. If Ollama is unreachable the app falls back to extractive mode and says so.

## Evaluation

Test questions are CSV rows: `question, expected_doc, expected_keywords (a|b), answerable (1/0)`.
A retrieved passage counts as *relevant* when it comes from the expected document **and** contains an expected keyword.

* **Recall@K / Precision@K** – computed on answerable questions.
* **Faithfulness / citation correctness** – automatic *proxies* (answer words found in retrieved text; cited passage is relevant). The dashboard has a **human-review table** to confirm them; report those, not the proxies.
* **Abstention rate** – share of unanswerable questions correctly refused. **Answer rate** – answerable questions that got an answer.
* **Latency** – mean and P95 on your machine.
* Export CSV or PDF from *Evaluation & Reports* or `python scripts/run_evaluation.py --pdf report.pdf`.

Do not quote any percentage until you have run the test set on your own documents.

## Tuning

`HUB_CHUNK_WORDS` / `HUB_CHUNK_OVERLAP` (Figure 3 of the proposal), `HUB_TOP_K`, and `HUB_MIN_SCORE` (abstention threshold, cosine
similarity; default 0.30 for MiniLM). Changing the embedding model: set `HUB_EMBED_MODEL` and press **Rebuild index** (done automatically at start-up if a mismatch is detected).

## Confidentiality checklist

1. Use public, openly licensed or synthetic documents until permission is confirmed (the bundled samples are synthetic).
2. Confirm where files (`data/uploads`), embeddings (`data/index`), logs and answers (`data/hub.sqlite3`) are stored.
3. Keep `HUB_LLM_BACKEND=extractive` or a local Ollama model; don't use a public AI API for confidential files.
4. Use the *minimum role* setting per document; change default credentials; set `HUB_SECRET_KEY`.

## Known limitations

* Scanned PDFs (images) are not supported – OCR is out of scope; they are flagged as errors in the library.
* The extractive generator can answer a question with a loosely related sentence when the topic words overlap (e.g. a question about an MBA fee matching a scholarship "tuition fee" sentence). Raise `HUB_MIN_SCORE`, use Ollama, and keep unanswerable questions in your test set to measure this.
* Tables inside PDFs are extracted as plain text lines.
* Basic access control only (3 roles, per-document minimum role) – not a replacement for institutional identity management.
* The dashboard talks to FastAPI by default (`HUB_MODE=api`); `HUB_MODE=local` skips the API.

## Tests

```bash
python -m unittest discover -s tests -v
```
