# Talent Market Scout Agent

A **Human-in-the-Loop (HITL)** talent market research agent built using Python, LangGraph, LangChain, Pydantic and Streamlit.

The agent converts a hiring request into an evidence-backed **Talent Market Brief** using real job postings from the Adzuna API. It analyses job demand, employer distribution, salary information, required skills and hiring outlook.

## Live Demo

**Try the deployed application:**

https://talent-market-scout-yadagiri.streamlit.app/

The application supports request clarification, search-plan approval, automatic search broadening, market analysis and downloadable JSON and Markdown reports.

## Project Overview

A typical workflow:

```text
User hiring request
        |
        v
   Intake Node
        |
        v
 Is request clear?
    /       \
  No         Yes
  |           |
Clarify    Plan Search
  |           |
  v           v
Resume     Human Review
  |           |
  v           v
Intake     Fetch Job Postings
                |
                v
        Enough Postings?
           /       \
         No         Yes
         |           |
    Broaden Search   |
     (Max 2 retries) |
         |           |
         +-----------+
                |
                v
         Compute Statistics
                |
                v
        Extract Skills in Batches
                |
                v
        Aggregate Skill Results
                |
                v
          Generate Reports
                |
                v
       brief.json + brief.md
```

## Architecture

The application uses LangGraph `StateGraph` with a single typed state defined in `agent/state.py`.

```mermaid
flowchart TD
    START([START]) --> INTAKE["intake: LLM checks request clarity"]
    INTAKE -->|Not clear| CLARIFY["clarify: interrupt and ask human"]
    CLARIFY --> INTAKE
    INTAKE -->|Clear| PLAN["plan_search: generate search plan"]
    INTAKE -->|Missing role or location| BRIEF["write_brief: insufficient input"]
    PLAN -->|Review requested| REVIEW["review_plan: human approval"]
    PLAN -->|No review needed| FETCH["fetch_postings: call search_jobs tool"]
    REVIEW --> FETCH
    FETCH -->|Too few postings and retries remain| BROADEN["broaden_search: increment retry count"]
    BROADEN --> FETCH
    FETCH -->|Enough postings or retries exhausted| STATS["compute_stats: demand and salary"]
    STATS -->|Postings available| SKILLS["extract_skills_batch: parallel LLM analysis"]
    STATS -->|No postings| BRIEF
    SKILLS --> AGGREGATE["aggregate_skills: merge variants and count once per posting"]
    AGGREGATE --> BRIEF
    BRIEF --> END([END])
```

An auto-generated diagram of the compiled graph is available in `docs/graph.md`.

### Key Design Decision

**The LLM understands and generates language; Python performs calculations and bookkeeping.**

| Responsibility | Implementation | Reason |
|---|---|---|
| Request clarity and clarification questions | LLM (`intake`) | Understands natural language |
| Search-plan generation | LLM (`plan_search`) | Interprets hiring requirements |
| Job search tool selection | LLM + LangChain tool calling | Selects search arguments |
| Posting counts and recency | Python (`services/demand.py`) | Deterministic calculations |
| Salary statistics | Python (`services/salary.py`) | Accurate numerical calculations |
| Skill extraction | LLM, batched and parallel | Understands job descriptions |
| Skill merging and counting | Python (`services/skills.py`) | Consistent skill aggregation |
| Confidence calculation | Python (`services/report.py`) | Evidence-based reporting |
| Summary and hiring outlook | LLM, with validation | Natural-language interpretation |

### Grounding Guard

Python calculates the underlying market facts before the LLM generates the final narrative.

The LLM can rephrase the facts, but it cannot introduce unsupported numerical claims. Unsupported figures are replaced with the corresponding Python-generated facts.

Confidence levels, posting counts and salary calculations are controlled by Python rather than generated freely by the LLM.

## State Management

The application uses one typed `TypedDict` state in `agent/state.py`.

Important state fields include:

- `role`, `location`, `seniority`, `work_mode`, `currency` and `details`
- `resolved`, `request_is_clear` and `pending_questions`
- `clarification_round` and `qa_history`
- `plan` and `search_log`
- `raw_postings` and `postings`
- `retry_count`
- `demand_stats`, `salary_stats` and `skill_stats`
- `assumptions`, `warnings` and `brief`

Fields annotated with `operator.add` act as reducers, allowing parallel batch nodes to append results instead of overwriting shared state.

## Human-in-the-Loop Workflow

