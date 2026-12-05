"""Institutional AI Knowledge Hub - Streamlit dashboard.

Run:  streamlit run app/streamlit_app.py
By default the dashboard talks to the FastAPI service (HUB_MODE=api, HUB_API_URL=http://localhost:8000).
Set HUB_MODE=local to run everything in one process without the API.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from hub import planning
from hub.auth import ROLES
from hub.backend import ApiBackend, make_backend
from hub.service import HubError

st.set_page_config(page_title="Institutional AI Knowledge Hub", page_icon="📚", layout="wide")
NAVY, TEAL, AMBER = "#1F3A5F", "#2A7F8E", "#E0A030"


@st.cache_resource(show_spinner="Starting backend...")
def get_backend():
    return make_backend()


be = get_backend()
PAGES = ["Overview", "Knowledge / Ingestion", "AI Assistant", "Testing Laboratory",
         "Evaluation & Reports", "Planning & Analytics", "Administration"]


def pct(v):
    return "n/a" if v is None else f"{v * 100:.1f}%"


def stop_on_error(exc: Exception):
    st.error(str(exc))
    st.stop()


# ----------------------------------------------------------------------------- connection check
if isinstance(be, ApiBackend):
    try:
        be.health()
    except Exception:
        st.title("📚 Institutional AI Knowledge Hub")
        st.error(f"The API is not reachable at {be.base}.")
        st.code("uvicorn api.main:app --port 8000", language="bash")
        st.caption("Start the API in a second terminal and refresh, or set HUB_MODE=local to run without it.")
        st.stop()


# ----------------------------------------------------------------------------- login
def login_view() -> None:
    st.title("📚 Institutional AI Knowledge Hub")
    st.caption("Retrieval-based assistant that answers only from approved institutional documents.")
    with st.form("login"):
        u = st.text_input("Username")
        p = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            try:
                user = be.login(u, p)
            except HubError as exc:
                stop_on_error(exc)
            if user:
                st.session_state.user = user
                st.rerun()
            st.error("Wrong username or password.")
    st.info("First run: sign in as **admin** with the password from HUB_ADMIN_PASSWORD, then change it in Administration.")


if "user" not in st.session_state:
    login_view()
    st.stop()

user = st.session_state.user
is_admin = user["role"] == "admin"
try:
    info = be.info(user)
except HubError as exc:
    if "expired" in str(exc):
        del st.session_state["user"]
        st.rerun()
    stop_on_error(exc)

with st.sidebar:
    st.title("📚 Knowledge Hub")
    st.write(f"Signed in as **{user['username']}** ({user['role']})")
    page = st.radio("Module", PAGES if is_admin else ["AI Assistant"], label_visibility="collapsed")
    if st.button("Sign out"):
        del st.session_state["user"]
        st.rerun()
    b = info["backend"]
    st.caption(f"Connection: {be.mode}\n\nEmbedder: {b['embedder']}\n\nVector store: {b['vector_store']}\n\nAnswers: {b['answer_mode']}")
    if "hashing" in b["embedder"]:
        st.warning("Dev fallback embedder active - install requirements.txt for real semantic search.")
    if info.get("remote_llm"):
        st.warning("Remote answer model configured. Confidential documents are never sent to it.")


def sources_view(res: dict) -> None:
    for i, h in enumerate(res["sources"], 1):
        mark = "✅ cited" if i in res["cited"] else ""
        lock = " 🔒" if h.get("confidential") else ""
        with st.expander(f"[{i}] {h['document']} - {h['location']} | similarity {h['score']:.2f} {mark}{lock}"):
            st.write(h["text"])
            st.caption(f"Category: {h['category']} | chunk id {h['chunk_id']}")


# ----------------------------------------------------------------------------- 1. Overview
if page == "Overview":
    st.header("Overview")
    try:
        s = be.stats(user)
    except HubError as exc:
        stop_on_error(exc)
    c = st.columns(6)
    c[0].metric("Documents indexed", s["documents"])
    c[1].metric("Indexed chunks", s["chunks"])
    c[2].metric("Questions asked", s["queries"])
    c[3].metric("Test questions executed", s["tested_total"])
    c[4].metric("Refused (no evidence)", s["abstained"])
    c[5].metric("Avg response", f"{s['avg_latency_ms']} ms" if s["avg_latency_ms"] else "n/a")
    if s["failed_documents"]:
        st.error(f"{s['failed_documents']} document(s) failed processing - see Knowledge / Ingestion.")
    if not s["documents"]:
        st.info("No documents yet. Go to **Knowledge / Ingestion** and upload files or load the sample set.")
    l, r = st.columns(2)
    if s["chunks_per_doc"]:
        l.plotly_chart(px.bar(pd.DataFrame(s["chunks_per_doc"]), x="name", y="n_chunks", title="Chunks per document",
                              color_discrete_sequence=[TEAL]), use_container_width=True)
    if s["by_category"]:
        r.plotly_chart(px.pie(pd.DataFrame(s["by_category"]), names="category", values="documents", title="Documents by category"), use_container_width=True)
    if s["queries_per_day"]:
        st.plotly_chart(px.line(pd.DataFrame(s["queries_per_day"]), x="day", y="queries", markers=True, title="Questions per day"), use_container_width=True)
    if s["last_run"]:
        lr = s["last_run"]
        st.subheader(f"Latest evaluation (run #{lr['id']}, K={lr['k']})")
        m = st.columns(5)
        m[0].metric("Recall@K", pct(lr["recall_at_k"]))
        m[1].metric("Precision@K", pct(lr["precision_at_k"]))
        m[2].metric("Answer relevance (proxy)", pct(lr["relevance_proxy"]))
        m[3].metric("Abstention rate", pct(lr["abstention_rate"]))
        m[4].metric("Avg latency", f"{lr['avg_latency_ms']} ms")
    st.subheader("Recent activity")
    st.dataframe(pd.DataFrame(be.audit_log(user, 10)), use_container_width=True, hide_index=True)

# ----------------------------------------------------------------------------- 2. Knowledge / Ingestion
elif page == "Knowledge / Ingestion":
    st.header("Knowledge / Ingestion")
    st.caption("“Training” here means adding documents, extracting text, creating embeddings and indexing them. No language model is trained.")
    st.warning("Upload only institution-approved or openly licensed documents. Do not upload confidential files unless the storage and answer model are approved and local.")
    with st.form("upload", clear_on_submit=True):
        files = st.file_uploader("PDF, DOCX or TXT files", type=["pdf", "docx", "txt", "md"], accept_multiple_files=True)
        c1, c2, c3 = st.columns(3)
        cat = c1.text_input("Category", "General")
        role = c2.selectbox("Minimum role allowed to see answers", ROLES, index=0)
        conf = c3.checkbox("Confidential (never sent to an external model)", value=False)
        go_btn = st.form_submit_button("Process & index", type="primary")
    if go_btn and files:
        bar = st.progress(0.0)
        for i, f in enumerate(files, 1):
            with st.spinner(f"Processing {f.name}..."):
                try:
                    res = be.upload(user, f.name, f.getvalue(), cat, role, conf)
                except HubError as exc:
                    stop_on_error(exc)
            msg = f"{res['name']}: {res['status']}" + (f" ({res['chunks']} chunks)" if res.get("chunks") else "") + (f" - {res['error']}" if res.get("error") else "")
            (st.success if res["status"] == "indexed" else st.warning if res["status"] == "duplicate" else st.error)(msg)
            bar.progress(i / len(files))
    c1, c2, _ = st.columns([1, 1, 3])
    if c1.button("Load sample documents"):
        try:
            for r in be.seed(user):
                st.write(f"{r['name']}: {r['status']}")
        except HubError as exc:
            st.error(str(exc))
    if c2.button("Rebuild index"):
        with st.spinner("Re-embedding all chunks..."):
            try:
                st.success(f"Re-indexed {be.reindex(user)} chunks.")
            except HubError as exc:
                st.error(str(exc))
    docs = be.documents(user)
    st.subheader("Document library")
    if docs:
        df = pd.DataFrame(docs).drop(columns=["id"])
        df["confidential"] = df["confidential"].astype(bool)
        st.dataframe(df, use_container_width=True, hide_index=True)
        failed = [d for d in docs if d["status"] == "error"]
        for d in failed:
            st.error(f"{d['name']}: {d['error']}")
    else:
        st.info("The library is empty.")

# ----------------------------------------------------------------------------- 3. AI Assistant
elif page == "AI Assistant":
    st.header("AI Assistant")
    st.caption("Answers come only from approved documents and always show their sources. If there is no evidence, the assistant says so.")
    cats = ["All"] + be.categories(user)
    cc1, cc2 = st.columns(2)
    category = cc1.selectbox("Search in", cats)
    k = cc2.slider("Passages to retrieve (K)", 1, 10, info["top_k"])
    history = st.session_state.setdefault("chat", [])
    for turn in history:
        with st.chat_message("user"):
            st.write(turn["question"])
        with st.chat_message("assistant"):
            st.write(turn["res"]["answer"])
            if turn["res"]["abstained"]:
                st.caption(f"No supported answer ({turn['res'].get('reason', '')}).")
            st.caption(f"{turn['res']['latency_ms']} ms · mode: {turn['res']['mode']}")
            sources_view(turn["res"])
    question = st.chat_input("Ask about regulations, policies, handbooks...")
    if question:
        try:
            history.append({"question": question, "res": be.ask(user, question, category, k)})
            st.rerun()
        except HubError as exc:
            st.error(str(exc))
    if history and st.button("Clear conversation"):
        st.session_state.chat = []
        st.rerun()

# ----------------------------------------------------------------------------- 4. Testing Laboratory
elif page == "Testing Laboratory":
    st.header("Testing Laboratory")
    t1, t2 = st.tabs(["Single question", "Predefined question set"])
    with t1:
        q = st.text_input("Test question")
        c1, c2 = st.columns(2)
        k = c1.slider("K", 1, 10, info["top_k"], key="labk")
        role = c2.selectbox("Test as role", ROLES, index=2)
        exp = st.text_input("Expected result (optional keywords, separate with |)", help="e.g. 75% | attendance")
        if st.button("Run", type="primary") and q:
            try:
                res = be.ask(user, q, None, k, as_role=role)
            except HubError as exc:
                stop_on_error(exc)
            m = st.columns(3)
            m[0].metric("Latency", f"{res['latency_ms']} ms")
            m[1].metric("Retrieval / generation", f"{res['retrieval_ms']} / {res['generation_ms']} ms")
            m[2].metric("Top similarity", f"{res['top_score']:.3f}", f"threshold {res['threshold']:.2f}", delta_color="off")
            st.write("**Answer:**", res["answer"])
            if res["abstained"]:
                st.warning(f"Refused: {res.get('reason')}")
            if exp.strip():
                kws = [x.strip().lower() for x in exp.replace(";", "|").split("|") if x.strip()]
                found = [kw for kw in kws if kw in res["answer"].lower()]
                in_ctx = [kw for kw in kws if any(kw in h["text"].lower() for h in res["sources"])]
                (st.success if len(found) == len(kws) else st.error)(
                    f"Expected result: {len(found)}/{len(kws)} keywords in the answer; {len(in_ctx)}/{len(kws)} present in retrieved passages.")
            st.subheader("Retrieved passages")
            sources_view(res)
    with t2:
        up = st.file_uploader("Upload test questions (CSV: question, expected_doc, expected_keywords, answerable)", type="csv")
        if up and st.button("Load questions"):
            try:
                st.success(f"Loaded {be.load_test_questions(user, up.getvalue())} questions.")
            except HubError as exc:
                st.error(str(exc))
        with st.expander("Add one question"):
            with st.form("addq", clear_on_submit=True):
                nq = st.text_input("Question")
                nd = st.text_input("Expected document (part of file name)")
                nk = st.text_input("Expected keywords (separate with |)")
                na = st.checkbox("Answerable from the documents", True)
                if st.form_submit_button("Add") and nq:
                    try:
                        be.add_test_question(user, nq, nd, nk, na)
                        st.rerun()
                    except HubError as exc:
                        st.error(str(exc))
        tq = be.test_questions(user)
        if tq:
            st.dataframe(pd.DataFrame(tq), use_container_width=True, hide_index=True)
            with st.expander("Delete a question"):
                qmap = {f"#{t['id']} {t['question'][:70]}": t["id"] for t in tq}
                pick = st.selectbox("Question", list(qmap))
                if st.button("Delete selected question"):
                    be.delete_test_question(user, qmap[pick])
                    st.rerun()
        kk = st.slider("K for evaluation", 1, 10, info["top_k"], key="evalk")
        if st.button("▶ Run all test questions", type="primary", disabled=not tq):
            with st.spinner("Running evaluation..."):
                try:
                    out = be.run_eval(user, kk)
                    st.success(f"Run #{out['run_id']} complete - open Evaluation & Reports.")
                    st.session_state["selected_run"] = out["run_id"]
                except HubError as exc:
                    st.error(str(exc))

# ----------------------------------------------------------------------------- 5. Evaluation & Reports
elif page == "Evaluation & Reports":
    st.header("Evaluation & Reports")
    runs = be.eval_runs(user)
    if not runs:
        st.info("No evaluation runs yet. Run the predefined questions in the Testing Laboratory.")
        st.stop()
    rdf = pd.DataFrame(runs)
    ids = rdf["id"].tolist()
    default = st.session_state.get("selected_run", ids[0])
    rid = st.selectbox("Run", ids, index=ids.index(default) if default in ids else 0,
                       format_func=lambda i: f"#{i} - {rdf[rdf.id == i].run_at.iloc[0]} (K={rdf[rdf.id == i].k.iloc[0]})")
    run = be.eval_run(user, rid)
    st.caption(f"Collection at run time: {run['n_docs']} documents, {run['n_chunks']} indexed chunks · embedder {run['embedder']} · answers {run['llm']}")
    m = st.columns(4)
    m[0].metric("Documents processed", run["n_docs"])
    m[1].metric("Indexed chunks", run["n_chunks"])
    m[2].metric("Recall@K", pct(run["recall_at_k"]))
    m[3].metric("Precision@K", pct(run["precision_at_k"]))
    m = st.columns(5)
    m[0].metric("Answer relevance (proxy)", pct(run["relevance_proxy"]))
    m[1].metric("Faithfulness (proxy)", pct(run["faithfulness_proxy"]))
    m[2].metric("Citation correctness (proxy)", pct(run["citation_proxy"]))
    m[3].metric("Abstention rate", pct(run["abstention_rate"]))
    m[4].metric("Avg / P95 response", f"{run['avg_latency_ms']} / {run['p95_latency_ms']} ms")
    st.caption("Faithfulness, relevance and citation scores are automatic proxies - confirm them with the human review table below before reporting them. "
               "These figures describe this test set only; they are not guarantees.")
    res = pd.DataFrame(be.eval_results(user, rid))
    ch1, ch2 = st.columns(2)
    ans = res[res.answerable == 1]
    if not ans.empty:
        ch1.plotly_chart(px.bar(ans, x=ans.index + 1, y="precision", color=ans.recall_hit.map({1: "relevant passage found", 0: "miss"}),
                                labels={"x": "question #", "precision": "Precision@K", "color": ""},
                                title="Precision@K per answerable question"), use_container_width=True)
    ch2.plotly_chart(px.bar(res, x=res.index + 1, y="latency_ms", labels={"x": "question #", "latency_ms": "ms"},
                            title="Response time per question", color_discrete_sequence=[TEAL]), use_container_width=True)
    if len(rdf) > 1:
        trend = rdf.sort_values("id")[["id", "recall_at_k", "precision_at_k", "relevance_proxy", "abstention_rate"]].melt("id", var_name="metric", value_name="value")
        st.plotly_chart(px.line(trend, x="id", y="value", color="metric", markers=True, title="Metric trend across runs", labels={"id": "run"}), use_container_width=True)
        with st.expander("Regression check: compare two runs"):
            ca, cb = st.columns(2)
            base = ca.selectbox("Baseline run", ids, index=min(1, len(ids) - 1), key="cmp_a")
            new = cb.selectbox("New run", ids, index=0, key="cmp_b")
            if st.button("Compare"):
                cmp = be.compare_runs(user, base, new)
                st.dataframe(pd.DataFrame(cmp["metrics"]), use_container_width=True, hide_index=True)
                if cmp["changed"]:
                    st.dataframe(pd.DataFrame(cmp["changed"]), use_container_width=True, hide_index=True)
                else:
                    st.success("No question changed outcome between these runs.")

    st.subheader("Results & human review")
    opts = ["Not reviewed", "Supported", "Unsupported"]
    enc = {None: opts[0], 1: opts[1], 0: opts[2]}
    show = pd.DataFrame({
        "id": res["id"], "question": res["question"], "expected": res["expected_keywords"], "answer": res["answer"],
        "refused": res["abstained"].astype(bool), "recall_hit": res["recall_hit"], "precision": res["precision"],
        "relevance": res["relevance"], "auto_faithfulness": res["faithfulness"], "auto_citation": res["citation_ok"], "ms": res["latency_ms"],
        "human_faithfulness": res["human_faithfulness"].map(lambda v: enc[None if pd.isna(v) else int(v)]),
        "human_citation": res["human_citation"].map(lambda v: enc[None if pd.isna(v) else int(v)]),
    })
    edited = st.data_editor(
        show, hide_index=True, use_container_width=True, disabled=[c for c in show.columns if not c.startswith("human_")],
        column_config={"human_faithfulness": st.column_config.SelectboxColumn(options=opts), "human_citation": st.column_config.SelectboxColumn(options=opts)},
    )
    if st.button("Save human review"):
        dec = {opts[0]: None, opts[1]: 1, opts[2]: 0}
        for _, row in edited.iterrows():
            be.save_review(user, int(row["id"]), dec[row["human_faithfulness"]], dec[row["human_citation"]])
        st.success("Saved.")
    d1, d2, _ = st.columns([1, 1, 3])
    d1.download_button("⬇ CSV report", be.export_csv(user, rid), f"evaluation_run_{rid}.csv", "text/csv")
    d2.download_button("⬇ PDF report", be.export_pdf(user, rid), f"evaluation_run_{rid}.pdf", "application/pdf")

# ----------------------------------------------------------------------------- 6. Planning & Analytics
elif page == "Planning & Analytics":
    st.header("Planning & Analytics")
    st.caption("Figures 1-4 of the proposal. They are planning aids and contain no measured accuracy, recall or latency values.")
    f1, f2, f3, f4 = st.tabs(["Fig 1 · Roadmap", "Fig 2 · Effort split", "Fig 3 · Chunk size vs index size", "Fig 4 · Risk matrix"])
    with f1:
        fig = go.Figure()
        for wk, task, deliverable in planning.ROADMAP:
            fig.add_trace(go.Bar(y=[task], x=[1], base=[wk - 1], orientation="h", marker_color=TEAL if wk % 2 else NAVY,
                                 text=f"Wk {wk}", textposition="inside", hovertext=deliverable, hoverinfo="text+y", showlegend=False))
        fig.update_layout(title="8-week development roadmap (planned schedule)", height=420, barmode="overlay",
                          xaxis=dict(tickvals=[i + 0.5 for i in range(8)], ticktext=[f"W{i}" for i in range(1, 9)], range=[0, 8]),
                          yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(pd.DataFrame(planning.ROADMAP, columns=["Week", "Activity", "Deliverable"]), hide_index=True, use_container_width=True)
    with f2:
        weeks = [f"W{i}" for i in range(1, 9)]
        fig = go.Figure([go.Bar(name="Workstream A: AI / Backend", x=weeks, y=planning.EFFORT_A, marker_color=NAVY, text=[f"{v}%" for v in planning.EFFORT_A]),
                         go.Bar(name="Workstream B: Dashboard / Testing / Docs", x=weeks, y=planning.EFFORT_B, marker_color=AMBER, text=[f"{v}%" for v in planning.EFFORT_B])])
        fig.update_layout(barmode="stack", title="Indicative effort split between the two workstreams (planning estimate)", yaxis_title="Share of weekly effort (%)", height=420)
        st.plotly_chart(fig, use_container_width=True)
    with f3:
        c1, c2 = st.columns(2)
        n_words = c1.number_input("Collection size (words)", 1000, 5_000_000, 50_000, step=1000, help="About 500 words per page")
        overlap = c2.number_input("Overlap (words)", 0, 200, 50)
        sizes = [s for s in planning.CHUNK_SIZES if s > overlap]
        counts = [planning.chunk_count(int(n_words), s, int(overlap)) for s in sizes]
        fig = go.Figure(go.Scatter(x=sizes, y=counts, mode="lines+markers+text", text=counts, textposition="top right", line=dict(color=TEAL)))
        fig.update_layout(title=f"Chunks to embed + index for {int(n_words):,} words (overlap {int(overlap)})", xaxis_title="Chunk size (words)", yaxis_title="Chunks", height=420)
        st.plotly_chart(fig, use_container_width=True)
        st.caption("chunks = ceil((N − overlap) / (size − overlap)). Smaller chunks give finer retrieval but a larger index; larger chunks may mix topics. This is a calculation, not a measurement.")
    with f4:
        z = [[planning.risk_level(l, i) for l in range(1, 6)] for i in range(1, 6)]
        num = [[{"low": 0, "medium": 1, "high": 2}[v] for v in row] for row in z]
        fig = go.Figure(go.Heatmap(z=num, x=list(range(1, 6)), y=list(range(1, 6)), showscale=False,
                                   colorscale=[[0, "#CFE6D6"], [0.5, "#F6E3B0"], [1, "#F1BDBD"]], zmin=0, zmax=2))
        for rid_, name, l, i, ctrl in planning.RISKS:
            fig.add_trace(go.Scatter(x=[l], y=[i], mode="markers+text", text=[str(rid_)], textfont=dict(color="white"),
                                     marker=dict(size=30, color=NAVY), hovertext=f"{name}: {ctrl}", hoverinfo="text", showlegend=False))
        fig.update_layout(title="Risk matrix (qualitative, planning judgement)", xaxis_title="Likelihood (1 low - 5 high)",
                          yaxis_title="Impact (1 low - 5 high)", height=480)
        st.plotly_chart(fig, use_container_width=True)
        st.dataframe(pd.DataFrame([(r[0], r[1], r[2], r[3], planning.risk_level(r[2], r[3]), r[4]) for r in planning.RISKS],
                                  columns=["#", "Risk", "Likelihood", "Impact", "Level", "Control in this system"]), hide_index=True, use_container_width=True)

# ----------------------------------------------------------------------------- 7. Administration
elif page == "Administration":
    st.header("Administration")
    u1, u2, u3 = st.tabs(["Users", "Document permissions", "Audit log"])
    with u1:
        users = be.users(user)
        st.dataframe(pd.DataFrame(users), use_container_width=True, hide_index=True)
        with st.form("newuser", clear_on_submit=True):
            c = st.columns(3)
            nu, npw, nr = c[0].text_input("Username"), c[1].text_input("Password", type="password"), c[2].selectbox("Role", ROLES)
            if st.form_submit_button("Create user"):
                try:
                    be.create_user(user, nu, npw, nr)
                    st.success("User created.")
                    st.rerun()
                except HubError as exc:
                    st.error(str(exc))
        others = [x["username"] for x in users if x["username"] != user["username"]]
        if others:
            c = st.columns(3)
            target = c[0].selectbox("Manage user", others)
            new_role = c[1].selectbox("New role", ROLES, key="newrole")
            if c[1].button("Change role"):
                be.set_role(user, target, new_role)
                st.rerun()
            if c[2].button("Delete user"):
                be.delete_user(user, target)
                st.rerun()
        with st.expander("Change my password"):
            with st.form("pw", clear_on_submit=True):
                old, new = st.text_input("Current password", type="password"), st.text_input("New password", type="password")
                if st.form_submit_button("Update"):
                    try:
                        be.change_password(user, old, new)
                        st.success("Password updated.")
                    except HubError as exc:
                        st.error(str(exc))
    with u2:
        docs = [d for d in be.documents(user) if d["status"] == "indexed"]
        if not docs:
            st.info("No indexed documents.")
        else:
            names = {f"{d['name']} (#{d['id']})": d for d in docs}
            sel = names[st.selectbox("Document", list(names))]
            ca, cb, cc = st.columns(3)
            new_cat = ca.text_input("Category", sel["category"], key=f"cat{sel['id']}")
            new_role = cb.selectbox("Minimum role", ROLES, index=ROLES.index(sel["min_role"]), key=f"role{sel['id']}")
            new_conf = cc.checkbox("Confidential", bool(sel["confidential"]), key=f"conf{sel['id']}")
            s1, s2, _ = st.columns([1, 1, 3])
            if s1.button("Save access settings", type="primary"):
                be.update_access(user, sel["id"], new_cat, new_role, new_conf)
                st.success("Saved.")
                st.rerun()
            if s2.button("Delete document"):
                be.delete_document(user, sel["id"])
                st.rerun()
            st.caption("Documents with a minimum role above 'student' are always treated as confidential for external-model purposes.")
    with u3:
        st.dataframe(pd.DataFrame(be.audit_log(user, 500)), use_container_width=True, hide_index=True)
