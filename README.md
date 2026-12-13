# Talent Market Scout Agent

A **human-in-the-loop (HITL) AI agent** built with Python, LangGraph, and LangChain that transforms a hiring request into an evidence-backed talent market brief.

It analyses real job postings from the Adzuna API to estimate:

- Job demand and posting volume
- Salary ranges, median salary, and pay disclosure
- Most frequently requested skills
- Employer distribution
- Posting recency
- Hiring outlook and confidence levels

## Live Demo

**Try the deployed application:**

https://talent-market-scout-yadagiri.streamlit.app/

The application supports clarification questions, search-plan approval, live job retrieval, retry/broadening, market analysis, and downloadable JSON and Markdown reports.

---

## How It Works

A user submits a hiring request, such as:

`Engineer, Texas`

The agent identifies ambiguity and asks clarification questions before continuing.

```text
User submits hiring request
          |
          v
     Intake Node
          |
          v
   Request sufficiently clear?
       /          \
     No            Yes
     |              |
     v              v
  Clarify       Plan Search
     |              |
     v              v
 Human answers   Review Search Plan
     |              |
     v              v
 Resume graph    Fetch Job Postings
                    |
                    v
              Enough postings?
                /       \
              No         Yes
              |           |
              v           v
        Broaden Search  Compute Statistics
              |           |
              v           v
          Retry Search  Extract Skills
              |           |
              +-----------+
                    |
                    v
              Aggregate Skills
                    |
                    v
               Write Brief
                    |
                    v
           brief.json + brief.md
```

The graph is implemented as a LangGraph `StateGraph`. An auto-generated compiled graph diagram is available in [`docs/graph.md`](docs/graph.md).

**Key design principle:** The LLM handles language understanding and reasoning, while Python performs numerical calculations and deterministic bookkeeping.

## Architecture and Design Decisions

| Responsibility | Implementation | Reason |
|---|---|---|
| Understand hiring request | LLM | Interpret natural language |
| Identify missing information | LLM | Ask relevant clarification questions |
| Create search plan | LLM | Select appropriate search terms and parameters |
| Retrieve job postings | Adzuna API through LangChain tool | Use real job-market data |
| Calculate demand and recency | Python | Accurate and reproducible calculations |
| Calculate salary statistics | Python | Reliable numerical analysis |
| Extract skills | LLM | Understand skills in job descriptions |
| Merge skill aliases | Python | Avoid duplicate skill counting |
| Calculate confidence | Python | Deterministic and explainable |
| Generate final report | LLM + Python | Combine insights with verified statistics |

### State Management

The agent uses a single typed `TypedDict` state defined in `agent/state.py`.

It tracks:

- User input and resolved hiring requirements
- Clarification questions and answer history
- Search plan and search history
- Raw and relevant job postings
- Retry count and warnings
- Demand, salary, and skill statistics
- Final structured brief and Markdown report

Parallel batch results use LangGraph reducers to safely aggregate analysis outputs.

### Human-in-the-Loop (HITL)

The application supports two human review points.

**1. Clarification**

The clarification node uses LangGraph's `interrupt()` function.

When important information is missing, the graph pauses and asks the user questions. After the user responds, the graph resumes using `Command(resume=...)` with the same thread ID.

The agent then reinterprets the request and continues.

**2. Search-plan approval**

Users can optionally review and approve or edit the proposed search plan before the application makes API requests.

A `MemorySaver` checkpointer maintains paused graph state during the session.

### Tool Calling

The Adzuna job-search function is implemented as a LangChain `@tool` in `tools/adzuna.py`.

The tool is bound to the LLM using `llm.bind_tools()`.

The model selects search arguments such as:

- Job title
- Location
- Search period
- Number of pages

The tool returns a short summary to the LLM while keeping the full posting data separate as an artifact.

This reduces unnecessary context usage when processing large job-search results.

### Search Broadening and Retry

The agent checks whether enough relevant postings have been retrieved.

If the number is below the configured minimum, it can broaden the search up to two times.

The retry strategy can:

1. Expand the posting date window.
2. Include related job titles.
3. Expand the geographical search area.

If the minimum posting threshold is still not reached, the agent continues with the available data and clearly reports the limitation.

### Batch Processing

For more than 200 postings, the agent splits the data into smaller batches.

Skill extraction runs in parallel using LangGraph's `Send` mechanism.

The results are merged and aggregated after batch processing.

### Market Analysis

The final report contains:

| Metric | Description |
|---|---|
| Job demand | Number of relevant job postings |
| Posting recency | Number and percentage of recent postings |
| Employer distribution | Employers with the most openings |
| Salary range | Employer-disclosed compensation |
| Median salary | Median of usable disclosed salary records |
| Middle 50% | 25th to 75th percentile salary range |
| Pay disclosure | Percentage of postings with usable disclosed pay |
| Top skills | Frequently requested skills across postings |
| Hiring outlook | Favourable, Competitive, Hard to fill, or Insufficient data |

