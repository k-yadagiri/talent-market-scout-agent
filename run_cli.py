"""Command-line runner (handy for demos and for generating the sample runs).

Examples
  python run_cli.py --role "Data Analyst" --location Bangalore --out samples/clear_request
  python run_cli.py --role Engineer --location Texas --out samples/ambiguous_request
  python run_cli.py --role Engineer --location Texas --answers "Software Engineer;Austin" --out /tmp/x
The CLI prints each clarification question and waits for your answer (or uses --answers).
"""
import argparse
import sys
import uuid
from typing import Callable, Optional

import config
from agent.graph import build_graph
from agent.llm import get_llm
from agent.runner import resume_run, start_run
from services.report import save_outputs


def check_credentials() -> list[str]:
    missing = []
    app_id, app_key = config.adzuna_credentials()
    if not app_id or not app_key:
        missing.append("ADZUNA_APP_ID and ADZUNA_APP_KEY  (free key: https://developer.adzuna.com/)")
    provider = config.llm_provider()
    if provider not in config.PROVIDER_KEY_VAR:
        missing.append(f"LLM_PROVIDER must be one of {sorted(config.PROVIDER_KEY_VAR)} (got '{provider}')")
        return missing
    key = config.PROVIDER_KEY_VAR[provider]
    if not config.env(key):
        missing.append(f"{key}  (needed for LLM_PROVIDER={provider})")
    return missing


def run_request(request: dict, answer_fn: Callable[[dict], object], out_dir: Optional[str] = None,
                graph=None, log=print) -> dict:
    """Drive the graph: start, and while it is paused ask `answer_fn(interrupt_payload)` for the human's reply."""
    graph = graph or build_graph(get_llm())
    thread_id = f"run-{uuid.uuid4().hex[:8]}"
    log(f"▶ Starting run (thread_id={thread_id}) for: {request}")
    status = start_run(graph, request, thread_id)
    while not status.done:
        payload = status.interrupt
        log(f"⏸ Paused for the human ({payload['type']}).")
        status = resume_run(graph, answer_fn(payload), thread_id)   # SAME thread_id -> resumes the paused run
    log("✔ Finished.")
    if out_dir:
        paths = save_outputs(status.state["brief"], out_dir)
        log("Saved: " + ", ".join(paths.values()))
    return status.state


def make_answer_fn(scripted: Optional[list[str]]) -> Callable[[dict], object]:
    queue = list(scripted or [])

    def answer(payload: dict):
        if payload["type"] == "clarification":
            answers = []
            for q in payload["questions"]:
                if queue:
                    a = queue.pop(0)
                    print(f"  ? {q}\n  > {a}   (scripted)")
                else:
                    a = input(f"  ? {q}\n  > ")
                answers.append(a)
            return answers
        if payload["type"] == "plan_approval":
            print("  Proposed plan:", payload["plan"])
            return True   # CLI approves as-is; use the Streamlit UI to edit the plan
        raise ValueError(f"Unknown interrupt type {payload['type']}")
    return answer


def main():
    ap = argparse.ArgumentParser(description="Talent Market Scout Agent (CLI)")
    ap.add_argument("--role", required=True)
    ap.add_argument("--location", required=True)
    ap.add_argument("--seniority")
    ap.add_argument("--work-mode", dest="work_mode")
    ap.add_argument("--currency")
    ap.add_argument("--details")
    ap.add_argument("--review-plan", action="store_true", help="enable the optional 2nd pause (approve the search plan)")
    ap.add_argument("--answers", help="semicolon-separated scripted answers to clarifying questions")
    ap.add_argument("--out", help="directory to write brief.json, brief.md, run_notes.md")
    a = ap.parse_args()

    missing = check_credentials()
    if missing:
        sys.exit("Missing credentials - set these in .env (see .env.example):\n  - " + "\n  - ".join(missing))
    request = {k: v for k, v in dict(role=a.role, location=a.location, seniority=a.seniority, work_mode=a.work_mode,
                                      currency=a.currency, details=a.details,
                                      require_plan_approval=a.review_plan).items() if v}
    scripted = [s.strip() for s in a.answers.split(";")] if a.answers else None
    state = run_request(request, make_answer_fn(scripted), a.out)
    print("\n" + state["brief_markdown"])


if __name__ == "__main__":
    main()
