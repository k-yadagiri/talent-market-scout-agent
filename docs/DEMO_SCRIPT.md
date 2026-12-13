# Demo Walkthrough Script (Target: 2:30)

## Before the Demo

Have ready:

- Deployed Streamlit application open.
- GitHub repository open.
- VS Code open on the project.
- `agent/graph.py` and `services/report.py` ready to show.
- A previously completed market brief available as a backup.

Do not expose API keys or `.env` contents during the demo.

---

## 0:00–0:20 — What the Project Does

**Show:** Streamlit application or the top of README.md.

"This is my Human-in-the-Loop Talent Market Scout Agent. It takes a hiring requirement, searches real job postings using the Adzuna API, analyses the talent market, and generates an evidence-backed market brief.

I built it using Python, LangGraph, LangChain, Gemini, and Pydantic. The main idea is to combine automated research with human approval at important decision points."

## 0:20–0:50 — LangGraph Architecture

**Show:** `agent/graph.py` or `docs/graph.md`.

"The application is built using a LangGraph StateGraph with a typed state.

The workflow starts with intake, checks whether the request needs clarification, creates a search plan, allows the user to review it, fetches job postings, analyses the results, extracts skills, and generates the final report.

Conditional routing controls clarification and whether the search needs to be broadened.

If the number of relevant postings is insufficient, the agent retries with broader search criteria. It allows a maximum of two retry rounds."

## 0:50–1:20 — Human-in-the-Loop

**Show:** Streamlit application using the previously tested ambiguous request.

"One important feature is Human-in-the-Loop interaction.

For example, when I entered 'Engineer' and 'Texas', the agent recognised that the request was ambiguous and asked me to clarify the engineering role and location scope.

I answered Software Engineer and Nationwide in the United States.

The graph paused using LangGraph's `interrupt()` function. The state was saved using a checkpointer and a thread ID. After I submitted my answers, the application resumed using `Command(resume=...)` with the same thread ID.

The agent then continued with the clarified request.

I also implemented a separate search-plan review step, where the user can approve or edit the plan before fetching jobs."

## 1:20–1:45 — Tool Calling and Search

**Show:** `tools/` folder or the job-search implementation.

"The job search uses the real Adzuna API through a LangChain tool.

The language model can select the search arguments through tool calling. The tool retrieves job postings, handles the API response, and returns the relevant results for further analysis.

I also implemented duplicate handling, missing salary handling, and retry logic to make the workflow more reliable."

## 1:45–2:10 — Analysis: LLM vs Python

**Show:** `services/report.py`.

"Another important design decision is separating numerical calculations from language generation.

Python calculates posting counts, salary statistics, compensation disclosure rates, and confidence levels.

The language model handles skill extraction and helps generate readable market insights.

For skill extraction, the application processes postings in batches. Python then aggregates the extracted skills and merges aliases so a skill is counted only once per posting.

This separation helps keep numerical results consistent and evidence-based."

## 2:10–2:30 — Results and Limitations

**Show:** Completed market brief and JSON/Markdown download options.

"The final output includes market demand, employer information, salary statistics, top skills, hiring outlook, confidence levels, and data-quality notes.

The application generates both JSON and Markdown reports.

I tested three scenarios:

1. A clear Data Analyst request for Bengaluru.
2. An ambiguous Engineer request for Texas, clarified as Software Engineer nationwide in the United States.
3. A low-result Marine Biologist search for Nome, Alaska, which triggered both retry rounds.

One limitation is that job descriptions may be truncated, so extracted skill counts can be lower bounds. Salary statistics also depend on the number of postings with disclosed compensation. The hiring outlook is a demand-side estimate, not a complete measure of talent availability.

My next improvements would be persistent checkpoint storage, better relevance filtering, and evaluation against a larger set of real job searches."

---

## If the Interviewer Asks for a Live Search

Use a clear request such as:

- Role: Data Analyst
- Location: Bengaluru
- Work mode: Onsite
- Currency: INR

Show the search-plan review, approve it, and explain the resulting market brief.

If asked about ambiguous requests, explain the Software Engineer clarification test.

If asked about retry handling, explain the Marine Biologist search, where the agent used two retries and transparently reported that only three relevant postings were found.

## Important Demo Tips

- Explain the architecture before showing the results.
- Do not spend too much time waiting for live API responses.
- Keep a completed report ready as a backup.
- Never claim that the agent found more relevant postings than it actually did.
- Be prepared to explain `interrupt()`, `Command(resume=...)`, conditional edges, tool calling, and retry limits.