The project implements human intervention using LangGraph's `interrupt()` and `Command(resume=...)`.

### Clarification

1. The user submits a hiring request.
2. The intake node checks whether the role and location are sufficiently clear.
3. If clarification is required, the graph calls `interrupt()`.
4. The application displays questions to the user.
5. The user provides answers.
6. The graph resumes using `Command(resume=...)` and the same thread ID.
7. The request is interpreted again before search planning.

The clarification loop is limited to two rounds.

### Search Plan Approval

The user can optionally enable search-plan review in the Streamlit application.

The graph pauses before making job API requests, allowing the user to approve or edit the proposed search plan.

### Checkpointing

The application uses LangGraph's `MemorySaver` checkpointer.

The same thread ID is used when resuming an interrupted workflow. This preserves state during the active application session.

## Tool Calling

The Adzuna integration is implemented in `tools/adzuna.py`.

The `search_jobs` function is exposed as a LangChain `@tool` and bound to the LLM using:

```python
llm.bind_tools([search_jobs])
```

The model can select search arguments such as:

- Job title
- Location
- Country
- Posting age
- Search pages

The tool uses `response_format="content_and_artifact"` so that the model receives a concise summary while the full posting data is passed separately as an artifact.

Additional controls include:

- Country validation against the search plan.
- Maximum tool-call limits.
- Duplicate removal.
- Fallback search when the model does not invoke the tool.
- API error handling and retry logic.

## Search Broadening and Retry Mechanism

When fewer than the configured minimum number of relevant postings are found, the agent automatically broadens the search.

The maximum number of broadening retries is two.

| Stage | Search behaviour |
|---|---|
| Initial search | Search the requested role and location |
| Retry 1 | Expand the date window, include related titles and widen the search radius |
| Retry 2 | Broaden the location to increase result coverage |
| Final stage | Continue with available results and clearly report limitations |

The agent does not hide insufficient data. It reports the actual number of postings found and adjusts confidence accordingly.

## Market Analysis

The agent generates insights across several dimensions.

### 1. Job Demand

- Total relevant postings analysed
- Posting recency
- Median posting age
- Distinct employers
- Top hiring employers
- Employer concentration

### 2. Compensation

- Employer-disclosed salary
- Salary disclosure rate
- Median annual salary
- Middle 50% salary range
- Minimum and maximum salary
- Exclusion of estimated or unusable salary values

### 3. Skills

- Frequently requested skills
- Skill aliases and variants
- Skill frequency by posting
- Top skills for the requested role

Each skill is counted at most once per posting after normalization.

### 4. Hiring Outlook

The agent provides one of the following hiring outlooks:

- Favourable
- Competitive
- Hard to fill

An additional `Insufficient data` outcome is used when there are no usable postings.

The outlook considers demand, recency, employer distribution and available skill evidence. It is a demand-side assessment, not a direct measurement of candidate supply.

## Confidence Tags

Confidence is based on the number of postings supporting each individual claim.

| Confidence | Supporting postings |
|---|---:|
| High | 30 or more |
| Medium | 10–29 |
| Low | Fewer than 10 |

Confidence may be capped at Medium when the search has been broadened, insufficient postings are available, or skill extraction coverage is below the configured threshold.

Every insight includes its supporting posting count and confidence reason.

## Edge Cases and Failure Handling

| Situation | Behaviour |
|---|---|
| More than 200 postings | Split into batches and analyse in parallel |
| Insufficient postings | Broaden the search up to two times |
| Zero postings | Generate an insufficient-data report |
| Ambiguous request | Ask clarification questions |
| Missing role or location | Do not perform an unsupported search |
| Missing salary | Exclude unavailable salary values |
| Adzuna estimated salary | Exclude predicted salary values |
| Mixed salary units | Normalize supported salary units to annual amounts |
| Duplicate postings | Remove duplicates using posting IDs and normalized fields |
| API errors | Retry with backoff and record failures |
| Malformed LLM output | Retry structured output generation and use deterministic fallbacks |

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application and business logic |
| LangGraph | Agent workflow and state management |
| LangChain | LLM integration and tool calling |
| Pydantic | Structured output validation |
| Gemini | LLM provider used in the deployed application |
| Adzuna API | Real job-posting data |
| Streamlit | Interactive web interface |
| Pandas / Python | Data processing and calculations |
| Pytest | Automated testing |

## Setup Instructions

### 1. Clone the repository

