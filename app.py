"""Minimal Streamlit UI for the Talent Market Scout Agent.

Run:  streamlit run app.py

How the pause works in the UI:
  1. start_run() invokes the graph. If a node calls interrupt(), invoke() returns early and
     the checkpointer (MemorySaver) keeps the paused state under our thread_id.
  2. We show the interrupt payload (questions / plan) and wait for the user.
  3. resume_run() sends Command(resume=<answers>) with the SAME thread_id -> the graph continues
     from the exact node that paused.
"""
import json
import uuid

import streamlit as st

from agent.runner import resume_run, start_run
from run_cli import check_credentials
from services.report import MarketBrief, render_run_notes_md

st.set_page_config(page_title="Talent Market Scout", page_icon="🔎", layout="centered")
st.title("🔎 Talent Market Scout Agent")
st.caption("Human-in-the-loop market brief from real Adzuna job postings · LangGraph + LangChain")


@st.cache_resource
def get_graph():
    """Built once per server process so the MemorySaver (paused runs) survives Streamlit reruns."""
    from agent.graph import build_graph
    from agent.llm import get_llm
    return build_graph(get_llm())


ss = st.session_state
ss.setdefault("run", None)
ss.setdefault("thread_id", None)
ss.setdefault("error", None)

missing = check_credentials()
if missing:
    st.error("Missing credentials. Add these to your `.env` file (copy `.env.example`) and restart:\n\n- " + "\n- ".join(missing))


def safe(fn, *args):
    """Run a graph call, turning any exception into a visible message instead of a crash."""
    try:
        with st.spinner("Agent is working…"):
            ss.run = fn(get_graph(), *args)
        ss.error = None
    except Exception as exc:  # noqa: BLE001 - surfaced to the user
        ss.error = f"{type(exc).__name__}: {exc}"
    st.rerun()


def reset():
    ss.run, ss.thread_id, ss.error = None, None, None
    st.rerun()


if ss.error:
    st.error(ss.error)
    st.button("Start over", on_click=lambda: ss.update(run=None, thread_id=None, error=None))

run = ss.run

# ── Stage 0: request form ────────────────────────────────────────────────────
if run is None and not ss.error:
    with st.form("request"):
        role = st.text_input("Role *", placeholder="e.g. Data Analyst  (try just 'Engineer' to see the pause)")
        location = st.text_input("Location *", placeholder="e.g. Bangalore  (or 'Texas')")
        c1, c2, c3 = st.columns(3)
        seniority = c1.text_input("Seniority", placeholder="optional")
        work_mode = c2.selectbox("Work mode", ["", "on-site", "remote", "hybrid"])
        currency = c3.text_input("Currency", placeholder="optional, e.g. USD")
        details = st.text_area("Anything else?", placeholder="optional", height=68)
        review = st.checkbox("Let me review/edit the search plan before fetching (2nd pause)")
        go = st.form_submit_button("Build market brief", disabled=bool(missing))
    if go:
        if not role.strip() or not location.strip():
            st.warning("Please enter at least a role and a location.")
        else:
            ss.thread_id = f"ui-{uuid.uuid4().hex[:8]}"
            req = {k: v for k, v in dict(role=role.strip(), location=location.strip(), seniority=seniority,
                                          work_mode=work_mode, currency=currency, details=details,
                                          require_plan_approval=review).items() if v}
            safe(start_run, req, ss.thread_id)

# ── Stage 1: paused, waiting for the human ───────────────────────────────────
elif run is not None and not run.done:
    p = run.interrupt
    if p["type"] == "clarification":
        st.info(f"⏸ I need a little more detail (round {p['round']}). The run is paused and will continue from here.")
        with st.form(f"clarify-{p['round']}"):
            answers = [st.text_input(q, key=f"ans-{p['round']}-{i}") for i, q in enumerate(p["questions"])]
            sent = st.form_submit_button("Continue")
        if sent:
            safe(resume_run, answers, ss.thread_id)
    elif p["type"] == "plan_approval":
        st.info("⏸ Here is the search plan. Approve it or edit it before any job-API calls are made.")
        plan = p["plan"]
        with st.form("plan"):
            titles = st.text_input("Title variants (comma-separated)", ", ".join(plan["title_variants"]))
            where = st.text_input("Location", plan["location"])
            days = st.number_input("Max posting age (days)", 1, 365, int(plan["max_days_old"]))
            st.caption(f"Country: `{plan['country_code']}` · related titles used only if broadening: {plan['related_titles']}")
            approve = st.form_submit_button("Approve / apply edits and fetch")
        if approve:
            edits = {"title_variants": [t.strip() for t in titles.split(",") if t.strip()],
                     "location": where.strip(), "max_days_old": int(days)}
            safe(resume_run, {"plan": edits}, ss.thread_id)

# ── Stage 2: finished ────────────────────────────────────────────────────────
elif run is not None and run.done:
    brief_md, brief = run.state.get("brief_markdown", ""), run.state.get("brief")
    st.markdown(brief_md)
    if brief:
        st.download_button("⬇ brief.json", json.dumps(brief, indent=2), "brief.json", "application/json")
        st.download_button("⬇ brief.md", brief_md, "brief.md", "text/markdown")
        with st.expander("Run notes"):
            st.markdown(render_run_notes_md(MarketBrief(**brief)))
        with st.expander("Raw JSON"):
            st.json(brief)
    st.button("New request", on_click=lambda: ss.update(run=None, thread_id=None, error=None))
