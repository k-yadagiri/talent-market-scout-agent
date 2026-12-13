# Sample run 2 - ambiguous request: "Engineer, Texas"

**Status: NOT YET GENERATED.** Same reason as `samples/clear_request/README.md`. Nothing here is invented.

```bash
python run_cli.py --role Engineer --location Texas --out samples/ambiguous_request
# the agent pauses and asks 1-3 questions; answer e.g. "Software engineer" and "Austin" (or "whole of Texas")
# non-interactive: add  --answers "Software Engineer;Austin"
```
Expected behaviour: the graph pauses at `clarify` (interrupt), you answer, it resumes on the same thread and finishes.
`run_notes.md` will list the questions asked and your answers.