Only employer-disclosed salary information is used. Predicted salary estimates are excluded.

### Confidence Levels

Confidence is based on the number of postings supporting an insight.

| Confidence | Supporting postings |
|---|---:|
| High | 30 or more |
| Medium | 10–29 |
| Low | Fewer than 10 |

Confidence can be capped when the search is broadened, insufficient postings are found, or skill extraction coverage is low.

The report includes supporting posting counts and relevant warnings.

---

## Technology Stack

| Category | Technologies |
|---|---|
| Programming language | Python |
| Agent framework | LangGraph |
| LLM orchestration | LangChain |
| LLM providers | Google Gemini, Anthropic Claude, OpenAI |
| Job data source | Adzuna Jobs API |
| Structured output | Pydantic |
| Web application | Streamlit |
| Data processing | Python |
| State management | LangGraph MemorySaver |
| Testing | Pytest |
| Deployment | Streamlit Community Cloud |
| Version control | Git and GitHub |

---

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
│   │   ├── brief.json
│   │   └── brief.md
│   │
│   ├── ambiguous_request/
│   │   ├── README.md
│   │   ├── brief.json
│   │   └── brief.md
│   │
│   └── retry_scenario/
│       ├── README.md
│       ├── brief.json
│       └── brief.md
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

---

## Setup and Installation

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

On macOS/Linux:

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file using `.env.example` as a reference.

The application requires:

- Adzuna API credentials
- An API key for one supported LLM provider

Example configuration using Gemini:

```env
ADZUNA_APP_ID=your_adzuna_app_id
ADZUNA_APP_KEY=your_adzuna_app_key

LLM_PROVIDER=gemini
GOOGLE_API_KEY=your_google_api_key
```

### API Key Sources

| Environment variable | Provider |
|---|---|
| `ADZUNA_APP_ID` | Adzuna |
| `ADZUNA_APP_KEY` | Adzuna |
| `GOOGLE_API_KEY` | Google AI Studio |
| `ANTHROPIC_API_KEY` | Anthropic |
| `OPENAI_API_KEY` | OpenAI |

Get your credentials:

- Adzuna: https://developer.adzuna.com/signup
- Google AI Studio: https://aistudio.google.com/apikey
- Anthropic: https://console.anthropic.com/
- OpenAI: https://platform.openai.com/api-keys

**Important:** Use only one LLM provider for a run. Never commit your `.env` file or expose API keys in GitHub.

### Choosing an LLM Provider

The provider is configured through `LLM_PROVIDER`.

| Provider | Configuration |
|---|---|
| Gemini | `LLM_PROVIDER=gemini` |
| Anthropic | `LLM_PROVIDER=anthropic` |
| OpenAI | `LLM_PROVIDER=openai` |

The Gemini configuration uses `gemini-2.5-flash` by default.

The configured model can be overridden using `LLM_MODEL`.

---

## Running the Application

### Streamlit web application

```bash
streamlit run app.py
```

### CLI: Clear request

```bash
python run_cli.py --role "Data Analyst" --location Bangalore --out samples/clear_request
```

### CLI: Ambiguous request

```bash
python run_cli.py --role Engineer --location Texas --out samples/ambiguous_request
```

This scenario requires clarification before the graph continues.

### Run automated tests

```bash
python -m pytest -q
```

The tests are intended to run offline using mocked external services.

---

## Live Test Scenarios

The deployed Streamlit application was manually tested using three different scenarios.

### Test 1: Clear Request — Data Analyst, Bengaluru

**Objective:** Test a straightforward hiring request without clarification or search broadening.

| Metric | Result |
|---|---:|
| Unique postings fetched | 133 |
| Relevant postings analysed | 62 |
| Distinct employers | 55 |
| Postings from the last 14 days | 43 (69.4%) |
| Usable salary records | 5 |
| Median annual salary | INR 1,450,000 |
| Middle 50% salary | INR 1,100,000–1,950,000 |
| Hiring outlook | Favourable |
| Confidence | High |
| Retry rounds | 0 |

**Observation:** The agent completed the request without clarification or retries and generated both JSON and Markdown reports.

Salary statistics have low underlying sample size despite the overall hiring outlook confidence being High.

Sample outputs:

- [`brief.json`](samples/clear_request/brief.json)
- [`brief.md`](samples/clear_request/brief.md)

### Test 2: Ambiguous Request — Engineer, Texas

**Objective:** Verify that the agent identifies ambiguity and asks for clarification before searching.

**Initial request:** Engineer, Texas

The agent asked:

1. Which kind of engineer: software, civil, mechanical, or other?
2. Which city or area in Texas, or nationwide in the United States?

