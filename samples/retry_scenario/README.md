
# Retry Scenario – Marine Biologist, Nome, Alaska

This sample demonstrates the agent's search broadening and retry mechanism when the initial job search returns insufficient results.

## User Request

- **Role:** Marine Biologist
- **Location:** Nome, Alaska, USA

## Agent Behaviour

1. The agent identified that the location needed clarification.
2. The user clarified the location as Nome, Alaska, USA.
3. The agent executed the initial job search.
4. Since no relevant postings were found, it triggered Retry 1.
5. Retry 1 expanded the search window and included related job titles.
6. Since results were still insufficient, Retry 2 broadened the location to Alaska.

## Final Results

- **Unique postings fetched:** 11
- **Relevant postings analysed:** 3
- **Retry rounds:** 2
- **Hiring outlook:** Favourable
- **Confidence:** Low
- **Median annual pay:** USD 61,360 (based on 1 usable salary record)

## Key Learning

This scenario demonstrates how the agent handles low-data situations, broadens search criteria, retries automatically, and communicates data limitations rather than presenting weak evidence as a strong market conclusion.

## Output Files

- `brief.md` – Human-readable market report.
- `brief.json` – Structured JSON report containing metrics, insights, search history, and retry details.
