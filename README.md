
# Talent Market Scout Agent

A **human-in-the-loop** agent (Python · LangGraph · LangChain) that turns a hiring request into an
evidence-backed **talent market brief**: how many jobs are open, what they pay, which skills employers ask for,
and how hard the role will be to hire. Data comes from the **Adzuna** jobs API.

```text
"Engineer, Texas" -> asks you 1-3 questions (graph PAUSES) -> you answer -> graph RESUMES
                  -> plans search -> fetches real postings (tool calling) -> enough? else broaden (up to 2 retries)
                  -> analyses in parallel batches -> brief.json + brief.md + run_notes.md
```

## Architecture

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

(An auto-generated diagram of the compiled graph is in `docs/graph.md`.)

**Key design decision: the LLM understands and phrases; Python does arithmetic and bookkeeping.**

| Job | Who does it | Why |
|---|---|---|
| Is the request clear? What to ask? | LLM (`intake`) | Judgement on language |
| Search plan, which tool calls to make | LLM (`plan_search`, `fetch_postings`) | The model decides how to use the tool |
| Postings count, recency, top employers | Python (`services/demand.py`) | Exact numbers |
| Salary median / middle 50% / disclosure % | Python (`services/salary.py`) | Exact numbers, unit handling |
| Extract skills from each posting | LLM, batched + parallel | Reading free text |
| Merge "Postgres"/"PostgreSQL", count once per posting | Python (`services/skills.py`) | Exact counts |
| Confidence tag + supporting posting count | Python (`services/report.py`) | Deterministic, explainable |
| Summary, insight wording, title, lead skills, outlook | LLM, then checked | Language + judgement |

**Grounding guard.** Python first writes facts ("17 of 60 postings state pay …"). The LLM may only reword facts.
Any number in the LLM text that is not in the fact it cites is rejected and replaced by the fact's own sentence;
confidence, counts and the salary band are always taken from Python, never from the LLM. Corrections are listed in the run notes.

### State (`agent/state.py`) — one typed `TypedDict`

`role/location/seniority/work_mode/currency/details` (user input) · `resolved` + `request_is_clear` + `pending_questions` +
`clarification_round` + `qa_history` (clarification loop) · `plan` · `raw_postings` (all unique) + `postings` (relevant) +
`search_log` + `retry_count` (retrieval) · `demand_stats` `salary_stats` `skill_extractions` `skill_stats` (analysis) ·
`assumptions` `warnings` `brief` `brief_markdown` (output). Fields annotated with `operator.add` are reducers: parallel
batch nodes append to them instead of overwriting.

### The two required routing decisions (`agent/routing.py`, pure functions, unit-tested)

1. **Request clear?** `route_after_intake` → `plan_search` or `clarify` (the pause).
2. **Enough postings?** `route_after_fetch` → `compute_stats` if ≥ `MIN_POSTINGS` (default 30) **or** 2 retries are used up,
   otherwise `broaden_search` → fetch again. After the retries the agent continues and the brief says so.

### Human-in-the-loop

`clarify` calls `interrupt({"type": "clarification", "questions": [...]})`. The graph stops; the checkpointer (`MemorySaver`)
stores the state under a `thread_id`. The UI/CLI shows the questions, then calls
`graph.invoke(Command(resume=[answers]), same_thread_id)`. The node re-runs, `interrupt()` now returns the answers, they are
appended to `qa_history`, and the graph loops back to `intake` to re-interpret the request. Max 2 rounds (`MAX_CLARIFY_ROUNDS`); a vague
answer after that proceeds with a stated assumption instead of looping forever. Optional second pause: tick *"review the search
plan"* in the UI (or `--review-plan`) to approve/edit the plan before any API call is spent.

### Tool calling (`tools/adzuna.py`)

`search_jobs` is a LangChain `@tool` bound to the model with `llm.bind_tools([...])`. The model chooses the arguments (title, place, days, pages).
It uses `response_format="content_and_artifact"`: the model sees a short summary; the full postings travel out-of-band as an artifact, so
hundreds of postings never fill the context window. Guardrails: the country is forced to the plan's value, calls per fetch are capped
(API quota), and if the model makes no call the agent runs the primary search itself (and logs a warning).

