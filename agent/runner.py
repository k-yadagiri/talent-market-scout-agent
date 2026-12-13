"""Thin helpers to start / resume a run and tell whether the graph paused or finished.
Used by the Streamlit UI, the CLI and the tests, so the pause/resume logic lives in ONE place."""
from dataclasses import dataclass
from typing import Optional

from langgraph.types import Command


@dataclass
class RunStatus:
    done: bool
    interrupt: Optional[dict]   # payload passed to interrupt() when paused
    state: dict                 # latest state values


def _cfg(thread_id: str) -> dict:
    # Same thread_id => same checkpoint => resume continues the paused run.
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}


def _status(graph, thread_id: str) -> RunStatus:
    snap = graph.get_state(_cfg(thread_id))
    pending = [i for t in snap.tasks for i in getattr(t, "interrupts", ())]
    if snap.next and pending:
        return RunStatus(False, pending[0].value, dict(snap.values))
    return RunStatus(True, None, dict(snap.values))


def start_run(graph, request: dict, thread_id: str) -> RunStatus:
    graph.invoke(request, _cfg(thread_id))
    return _status(graph, thread_id)


def resume_run(graph, value, thread_id: str) -> RunStatus:
    graph.invoke(Command(resume=value), _cfg(thread_id))
    return _status(graph, thread_id)
