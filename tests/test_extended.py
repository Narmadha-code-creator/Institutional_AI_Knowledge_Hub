"""Security, generator, planning, regression and API-contract tests."""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import planning  # noqa: E402
from hub.config import Settings  # noqa: E402
from hub.generator import NOT_FOUND, Generator  # noqa: E402
from hub.ingestion import window_words  # noqa: E402
from hub.service import HubError, HubService  # noqa: E402

ADMIN = {"username": "admin", "role": "admin"}
STUDENT = {"username": "stu", "role": "student"}

HITS_PUBLIC = [{"document": "a.txt", "location": "page 1", "text": "The fee is Rs. 500.", "confidential": False}]
HITS_SECRET = [{"document": "b.txt", "location": "page 1", "text": "The fee is Rs. 900.", "confidential": True}]


def fake_post(captured):
    class Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "The fee is Rs. 500 [1]."}}], "response": "The fee is Rs. 500 [1]."}

    def post(url, **kwargs):
        captured.append((url, kwargs))
        return Resp()

    return post


class GeneratorSecurityTests(unittest.TestCase):
    def settings(self, **kw):
        base = dict(data_dir=Path(tempfile.gettempdir()), llm_backend="endpoint", llm_endpoint="https://llm.example.com/v1",
                    llm_model="m", llm_api_key="KEY", allow_remote_llm="true")
        base.update(kw)
        return Settings(**base)

    def test_remote_blocked_unless_allowed(self):
        calls = []
        with mock.patch("requests.post", fake_post(calls)):
            text, mode = Generator(self.settings(allow_remote_llm="false")).generate("What is the fee?", HITS_PUBLIC)
        self.assertEqual(calls, [])
        self.assertIn("remote model disabled", mode)
        self.assertIn("500", text)

    def test_confidential_passages_never_leave(self):
        calls = []
        with mock.patch("requests.post", fake_post(calls)):
            text, mode = Generator(self.settings()).generate("What is the fee?", HITS_SECRET)
        self.assertEqual(calls, [], "confidential text must not be sent to a remote endpoint")
        self.assertIn("confidential", mode)

    def test_public_passages_use_endpoint_with_key(self):
        calls = []
        with mock.patch("requests.post", fake_post(calls)):
            text, mode = Generator(self.settings()).generate("What is the fee?", HITS_PUBLIC)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][0].endswith("/chat/completions"))
        self.assertEqual(calls[0][1]["headers"]["Authorization"], "Bearer KEY")
        self.assertIn("endpoint:m", mode)

    def test_localhost_ollama_is_local(self):
        g = Generator(self.settings(llm_backend="ollama", ollama_url="http://localhost:11434"))
        self.assertFalse(g.is_remote())
        self.assertTrue(Generator(self.settings(llm_backend="ollama", ollama_url="http://10.0.0.5:11434")).is_remote())

    def test_endpoint_failure_falls_back_to_extractive(self):
        with mock.patch("requests.post", side_effect=RuntimeError("down")):
            text, mode = Generator(self.settings()).generate("What is the fee?", HITS_PUBLIC)
        self.assertIn("unavailable", mode)
        self.assertIn("500", text)

    def test_extractive_abstains_on_unrelated_passage(self):
        g = Generator(Settings(data_dir=Path(tempfile.gettempdir())))
        self.assertEqual(g._extractive("Who won the cricket world cup?", HITS_PUBLIC), NOT_FOUND)


class PlanningTests(unittest.TestCase):
    def test_figure3_values_match_proposal(self):
        expected = {100: 999, 150: 500, 200: 333, 300: 200, 400: 143, 500: 111, 700: 77}
        for size, n in expected.items():
            self.assertEqual(planning.chunk_count(50_000, size, 50), n)

    def test_formula_matches_real_chunker(self):
        for n, size, ov in [(5000, 200, 50), (777, 150, 30), (90, 100, 20)]:
            self.assertEqual(planning.chunk_count(n, size, ov), len(window_words(["w"] * n, size, ov)))

    def test_effort_sums_to_100_and_risk_levels(self):
        self.assertTrue(all(a + b == 100 for a, b in zip(planning.EFFORT_A, planning.EFFORT_B)))
        self.assertEqual(len(planning.ROADMAP), 8)
        levels = {r[0]: planning.risk_level(r[2], r[3]) for r in planning.RISKS}
        self.assertEqual(levels[4], "low")  # confidential-data exposure: low likelihood, controlled


class ServiceExtrasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "data" / "sample_docs", cls.tmp / "sample_docs")
        cls.svc = HubService(Settings(data_dir=cls.tmp, embed_backend="hashing"))
        cls.svc.seed_samples(ADMIN)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_restricted_documents_flagged_confidential(self):
        hits = self.svc.qa.retrieve("casual leave days", "admin")
        staff_hits = [h for h in hits if h["document"].startswith("Staff")]
        self.assertTrue(staff_hits and all(h["confidential"] for h in staff_hits))
        pub = [h for h in self.svc.qa.retrieve("library fine", "admin") if h["document"].startswith("Library")]
        self.assertTrue(pub and not any(h["confidential"] for h in pub))

    def test_admin_can_test_as_other_role_but_student_cannot_escalate(self):
        q = "How many casual leave days do staff get per year?"
        self.assertFalse(self.svc.ask(q, ADMIN, as_role="staff")["abstained"])
        self.assertTrue(self.svc.ask(q, ADMIN, as_role="student")["abstained"])
        self.assertTrue(self.svc.ask(q, STUDENT, as_role="admin")["abstained"])

    def test_regression_compare(self):
        a = self.svc.run_evaluation(ADMIN, 4)["run_id"]
        b = self.svc.run_evaluation(ADMIN, 1)["run_id"]
        cmp = self.svc.compare_runs(a, b)
        self.assertEqual({m["metric"] for m in cmp["metrics"]} >= {"recall_at_k", "precision_at_k"}, True)
        self.assertIsInstance(cmp["changed"], list)
        with self.assertRaises(HubError):
            self.svc.compare_runs(a, 9999)

    def test_stats_and_config(self):
        st = self.svc.stats()
        self.assertIn("tested_total", st)
        info = self.svc.config_info()
        self.assertEqual(info["top_k"], self.svc.s.top_k)
        self.assertIn("embedder", info["backend"])

    def test_change_password(self):
        self.svc.create_user("pwuser", "abcdef", "student")
        with self.assertRaises(HubError):
            self.svc.change_password("pwuser", "wrong", "newpass1")
        self.svc.change_password("pwuser", "abcdef", "newpass1")
        self.assertIsNotNone(self.svc.authenticate("pwuser", "newpass1"))
        self.assertIsNone(self.svc.authenticate("pwuser", "abcdef"))

    def test_confidential_flag_roundtrip(self):
        res = self.svc.ingest_bytes(b"1. Secret Memo\nThe vault code review happens every Monday morning.", "memo.txt", "HR", "student", ADMIN, True)
        row = [d for d in self.svc.list_documents() if d["id"] == res["doc_id"]][0]
        self.assertEqual(row["confidential"], 1)
        self.svc.update_document_access(res["doc_id"], "HR", "student", ADMIN, False)
        row = [d for d in self.svc.list_documents() if d["id"] == res["doc_id"]][0]
        self.assertEqual(row["confidential"], 0)
        self.svc.delete_document(res["doc_id"], ADMIN)


class ApiContractTests(unittest.TestCase):
    """The dashboard's ApiBackend must only call routes that api/main.py really defines."""

    def test_backend_routes_exist_in_api(self):
        api = (ROOT / "api" / "main.py").read_text()
        defined = {(m.upper(), re.sub(r"\{[^}]+\}", "{}", p)) for m, p in re.findall(r'@app\.(get|post|put|patch|delete)\("([^"]+)"', api)}
        backend = (ROOT / "hub" / "backend.py").read_text()
        used = set()
        for m, p in re.findall(r'_req\(\s*"([A-Z]+)",\s*f?"([^"]+)"', backend):
            used.add((m, re.sub(r"\{[^}]+\}", "{}", p)))
        self.assertGreater(len(used), 20)
        self.assertEqual(used - defined, set(), f"backend calls undefined routes: {used - defined}")


if __name__ == "__main__":
    unittest.main()
