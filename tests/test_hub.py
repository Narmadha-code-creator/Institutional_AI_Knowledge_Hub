"""Run with:  python -m unittest discover -s tests -v   (or: pytest)

Uses the lightweight hashing embedder so tests need no model download. The same code path
runs with Sentence Transformers + FAISS when those are installed and HUB_EMBED_BACKEND=auto.
"""
from __future__ import annotations

import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import auth  # noqa: E402
from hub.config import Settings  # noqa: E402
from hub.ingestion import ExtractionError, chunk_units, extract_units, window_words  # noqa: E402
from hub.service import HubError, HubService  # noqa: E402
from hub.textutils import split_sentences  # noqa: E402

ADMIN = {"username": "admin", "role": "admin"}
STUDENT = {"username": "stu", "role": "student"}
STAFF = {"username": "fac", "role": "staff"}


class ChunkingTests(unittest.TestCase):
    def test_count_matches_proposal_formula(self):
        for n, size, overlap in [(500, 200, 50), (1000, 100, 50), (333, 100, 20)]:
            words = [f"w{i}" for i in range(n)]
            expected = math.ceil((n - overlap) / (size - overlap))
            self.assertEqual(len(window_words(words, size, overlap)), expected)

    def test_overlap_is_shared(self):
        words = [f"w{i}" for i in range(100)]
        a, b = window_words(words, 40, 10)[:2]
        self.assertEqual(a.split()[-10:], b.split()[:10])

    def test_short_text_is_single_chunk(self):
        self.assertEqual(len(window_words("a b c".split(), 150, 30)), 1)

    def test_invalid_overlap(self):
        with self.assertRaises(ValueError):
            window_words(["a"] * 10, 5, 5)

    def test_sentence_split_keeps_abbreviations(self):
        self.assertEqual(len(split_sentences("The fee is Rs. 500 per course. It is due monthly.")), 2)


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.samples = ROOT / "data" / "sample_docs"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_txt_sections(self):
        units, _ = extract_units(self.samples / "Library_Manual.txt")
        self.assertIn("Borrowing Rules", {u.section for u in units})

    def test_docx_headings(self):
        units, _ = extract_units(self.samples / "Student_Handbook.docx")
        self.assertIn("Scholarships", {u.section for u in units})

    def test_empty_file_rejected(self):
        p = self.tmp / "empty.txt"
        p.write_text("   \n")
        with self.assertRaises(ExtractionError):
            extract_units(p)

    def test_unsupported_type(self):
        p = self.tmp / "x.exe"
        p.write_bytes(b"MZ")
        with self.assertRaises(ExtractionError):
            extract_units(p)

    def test_chunk_metadata(self):
        units, _ = extract_units(self.samples / "Library_Manual.txt")
        chunks = chunk_units(units, 30, 5)
        self.assertTrue(all(c.section for c in chunks))
        self.assertEqual([c.index for c in chunks], list(range(len(chunks))))

    def test_pdf_pages_and_header_removal(self):
        try:
            import fitz  # noqa: F401
        except ImportError:
            try:
                import pypdf  # noqa: F401
            except ImportError:
                self.skipTest("no PDF reader installed")
        units, meta = extract_units(self.samples / "Academic_Regulations.pdf")
        self.assertGreaterEqual(meta["pages"], 2)
        self.assertTrue(all(u.page for u in units))
        self.assertFalse(any("Greenfield Institute of Technology |" in u.text for u in units))


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "data" / "sample_docs", cls.tmp / "sample_docs")
        cls.svc = HubService(Settings(data_dir=cls.tmp, embed_backend="hashing"))
        cls.seed = cls.svc.seed_samples(ADMIN)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_all_samples_indexed(self):
        self.assertTrue(all(r["status"] == "indexed" for r in self.seed), self.seed)
        self.assertEqual(self.svc.stats()["documents"], 5)

    def test_grounded_answer_with_citation(self):
        r = self.svc.ask("What is the revaluation fee per paper?", STUDENT)
        self.assertFalse(r["abstained"])
        self.assertIn("1000", r["answer"])
        self.assertEqual(r["sources"][r["cited"][0] - 1]["document"], "Academic_Regulations.pdf")

    def test_abstains_without_evidence(self):
        r = self.svc.ask("Who won the cricket world cup in 2011?", STUDENT)
        self.assertTrue(r["abstained"])

    def test_role_permissions(self):
        q = "How many casual leave days do staff get per year?"
        self.assertTrue(self.svc.ask(q, STUDENT)["abstained"])
        r = self.svc.ask(q, STAFF)
        self.assertFalse(r["abstained"])
        self.assertIn("12", r["answer"])

    def test_category_filter(self):
        hits = self.svc.qa.retrieve("fee", "admin", category="Library")
        self.assertTrue(hits and all(h["category"] == "Library" for h in hits))

    def test_only_admin_can_ingest(self):
        with self.assertRaises(HubError):
            self.svc.ingest_bytes(b"hello world text here", "x.txt", "General", "student", STUDENT)

    def test_duplicate_and_bad_upload(self):
        f = ROOT / "data" / "sample_docs" / "Library_Manual.txt"
        self.assertEqual(self.svc.ingest_bytes(f.read_bytes(), "copy.txt", "Library", "student", ADMIN)["status"], "duplicate")
        self.assertEqual(self.svc.ingest_bytes(b"   \n", "blank.txt", "General", "student", ADMIN)["status"], "error")
        for d in self.svc.list_documents():
            if d["name"] == "blank.txt":
                self.svc.delete_document(d["id"], ADMIN)
        with self.assertRaises(HubError):
            self.svc.ingest_bytes(b"", "empty.txt", "General", "student", ADMIN)

    def test_unreadable_file_recorded_as_error(self):
        res = self.svc.ingest_bytes(b"not really a pdf", "broken.pdf", "General", "student", ADMIN)
        self.assertEqual(res["status"], "error")
        self.assertTrue(any(d["status"] == "error" and d["name"] == "broken.pdf" for d in self.svc.list_documents()))
        bad = [d for d in self.svc.list_documents() if d["name"] == "broken.pdf"][0]
        self.svc.delete_document(bad["id"], ADMIN)

    def test_evaluation_run_and_exports(self):
        out = self.svc.run_evaluation(ADMIN, k=4)
        self.assertEqual(out["n_questions"], 17)
        self.assertGreaterEqual(out["recall_at_k"], 0.9)
        self.assertGreater(out["abstention_rate"], 0)
        rid = out["run_id"]
        self.assertTrue(self.svc.export_eval_pdf(rid).startswith(b"%PDF"))
        self.assertIn(b"question", self.svc.export_eval_csv(rid)[:200])
        first = self.svc.get_eval_results(rid)[0]
        self.svc.save_human_review(first["id"], 1, 1)
        self.assertEqual(self.svc.get_eval_results(rid)[0]["human_faithfulness"], 1)

    def test_delete_removes_vectors(self):
        before = self.svc.store.count
        res = self.svc.ingest_bytes(b"1. Parking Rules\nVisitors may park in lot B only after 6 PM on weekdays.", "parking.txt", "General", "student", ADMIN)
        self.assertEqual(res["status"], "indexed")
        self.assertGreater(self.svc.store.count, before)
        self.svc.delete_document(res["doc_id"], ADMIN)
        self.assertEqual(self.svc.store.count, before)

    def test_index_rebuild_matches(self):
        n = self.svc.reindex_all(ADMIN)
        self.assertEqual(n, self.svc.store.count)
        self.assertFalse(self.svc.ask("What is the monthly mess fee?", STUDENT)["abstained"])


class AuthTests(unittest.TestCase):
    def test_password_and_token(self):
        h, salt = auth.hash_password("secret1")
        self.assertTrue(auth.verify_password("secret1", h, salt))
        self.assertFalse(auth.verify_password("wrong", h, salt))
        tok = auth.make_token("a", "admin", "k")
        self.assertEqual(auth.parse_token(tok, "k"), {"username": "a", "role": "admin"})
        self.assertIsNone(auth.parse_token(tok, "other-key"))
        self.assertIsNone(auth.parse_token("garbage", "k"))

    def test_role_rank(self):
        self.assertTrue(auth.can_access("admin", "staff"))
        self.assertFalse(auth.can_access("student", "staff"))


if __name__ == "__main__":
    unittest.main()
