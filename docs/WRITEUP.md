# Talent Market Scout Agent: write-up

## Architecture
The agent is a LangGraph `StateGraph` over one typed state (`agent/state.py`). Nodes follow the reference flow:
`intake → [clarify] → plan_search → [review_plan] → fetch_postings ⇄ broaden_search → compute_stats → extract_skills_batch ×N → aggregate_skills → write_brief`.
Both required decisions are conditional edges implemented as small pure functions (`agent/routing.py`): *request clear?* and *enough postings?* (≥ 30 relevant postings, or 2 retries used up).

I split the work by what each side is good at. **The LLM handles language and judgement**: deciding whether a request is clear and what to ask, drafting the search plan,
choosing tool calls, extracting skills from posting text, and phrasing the brief. **Python handles every number**: posting counts, recency, top employers, salary median and
quartiles, disclosure rate, skill merging/counting (once per posting) and confidence tags. The jobs API is a LangChain `@tool` bound to the model; it returns a short summary to
the model and the full postings as an out-of-band artifact, which keeps the context small. Skill extraction runs as parallel batches via `Send` (the >200-posting requirement is
met by always batching at 40). The brief is built from *facts* computed in Python; the LLM may only reword them, and any number it writes that is not in the cited fact is
rejected and replaced by the fact sentence. I chose this so that "every number traces back to real postings" is enforced by code, not by a prompt.

## Human-in-the-loop
`clarify` calls `interrupt()` with 1-3 questions. `MemorySaver` stores the paused state under a `thread_id`; the UI resumes with `Command(resume=answers)` on the same thread. The node
re-runs, `interrupt()` returns the answers, they are recorded in `qa_history` (and in the run notes), and control returns to `intake`, which re-interprets the request with the answers.
I cap this at two rounds so a vague answer ("anything") cannot loop: after that the agent proceeds with a recorded assumption. An optional second interrupt lets the user approve or edit the
search plan before any API quota is spent. Nothing before `interrupt()` in a node has side effects, because the node re-executes on resume.

## Failure modes (what it gets wrong, and why)
- **Skill counts are lower bounds.** Adzuna returns truncated descriptions (~500 chars), so skills listed late in a posting are missed.
- **Hiring outlook is weakly grounded.** There is no supply-side data (candidates, time-to-fill). The label is a judgement from demand signals; I attach a confidence tag but it is still the least evidence-based part of the brief.
- **Strict relevance filter.** A posting must contain every word of one title variant; "Data Analytics Specialist" is dropped for "Data Analyst". That can understate volume and trigger needless broadening.
- **Salary data is thin and biased.** Only employer-stated pay counts (Adzuna's own estimates are excluded), so the sample is the employers who disclose pay. Unit detection relies on text hints; ambiguous values are excluded rather than guessed. No currency conversion.
- **Sampling, not census.** We analyse the pages we fetch (sorted by Adzuna relevance), not every posting; the API's total match count is reported separately and is fuzzy.
- **Broadening can drift.** Retry 2 widens the location, so results may include postings outside the requested place (flagged in the notes).
- **LLM variability.** Whether "Texas" triggers a question depends on the model's judgement; malformed output is retried and then falls back to a deterministic brief, but the clarity decision itself is not deterministic.
- **Tested offline only in my build environment:** the graph, routing, pause/resume, retries, batching and analysis are covered by automated tests using a scripted fake model and mocked HTTP; live Adzuna/LLM behaviour is checked by running the sample commands.

## What's next
1. Persistent checkpointer (SQLite/Postgres) so paused runs survive restarts; deploy the Streamlit app.
2. A LangGraph `Store` for long-term preferences (currency, usual markets).
3. Better relevance: embeddings or an LLM relevance check instead of token matching; and a second data source to cross-check volume and pay.
4. Calibrate the outlook against a labelled set of roles, and add supply proxies (e.g. posting age distribution, repost rate).
5. FX conversion and a salary-unit classifier; evaluation harness that replays saved postings to compare prompt versions.
