
# Sample Run 1 – Clear Request: Data Analyst, Bengaluru

**Status: Completed successfully using live Adzuna job postings.**

This sample demonstrates the agent's workflow when the user provides a clear job role and location.

## User Request

- **Role:** Data Analyst
- **Location:** Bengaluru, India
- **Work mode:** Onsite
- **Currency:** INR

## Agent Behaviour

1. The agent identified the request as clear.
2. It generated a search plan without asking clarification questions.
3. The user reviewed and approved the search plan.
4. The agent fetched real job postings from Adzuna.
5. The agent analysed demand, employers, salaries, and skills.
6. It generated Markdown and JSON market reports.

## Final Results

- **Unique postings fetched:** 133
- **Relevant postings analysed:** 62
- **Distinct employers:** 55
- **Postings from the last 14 days:** 69.4%
- **Median annual salary:** INR 14,50,000
- **Middle 50% salary range:** INR 11,00,000–19,50,000
- **Hiring outlook:** Favourable
- **Confidence:** High
- **Retry rounds:** 0

## Key Learning

This scenario demonstrates the successful execution of the agent's standard workflow for a clear request, from search planning and human approval to job-market analysis and report generation.

## Output Files

- `brief.md` – Human-readable market report.
- `brief.json` – Structured JSON report containing metrics, insights, and run notes.

## Data Limitations

- Only 5 of 62 postings disclosed usable employer-stated pay.
- Salary insights therefore have Low confidence.
- Adzuna does not provide a reliable on-site/remote filter for this search.
- Skill counts may be lower bounds because posting descriptions are truncated.
