"""The typed graph state.

LangGraph passes ONE shared state object between nodes. Each node returns a
dict with only the keys it wants to update. Keys declared with a *reducer*
(`Annotated[list, operator.add]`) are APPENDED to instead of overwritten -
this is what lets parallel batch nodes (Send API) all write to the same key.

Field-by-field (the order mirrors the graph):
"""
import operator
from typing import Annotated, Optional, TypedDict


class AgentState(TypedDict, total=False):
    # ── 1. Intake: what the user typed ──────────────────────────────────────
    role: str                    # raw role text, e.g. "Engineer"
    location: str                # raw location text, e.g. "Texas"
    seniority: Optional[str]
    work_mode: Optional[str]     # remote / on-site / hybrid
    currency: Optional[str]      # requested currency (we do NOT convert; see assumptions)
    details: Optional[str]       # any free-text extra context
    require_plan_approval: bool  # optional 2nd pause: user approves/edits the search plan

    # ── 2. Clarification loop ───────────────────────────────────────────────
    resolved: dict               # IntakeResult as dict: the normalised request the rest of the graph uses
    request_is_clear: bool       # drives the "clarify or skip" conditional edge
    abort: bool                  # True if role/location could not be determined even after clarification
    pending_questions: list      # 1-3 questions currently waiting for the human
    clarification_round: int     # how many times we have paused (capped by MAX_CLARIFY_ROUNDS)
    qa_history: Annotated[list, operator.add]   # [{question, answer}] appended across rounds

    # ── 3. Plan + retrieval ─────────────────────────────────────────────────
    plan: dict                   # SearchPlan as dict
    raw_postings: list           # every UNIQUE posting fetched so far (cumulative across retries)
    postings: list               # the subset judged RELEVANT to the role - this is what we analyse
    search_log: Annotated[list, operator.add]   # one entry per jobs-API call (query, results, errors)
    retry_count: int             # how many times we broadened (max 2) - drives the "enough?" conditional edge

    # ── 4. Analysis ─────────────────────────────────────────────────────────
    demand_stats: dict           # volume, recency, top employers      (computed in Python)
    salary_stats: dict           # median, middle 50%, disclosure rate (computed in Python)
    skill_extractions: Annotated[list, operator.add]  # per-posting skills from the LLM batches (parallel writers)
    skill_batches_total: int
    skill_batches_failed: Annotated[list, operator.add]  # batch indexes whose LLM call failed
    skill_stats: dict            # merged + counted once per posting

    # ── 5. Output ───────────────────────────────────────────────────────────
    assumptions: Annotated[list, operator.add]
    warnings: Annotated[list, operator.add]
    brief: dict                  # MarketBrief as dict (JSON-ready)
    brief_markdown: str


class BatchInput(TypedDict):
    """Private input for each parallel `extract_skills_batch` node (sent via Send)."""
    batch_index: int
    role: str
    items: list   # [{pid, title, company, description}]
