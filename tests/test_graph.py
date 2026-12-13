"""End-to-end graph tests. The LLM is a scripted FAKE and Adzuna HTTP is mocked, so these verify
OUR orchestration (state, routing, interrupt/resume, retries, batching, fallbacks) - not model quality
and not live API behaviour."""
import json

from langgraph.checkpoint.memory import MemorySaver

import config
from agent.graph import build_graph
from agent.runner import resume_run, start_run
from agent.schemas import BatchSkills, BriefDraft, InsightDraft, IntakeResult, MarketBrief
from tests.fakes import FakeLLM, make_results


def run(llm, request, **kw):
    graph = build_graph(llm, MemorySaver())
    return graph, start_run(graph, request, kw.get("thread", "t1"))


CLEAR = {"role": "Data Analyst", "location": "Bangalore"}


def test_clear_request_runs_straight_through_without_pause(install_api):
    install_api(make_results(80))
    llm = FakeLLM()
    _, st = run(llm, CLEAR)
    assert st.done and st.interrupt is None
    brief = MarketBrief(**st.state["brief"])                    # schema-valid
    assert brief.run_notes.questions_and_answers == []
    assert brief.run_notes.postings_relevant_analysed == 80
    assert llm.calls.count("IntakeResult") == 1                 # no re-intake -> no pause happened
    assert brief.hiring_outlook.rating == "Competitive"
    assert "Talent Market Brief" in st.state["brief_markdown"]


def test_guardrail_forces_plan_country_on_tool_calls(install_api):
    fake = install_api(make_results(60))
    run(FakeLLM(), CLEAR)                                       # fake model asks for country 'xx'
    assert all("/in/search/" in r["url"] for r in fake.requests)


def test_ambiguous_request_pauses_then_resumes_on_same_thread(install_api):
    install_api(make_results(60, title="Software Engineer"))
    llm = FakeLLM()
    graph = build_graph(llm, MemorySaver())
    st = start_run(graph, {"role": "Engineer", "location": "Texas"}, "thread-A")
    assert not st.done and st.interrupt["type"] == "clarification"
    assert st.interrupt["questions"] == ["Which kind of engineer?", "Whole of Texas or one city?"]
    assert "brief" not in st.state                              # nothing downstream ran yet
    assert "raw_postings" not in st.state or not st.state["raw_postings"]

    st2 = resume_run(graph, ["Software Engineer", "Austin"], "thread-A")
    assert st2.done
    brief = MarketBrief(**st2.state["brief"])
    assert [(q.question, q.answer) for q in brief.run_notes.questions_and_answers] == [
        ("Which kind of engineer?", "Software Engineer"), ("Whole of Texas or one city?", "Austin")]
    assert brief.role == "Software Engineer" and brief.location == "Austin"
    assert llm.calls.count("IntakeResult") == 2                 # re-interpreted after the answers


def test_resume_with_other_thread_does_not_continue_the_paused_run(install_api):
    install_api(make_results(60))
    graph = build_graph(FakeLLM(), MemorySaver())
    start_run(graph, {"role": "Engineer", "location": "Texas"}, "A")
    other = graph.get_state({"configurable": {"thread_id": "B"}})
    assert not other.values                                     # thread B has no state: threads are isolated
    assert graph.get_state({"configurable": {"thread_id": "A"}}).next == ("clarify",)


def test_vague_answers_stop_after_max_rounds_and_proceed_with_assumption(install_api):
    install_api(make_results(60, title="Engineer"))

    def stubborn(msgs):
        return IntakeResult(role="Engineer", location="Texas", is_clear=False, questions=["Which engineer?"])
    llm = FakeLLM({IntakeResult: stubborn})
    graph = build_graph(llm, MemorySaver())
    st = start_run(graph, {"role": "Engineer", "location": "Texas"}, "v")
    rounds = 0
    while not st.done:
        rounds += 1
        st = resume_run(graph, "whatever", "v")
        assert rounds <= config.MAX_CLARIFY_ROUNDS + 1
    assert rounds == config.MAX_CLARIFY_ROUNDS
    brief = MarketBrief(**st.state["brief"])
    assert any("still vague" in a for a in brief.run_notes.assumptions)


def test_missing_role_and_location_never_searches(install_api):
    fake = install_api(make_results(60))

    def empty(msgs):
        return IntakeResult(role="", location="", is_clear=False, questions=[])
    graph = build_graph(FakeLLM({IntakeResult: empty}), MemorySaver())
    st = start_run(graph, {"role": "", "location": ""}, "e")
    n = 0
    while not st.done and n < 5:
        st, n = resume_run(graph, "", "e"), n + 1
    brief = MarketBrief(**st.state["brief"])
    assert fake.requests == [] and brief.hiring_outlook.rating == "Insufficient data"
    assert st.state["abort"] is True