```bash
git clone https://github.com/k-yadagiri/talent-market-scout-agent.git

cd talent-market-scout-agent
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.\.venv\Scripts\Activate.ps1
```

Activate it on macOS/Linux:

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure API keys

Create a `.env` file using `.env.example` as a template.

You need Adzuna credentials and an API key for one supported LLM provider.

| Environment variable | Provider |
|---|---|
| `ADZUNA_APP_ID` | Adzuna |
| `ADZUNA_APP_KEY` | Adzuna |
| `GOOGLE_API_KEY` | Gemini |
| `ANTHROPIC_API_KEY` | Anthropic |
| `OPENAI_API_KEY` | OpenAI |

### Example Gemini configuration

```env
ADZUNA_APP_ID=your_adzuna_app_id
ADZUNA_APP_KEY=your_adzuna_app_key

LLM_PROVIDER=gemini
GOOGLE_API_KEY=your_google_api_key
```

Only configure the LLM provider you intend to use.

API keys must never be committed to GitHub.

### Supported LLM Providers

| Provider | Configuration | Default model |
|---|---|---|
| Google Gemini | `LLM_PROVIDER=gemini` | `gemini-2.5-flash` |
| Anthropic | `LLM_PROVIDER=anthropic` | Configured in `agent/llm.py` |
| OpenAI | `LLM_PROVIDER=openai` | `gpt-4o` |

Provider implementations are maintained in `agent/llm.py`. The required provider package must be installed for the selected provider.

## Run the Application

### Streamlit Web Application

```bash
streamlit run app.py
```

### CLI – Clear Request

```bash
python run_cli.py --role "Data Analyst" --location Bengaluru --out samples/clear_request
```

### CLI – Ambiguous Request

```bash
python run_cli.py --role Engineer --location Texas --out samples/ambiguous_request
```

This request may pause to ask clarification questions before continuing.

### Generate Sample Reports

```bash
python -m scripts.generate_samples
```

This command runs the sample-generation workflow using configured live API credentials.

### Run Automated Tests

```bash
python -m pytest -q
```

## Live Test Scenarios

The deployed Streamlit application has been manually tested using live Adzuna job-posting data and the configured Gemini provider.

Three scenarios were completed successfully.

### Sample Run 1 – Clear Request

**Request:** Data Analyst, Bengaluru, India.

The request was clear, so the agent proceeded to search planning without clarification.

| Metric | Result |
|---|---:|
| Unique postings fetched | 133 |
| Relevant postings analysed | 62 |
| Distinct employers | 55 |
| Postings from last 14 days | 69.4% |
| Median annual salary | INR 14,50,000 |
| Middle 50% salary range | INR 11,00,000–19,50,000 |
| Hiring outlook | Favourable |
| Confidence | High |
| Retry rounds | 0 |

**Sample files:** `samples/clear_request/`

### Sample Run 2 – Ambiguous Request

**Initial request:** Engineer, Texas, USA.

The agent asked the user to clarify the engineering discipline and geographical scope.

**Clarification answers:**
- Software Engineer
- Nationwide in the United States

The graph resumed after clarification and search-plan approval.

| Metric | Result |
|---|---:|
| Unique postings fetched | 368 |
| Relevant postings analysed | 331 |
| Distinct employers | 95 |
| Postings from last 14 days | 75.5% |
| Median annual salary | USD 150,000 |
| Middle 50% salary range | USD 92,500–188,000 |
| Hiring outlook | Competitive |
| Confidence | High |
| Retry rounds | 0 |

**Sample files:** `samples/ambiguous_request/`

### Sample Run 3 – Insufficient Data and Retry Scenario

**Initial request:** Marine Biologist, Nome, Alaska, USA.

The initial search returned insufficient relevant postings. The agent clarified the location and automatically broadened the search through two retry rounds.

| Metric | Result |
|---|---:|
| Unique postings fetched | 11 |
| Relevant postings analysed | 3 |
| Retry rounds | 2 |
| Median annual salary | USD 61,360 |
| Usable salary records | 1 |
| Hiring outlook | Favourable |
| Confidence | Low |

The final report clearly identified the low posting volume and limitations of the broadened location.

**Sample files:** `samples/retry_scenario/`

### Sample Output Formats

Each scenario contains:

- `brief.md` – Human-readable talent market report.
- `brief.json` – Structured report with metrics, insights and run notes.
- `README.md` – Scenario description and observed behaviour.