**User clarification:**

- Role: Software Engineer
- Location: Nationwide in the United States

| Metric | Result |
|---|---:|
| Unique postings fetched | 368 |
| Relevant postings analysed | 331 |
| Distinct employers | 95 |
| Postings from the last 14 days | 250 (75.5%) |
| Usable salary records | 65 |
| Median annual salary | USD 150,000 |
| Middle 50% salary | USD 92,500–188,000 |
| Hiring outlook | Competitive |
| Confidence | High |
| Retry rounds | 0 |

**Observation:** The graph paused for clarification, resumed after the user's answers, and completed the market analysis successfully.

Sample outputs:

- [`brief.json`](samples/ambiguous_request/brief.json)
- [`brief.md`](samples/ambiguous_request/brief.md)

### Test 3: Retry Scenario — Marine Biologist, Nome, Alaska

**Objective:** Verify that the agent broadens its search when the requested location and role produce insufficient postings.

**Initial request:**

- Role: Marine Biologist
- Location: Nome, Alaska, USA

The agent requested clarification of the specific location. After the user confirmed Nome, the search proceeded.

The initial search returned no relevant postings. The agent then used two broadening rounds:

1. Expanded the date window and added related job titles.
2. Broadened the location to Alaska.

| Metric | Result |
|---|---:|
| Unique postings fetched | 11 |
| Relevant postings analysed | 3 |
| Employers | 1 |
| Retry rounds | 2 |
| Usable salary records | 1 |
| Median annual salary | USD 61,360 |
| Hiring outlook | Favourable |
| Confidence | Low |

**Observation:** The agent completed the workflow after two retries and explicitly warned that only three relevant postings were available. The salary figure is based on one usable salary record and should not be treated as a reliable market estimate.

Sample outputs:

- [`brief.json`](samples/retry_scenario/brief.json)
- [`brief.md`](samples/retry_scenario/brief.md)

---

## Testing and Verification

The original implementation workflow reported **69 automated tests passing**.

These tests were reported using mocked Adzuna responses and a scripted/fake LLM. They cover areas such as:

- LangGraph state and routing
- HITL pause and resume
- Clarification handling
- Search broadening and retry limits
- Parallel batch processing
- Salary calculations
- Skill extraction and aggregation
- Adzuna error handling
- Report generation
- Streamlit interaction flows

The 69-test result was reported by the implementation workflow; it has not been independently rerun by me as part of the live deployment verification.

### Live Integration Verification

Three manual scenarios were completed through the deployed Streamlit application:

1. Clear hiring request — Data Analyst, Bengaluru.
2. Ambiguous hiring request — Engineer, Texas.
3. Insufficient-data retry scenario — Marine Biologist, Nome, Alaska.

These runs used live Adzuna job-search data and the configured Gemini provider.

The resulting JSON and Markdown reports are included in the repository under `samples/`.

**Important distinction:** Automated mocked tests and live integration runs verify different things. The three live runs demonstrate that the deployed workflow completed these scenarios; they do not prove that every possible request or edge case works correctly.

---

## Limitations

- Adzuna job descriptions may be truncated, which can affect skill extraction.
- Salary information is often missing or estimated; only usable employer-disclosed pay is considered.
- Hiring outlook is a demand-side estimate, not a direct measurement of candidate availability.
- Search results are limited by API coverage, keyword matching, and configured page limits.
- Remote, hybrid, and on-site preferences are recorded but cannot always be reliably enforced through the Adzuna API.
- Broadening the search can introduce postings outside the originally requested location.
- `MemorySaver` stores state in memory, so paused runs may be lost if the application restarts.
- Salary estimates based on very few records should be interpreted cautiously.

## Future Improvements

- Add persistent checkpointing using SQLite or PostgreSQL.
- Improve job-description retrieval and skill extraction.
- Introduce additional job data providers.
- Improve geographical relevance and location filtering.
- Add more comprehensive evaluation metrics for retrieval and skill extraction.
- Add candidate-supply data to improve hiring-outlook estimation.
- Expand automated live integration testing.

## Documentation

Additional project documentation:

- [Architecture and technical write-up](docs/WRITEUP.md)
- [Demo walkthrough script](docs/DEMO_SCRIPT.md)
- [Compiled LangGraph diagram](docs/graph.md)

## Security

- API credentials are stored in environment variables or Streamlit Secrets.
- `.env` is excluded through `.gitignore`.
- `.env.example` contains placeholder values only.
- Assessment documents and confidential files should not be committed to the public repository.

## Author

**Yadagiri Kuruva**

B.Tech — Computer Science and Engineering (AI & Data Science)

GitHub: https://github.com/k-yadagiri

Project Repository: https://github.com/k-yadagiri/talent-market-scout-agent

Live Application: https://talent-market-scout-yadagiri.streamlit.app/
