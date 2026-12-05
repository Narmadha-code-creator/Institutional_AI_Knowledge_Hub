"""Backends used by the dashboard.

LocalBackend  - calls HubService in-process (HUB_MODE=local).
ApiBackend    - calls the FastAPI service over HTTP (HUB_MODE=api, the default): Streamlit -> FastAPI -> hub.
Both expose the same methods; `user` is the dict returned by login() (the API backend keeps its token in it).
"""
from __future__ import annotations

from .config import Settings
from .service import HubError, HubService


class LocalBackend:
    mode = "local"

    def __init__(self, settings: Settings | None = None):
        self.svc = HubService(settings)

    def login(self, username, password):
        return self.svc.authenticate(username, password)

    def info(self, user):
        return self.svc.config_info()

    def stats(self, user):
        return self.svc.stats()

    def audit_log(self, user, limit=200):
        return self.svc.audit_log(limit)

    def documents(self, user):
        return self.svc.list_documents()

    def categories(self, user):
        return self.svc.categories()

    def upload(self, user, filename, data, category, min_role, confidential=False):
        try:
            return self.svc.ingest_bytes(data, filename, category, min_role, user, confidential)
        except HubError as exc:
            return {"name": filename, "status": "error", "error": str(exc)}

    def delete_document(self, user, doc_id):
        self.svc.delete_document(doc_id, user)

    def update_access(self, user, doc_id, category, min_role, confidential=False):
        self.svc.update_document_access(doc_id, category, min_role, user, confidential)

    def reindex(self, user):
        return self.svc.reindex_all(user)

    def seed(self, user):
        return self.svc.seed_samples(user)

    def ask(self, user, question, category=None, k=None, as_role=None):
        return self.svc.ask(question, user, category, k, as_role)

    def test_questions(self, user):
        return self.svc.list_test_questions()

    def add_test_question(self, user, question, expected_doc, expected_keywords, answerable):
        self.svc.add_test_question(question, expected_doc, expected_keywords, answerable, user)

    def load_test_questions(self, user, data):
        return self.svc.load_test_questions_csv(data, user)

    def delete_test_question(self, user, qid):
        self.svc.delete_test_question(qid, user)

    def run_eval(self, user, k=None):
        return self.svc.run_evaluation(user, k)

    def eval_runs(self, user):
        return self.svc.list_eval_runs()

    def eval_run(self, user, run_id):
        return self.svc.get_eval_run(run_id)

    def eval_results(self, user, run_id):
        return self.svc.get_eval_results(run_id)

    def save_review(self, user, result_id, faithful, citation):
        self.svc.save_human_review(result_id, faithful, citation)

    def export_csv(self, user, run_id):
        return self.svc.export_eval_csv(run_id)

    def export_pdf(self, user, run_id):
        return self.svc.export_eval_pdf(run_id)

    def compare_runs(self, user, run_a, run_b):
        return self.svc.compare_runs(run_a, run_b)

    def users(self, user):
        return self.svc.list_users()

    def create_user(self, user, username, password, role):
        self.svc.create_user(username, password, role, user["username"])

    def set_role(self, user, username, role):
        self.svc.set_role(username, role, user)

    def delete_user(self, user, username):
        self.svc.delete_user(username, user)

    def change_password(self, user, old, new):
        self.svc.change_password(user["username"], old, new)