### Confidence tags

Based on **how many postings actually back the claim**: **High ≥ 30**, **Medium 10–29**, **Low < 10**. Capped at **Medium** if the search had
to be broadened, fewer than `MIN_POSTINGS` were found, or skills were extracted for < 80% of postings. Each insight shows `supporting / examined`
postings and the reason. Thresholds live in `config.py` (`CONF_HIGH`, `CONF_MEDIUM`); they are judgement calls, chosen so that a claim resting on
a handful of postings is never presented as safe to share.

### Edge cases

| Situation | Behaviour |
|---|---|
| > 200 postings | Split into batches of `BATCH_SIZE` (40), analysed in parallel with `Send`, merged. A failed batch is skipped and reported. |
| Few postings / niche role | Broaden twice (wider dates + related titles + 50 km → wider location), then continue and say so; confidence capped. |
| Zero postings | Explicit brief with outlook `Insufficient data`; nothing invented. (This 4th label exists only for this case.) |
| Vague request / vague answer | Clarify (≤ 2 rounds), then proceed with a recorded assumption. Missing role/location is never searched. |
| No salary / mixed units | Only employer-stated pay counts. Adzuna's own estimates (`salary_is_predicted=1`) are excluded. "Per hour/month" text is converted to annual; implausibly small values and extreme outliers are excluded and counted, never guessed. |
| API rate limit / timeout / 5xx | Retry with backoff (3 attempts), then a clear error in run notes; partial pages are kept. |
| Duplicates | Removed by API id and by normalised title + company + location. |
| Malformed LLM output | Re-prompted up to 3 times; then deterministic fallback (e.g. unrated outlook) with a warning. |

## Setup

```bash
git clone https://github.com/k-yadagiri/talent-market-scout-agent.git
cd talent-market-scout-agent

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env             # then edit .env
```

### API keys you need

You need the Adzuna keys **plus the key for ONE LLM provider** (pick it with `LLM_PROVIDER` in `.env`).

| Key | Where to get it | Used when |
|---|---|---|
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | https://developer.adzuna.com/signup (free tier) | Always |
| `GOOGLE_API_KEY` | https://aistudio.google.com/apikey | `LLM_PROVIDER=gemini` |
| `ANTHROPIC_API_KEY` | https://console.anthropic.com/ → API keys | `LLM_PROVIDER=anthropic` (default) |
| `OPENAI_API_KEY` | https://platform.openai.com/api-keys | `LLM_PROVIDER=openai` |

A run is roughly 8–20 model calls.

### Choosing the LLM provider

All three go through LangChain chat models (`agent/llm.py`), so the graph, tool calling and structured output code is identical.

| `LLM_PROVIDER` | Package (in `requirements.txt`) | Default model | Override with `LLM_MODEL` |
|---|---|---|---|
| `gemini` (aliases: `google`, `google_genai`) | `langchain-google-genai` | `gemini-2.5-flash` | e.g. `gemini-2.5-pro` |
| `anthropic` (default) | `langchain-anthropic` | `claude-sonnet-5-5` | Any Claude model id |
| `openai` | `langchain-openai` (uncomment in `requirements.txt`, or `pip install langchain-openai`) | `gpt-4o` | Any OpenAI model id |

Example `.env` for Gemini:

```env
ADZUNA_APP_ID=your_adzuna_app_id
ADZUNA_APP_KEY=your_adzuna_app_key
LLM_PROVIDER=gemini
GOOGLE_API_KEY=your_google_api_key
```

If the key for the chosen provider is missing, the CLI and the Streamlit app tell you exactly which variable to set. If a model id is rejected by the provider, set `LLM_MODEL` to one your key can access.

On Streamlit Community Cloud, put the same names in **Secrets** instead of `.env`.

Adzuna's free tier has request limits; one run makes roughly 2–30 Adzuna requests depending on retries (capped by `MAX_TOOL_CALLS_PER_FETCH`).

## Run