def test_too_few_postings_retries_twice_then_continues_and_says_so(install_api):
    fake = install_api(lambda p: make_results(8))               # always only 8 postings
    llm = FakeLLM()
    _, st = run(llm, CLEAR)
    assert st.done and st.state["retry_count"] == 2
    brief = MarketBrief(**st.state["brief"])
    assert brief.run_notes.retries_used == 2
    assert any("Only 8 relevant postings" in n for n in brief.data_quality_notes)
    assert all(i.confidence != "High" for i in brief.insights)  # thin data can never be High
    assert any("Retry 1" in n for n in brief.data_quality_notes)
    # third fetch attempt never happens: 3 fetch rounds (initial + 2 retries) x 2 titles(+related)
    days = [r["max_days_old"] for r in fake.requests]
    assert 30 in days and 60 in days and 90 in days
    assert "Karnataka" in [r.get("where") for r in fake.requests]   # retry 2 widened the location


def test_retry_that_finds_enough_postings_stops_early(install_api):
    install_api(lambda p: make_results(10 if p["max_days_old"] == 30 else 80))
    _, st = run(FakeLLM(), CLEAR)
    assert st.state["retry_count"] == 1 and len(st.state["postings"]) >= 30


def test_over_200_postings_are_batched_and_merged(install_api):
    # 3 title variants x 100 distinct postings each = 300 relevant postings (> 200 -> batched)
    from agent.schemas import SearchPlan
    starts = {"data analyst": 0, "data analyst reporting": 100, "data analyst bi": 200}
    install_api(lambda p: make_results(100, start=starts[p["what"].lower()]))

    def plan3(msgs):
        return SearchPlan(title_variants=["Data Analyst", "Data Analyst Reporting", "Data Analyst BI"],
                          location="Bangalore", country_code="in", target_postings=200)
    llm = FakeLLM({SearchPlan: plan3})
    _, st = run(llm, CLEAR)
    assert len(st.state["postings"]) == 300
    n_batches = -(-300 // config.BATCH_SIZE)
    assert n_batches >= 2 and llm.calls.count("BatchSkills") == n_batches
    assert st.state["skill_stats"]["postings_with_extraction"] == 300
    top = {s["skill"]: s["postings"] for s in st.state["skill_stats"]["top_skills"]}
    assert top["SQL"] == 300 and top["PostgreSQL"] == 300       # variants merged, once per posting
    assert top["Power BI"] == 150


def test_duplicates_across_queries_removed(install_api):
    install_api(make_results(60))                               # same 60 returned for every title query
    _, st = run(FakeLLM(), CLEAR)
    assert len(st.state["raw_postings"]) == 60


def test_salary_stats_reflect_only_disclosed_pay(install_api):
    install_api(make_results(60, salary_every=3, predicted_every=0))
    _, st = run(FakeLLM(), CLEAR)
    b = MarketBrief(**st.state["brief"])
    sal = b.metrics["salary"]
    assert sal["disclosed_by_employer"] == 20 and sal["disclosure_rate_pct"] == 33.3
    assert b.recommendations.salary_band.currency == "INR" and b.recommendations.salary_band.postings_used == 20
    assert 600000 <= sal["median"] <= 1200000


def test_no_salary_data_gives_no_band_and_no_crash(install_api):
    install_api(make_results(60, salary_every=0))
    _, st = run(FakeLLM(), CLEAR)
    b = MarketBrief(**st.state["brief"])
    assert b.recommendations.salary_band is None and "too few" in b.recommendations.salary_note
    sal_ins = [i for i in b.insights if i.fact_id == "F_SALARY"][0]
    assert sal_ins.confidence == "Low" and sal_ins.supporting_postings == 0


def test_api_down_gives_explicit_insufficient_data_brief(install_api):
    install_api([], status=500)
    _, st = run(FakeLLM(), CLEAR)
    b = MarketBrief(**st.state["brief"])
    assert st.done and b.hiring_outlook.rating == "Insufficient data" and b.insights == []
    assert any("Jobs API problem" in w for w in b.run_notes.warnings)


def test_model_that_never_calls_tool_triggers_direct_fallback(install_api):
    fake = install_api(make_results(60))
    _, st = run(FakeLLM(skip_tools=True), CLEAR)
    assert fake.requests and st.done
    assert any("no search calls" in w for w in st.state["warnings"])


def test_invented_numbers_in_llm_text_are_rejected(install_api):
    install_api(make_results(60))

    def lying(msgs):
        return BriefDraft(summary="Demand is up 340% with 9999 postings.",
                          insights=[InsightDraft(fact_id="F_DEMAND", statement="There are 9999 openings."),
                                    InsightDraft(fact_id="F_EMPLOYERS", statement="Top employers dominate."),
                                    InsightDraft(fact_id="F_SKILLS", statement="SQL leads."),
                                    InsightDraft(fact_id="NOT_A_FACT", statement="ghost")],
                          suggested_job_title="Data Analyst", lead_skills=["SQL"], recommendation_rationale="ok",
                          outlook="Hard to fill", outlook_reason="Only 7 candidates exist per 1000 jobs.")
    _, st = run(FakeLLM({BriefDraft: lying}), CLEAR)
    b = MarketBrief(**st.state["brief"])
    assert "9999" not in b.summary and "340" not in b.summary
    demand = [i for i in b.insights if i.fact_id == "F_DEMAND"][0]
    assert "9999" not in demand.statement and "60 relevant postings" in demand.statement
    assert all(i.fact_id != "NOT_A_FACT" for i in b.insights)
    assert "1000" not in b.hiring_outlook.reason
    assert b.hiring_outlook.rating == "Hard to fill"            # the judgement itself is kept
    assert b.run_notes.warnings                                 # and the correction is disclosed


def test_confidence_and_counts_come_from_python_not_the_llm(install_api):
    install_api(make_results(60))
    _, st = run(FakeLLM(), CLEAR)
    b = MarketBrief(**st.state["brief"])
    for i in b.insights:
        want = "High" if i.supporting_postings >= 30 else "Medium" if i.supporting_postings >= 10 else "Low"
        if i.fact_id == "F_DISCLOSURE":
            want = "High" if i.out_of >= 30 else "Medium" if i.out_of >= 10 else "Low"
        assert i.confidence == want, (i.fact_id, i.confidence, i.supporting_postings)
    assert set(b.recommendations.lead_skills) <= {s["skill"] for s in b.metrics["skills"]["top_skills"]}
    assert "Totally Invented Skill" not in b.recommendations.lead_skills


def test_brief_llm_failure_falls_back_to_deterministic_brief(install_api):
    install_api(make_results(60))

    def boom(msgs):
        raise ValueError("malformed")
    _, st = run(FakeLLM({BriefDraft: boom}), CLEAR)
    b = MarketBrief(**st.state["brief"])
    assert b.insights and b.hiring_outlook.confidence == "Low" and "unrated" in b.hiring_outlook.reason
    assert any("deterministic brief" in w for w in b.run_notes.warnings)


def test_one_failed_skill_batch_does_not_kill_the_run(install_api):
    install_api(make_results(100))
    calls = {"n": 0}

    def flaky(msgs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("rate limited")
        from tests.fakes import default_skills
        return default_skills(msgs)
    _, st = run(FakeLLM({BatchSkills: flaky}), CLEAR)
    b = MarketBrief(**st.state["brief"])
    assert st.done and len(st.state["skill_batches_failed"]) == 1
    assert b.run_notes.postings_with_skills_extracted < 100
    assert any("Skill extraction failed" in w for w in b.run_notes.warnings)


def test_second_pause_plan_approval_with_edit(install_api):
    fake = install_api(make_results(60, title="Business Data Analyst"))
    graph = build_graph(FakeLLM(), MemorySaver())
    st = start_run(graph, {**CLEAR, "require_plan_approval": True}, "p")
    assert not st.done and st.interrupt["type"] == "plan_approval" and fake.requests == []   # no API spend before approval
    st = resume_run(graph, {"plan": {"title_variants": ["Business Data Analyst"], "max_days_old": 14}}, "p")
    assert st.done and st.state["plan"]["max_days_old"] == 14
    assert fake.requests[0]["what"] == "Business Data Analyst"
    assert any("edited the search plan" in a for a in st.state["assumptions"])


def test_json_roundtrip_and_markdown_contain_required_sections(install_api):
    install_api(make_results(60))
    _, st = run(FakeLLM(), CLEAR)
    MarketBrief(**json.loads(json.dumps(st.state["brief"])))
    md = st.state["brief_markdown"]
    for section in ["## Summary", "## Hiring outlook", "## Insights", "## Recommendations", "## Run notes"]:
        assert section in md
    assert "[High]" in md and "Evidence:" in md
