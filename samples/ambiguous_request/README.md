
# Sample Run 2 – Ambiguous Request: Engineer, Texas

**Status: Completed successfully using live Adzuna job postings.**

This sample demonstrates the agent's Human-in-the-Loop (HITL) clarification workflow.

## User Request

- **Role:** Engineer
- **Location:** Texas, USA

## Clarification

The agent identified that the request was ambiguous and asked:

1. Which kind of engineer: software, civil, mechanical, or other?
2. Which city or area in Texas, or nationwide in the US?

**User's answers:**
- Software Engineer
- Nationwide in the United States

The agent resumed execution after receiving the answers and presented a search plan for approval.

## Final Results

- **Unique postings fetched:** 368
- **Relevant postings analysed:** 331
- **Distinct employers:** 95
- **Postings from the last 14 days:** 75.5%
- **Median annual salary:** USD 150,000
- **Middle 50% salary range:** USD 92,500–188,000
- **Hiring outlook:** Competitive
- **Confidence:** High
- **Retry rounds:** 0

## Key Learning

This scenario demonstrates how the LangGraph agent handles ambiguous requests through clarification, resumes execution using the same thread, obtains human approval of the search plan, and generates an evidence-backed market report.

## Output Files

- `brief.md` – Human-readable market report.
- `brief.json` – Structured JSON report containing metrics, insights, and run notes.