```bash
streamlit run app.py                                      # web UI (handles both pauses)

python run_cli.py --role "Data Analyst" --location Bangalore --out samples/clear_request

python run_cli.py --role Engineer --location Texas --out samples/ambiguous_request
# This run pauses and asks you clarification questions.

python -m scripts.generate_samples                        # regenerates both sample folders from live data

python -m pytest -q                                       # tests (offline)
```

## Project structure

```text
app.py                  Streamlit UI (request form, clarification + plan-approval pauses, brief view/download)
run_cli.py              CLI runner (also used to generate samples)
config.py               env vars + all tunable constants (thresholds, limits, country/currency tables)

agent/
    state.py             Typed graph state
    graph.py             StateGraph wiring
    nodes.py             Node functions
    routing.py           Conditional edges (pure)
    schemas.py           Pydantic models (LLM-facing + final MarketBrief)
    prompts.py           All prompts
    llm.py               Model factory + structured-output retry
    runner.py            Start/resume helpers

tools/
    adzuna.py             Adzuna client + @tool search_jobs

services/
    cleaning.py           Posting cleaning and deduplication
    demand.py             Demand analysis
    salary.py             Salary analysis
    skills.py             Skill extraction aggregation
    report.py             Deterministic analysis + report rendering

samples/
    clear_request/
    ambiguous_request/

scripts/
    generate_samples.py   Generates sample reports from live data

tests/                   Routing, salary, skills/cleaning, Adzuna tool, graph, CLI and UI tests

docs/
    WRITEUP.md
    DEMO_SCRIPT.md
    graph.md
```

## What has and has not been verified

**Verified (69 automated tests, all offline):** graph wiring; `interrupt()` pause and `Command(resume=...)` on the same thread (and thread isolation);
both conditional routes; broaden-and-retry capped at 2; batching/merging of 300 postings; skill merging and once-per-posting counting; salary
maths including hourly/predicted/missing/outliers; Adzuna retry/error handling; grounding guard; fallbacks; the Streamlit pause/resume flow (via
Streamlit's `AppTest`); that the real `ChatAnthropic`, `ChatGoogleGenerativeAI` (Gemini) and `ChatOpenAI` classes are configured correctly from env vars and accept the tool binding and all four structured-output schemas (constructed only, never called); provider aliases, defaults and the missing-key messages.

These tests use a **scripted fake LLM** and **mocked Adzuna HTTP** with synthetic data.

**Not verified in the build environment:** live Adzuna responses and live model behaviour for ANY provider, including Gemini (no keys / no network to Adzuna there; the schema acceptance and JSON output of each provider's real API is untested). So:

- The two `samples/` runs must be generated by you (see the READMEs in those folders).
- Real-world quirks (e.g. how often Adzuna India returns employer-stated salaries) are untested.

If a live run misbehaves, check `run_notes.md` first: every search, error and assumption is logged there.

## Limitations (honest)

- **Skills come from truncated descriptions.** Adzuna returns around 500 characters per posting, so skill counts are lower bounds. Fetching full pages would mean scraping, which the rules discourage.
- **Hiring outlook is a demand-side proxy.** We have no candidate-supply data; the label is the model's judgement from volume, recency, employer spread and skills. Treat it as a conversation starter.
- **Adzuna's coverage is uneven** (stronger in some countries; salary often missing or estimated), and keyword search is fuzzy; our title filter is strict (every word of a title variant must appear) and can drop valid postings with different wording.
- **Currency:** figures stay in the local currency; there is no FX conversion. A requested different currency is only noted as an assumption.
- **Remote/on-site preference** is recorded but cannot be applied (Adzuna has no reliable filter).
- **"Relevant postings" is a sample**, capped by pages fetched, not the whole market; the API's total match count is reported separately.
- `MemorySaver` is in-memory: paused runs are lost if the server restarts. Use a persistent checkpointer (e.g. SQLite/Postgres) in production.
- No long-term memory (LangGraph Store), no deployed demo link.

## Security

Keys live only in `.env` (git-ignored). `.env.example` has no secrets. Do **not** commit the assessment PDF (it is git-ignored by name).
