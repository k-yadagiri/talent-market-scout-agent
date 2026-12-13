# Demo walkthrough script (target 2:30)

Have ready: `streamlit run app.py` running, VS Code open on the repo, `docs/graph.md` diagram open, `.env` filled.

**0:00-0:20 · What it is** (show the README top or the UI)
"This is a human-in-the-loop Talent Market Scout. Give it a role and a location and it returns an evidence-backed market brief built from real Adzuna postings. It's a LangGraph StateGraph, so every step is an explicit node and every decision is an edge I can point at."

**0:20-0:55 · The graph** (open `agent/graph.py` or the mermaid diagram)
"State is one typed dict: user input, the clarification loop, the plan, the postings, the analysis, and the final brief. Two decisions are conditional edges, written as small pure functions in `routing.py`: is the request clear, and are there enough postings. If not enough, `broaden_search` increments `retry_count` and loops back to fetch — capped at two, then we continue and the brief says so."

**0:55-1:30 · Live: ambiguous request** (UI: Role `Engineer`, Location `Texas`)
"Watch the pause. `clarify` calls `interrupt()`, so the graph stops and the checkpointer stores the state under a thread ID. The UI shows my questions. I answer 'Software Engineer' and 'Austin'; the UI calls `Command(resume=...)` on the same thread, the node re-runs, `interrupt()` returns my answers, and it loops back to intake to re-interpret."
(While it runs) "Fetching is tool calling: `search_jobs` is a LangChain tool bound to the model. The model picks the arguments; the tool returns a short summary to the model and the full postings as an artifact, so the context stays small."

**1:30-2:05 · Design decision: LLM vs Python** (open `services/report.py`, scroll to `build_facts` and `numbers_supported`)
"Key decision: the model never does arithmetic. Python computes counts, salary quartiles, disclosure rate, and confidence — High is 30 or more postings, Medium 10 to 29, Low below, capped at Medium if we had to broaden. Python writes facts; the model only rewords them, and if it writes a number that isn't in the fact, the code replaces it. Skills: the model extracts per posting in parallel batches with `Send`; Python merges Postgres and PostgreSQL and counts once per posting."

**2:05-2:30 · Result + honesty** (show the finished brief and run notes)
"Here's the brief: summary, insights each with a confidence tag and 'x of y postings', recommendations, outlook, and run notes with my questions and answers. Limits: Adzuna descriptions are truncated so skill counts are lower bounds, and the outlook is a demand-side proxy with no supply data. Next I'd add a persistent checkpointer, better relevance filtering, and long-term memory."

**If the interviewer gives you a role live:** run it through the UI, point at `run_notes.md` for searches/retries, and be ready to explain `interrupt()` re-running the node on resume.