## Project Structure

```text
talent-market-scout-agent/
│
├── app.py
├── run_cli.py
├── config.py
├── requirements.txt
├── .env.example
├── .gitignore
│
├── agent/
│   ├── state.py
│   ├── graph.py
│   ├── nodes.py
│   ├── routing.py
│   ├── schemas.py
│   ├── prompts.py
│   ├── llm.py
│   └── runner.py
│
├── tools/
│   └── adzuna.py
│
├── services/
│   ├── cleaning.py
│   ├── demand.py
│   ├── salary.py
│   ├── skills.py
│   └── report.py
│
├── samples/
│   ├── clear_request/
│   │   ├── README.md
│   │   ├── brief.md
│   │   └── brief.json
│   │
│   ├── ambiguous_request/
│   │   ├── README.md
│   │   ├── brief.md
│   │   └── brief.json
│   │
│   └── retry_scenario/
│       ├── README.md
│       ├── brief.md
│       └── brief.json
│
├── scripts/
│   └── generate_samples.py
│
├── tests/
│
└── docs/
    ├── WRITEUP.md
    ├── DEMO_SCRIPT.md
    └── graph.md
```

## Testing and Verification

### Automated Testing

The project was reported by its original implementation workflow to have **69 automated tests** covering areas such as:

- LangGraph workflow and routing
- HITL pause and resume behaviour
- Thread-based state handling
- Search broadening and retry limits
- Posting batching and merging
- Salary calculations and normalization
- Skill aggregation
- Adzuna tool error handling
- Structured output and fallback behaviour
- Streamlit application flow

The reported automated tests use mocked Adzuna HTTP responses and a scripted LLM. They do not establish live API correctness.

**Note:** The 69-test result was reported during project generation; it has not been independently rerun and verified by the project author.

### Live Integration Testing

Three live scenarios were manually executed through the deployed Streamlit application.

The resulting Markdown and JSON reports are available in the `samples/` directory.

These runs demonstrate actual API integration and application workflow behaviour, but do not guarantee that future searches will return the same results.

## Limitations

- **Truncated job descriptions:** Skill extraction uses descriptions returned by Adzuna, which may be limited to approximately 500 characters. Skill counts are therefore lower bounds.
- **Hiring outlook:** The outlook is a demand-side proxy. Candidate supply is not measured.
- **Salary disclosure:** Many postings do not disclose employer-stated salary information. Salary statistics may be based on a small subset.
- **Adzuna coverage:** Job-posting coverage varies by country, role and location.
- **Search relevance:** Keyword-based search and title filtering may exclude some relevant postings.
- **Currency:** Salary values remain in the selected local currency. Automatic foreign-exchange conversion is not implemented.
- **Work mode:** Remote, hybrid and on-site preferences are recorded, but Adzuna does not provide a reliable filter for all searches.
- **Posting sample:** Analysed postings are limited by the pages fetched and API availability; they do not represent the entire labour market.
- **In-memory checkpointing:** `MemorySaver` does not persist interrupted workflows across server restarts.
- **Production persistence:** A persistent SQLite or PostgreSQL checkpointer would be preferable for production deployment.

## Future Improvements

- Add persistent checkpointing with SQLite or PostgreSQL.
- Integrate additional job-posting data sources.
- Improve job-title relevance and search filtering.
- Add evaluation metrics for skill extraction and hiring-outlook accuracy.
- Improve salary-unit normalization and compensation analysis.
- Add currency conversion where required.
- Implement more comprehensive agent evaluation and monitoring.

## Security

- API keys are stored in local `.env` files or Streamlit Cloud Secrets.
- `.env` is excluded through `.gitignore`.
- `.env.example` contains placeholders only.
- Assessment PDFs and confidential files must not be committed.
- Never expose API credentials in source code, screenshots or public repositories.

## Documentation

Additional project documentation:

- `docs/WRITEUP.md` – Architecture, HITL design, failure modes and future improvements.
- `docs/DEMO_SCRIPT.md` – Demonstration walkthrough.
- `docs/graph.md` – Compiled LangGraph workflow diagram.

## Author

**Yadagiri Kuruva**

GitHub: https://github.com/k-yadagiri

LinkedIn: https://www.linkedin.com/in/k-yadagiri/

---

**Talent Market Scout Agent** – A practical demonstration of Human-in-the-Loop workflows, agentic search, real-world API integration and evidence-backed talent market analysis.
