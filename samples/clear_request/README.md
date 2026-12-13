# Sample run 1 - clear request: "Data Analyst, Bangalore"

**Status: NOT YET GENERATED.** This run needs live Adzuna + LLM keys, and the environment this project was built in
had neither (no network access to Adzuna, no keys). Nothing in this folder is invented.

Generate it (writes `brief.json`, `brief.md`, `run_notes.md` here):

```bash
python -m scripts.generate_samples        # runs both samples; asks you the clarifying questions in the ambiguous one
# or just this one:
python run_cli.py --role "Data Analyst" --location Bangalore --out samples/clear_request
```
Expected behaviour: no pause (the request is clear) -> plan -> fetch -> analyse -> brief.
Delete this README after generating, or keep it as a note on how the files were produced.
