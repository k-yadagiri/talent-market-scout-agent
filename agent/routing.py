"""Routing functions = the conditional edges. Pure functions of the state (easy to unit-test).

Decision 1  route_after_intake : request clear?  -> plan_search | clarify (pause) | write_brief (abort)
Decision 2  route_after_fetch  : enough postings? -> compute_stats | broaden_search (retry, max 2)
Plus        route_after_plan   : optional 2nd pause (approve the plan)
Plus        dispatch_batches   : fan-out - one parallel LLM job per batch of postings (Send API)
"""
from langgraph.types import Send

import config


def route_after_intake(state: dict) -> str:
    if state.get("abort"):
        return "write_brief"            # could not even determine role/location -> explicit empty brief
    return "plan_search" if state.get("request_is_clear") else "clarify"


def route_after_plan(state: dict) -> str:
    return "review_plan" if state.get("require_plan_approval") else "fetch_postings"


def enough_postings(state: dict) -> bool:
    plan = state.get("plan", {})
    return len(state.get("postings", [])) >= plan.get("min_postings", config.MIN_POSTINGS)


def route_after_fetch(state: dict) -> str:
    if enough_postings(state):
        return "compute_stats"
    if state.get("retry_count", 0) >= config.MAX_RETRIES:
        return "compute_stats"          # retries used up: continue with what we have (brief says so)
    return "broaden_search"


def make_batches(postings: list[dict], size: int) -> list[list[dict]]:
    return [postings[i:i + size] for i in range(0, len(postings), size)]


def dispatch_batches(state: dict):
    """Conditional edge that returns Send objects: LangGraph runs one `extract_skills_batch`
    node per Send IN PARALLEL, each with its own private input. No postings -> skip to the brief."""
    postings = state.get("postings", [])
    if not postings:
        return "write_brief"
    role = state.get("resolved", {}).get("role", "")
    sends = []
    for i, batch in enumerate(make_batches(postings, config.BATCH_SIZE)):
        items = [{"pid": p["pid"], "title": p["title"], "company": p["company"],
                  "description": p["description"][:config.DESCRIPTION_CHARS]} for p in batch]
        sends.append(Send("extract_skills_batch", {"batch_index": i, "role": role, "items": items}))
    return sends
