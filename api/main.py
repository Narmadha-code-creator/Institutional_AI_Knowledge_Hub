"""FastAPI backend (the dashboard talks to this service).

Run:   uvicorn api.main:app --port 8000        Interactive docs:  http://localhost:8000/docs
Every endpoint except /health and /auth/login needs  Authorization: Bearer <token>.
"""
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import Response  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from hub.service import HubError, HubService  # noqa: E402

app = FastAPI(title="Institutional AI Knowledge Hub API", version="1.0.0")
svc = HubService()


# ------------------------------------------------------------------ request bodies
class LoginBody(BaseModel):
    username: str
    password: str


class PasswordBody(BaseModel):
    old_password: str
    new_password: str


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    category: Optional[str] = None
    k: Optional[int] = Field(default=None, ge=1, le=20)
    as_role: Optional[str] = None  # admins only: test what another role would see


class EvalBody(BaseModel):
    k: Optional[int] = Field(default=None, ge=1, le=20)


class UserBody(BaseModel):
    username: str
    password: str
    role: str = "student"


class RoleBody(BaseModel):
    role: str


class AccessBody(BaseModel):
    category: str = "General"
    min_role: str = "student"
    confidential: bool = False


class TestQuestionBody(BaseModel):
    question: str
    expected_doc: str = ""
    expected_keywords: str = ""
    answerable: bool = True


class ReviewBody(BaseModel):
    faithful: Optional[int] = None
    citation: Optional[int] = None


# ------------------------------------------------------------------ auth helpers
def current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token. POST /auth/login first.")
    user = svc.user_from_token(authorization.split(" ", 1)[1])
    if not user:
        raise HTTPException(401, "Invalid or expired token.")
    return user


def admin_user(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Administrator permission required.")
    return user


def guarded(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HubError as exc:
        raise HTTPException(400, str(exc)) from exc


# ------------------------------------------------------------------ public
@app.get("/health")
def health():
    st = svc.stats()
    return {"status": "ok", "documents": st["documents"], "chunks": st["chunks"], **st["backend"]}


@app.post("/auth/login")
def login(body: LoginBody):
    user = svc.authenticate(body.username, body.password)
    if not user:
        raise HTTPException(401, "Wrong username or password.")
    return {"access_token": svc.issue_token(user), "token_type": "bearer", **user}


@app.post("/auth/password")
def change_password(body: PasswordBody, user: dict = Depends(current_user)):
    guarded(svc.change_password, user["username"], body.old_password, body.new_password)
    return {"changed": True}


# ------------------------------------------------------------------ info
@app.get("/config")
def config(user: dict = Depends(current_user)):
    return svc.config_info()


@app.get("/stats")
def stats(user: dict = Depends(current_user)):
    return svc.stats()


# ------------------------------------------------------------------ documents
@app.get("/documents")
def documents(user: dict = Depends(current_user)):
    return svc.list_documents()


@app.get("/categories")
def categories(user: dict = Depends(current_user)):
    return svc.categories()


@app.post("/documents/upload")
async def upload(file: UploadFile = File(...), category: str = Form("General"), min_role: str = Form("student"),
                 confidential: str = Form("false"), user: dict = Depends(admin_user)):
    data = await file.read()
    return guarded(svc.ingest_bytes, data, file.filename or "upload", category, min_role, user,
                   confidential.strip().lower() in ("1", "true", "yes"))


@app.post("/documents/reindex")
def reindex(user: dict = Depends(admin_user)):
    return {"chunks_indexed": guarded(svc.reindex_all, user)}


@app.post("/documents/seed")
def seed(user: dict = Depends(admin_user)):
    return guarded(svc.seed_samples, user)


@app.patch("/documents/{doc_id}")
def update_document(doc_id: int, body: AccessBody, user: dict = Depends(admin_user)):
    guarded(svc.update_document_access, doc_id, body.category, body.min_role, user, body.confidential)
    return {"updated": doc_id}


@app.delete("/documents/{doc_id}")
def delete_document(doc_id: int, user: dict = Depends(admin_user)):
    guarded(svc.delete_document, doc_id, user)
    return {"deleted": doc_id}


# ------------------------------------------------------------------ question answering
@app.post("/ask")
def ask(body: AskBody, user: dict = Depends(current_user)):
    return guarded(svc.ask, body.question, user, body.category, body.k, body.as_role)


# ------------------------------------------------------------------ test questions & evaluation
@app.get("/test-questions")
def test_questions(user: dict = Depends(admin_user)):
    return svc.list_test_questions()


@app.post("/test-questions")
def add_test_question(body: TestQuestionBody, user: dict = Depends(admin_user)):
    guarded(svc.add_test_question, body.question, body.expected_doc, body.expected_keywords, body.answerable, user)
    return {"added": True}


@app.post("/test-questions/upload")
async def upload_questions(file: UploadFile = File(...), user: dict = Depends(admin_user)):
    return {"loaded": guarded(svc.load_test_questions_csv, await file.read(), user)}


@app.delete("/test-questions/{qid}")
def delete_test_question(qid: int, user: dict = Depends(admin_user)):
    guarded(svc.delete_test_question, qid, user)
    return {"deleted": qid}


@app.post("/evaluation/run")
def run_eval(body: EvalBody, user: dict = Depends(admin_user)):
    return guarded(svc.run_evaluation, user, body.k)


@app.get("/evaluation/runs")
def eval_runs(user: dict = Depends(admin_user)):
    return svc.list_eval_runs()


@app.get("/evaluation/compare")
def eval_compare(baseline: int, new: int, user: dict = Depends(admin_user)):
    return guarded(svc.compare_runs, baseline, new)


@app.get("/evaluation/runs/{run_id}")
def eval_run(run_id: int, user: dict = Depends(admin_user)):
    run = svc.get_eval_run(run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    return {"run": run, "results": svc.get_eval_results(run_id)}


@app.get("/evaluation/runs/{run_id}/report.csv")
def eval_csv(run_id: int, user: dict = Depends(admin_user)):
    return Response(svc.export_eval_csv(run_id), media_type="text/csv")


@app.get("/evaluation/runs/{run_id}/report.pdf")
def eval_pdf(run_id: int, user: dict = Depends(admin_user)):
    return Response(guarded(svc.export_eval_pdf, run_id), media_type="application/pdf")


@app.put("/evaluation/results/{result_id}/review")
def review(result_id: int, body: ReviewBody, user: dict = Depends(admin_user)):
    svc.save_human_review(result_id, body.faithful, body.citation)
    return {"saved": result_id}


# ------------------------------------------------------------------ administration
@app.get("/users")
def users(user: dict = Depends(admin_user)):
    return svc.list_users()


@app.post("/users")
def create_user(body: UserBody, user: dict = Depends(admin_user)):
    guarded(svc.create_user, body.username, body.password, body.role, user["username"])
    return {"created": body.username}


@app.put("/users/{username}/role")
def set_role(username: str, body: RoleBody, user: dict = Depends(admin_user)):
    guarded(svc.set_role, username, body.role, user)
    return {"updated": username}


@app.delete("/users/{username}")
def delete_user(username: str, user: dict = Depends(admin_user)):
    guarded(svc.delete_user, username, user)
    return {"deleted": username}


@app.get("/audit")
def audit(limit: int = 200, user: dict = Depends(admin_user)):
    return svc.audit_log(min(limit, 1000))
