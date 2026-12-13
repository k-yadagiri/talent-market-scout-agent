"""Regenerates the two required sample runs from LIVE data.

    python -m scripts.generate_samples                       # asks you the clarifying questions
    python -m scripts.generate_samples --answers "Software Engineer;Austin"   # non-interactive

Requires real ADZUNA_* and LLM keys in .env. Output goes to samples/clear_request and
samples/ambiguous_request (brief.json, brief.md, run_notes.md).
"""
import argparse
import sys

from agent.graph import build_graph
from agent.llm import get_llm
from run_cli import check_credentials, make_answer_fn, run_request

SAMPLES = [
    ("samples/clear_request", {"role": "Data Analyst", "location": "Bangalore"}),
    ("samples/ambiguous_request", {"role": "Engineer", "location": "Texas"}),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", help="semicolon-separated answers for the ambiguous run, e.g. 'Software Engineer;Austin'")
    a = ap.parse_args()
    missing = check_credentials()
    if missing:
        sys.exit("Missing credentials - set these in .env:\n  - " + "\n  - ".join(missing))
    graph = build_graph(get_llm())
    scripted = [s.strip() for s in a.answers.split(";")] if a.answers else None
    for out_dir, req in SAMPLES:
        print(f"\n=== {out_dir}: {req} ===")
        state = run_request(req, make_answer_fn(scripted if "ambiguous" in out_dir else None), out_dir, graph=graph)
        if "ambiguous" in out_dir and not state.get("qa_history"):
            print("NOTE: the model judged this request clear, so no pause happened; "
                  "the ambiguous sample will not show a clarification. Try re-running.")


if __name__ == "__main__":
    main()
