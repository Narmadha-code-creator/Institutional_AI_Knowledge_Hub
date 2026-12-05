"""Command-line evaluation.  Usage: python scripts/run_evaluation.py [--k 4] [--pdf report.pdf]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub.service import HubService  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--k", type=int, default=None)
ap.add_argument("--pdf", help="also write the PDF report here")
ap.add_argument("--csv", help="also write the CSV report here")
a = ap.parse_args()

svc = HubService()
out = svc.run_evaluation({"username": "cli", "role": "admin"}, a.k)
for key, val in out.items():
    print(f"{key:>20}: {val}")
if a.pdf:
    Path(a.pdf).write_bytes(svc.export_eval_pdf(out["run_id"]))
if a.csv:
    Path(a.csv).write_bytes(svc.export_eval_csv(out["run_id"]))
