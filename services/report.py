"""Report generation.

The key design idea ("grounded brief"):
  1. Python turns the computed stats into FACTS - short sentences with the real numbers,
     the supporting-posting count and a deterministic confidence tag.
  2. The LLM only PHRASES: it picks facts, writes the summary/recommendations/outlook.
  3. Python then CHECKS the LLM text: every number in an insight must appear in its fact;
     otherwise the insight is replaced by the fact's own sentence. Confidence tags, counts and
     the salary band are always taken from Python, never from the LLM.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import config
from agent.schemas import (BriefDraft, HiringOutlook, Insight, MarketBrief, QA, Recommendations,
                           RunNotes, SalaryBand, SearchLogEntry)
from services.skills import canonical_skill

# ───────────────────────── confidence ─────────────────────────────────────
def confidence_for(n: int, cap_reasons: list[str]) -> tuple[str, str]:
    """High >= CONF_HIGH postings, Medium >= CONF_MEDIUM, else Low.
    Capped at Medium when the data itself is weaker than the raw count suggests."""
    if n >= config.CONF_HIGH:
        tag = "High"
    elif n >= config.CONF_MEDIUM:
        tag = "Medium"
    else:
        tag = "Low"
    reason = f"{n} postings behind it (High >= {config.CONF_HIGH}, Medium >= {config.CONF_MEDIUM}, else Low)"
    if tag == "High" and cap_reasons:
        tag = "Medium"
        reason += "; capped at Medium because " + " and ".join(cap_reasons)
    return tag, reason


# ───────────────────────── number grounding ───────────────────────────────
_NUM = re.compile(r"\d[\d,]*\.?\d*")


def numbers_in(text: str) -> set[str]:
    out = set()
    for tok in _NUM.findall(text or ""):
        tok = tok.replace(",", "").rstrip(".")
        try:
            f = float(tok)
        except ValueError:
            continue
        out.add(str(int(f)) if f.is_integer() else str(f))
    return out


_FREE = {"1", "2", "3", "4", "5"}  # "top 3 employers" style counts are not statistics


def numbers_supported(text: str, allowed_text: str) -> bool:
    return numbers_in(text) <= (numbers_in(allowed_text) | _FREE)


# ───────────────────────── facts ──────────────────────────────────────────
def _money(cur: str, v: Optional[float]) -> str:
    return f"{cur} {v:,.0f}" if v is not None else "n/a"


def build_facts(demand: dict, salary: dict, skills: dict, cap_reasons: list[str]) -> list[dict]:
    """Every fact: id, category, text, supporting (n behind it), out_of, confidence, reason."""
    facts: list[dict] = []

    def add(fid, category, text, supporting, out_of, basis):
        tag, reason = confidence_for(basis, cap_reasons)
        facts.append({"id": fid, "category": category, "text": text, "supporting": supporting,
                      "out_of": out_of, "confidence": tag, "confidence_reason": reason})

    n = demand["postings_analysed"]
    total = demand.get("api_total_matches_primary_query")
    age = demand.get("median_age_days")
    pct14 = demand.get("pct_last_14d")
    text = f"{n} relevant postings were analysed"
    if total is not None:
        text += f" (the API reported {total} keyword matches for the primary query, before relevance filtering)"
    text += "."
    if pct14 is not None:
        text += (f" {demand['posted_last_14d']} postings ({pct14}%) were posted in the last 14 days;"
                 f" the median posting age is {age} days.")
    add("F_DEMAND", "demand", text, n, n, n)

    emp = demand["top_employers"]
    if emp:
        listing = ", ".join(f"{name} ({c})" for name, c in emp[:5])
        add("F_EMPLOYERS", "employers",
            f"Top hiring employers: {listing}. {demand['distinct_employers']} distinct employers appear; "
            f"the top 5 account for {demand['top5_employer_share_pct']}% of postings with a named employer.",
            demand["postings_with_employer"], n, demand["postings_with_employer"])

    cur = salary["currency"]
    add("F_DISCLOSURE", "pay_transparency",
        f"{salary['disclosed_by_employer']} of {salary['postings_total']} postings "
        f"({salary['disclosure_rate_pct']}%) state pay. A further {salary['estimated_by_adzuna_ignored']} carry only "
        f"an Adzuna estimate, which is excluded.",
        salary["disclosed_by_employer"], salary["postings_total"], salary["postings_total"])
    if salary["postings_used"] > 0:
        add("F_SALARY", "compensation",
            f"Median annual pay is {_money(cur, salary['median'])}; the middle 50% is "
            f"{_money(cur, salary['p25'])} to {_money(cur, salary['p75'])}; the range is "
            f"{_money(cur, salary['min'])} to {_money(cur, salary['max'])} "
            f"(based on {salary['postings_used']} postings with usable stated pay).",
            salary["postings_used"], n, salary["postings_used"])
    else:
        add("F_SALARY", "compensation",
            "No usable stated salary data was found in these postings, so no pay statistics are reported.",
            0, n, 0)

    if demand["top_titles"]:
        listing = ", ".join(f"{t} ({c})" for t, c in demand["top_titles"][:4])
        add("F_TITLES", "titles", f"Most common job titles (seniority words removed): {listing}.", n, n, n)

    ts = skills["top_skills"]
    m = skills["postings_with_extraction"]
    if ts and m:
        listing = ", ".join(f"{s['skill']} ({s['postings']})" for s in ts[:8])
        add("F_SKILLS", "skills",
            f"Most requested skills, each counted once per posting across {m} postings: {listing}.",
            m, m, m)
        for i, s in enumerate(ts[:3], 1):
            add(f"F_SKILL_{i}", "skills",
                f"{s['skill']} is requested in {s['postings']} of {m} postings ({s['pct']}%).",
                s["postings"], m, s["postings"])
    else:
        add("F_SKILLS", "skills", "Skill data could not be extracted from these postings.", 0, n, 0)
    return facts


# ───────────────────────── brief assembly ─────────────────────────────────
def fallback_summary(role: str, location: str, facts_by_id: dict) -> str:
    parts = [f"Market snapshot for {role} in {location}: {facts_by_id['F_DEMAND']['text']}"]
    sal = facts_by_id.get("F_SALARY")
    if sal:
        parts.append(sal["text"])
    return " ".join(parts)


def assemble_brief(*, role: str, location: str, draft: Optional[BriefDraft], facts: list[dict],
                   demand: dict, salary: dict, skills: dict, run_notes: RunNotes,
                   cap_reasons: list[str], quality_notes: list[str]) -> tuple[MarketBrief, list[str]]:
    """Merge the LLM draft (may be None) with Python facts. Returns (brief, warnings)."""
    warnings: list[str] = []
    by_id = {f["id"]: f for f in facts}
    all_fact_text = " ".join(f["text"] for f in facts)
    n = demand["postings_analysed"]

    # --- summary (grounded or deterministic fallback)
    if draft and numbers_supported(draft.summary, all_fact_text):
        summary = draft.summary.strip()
    else:
        if draft:
            warnings.append("LLM summary contained numbers not found in the computed facts; replaced with a deterministic summary.")
        summary = fallback_summary(role, location, by_id)

    # --- insights: numbers/counts/confidence always come from the fact
    insights: list[Insight] = []
    used: set[str] = set()
    drafts = draft.insights if draft else []
    for d in drafts:
        f = by_id.get(d.fact_id)
        if not f or d.fact_id in used:
            continue
        used.add(d.fact_id)
        statement = d.statement.strip()
        if not numbers_supported(statement, f["text"]):
            warnings.append(f"Insight for {d.fact_id} had unsupported numbers; used the fact sentence instead.")
            statement = f["text"]
        insights.append(_insight(f, statement))
    if len(insights) < 4:   # fallback / top-up: guarantee the core dimensions are present
        for fid in ("F_DEMAND", "F_EMPLOYERS", "F_DISCLOSURE", "F_SALARY", "F_SKILLS"):
            if fid in by_id and fid not in used:
                insights.append(_insight(by_id[fid], by_id[fid]["text"]))
                used.add(fid)

    # --- recommendations
    top_skill_names = [s["skill"] for s in skills["top_skills"]]
    lead: list[str] = []
    for raw in (draft.lead_skills if draft else []):
        c = canonical_skill(raw)
        match = next((t for t in top_skill_names if t.lower() == c.lower()), None)
        if match and match not in lead:
            lead.append(match)
    for t in top_skill_names:                      # top-up from real data
        if len(lead) >= 5:
            break
        if t not in lead:
            lead.append(t)
    lead = lead[:8]

    top_title = demand["top_titles"][0][0].title() if demand["top_titles"] else role
    title = (draft.suggested_job_title.strip() if draft and draft.suggested_job_title.strip() else top_title)

    band, band_note = None, ""
    if salary["postings_used"] >= 5:
        band = SalaryBand(currency=salary["currency"], low_p25=salary["p25"], median=salary["median"],
                          high_p75=salary["p75"], postings_used=salary["postings_used"])
        band_note = (f"Band = middle 50% of {salary['postings_used']} postings with stated pay "
                     f"({salary['disclosure_rate_pct']}% of postings disclose pay).")
    else:
        band_note = (f"Only {salary['postings_used']} postings give usable stated pay, too few to recommend a band; "
                     f"check pay benchmarks before publishing.")

    rationale = draft.recommendation_rationale.strip() if draft else "Derived from the most frequent titles and skills in the analysed postings."
    if not numbers_supported(rationale, all_fact_text):
        rationale = "Derived from the most frequent titles and skills in the analysed postings."

    # --- outlook (the label is the model's judgement; the confidence is Python's)
    otag, oreason_conf = confidence_for(n, cap_reasons)
    if draft:
        reason = draft.outlook_reason.strip().split("\n")[0]
        if not numbers_supported(reason, all_fact_text):
            warnings.append("Outlook reason had unsupported numbers; replaced.")
            reason = "Rating based on posting volume, recency, employer spread and pay transparency in the analysed postings."
        outlook = HiringOutlook(rating=draft.outlook, reason=reason, confidence=otag)
    else:
        outlook = HiringOutlook(
            rating="Competitive",
            reason="Default rating: the language model was unavailable, so no demand signal was interpreted. Treat as unrated.",
            confidence="Low")

    brief = MarketBrief(
        role=role, location=location,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        summary=summary, insights=insights,
        recommendations=Recommendations(suggested_job_title=title, salary_band=band, salary_note=band_note,
                                        lead_skills=lead, rationale=rationale),
        hiring_outlook=outlook, data_quality_notes=quality_notes,
        metrics={"demand": demand, "salary": salary, "skills": skills},
        run_notes=run_notes)
    return brief, warnings


def _insight(f: dict, statement: str) -> Insight:
    return Insight(category=f["category"], statement=statement, confidence=f["confidence"],
                   supporting_postings=f["supporting"], out_of=f["out_of"],
                   confidence_reason=f["confidence_reason"], fact_id=f["id"])


def empty_brief(role: str, location: str, run_notes: RunNotes, notes: list[str]) -> MarketBrief:
    """Used when ZERO relevant postings were found: be explicit instead of inventing anything."""
    return MarketBrief(
        role=role, location=location, generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        summary=f"No usable job postings were retrieved for {role} in {location}, so no market statistics can be reported.",
        insights=[], recommendations=Recommendations(suggested_job_title=role, salary_band=None,
                                                     salary_note="No data.", lead_skills=[], rationale="No data."),
        hiring_outlook=HiringOutlook(rating="Insufficient data",
                                     reason="No relevant postings were retrieved.", confidence="Low"),
        data_quality_notes=notes, metrics={}, run_notes=run_notes)


# ───────────────────────── run notes ──────────────────────────────────────
def build_run_notes(state: dict, extra_warnings: list[str]) -> RunNotes:
    return RunNotes(
        resolved_request=state.get("resolved", {}),
        questions_and_answers=[QA(**qa) for qa in state.get("qa_history", [])],
        searches=[SearchLogEntry(**s) for s in state.get("search_log", [])],
        retries_used=state.get("retry_count", 0),
        postings_fetched_unique=len(state.get("raw_postings", [])),
        postings_relevant_analysed=len(state.get("postings", [])),
        postings_with_skills_extracted=state.get("skill_stats", {}).get("postings_with_extraction", 0),
        assumptions=list(state.get("assumptions", [])),
        warnings=list(state.get("warnings", [])) + extra_warnings,
    )


# ───────────────────────── rendering ──────────────────────────────────────
def render_run_notes_md(b: MarketBrief) -> str:
    rn = b.run_notes
    L = [f"# Run notes - {b.role}, {b.location}", ""]
    L.append("## Questions asked and answers given")
    if rn.questions_and_answers:
        for qa in rn.questions_and_answers:
            L.append(f"- **Q:** {qa.question}  \n  **A:** {qa.answer}")
    else:
        L.append("- None: the request was clear, so the agent did not pause.")
    L += ["", "## Resolved request", f"`{rn.resolved_request}`", "", "## Searches performed"]
    if rn.searches:
        for s in rn.searches:
            err = f" - ERROR: {s.error}" if s.error else ""
            L.append(f"- what=`{s.query}` where=`{s.where or '(country-wide)'}` country=`{s.country}` "
                     f"days<={s.max_days_old}: returned {s.returned} (API total {s.total_matches}){err}")
    else:
        L.append("- none")
    L += ["", "## Volumes",
          f"- Unique postings fetched: {rn.postings_fetched_unique}",
          f"- Relevant postings analysed: {rn.postings_relevant_analysed}",
          f"- Postings with skills extracted: {rn.postings_with_skills_extracted}",
          f"- Broaden-and-retry rounds used: {rn.retries_used} (max {config.MAX_RETRIES})",
          "", "## Assumptions"]
    L += [f"- {a}" for a in rn.assumptions] or ["- none"]
    L += ["", "## Warnings"]
    L += [f"- {w}" for w in rn.warnings] or ["- none"]
    return "\n".join(L) + "\n"


def render_markdown(b: MarketBrief) -> str:
    r, o = b.recommendations, b.hiring_outlook
    L = [f"# Talent Market Brief: {b.role} - {b.location}", f"_Generated {b.generated_at} from live Adzuna postings._", "",
         "## Summary", b.summary, "", f"## Hiring outlook: **{o.rating}** (confidence: {o.confidence})", o.reason, ""]
    if b.data_quality_notes:
        L += ["## Data quality notes"] + [f"- {n}" for n in b.data_quality_notes] + [""]
    L.append("## Insights")
    for i in b.insights:
        L.append(f"- **[{i.confidence}]** {i.statement}  \n  _Evidence: {i.supporting_postings} of {i.out_of} postings. "
                 f"{i.confidence_reason}._")
    L += ["", "## Recommendations", f"- **Suggested job title:** {r.suggested_job_title}"]
    if r.salary_band:
        sb = r.salary_band
        L.append(f"- **Salary band ({sb.currency}, annual):** {sb.low_p25:,.0f} - {sb.high_p75:,.0f} (median {sb.median:,.0f}). {r.salary_note}")
    else:
        L.append(f"- **Salary band:** not recommended. {r.salary_note}")
    L.append("- **Lead the job description with:** " + (", ".join(r.lead_skills) or "n/a"))
    L += [f"- **Rationale:** {r.rationale}", "", "## Run notes (summary)"]
    rn = b.run_notes
    L.append(f"- Postings: {rn.postings_fetched_unique} unique fetched, {rn.postings_relevant_analysed} relevant analysed; "
             f"{rn.retries_used} broaden-and-retry round(s).")
    if rn.questions_and_answers:
        L.append("- Clarifications:")
        L += [f"  - Q: {q.question} -> A: {q.answer}" for q in rn.questions_and_answers]
    else:
        L.append("- Clarifications: none needed.")
    L += [f"- Assumption: {a}" for a in rn.assumptions]
    L += [f"- Warning: {w}" for w in rn.warnings]
    L += ["", "_Full run notes are in `run_notes.md`. Confidence tags: High >= "
          f"{config.CONF_HIGH}, Medium >= {config.CONF_MEDIUM}, Low below, counted in postings behind each claim._"]
    return "\n".join(L) + "\n"


def save_outputs(brief_dict: dict, out_dir: str) -> dict:
    """Write brief.json, brief.md and run_notes.md. Returns the paths."""
    brief = MarketBrief(**brief_dict)
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    paths = {"json": d / "brief.json", "markdown": d / "brief.md", "run_notes": d / "run_notes.md"}
    paths["json"].write_text(json.dumps(brief.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
    paths["markdown"].write_text(render_markdown(brief), encoding="utf-8")
    paths["run_notes"].write_text(render_run_notes_md(brief), encoding="utf-8")
    return {k: str(v) for k, v in paths.items()}