class ApiBackend:
    mode = "api"

    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")

    # ------------------------------------------------------------------ http helper
    def _req(self, method: str, path: str, user: dict | None = None, raw: bool = False, **kw):
        import requests

        headers = {"Authorization": f"Bearer {user['token']}"} if user and user.get("token") else {}
        try:
            resp = requests.request(method, self.base + path, headers=headers, timeout=kw.pop("timeout", 300), **kw)
        except requests.ConnectionError as exc:
            raise HubError(f"Cannot reach the API at {self.base}. Start it with:  uvicorn api.main:app --port 8000") from exc
        if resp.status_code == 401 and user:
            raise HubError("Your session expired. Please sign in again.")
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except Exception:
                detail = resp.text
            if isinstance(detail, list):  # pydantic validation errors
                detail = "; ".join(str(d.get("msg", d)) for d in detail)
            raise HubError(str(detail))
        return resp.content if raw else resp.json()

    def health(self):
        return self._req("GET", "/health", timeout=5)

    # ------------------------------------------------------------------ auth / info
    def login(self, username, password):
        try:
            data = self._req("POST", "/auth/login", json={"username": username, "password": password})
        except HubError as exc:
            if "Cannot reach" in str(exc):
                raise
            return None
        return {"username": data["username"], "role": data["role"], "token": data["access_token"]}

    def info(self, user):
        return self._req("GET", "/config", user)

    def stats(self, user):
        return self._req("GET", "/stats", user)

    def audit_log(self, user, limit=200):
        return self._req("GET", "/audit", user, params={"limit": limit})

    # ------------------------------------------------------------------ documents
    def documents(self, user):
        return self._req("GET", "/documents", user)

    def categories(self, user):
        return self._req("GET", "/categories", user)

    def upload(self, user, filename, data, category, min_role, confidential=False):
        try:
            return self._req("POST", "/documents/upload", user, files={"file": (filename, data)},
                             data={"category": category, "min_role": min_role, "confidential": str(bool(confidential)).lower()})
        except HubError as exc:
            if "Cannot reach" in str(exc):
                raise
            return {"name": filename, "status": "error", "error": str(exc)}

    def delete_document(self, user, doc_id):
        self._req("DELETE", f"/documents/{doc_id}", user)

    def update_access(self, user, doc_id, category, min_role, confidential=False):
        self._req("PATCH", f"/documents/{doc_id}", user, json={"category": category, "min_role": min_role, "confidential": confidential})

    def reindex(self, user):
        return self._req("POST", "/documents/reindex", user)["chunks_indexed"]

    def seed(self, user):
        return self._req("POST", "/documents/seed", user)

    # ------------------------------------------------------------------ Q&A
    def ask(self, user, question, category=None, k=None, as_role=None):
        return self._req("POST", "/ask", user, json={"question": question, "category": category, "k": k, "as_role": as_role})

    # ------------------------------------------------------------------ testing / evaluation
    def test_questions(self, user):
        return self._req("GET", "/test-questions", user)

    def add_test_question(self, user, question, expected_doc, expected_keywords, answerable):
        self._req("POST", "/test-questions", user, json={"question": question, "expected_doc": expected_doc,
                                                         "expected_keywords": expected_keywords, "answerable": answerable})

    def load_test_questions(self, user, data):
        return self._req("POST", "/test-questions/upload", user, files={"file": ("questions.csv", data)})["loaded"]

    def delete_test_question(self, user, qid):
        self._req("DELETE", f"/test-questions/{qid}", user)

    def run_eval(self, user, k=None):
        return self._req("POST", "/evaluation/run", user, json={"k": k})

    def eval_runs(self, user):
        return self._req("GET", "/evaluation/runs", user)

    def eval_run(self, user, run_id):
        return self._req("GET", f"/evaluation/runs/{run_id}", user)["run"]

    def eval_results(self, user, run_id):
        return self._req("GET", f"/evaluation/runs/{run_id}", user)["results"]

    def save_review(self, user, result_id, faithful, citation):
        self._req("PUT", f"/evaluation/results/{result_id}/review", user, json={"faithful": faithful, "citation": citation})

    def export_csv(self, user, run_id):
        return self._req("GET", f"/evaluation/runs/{run_id}/report.csv", user, raw=True)

    def export_pdf(self, user, run_id):
        return self._req("GET", f"/evaluation/runs/{run_id}/report.pdf", user, raw=True)

    def compare_runs(self, user, run_a, run_b):
        return self._req("GET", "/evaluation/compare", user, params={"baseline": run_a, "new": run_b})

    # ------------------------------------------------------------------ administration
    def users(self, user):
        return self._req("GET", "/users", user)

    def create_user(self, user, username, password, role):
        self._req("POST", "/users", user, json={"username": username, "password": password, "role": role})

    def set_role(self, user, username, role):
        self._req("PUT", f"/users/{username}/role", user, json={"role": role})

    def delete_user(self, user, username):
        self._req("DELETE", f"/users/{username}", user)

    def change_password(self, user, old, new):
        self._req("POST", "/auth/password", user, json={"old_password": old, "new_password": new})


def make_backend(settings: Settings | None = None):
    s = settings or Settings()
    return ApiBackend(s.api_url) if s.mode.lower() == "api" else LocalBackend(s)
