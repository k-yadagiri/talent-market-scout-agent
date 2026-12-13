"""Builds the LangGraph StateGraph.

                 ┌─────────────── clarify (interrupt) ◄──┐
                 ▼                                        │ not clear
  START ─► intake ──(clear?)── yes ─► plan_search ─(approve?)─► [review_plan (interrupt)] ─► fetch_postings ◄─┐
                 │ abort                                                                         │           │
                 │                                                       enough? ── no, retries left ──► broaden_search
                 │                                                          │ yes / retries used up
                 │                                                          ▼
                 │                                                    compute_stats ─(Send × N batches)─► extract_skills_batch
                 │                                                          │ no postings                        │
                 └──────────────────────────────────► write_brief ◄── aggregate_skills ◄──────────────────────────┘
                                                          ▼
                                                         END
"""
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agent.nodes import AgentNodes
from agent.routing import dispatch_batches, route_after_fetch, route_after_intake, route_after_plan
from agent.state import AgentState
from tools.adzuna import search_jobs


def build_graph(llm, checkpointer=None, jobs_tool=None):
    """llm: any LangChain chat model. checkpointer: defaults to in-memory MemorySaver
    (REQUIRED for interrupt()/resume: it stores the paused state per thread_id)."""
    nodes = AgentNodes(llm, jobs_tool or search_jobs)
    g = StateGraph(AgentState)

    g.add_node("intake", nodes.intake)
    g.add_node("clarify", nodes.clarify)
    g.add_node("plan_search", nodes.plan_search)
    g.add_node("review_plan", nodes.review_plan)
    g.add_node("fetch_postings", nodes.fetch_postings)
    g.add_node("broaden_search", nodes.broaden_search)
    g.add_node("compute_stats", nodes.compute_stats)
    g.add_node("extract_skills_batch", nodes.extract_skills_batch)
    g.add_node("aggregate_skills", nodes.aggregate_skills)
    g.add_node("write_brief", nodes.write_brief)

    g.add_edge(START, "intake")
    # Decision 1: is the request clear?
    g.add_conditional_edges("intake", route_after_intake,
                            {"clarify": "clarify", "plan_search": "plan_search", "write_brief": "write_brief"})
    g.add_edge("clarify", "intake")                       # after the human answers, re-interpret the request
    g.add_conditional_edges("plan_search", route_after_plan,
                            {"review_plan": "review_plan", "fetch_postings": "fetch_postings"})
    g.add_edge("review_plan", "fetch_postings")
    # Decision 2: enough postings?
    g.add_conditional_edges("fetch_postings", route_after_fetch,
                            {"broaden_search": "broaden_search", "compute_stats": "compute_stats"})
    g.add_edge("broaden_search", "fetch_postings")        # the retry loop (max 2 via retry_count)
    # Fan-out: one parallel node per batch of postings
    g.add_conditional_edges("compute_stats", dispatch_batches, ["extract_skills_batch", "write_brief"])
    g.add_edge("extract_skills_batch", "aggregate_skills")  # fan-in
    g.add_edge("aggregate_skills", "write_brief")
    g.add_edge("write_brief", END)

    return g.compile(checkpointer=checkpointer or MemorySaver())
