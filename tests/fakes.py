"""TEST DOUBLES ONLY. Everything here is SYNTHETIC and exists to exercise the graph offline.
None of it is ever used outside tests/ and none of it appears in samples/."""
import json
import re
from datetime import datetime, timedelta, timezone

from langchain_core.messages import AIMessage, ToolMessage

from agent.schemas import BatchSkills, BriefDraft, InsightDraft, IntakeResult, PostingSkills, SearchPlan


# ───────────────────────── fake LLM ───────────────────────────────────────
class _Structured:
    def __init__(self, llm, schema):
        self.llm, self.schema = llm, schema

    def invoke(self, msgs):
        self.llm.calls.append(self.schema.__name__)
        return self.llm.handlers[self.schema](msgs)


class _ToolBound:
    def __init__(self, llm):
        self.llm = llm

    def invoke(self, msgs):
        self.llm.calls.append("tool_loop")
        if self.llm.skip_tools or any(isinstance(m, ToolMessage) for m in msgs):
            return AIMessage(content="DONE")
        human = msgs[1].content
        plan = json.loads(re.search(r"PLAN: (\{.*?\})\nActive", human, re.S).group(1))
        titles = re.search(r"Active titles to search: (\[.*?\])", human).group(1)
        titles = json.loads(titles.replace("'", '"'))
        calls = [{"name": "search_jobs", "id": f"call{i}", "type": "tool_call",
                  "args": {"what": t, "where": plan["location"], "country": "xx",   # wrong on purpose: guardrail must fix it
                           "max_days_old": plan["max_days_old"], "max_pages": 2,
                           "distance_km": plan["distance_km"]}} for i, t in enumerate(titles[:3])]
        return AIMessage(content="", tool_calls=calls)


class FakeLLM:
    def __init__(self, handlers=None, skip_tools=False):
        self.calls: list[str] = []
        self.skip_tools = skip_tools
        self.handlers = {IntakeResult: default_intake, SearchPlan: default_plan,
                         BatchSkills: default_skills, BriefDraft: default_brief}
        self.handlers.update(handlers or {})

    def with_structured_output(self, schema):
        return _Structured(self, schema)

    def bind_tools(self, tools):
        return _ToolBound(self)


# ───────────────────────── default scripted behaviours ────────────────────
def default_intake(msgs):
    text = msgs[-1].content
    role = re.search(r"Role: (.*)", text).group(1).strip()
    loc = re.search(r"Location: (.*)", text).group(1).strip()
    if "Clarifications so far" in text:   # answers present -> clear; take the last answers as role/location
        answers = re.findall(r"A: (.*)", text)
        role, loc = (answers + ["", ""])[:2] if role.lower() == "engineer" else (role, loc)
        return IntakeResult(role=role, location=loc, is_clear=True)
    if role.lower() == "engineer" or loc.lower() == "texas":
        return IntakeResult(role=role, location=loc, is_clear=False,
                            questions=["Which kind of engineer?", "Whole of Texas or one city?"])
    return IntakeResult(role=role, location=loc, is_clear=True)


def default_plan(msgs):
    text = msgs[-1].content
    role = re.search(r"Role: (.*)", text).group(1).strip()
    loc = re.search(r"Location: (.*)", text).group(1).strip()
    country = "in" if "bangalore" in loc.lower() else "us"
    return SearchPlan(title_variants=[role], related_titles=[f"{role} II", "Business Analyst"],
                      location=loc, broader_location="Karnataka" if country == "in" else "",
                      country_code=country, target_postings=100)


def default_skills(msgs):
    pids = re.findall(r"\[(P\d+)\]", msgs[-1].content)
    out = []
    for p in pids:
        i = int(p[1:])
        out.append(PostingSkills(pid=p, skills=["SQL", "PostgreSQL", "Excel"] if i % 2 == 0 else ["sql", "Postgres", "PowerBI", "Power BI"]))
    return BatchSkills(postings=out)


def default_brief(msgs):
    text = msgs[-1].content
    facts = dict(re.findall(r"\[(F_[A-Z_0-9]+)\] \([^)]*\) (.*)", text))
    ins = [InsightDraft(fact_id=k, statement=v) for k, v in facts.items() if k in
           ("F_DEMAND", "F_EMPLOYERS", "F_DISCLOSURE", "F_SALARY", "F_SKILLS")]
    return BriefDraft(summary=facts["F_DEMAND"], insights=ins, suggested_job_title="Data Analyst",
                      lead_skills=["sql", "postgres", "Excel", "Totally Invented Skill"],
                      recommendation_rationale="Based on the most common titles and skills.",
                      outlook="Competitive", outlook_reason="Many employers are posting recently.")


# ───────────────────────── fake Adzuna ────────────────────────────────────
NOW = datetime.now(timezone.utc)


def make_results(n: int, title="Data Analyst", salary_every=3, predicted_every=0, start=0):
    """n synthetic Adzuna-shaped results."""
    out = []
    for i in range(start, start + n):
        has_sal = salary_every and i % salary_every == 0
        predicted = predicted_every and i % predicted_every == 0
        out.append({
            "id": f"id{i}", "title": f"<strong>{title}</strong> - Team {i}",
            "company": {"display_name": f"Company {i % 12}"},
            "location": {"display_name": "Bangalore, Karnataka"},
            "created": (NOW - timedelta(days=i % 25)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "description": f"We need SQL and Excel skills. Posting {i}.",
            "salary_min": 600000 + 10000 * (i % 20) if has_sal else None,
            "salary_max": 900000 + 10000 * (i % 20) if has_sal else None,
            "salary_is_predicted": "1" if predicted else "0",
            "redirect_url": f"https://example.invalid/{i}",
        })
    return out


class FakeAdzuna:
    """Replaces requests.get. `pool(params)` returns the full list of results for a query."""
    def __init__(self, pool, status=200, fail_first=0):
        self.pool, self.status, self.fail_first = pool, status, fail_first
        self.requests: list[dict] = []

    def __call__(self, url, params=None, timeout=None):
        self.requests.append({"url": url, **params})
        if self.fail_first > 0:
            self.fail_first -= 1
            return _Resp(429, {}, {"Retry-After": "0"})
        if self.status != 200:
            return _Resp(self.status, {})
        results = self.pool(params) if callable(self.pool) else self.pool
        page = int(url.rsplit("/", 1)[-1])
        size = params["results_per_page"]
        return _Resp(200, {"count": len(results), "results": results[(page - 1) * size: page * size]})


class _Resp:
    def __init__(self, code, data, headers=None):
        self.status_code, self._data, self.headers = code, data, headers or {}

    def json(self):
        return self._data
