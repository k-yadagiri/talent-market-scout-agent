# Talent Market Scout Agent: Technical Write-up

## Architecture

The agent is implemented as a LangGraph `StateGraph` using one typed state (`agent/state.py`). Its workflow follows this sequence:

`intake → [clarify] → plan_search → [review_plan] → fetch_postings ⇄ broaden_search → compute_stats → extract_skills_batch × N → aggregate_skills → write_brief`

Both required decisions use conditional edges implemented as pure routing functions (`agent/routing.py`): whether the request is sufficiently clear and whether enough relevant job postings have been retrieved (at least 30 relevant postings, or two retries have been exhausted).

The system separates LLM responsibilities from deterministic Python operations.

**The LLM handles language and judgement:** interpreting requests, identifying ambiguity, generating clarification questions, drafting search plans, selecting tool calls, extracting skills from job descriptions, and writing the market brief.

**Python handles numerical calculations:** posting counts, recency, employer distribution, salary median and quartiles, salary disclosure rates, skill normalization and counting, and confidence levels.

The jobs API is exposed as a LangChain `@tool` and bound to the model. It returns a concise summary to the LLM while keeping complete job-posting data available separately, reducing unnecessary context usage.

Skill extraction uses parallel batches through LangGraph `Send`. Postings are processed in batches of 40, supporting the requirement to handle more than 200 postings.

The final report is generated from facts calculated by Python. The LLM can explain these facts but cannot introduce unsupported numerical claims. If generated text contains a number that does not match the underlying evidence, the application replaces it with the corresponding fact-based statement.

This design ensures that numerical insights remain traceable to retrieved job postings rather than depending on LLM-generated estimates.

## Human-in-the-Loop (HITL)

The application implements human-in-the-loop functionality using LangGraph's `interrupt()` and `Command(resume=...)`.

During the clarification stage, the agent pauses and asks one to three questions when important information is missing. `MemorySaver` stores the paused graph state using a `thread_id`. The Streamlit interface resumes execution with `Command(resume=answers)` using the same thread ID.

After resumption, the answers are recorded in `qa_history` and included in the run notes. The agent reinterprets the request using the additional information before continuing.

Clarification is limited to two rounds to prevent indefinite questioning. If the request remains unclear, the agent proceeds using a recorded assumption.

A second optional interruption allows the user to review, approve, or edit the search plan before any job API calls are made. This provides control over the search criteria and avoids unnecessary API usage.

The graph uses checkpointing to preserve execution state across interruptions. Nodes are designed to avoid performing external side effects before an interruption, because interrupted nodes may execute again when resumed.

## Failure Modes and Limitations

- **Skill counts are lower bounds:** Adzuna returns descriptions that may be truncated to approximately 500 characters. Skills mentioned later in a job description may therefore be missed.

- **Hiring outlook is weakly grounded:** The application uses demand signals to classify the market as Favourable, Competitive, or Hard to fill. It does not have direct candidate-supply, time-to-fill, or applicant-competition data. Confidence labels communicate this limitation.

- **Strict relevance filtering:** A posting must match every word of a title variant. This can exclude relevant postings with different wording and may understate job-market volume.

- **Salary data is limited and potentially biased:** Only employer-disclosed compensation is included. Adzuna's estimated salary values are excluded. Salary units are identified using text-based hints, and ambiguous values are excluded rather than guessed. Currency conversion is not currently implemented.

- **Sampling rather than a complete market census:** The application analyses the job postings retrieved from the API, sorted by Adzuna relevance. The API's total match count is reported separately and should not be interpreted as the number of postings fully analysed.

- **Search broadening can introduce location drift:** The second retry can expand the search location. As a result, some postings may be outside the originally requested location. This limitation is disclosed in the run notes.

- **LLM variability:** Clarification decisions and skill extraction depend partly on model judgement. Malformed outputs are retried, with deterministic fallback behaviour where implemented. The clarity decision itself is not fully deterministic.

- **API and model availability:** Live execution depends on valid Adzuna credentials, a working Gemini API connection, available API quota, and network connectivity.

## Testing and Validation

The project includes automated tests covering graph execution, conditional routing, human-in-the-loop pause and resume, search broadening, batching, and analysis. These tests use a scripted fake model and mocked HTTP responses to validate application behaviour without depending on live external services.

In addition, the deployed Streamlit application was manually tested using live Adzuna and Gemini integrations.

The following scenarios were successfully verified:

1. **Clear request:** Data Analyst in Bengaluru. The application retrieved and analysed 62 relevant job postings and generated a market brief.

2. **Ambiguous request:** Engineer in Texas. The agent requested clarification about the engineering discipline and target location. After receiving the answers, it resumed execution and analysed 331 relevant job postings across the United States.

3. **Human-in-the-loop search-plan review:** The application displayed the proposed search plan and allowed approval before fetching job postings.

4. **Report generation:** The application generated structured JSON and Markdown reports, along with run notes and raw JSON output. Both JSON and Markdown report downloads were verified.

5. **Search broadening and retries:** Marine Biologist in Nome, Alaska. The initial search returned no relevant postings. The agent performed two broadening retries by expanding the date range, adding related job titles, and widening the location. It ultimately analysed three relevant postings and clearly reported the limited data and low confidence.

These live tests verified the integration between the Streamlit interface, LangGraph workflow, Adzuna job-search API, and Gemini model.

The retry test also confirmed that the application continues with available data after exhausting its retry limit and communicates the resulting data limitations instead of presenting unsupported conclusions.

## What's Next

1. **Persistent checkpointing:** Replace the in-memory checkpointer with SQLite or PostgreSQL so paused workflows can survive application restarts.

2. **Long-term preferences:** Introduce a LangGraph Store to maintain user preferences such as preferred currency, job markets, and search settings.

3. **Improved relevance matching:** Explore embedding-based retrieval or LLM-assisted relevance checking to improve job-posting filtering and reduce missed matches.

4. **Additional data sources:** Integrate another job-market data provider to cross-check posting volume, employer demand, and compensation information.

5. **Hiring outlook evaluation:** Calibrate hiring-outlook classifications against labelled market data and introduce supply-side indicators such as posting age distribution and repost frequency.

6. **Compensation improvements:** Add currency conversion, more robust salary-unit classification, and an evaluation framework to compare analysis results across prompt versions.

## Deployment

The application is deployed using Streamlit Community Cloud and connected to the public GitHub repository.

- **Frontend:** Streamlit
- **Workflow orchestration:** LangGraph
- **LLM integration:** LangChain with Google Gemini
- **Job data provider:** Adzuna API
- **Data validation:** Pydantic
- **Checkpointing:** LangGraph MemorySaver
- **Version control:** Git and GitHub

API credentials are stored in Streamlit Secrets and are not committed to the public repository.
