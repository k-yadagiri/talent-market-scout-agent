"""Graph nodes. Each node = one step of the reference flow in the assessment.

A node is just a function: (state) -> dict of state updates. Dependencies (the LLM and the jobs
tool) are injected through the constructor, which makes the whole graph testable with a fake LLM.
"""
import json
from typing import Optional

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.types import interrupt
from pydantic import ValidationError

import config
from agent import prompts
from agent.llm import StructuredOutputError, invoke_structured
from agent.schemas import BatchSkills, BriefDraft, IntakeResult, SearchPlan
from agent.state import AgentState, BatchInput
from services import cleaning, report
from services.demand import analyse_demand
from services.salary import analyse_salaries
from services.skills import count_skills


def _normalise_answers(reply, n: int) -> list[str]:
    """The human's resume value may be a list of answers, a dict, or one string."""
    if isinstance(reply, dict):
        reply = reply.get("answers", list(reply.values()))
    if isinstance(reply, str):
        reply = [reply]
    answers = [str(a).strip() for a in (reply or [])][:n]
    answers += [""] * (n - len(answers))
    return [a or "(no answer given)" for a in answers]


class AgentNodes:
    def __init__(self, llm, jobs_tool):
        self.llm = llm
        self.jobs_tool = jobs_tool

    # ───────────────────────── STEP 1+2: intake & clarify ─────────────────
    def intake(self, state: AgentState) -> dict:
        """Interpret the request (first pass AND after each clarification) and decide: clear or not?"""
        rnd = state.get("clarification_round", 0)
        qa = state.get("qa_history", [])
        human = (
            f"Role: {state.get('role') or '(not given)'}\nLocation: {state.get('location') or '(not given)'}\n"
            f"Seniority: {state.get('seniority') or '-'}\nWork mode: {state.get('work_mode') or '-'}\n"
            f"Currency: {state.get('currency') or '-'}\nExtra details: {state.get('details') or '-'}\n"
            f"Clarification rounds already used: {rnd} of {config.MAX_CLARIFY_ROUNDS}\n"
        )
        if qa:
            human += "\nClarifications so far:\n" + "\n".join(f"Q: {x['question']}\nA: {x['answer']}" for x in qa)
        warnings = []
        try:
            res = invoke_structured(self.llm, IntakeResult,
                                    [SystemMessage(prompts.INTAKE_SYSTEM), HumanMessage(human)])
        except StructuredOutputError as exc:
            warnings.append(f"Intake model output was malformed; used the raw request. ({exc})")
            res = IntakeResult(role=state.get("role", ""), location=state.get("location", ""),
                               is_clear=bool(state.get("role") and state.get("location")))

        role, location = res.role.strip(), res.location.strip()
        questions = [q.strip() for q in res.questions if q.strip()][:3]
        is_clear = res.is_clear
        # Deterministic guard: never search without a role and a location.
        if not role or not location:
            is_clear = False
        if not is_clear and not questions:
            questions = ["Which specific job role do you want to research, and in which city or area?"]

        assumptions, abort = [], False
        if not is_clear and rnd >= config.MAX_CLARIFY_ROUNDS:
            # Vague even after the allowed rounds: stop asking, proceed with a best guess and SAY so.
            role = role or (state.get("role") or "").strip()
            location = location or (state.get("location") or "").strip()
            if role and location:
                is_clear = True
                assumptions.append(f"The request was still vague after {rnd} clarification round(s); "
                                   f"proceeded with best interpretation: role='{role}', location='{location}'.")
            else:
                abort = True
                warnings.append("Role and/or location could not be determined after clarification; no search was run.")
        resolved = res.model_dump()
        resolved.update(role=role, location=location, is_clear=is_clear)
        return {"resolved": resolved, "request_is_clear": is_clear, "pending_questions": [] if is_clear else questions,
                "abort": abort, "assumptions": assumptions, "warnings": warnings}

    def clarify(self, state: AgentState) -> dict:
        """THE HUMAN-IN-THE-LOOP PAUSE.
        `interrupt(payload)` stops the graph here and hands `payload` to the caller. When the caller
        resumes with `Command(resume=answers)` on the SAME thread_id, this node re-runs from its
        first line and `interrupt()` now RETURNS the answers. So everything before interrupt() must
        be side-effect free (it is)."""
        questions = state["pending_questions"]
        rnd = state.get("clarification_round", 0)
        reply = interrupt({"type": "clarification", "round": rnd + 1, "questions": questions})
        answers = _normalise_answers(reply, len(questions))
        return {"qa_history": [{"question": q, "answer": a} for q, a in zip(questions, answers)],
                "clarification_round": rnd + 1, "pending_questions": []}

    # ───────────────────────── STEP 3: plan ───────────────────────────────
    def plan_search(self, state: AgentState) -> dict:
        r = state["resolved"]
        human = (f"Role: {r['role']}\nLocation: {r['location']}\nSeniority: {r.get('seniority') or '-'}\n"
                 f"Work mode: {r.get('work_mode') or '-'}")
        warnings, assumptions = [], []
        try:
            plan = invoke_structured(self.llm, SearchPlan, [SystemMessage(prompts.PLAN_SYSTEM), HumanMessage(human)])
        except StructuredOutputError as exc:
            warnings.append(f"Planner output was malformed; used a minimal plan. ({exc})")
            plan = SearchPlan(title_variants=[r["role"]], location=r["location"], country_code=config.DEFAULT_COUNTRY)

        plan.country_code = plan.country_code.lower().strip()
        if plan.country_code not in config.COUNTRY_CURRENCY:
            assumptions.append(f"Country code '{plan.country_code}' is not supported by Adzuna; used '{config.DEFAULT_COUNTRY}'.")
            plan.country_code = config.DEFAULT_COUNTRY
        plan.min_postings = config.MIN_POSTINGS            # thresholds are config, not LLM opinion
        plan.target_postings = max(config.MIN_POSTINGS, min(plan.target_postings, 250))
        plan.broaden_level, plan.distance_km = 0, 0

        local = config.COUNTRY_CURRENCY[plan.country_code]
        asked = (r.get("currency") or "").upper()
        if asked and asked != local:
            assumptions.append(f"Currency {asked} was requested, but no FX data source is used; all pay is reported in {local} (the local currency of the postings).")
        else:
            assumptions.append(f"All pay figures are annual amounts in {local}.")
        if r.get("work_mode"):
            assumptions.append(f"Work-mode preference '{r['work_mode']}' is not applied: Adzuna has no reliable remote/on-site filter.")
        return {"plan": plan.model_dump(), "retry_count": 0, "raw_postings": [], "postings": [],
                "assumptions": assumptions, "warnings": warnings}

    def review_plan(self, state: AgentState) -> dict:
        """OPTIONAL SECOND PAUSE: the user approves or edits the plan before any API call is spent."""
        decision = interrupt({"type": "plan_approval", "plan": state["plan"]})
        if isinstance(decision, dict):
            edits = decision.get("plan", decision)
            allowed = {"title_variants", "related_titles", "location", "broader_location", "max_days_old", "target_postings"}
            merged = {**state["plan"], **{k: v for k, v in edits.items() if k in allowed and v not in (None, "", [])}}
            try:
                plan = SearchPlan(**merged)
            except ValidationError as exc:
                return {"warnings": [f"Plan edits were invalid and were ignored: {str(exc)[:200]}"]}
            return {"plan": plan.model_dump(), "assumptions": ["The user edited the search plan before fetching."]}
        return {}

    # ───────────────────────── STEP 3: fetch (tool calling) ───────────────
    def fetch_postings(self, state: AgentState) -> dict:
        """The LLM is bound to the `search_jobs` tool and decides which calls to make.
        Loop: model -> tool calls -> tool results -> model ... until it stops calling tools.
        Guardrails: hard cap on calls (API quota), and country is forced to the plan's value."""
        plan = SearchPlan(**state["plan"])
        r = state["resolved"]
        human = (f"PLAN: {json.dumps(plan.model_dump())}\nActive titles to search: {plan.active_titles}\n"
                 f"Role: {r['role']}. Postings collected so far: {len(state.get('raw_postings', []))}.")
        msgs = [SystemMessage(prompts.FETCH_SYSTEM), HumanMessage(human)]
        collected: list[dict] = []
        logs: list[dict] = []
        warnings: list[str] = []
        calls_made = 0

        def run_call(call: dict) -> ToolMessage:
            nonlocal calls_made
            if call["name"] != "search_jobs":
                return ToolMessage(content=json.dumps({"error": "unknown tool"}), tool_call_id=call["id"])
            if calls_made >= config.MAX_TOOL_CALLS_PER_FETCH:
                return ToolMessage(content=json.dumps({"error": "call budget exhausted; stop searching"}),
                                   tool_call_id=call["id"])
            calls_made += 1
            call = {**call, "args": {**call["args"], "country": plan.country_code}}   # guardrail
            try:
                msg = self.jobs_tool.invoke(call)
            except Exception as exc:                                  # bad arguments from the model etc.
                return ToolMessage(content=json.dumps({"error": f"tool call failed: {str(exc)[:200]}"}),
                                   tool_call_id=call["id"])
            art = msg.artifact or {}
            collected.extend(art.get("postings", []))
            if art.get("log"):
                logs.append(art["log"])
            return msg

        try:
            llm_t = self.llm.bind_tools([self.jobs_tool])
            for _ in range(config.MAX_TOOL_ROUNDS):
                ai = llm_t.invoke(msgs)
                msgs.append(ai)
                if not ai.tool_calls:
                    break
                for call in ai.tool_calls:
                    msgs.append(run_call(call))
        except Exception as exc:
            warnings.append(f"The model-driven tool loop failed ({type(exc).__name__}); using direct search calls.")

        if calls_made == 0:       # model did not call the tool (or loop failed): do the minimal search ourselves
            warnings.append("The model made no search calls; the agent ran the primary title search directly.")
            for title in plan.active_titles[:2]:
                run_call({"name": "search_jobs", "id": f"direct-{title}", "type": "tool_call",
                          "args": {"what": title, "where": plan.location, "country": plan.country_code,
                                   "max_days_old": plan.max_days_old, "max_pages": 2,
                                   "distance_km": plan.distance_km}})

        raw, n_dupes = cleaning.dedupe(state.get("raw_postings", []) + collected)
        relevant = cleaning.assign_pids(cleaning.filter_relevant(raw, plan.active_titles))
        for lg in logs:
            if lg.get("error"):
                warnings.append(f"Jobs API problem for '{lg['query']}': {lg['error']}")
        return {"raw_postings": raw, "postings": relevant, "search_log": logs, "warnings": warnings}

    def broaden_search(self, state: AgentState) -> dict:
        """Deterministic broadening (so it is predictable and explainable):
        retry 1 -> double the date window (max 90d), add related titles, add a 50 km radius.
        retry 2 -> widen the location to the wider region (or whole country), 90d window."""
        plan = SearchPlan(**state["plan"])
        level = state.get("retry_count", 0) + 1
        if level == 1:
            plan.broaden_level, plan.max_days_old = 1, min(plan.max_days_old * 2, 90)
            plan.distance_km = 50 if plan.location else 0
            note = (f"Retry 1: only {len(state.get('postings', []))} relevant postings (< {plan.min_postings}); widened the date window to "
                    f"{plan.max_days_old} days, added related titles {plan.related_titles} and a 50 km radius.")
        else:
            plan.broaden_level, plan.max_days_old, plan.distance_km = 2, 90, 0
            plan.location = plan.broader_location
            note = (f"Retry 2: still only {len(state.get('postings', []))} relevant postings; widened the location to "
                    f"'{plan.location or 'whole country'}'. Results may include postings outside the requested place.")
        return {"plan": plan.model_dump(), "retry_count": level, "warnings": [note]}

    # ───────────────────────── STEP 4: analyse ────────────────────────────
    def compute_stats(self, state: AgentState) -> dict:
        """Deterministic part of the analysis: demand + salary (no LLM, so numbers are exact)."""
        plan = state["plan"]
        postings = state.get("postings", [])
        currency = config.COUNTRY_CURRENCY[plan["country_code"]]
        total = next((s["total_matches"] for s in state.get("search_log", [])
                      if not s.get("error") and s.get("total_matches") is not None), None)
        warnings = []
        if len(postings) < plan["min_postings"]:
            warnings.append(f"Only {len(postings)} relevant postings were found (minimum wanted: {plan['min_postings']}) "
                            f"after {state.get('retry_count', 0)} broadening retries; continuing with what was retrieved.")
        if state.get("raw_postings") and not postings:
            warnings.append(f"{len(state['raw_postings'])} postings were fetched but none had a title matching "
                            f"{plan['title_variants']}, so none were analysed.")
        n_batches = -(-len(postings) // config.BATCH_SIZE) if postings else 0
        return {"demand_stats": analyse_demand(postings, total), "salary_stats": analyse_salaries(postings, currency),
                "skill_batches_total": n_batches, "warnings": warnings}

    def extract_skills_batch(self, batch: BatchInput) -> dict:
        """Runs once PER BATCH, in parallel (Send API). Splitting keeps each prompt inside the
        context window when there are 200+ postings. One failed batch never kills the run."""
        lines = [f"[{it['pid']}] {it['title']} @ {it['company']}\n{it['description']}" for it in batch["items"]]
        human = f"Role being researched: {batch['role']}\n\nPOSTINGS:\n\n" + "\n\n".join(lines)
        try:
            out = invoke_structured(self.llm, BatchSkills, [SystemMessage(prompts.SKILLS_SYSTEM), HumanMessage(human)])
        except Exception as exc:
            return {"skill_batches_failed": [batch["batch_index"]],
                    "warnings": [f"Skill extraction failed for batch {batch['batch_index']} "
                                 f"({len(batch['items'])} postings): {type(exc).__name__}"]}
        valid = {it["pid"] for it in batch["items"]}
        seen, extr = set(), []
        for p in out.postings:
            if p.pid in valid and p.pid not in seen:      # drop hallucinated / duplicate ids
                seen.add(p.pid)
                extr.append({"pid": p.pid, "skills": p.skills})
        return {"skill_extractions": extr}

    def aggregate_skills(self, state: AgentState) -> dict:
        """Merge spelling variants and count each skill once per posting (pure Python)."""
        stats = count_skills(state.get("skill_extractions", []))
        n = len(state.get("postings", []))
        warnings = []
        if n and stats["postings_with_extraction"] < 0.8 * n:
            warnings.append(f"Skills were extracted for only {stats['postings_with_extraction']} of {n} postings; skill counts are partial.")
        return {"skill_stats": stats, "warnings": warnings,
                "assumptions": ["Skill counts come from Adzuna's truncated posting descriptions (~500 characters), so they are lower bounds."]}

    # ───────────────────────── STEP 5: brief ──────────────────────────────
    def write_brief(self, state: AgentState) -> dict:
        r = state.get("resolved", {})
        role, location = r.get("role") or "(unspecified)", r.get("location") or "(unspecified)"
        postings = state.get("postings", [])
        plan = state.get("plan", {})

        if not postings:
            notes = ["No relevant postings were available, so no statistics were produced."]
            brief = report.empty_brief(role, location, report.build_run_notes(state, []), notes)
        else:
            demand, salary = state["demand_stats"], state["salary_stats"]
            skills = state.get("skill_stats") or {"postings_with_extraction": 0, "distinct_skills": 0, "top_skills": []}
            coverage = skills["postings_with_extraction"] / len(postings)
            caps = []
            if plan.get("broaden_level", 0) > 0:
                caps.append("the search had to be broadened beyond the original request")
            if len(postings) < plan.get("min_postings", config.MIN_POSTINGS):
                caps.append("fewer relevant postings than the minimum were found")
            if coverage < 0.8:
                caps.append("skills were extracted for under 80% of postings")
            facts = report.build_facts(demand, salary, skills, caps)

            quality = list(dict.fromkeys(
                [w for w in state.get("warnings", []) if w.startswith(("Retry", "Only", "Skills were", "Skill extraction"))]))
            if salary["disclosure_rate_pct"] < 30:
                quality.append(f"Only {salary['disclosure_rate_pct']}% of postings disclose pay; salary figures describe disclosing employers only.")

            warnings = []
            draft: Optional[BriefDraft] = None
            human = self._brief_prompt(role, location, facts, quality)
            try:
                draft = invoke_structured(self.llm, BriefDraft, [SystemMessage(prompts.BRIEF_SYSTEM), HumanMessage(human)])
            except Exception as exc:
                warnings.append(f"The model could not produce a valid brief draft ({type(exc).__name__}); "
                                f"a deterministic brief was generated and the outlook is unrated.")
            run_notes = report.build_run_notes(state, warnings)
            brief, extra = report.assemble_brief(role=role, location=location, draft=draft, facts=facts,
                                                 demand=demand, salary=salary, skills=skills, run_notes=run_notes,
                                                 cap_reasons=caps, quality_notes=quality)
            brief.run_notes.warnings.extend(extra)
        return {"brief": brief.model_dump(), "brief_markdown": report.render_markdown(brief)}

    @staticmethod
    def _brief_prompt(role: str, location: str, facts: list[dict], quality: list[str]) -> str:
        lines = [f"Role: {role}\nLocation: {location}\n", "FACTS (use these only):"]
        for f in facts:
            lines.append(f"[{f['id']}] ({f['category']}; {f['supporting']} of {f['out_of']} postings) {f['text']}")
        lines.append("\nCAVEATS: " + ("; ".join(quality) if quality else "none"))
        return "\n".join(lines)
