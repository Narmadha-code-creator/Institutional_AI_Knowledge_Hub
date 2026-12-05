"""Evaluation metrics. All automatic scores are PROXIES - faithfulness and citation correctness
must be confirmed by human review (the dashboard stores that review next to each result)."""
from __future__ import annotations

import io
import json
import re
from statistics import mean

import numpy as np
import pandas as pd

from .textutils import tokenize


def parse_keywords(raw: str | None) -> list[str]:
    return [k.strip().lower() for k in re.split(r"[|;]", raw or "") if k.strip()]


def is_relevant(hit: dict, expected_doc: str | None, keywords: list[str]) -> bool:
    """A retrieved chunk is relevant if it is from the expected document and holds an expected keyword."""
    if expected_doc and expected_doc.lower() not in hit["document"].lower():
        return False
    text = hit["text"].lower()
    return any(k in text for k in keywords) if keywords else bool(expected_doc)


def score_question(q: dict, res: dict) -> dict:
    keywords = parse_keywords(q.get("expected_keywords"))
    answerable = bool(q.get("answerable", 1))
    hits = res["sources"]
    abstained = res["abstained"]
    out = {"recall_hit": None, "precision": None, "faithfulness": None, "relevance": None,
           "citation_ok": None, "behaviour_ok": None}

    if answerable:
        rel = [is_relevant(h, q.get("expected_doc"), keywords) for h in hits]
        out["recall_hit"] = int(any(rel))
        out["precision"] = (sum(rel) / len(hits)) if hits else 0.0
        out["behaviour_ok"] = int(not abstained)  # answerable question should be answered
        if not abstained:
            answer = re.sub(r"\[\d+\]", "", res["answer"]).lower()
            ctx_tokens = set(tokenize(" ".join(h["text"] for h in hits)))
            ans_tokens = tokenize(answer)
            out["faithfulness"] = (sum(t in ctx_tokens for t in ans_tokens) / len(ans_tokens)) if ans_tokens else 0.0
            out["relevance"] = (sum(k in answer for k in keywords) / len(keywords)) if keywords else None
            cited_rel = [rel[i - 1] for i in res["cited"] if i - 1 < len(rel)]
            out["citation_ok"] = int(any(cited_rel))
    else:
        out["behaviour_ok"] = int(abstained)  # unanswerable question should be refused
    return out


def summarise(rows: list[dict], k: int) -> dict:
    def avg(key: str) -> float | None:
        vals = [r[key] for r in rows if r.get(key) is not None]
        return round(float(mean(vals)), 4) if vals else None

    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    lat = [r["latency_ms"] for r in rows]
    return {
        "k": k,
        "n_questions": len(rows),
        "n_answerable": len(answerable),
        "recall_at_k": avg("recall_hit"),
        "precision_at_k": avg("precision"),
        "faithfulness_proxy": avg("faithfulness"),
        "relevance_proxy": avg("relevance"),
        "citation_proxy": avg("citation_ok"),
        "answer_rate": round(mean(r["behaviour_ok"] for r in answerable), 4) if answerable else None,
        "abstention_rate": round(mean(r["behaviour_ok"] for r in unanswerable), 4) if unanswerable else None,
        "avg_latency_ms": round(float(np.mean(lat)), 1) if lat else None,
        "p95_latency_ms": round(float(np.percentile(lat, 95)), 1) if lat else None,
    }


def results_to_csv(results: list[dict]) -> bytes:
    df = pd.DataFrame(results)
    return df.to_csv(index=False).encode("utf-8")


def build_pdf_report(run: dict, results: list[dict]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small")
    small.fontSize = 7
    small.leading = 9
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=1.2 * cm, rightMargin=1.2 * cm,
                            topMargin=1.2 * cm, bottomMargin=1.2 * cm)
    pct = lambda v: "n/a" if v is None else f"{v * 100:.1f}%"  # noqa: E731
    story = [
        Paragraph("Institutional AI Knowledge Hub - Evaluation Report", styles["Title"]),
        Paragraph(f"Run #{run['id']} | {run['run_at']} UTC | run by {run.get('run_by') or '-'} | K = {run['k']} | "
                  f"embedder: {run.get('embedder')} | answer mode: {run.get('llm')}", styles["Normal"]),
        Paragraph(f"{run.get('n_docs')} documents, {run.get('n_chunks')} indexed chunks, "
                  f"{run['n_questions']} test questions ({run['n_answerable']} answerable).", styles["Normal"]),
        Spacer(1, 8),
    ]
    metrics = [
        ["Metric", "Value", "Note"],
        ["Recall@K", pct(run["recall_at_k"]), "Relevant passage in top K (answerable questions)"],
        ["Precision@K", pct(run["precision_at_k"]), "Share of retrieved passages that are relevant"],
        ["Faithfulness (proxy)", pct(run["faithfulness_proxy"]), "Answer words found in retrieved text; human review required"],
        ["Citation correctness (proxy)", pct(run["citation_proxy"]), "Cited passage is a relevant one; human review required"],
        ["Answer rate", pct(run["answer_rate"]), "Answerable questions that received an answer"],
        ["Abstention rate", pct(run["abstention_rate"]), "Unanswerable questions correctly refused"],
        ["Avg / P95 latency", f"{run['avg_latency_ms']} / {run['p95_latency_ms']} ms", "Retrieval + generation on this machine"],
    ]
    t = Table(metrics, colWidths=[5.5 * cm, 3 * cm, 15 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    story += [t, Spacer(1, 10), Paragraph("Per-question results", styles["Heading2"])]
    rows = [["#", "Question", "Expected doc", "Answered?", "Recall", "Prec.", "Cite", "ms", "Answer"]]
    for i, r in enumerate(results, 1):
        top = json.loads(r["top_sources"]) if r.get("top_sources") else []
        rows.append([
            str(i), Paragraph(r["question"], small), r.get("expected_doc") or "-",
            "refused" if r["abstained"] else "answered",
            "-" if r["recall_hit"] is None else str(r["recall_hit"]),
            "-" if r["precision"] is None else f"{r['precision']:.2f}",
            "-" if r["citation_ok"] is None else str(r["citation_ok"]),
            f"{r['latency_ms']:.0f}", Paragraph((r["answer"] or "")[:260], small),
        ])
    qt = Table(rows, repeatRows=1, colWidths=[0.7 * cm, 6 * cm, 4 * cm, 1.8 * cm, 1.2 * cm, 1.2 * cm, 1.1 * cm, 1.2 * cm, 9.5 * cm])
    qt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 7),
                            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [qt, Spacer(1, 8),
              Paragraph("These are measurements on a fixed test set, not guarantees. Automatic faithfulness and "
                        "citation scores are proxies and must be confirmed by human review.", small)]
    doc.build(story)
    return buf.getvalue()
