"""Create sample docs (if missing), index them and load the test questions.  Usage: python scripts/seed_demo.py"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub.service import HubService  # noqa: E402

if not (ROOT / "data" / "sample_docs" / "manifest.json").exists():
    subprocess.check_call([sys.executable, str(ROOT / "scripts" / "make_sample_docs.py")])
svc = HubService()
for r in svc.seed_samples():
    print(f"{r['name']:<36} {r['status']:<10} {r.get('chunks', '')} {r.get('error', '')}")
print("Stats:", {k: v for k, v in svc.stats().items() if k in ("documents", "chunks", "test_questions")})
