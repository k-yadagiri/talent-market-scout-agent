from services.cleaning import dedupe, filter_relevant, strip_html
from services.demand import analyse_demand
from services.skills import canonical_skill, count_skills


def test_spelling_variants_merge():
    assert canonical_skill("Postgres") == canonical_skill("PostgreSQL") == "PostgreSQL"
    assert canonical_skill("powerbi") == canonical_skill("Power BI") == "Power BI"
    assert canonical_skill("MS Excel") == "Excel"
    assert canonical_skill("k8s") == "Kubernetes" and canonical_skill("node.js") == "Node.js"


def test_skill_counted_once_per_posting():
    ex = [{"pid": "P0", "skills": ["SQL", "sql", "Structured Query Language", "Postgres", "PostgreSQL"]},
          {"pid": "P1", "skills": ["Postgres"]},
          {"pid": "P2", "skills": []}]
    out = count_skills(ex)
    by = {s["skill"]: s["postings"] for s in out["top_skills"]}
    assert by["SQL"] == 1                       # three spellings in ONE posting -> 1
    assert by["PostgreSQL"] == 2                # Postgres + PostgreSQL merged, 2 postings
    assert out["postings_with_extraction"] == 3
    assert out["top_skills"][0]["pct"] == round(100 * 2 / 3, 1)


def test_fuzzy_merge_of_typos_but_not_different_skills():
    ex = [{"pid": "a", "skills": ["Data Governance"]}, {"pid": "b", "skills": ["Data Governence"]},
          {"pid": "c", "skills": ["Java"]}, {"pid": "d", "skills": ["JavaScript"]}]
    by = {s["skill"]: s["postings"] for s in count_skills(ex)["top_skills"]}
    assert by["Data Governance"] == 2 and by["Java"] == 1 and by["JavaScript"] == 1


def test_strip_html_and_entities():
    assert strip_html("<strong>Data</strong> Analyst &amp; BI") == "Data Analyst & BI"


def test_dedupe_by_id_and_by_content():
    a = {"id": "1", "title": "Data Analyst", "company": "Acme", "location": "Bangalore"}
    dup_id = {**a, "title": "other"}
    dup_content = {**a, "id": "2", "title": "data analyst "}
    other = {"id": "3", "title": "Data Analyst", "company": "Beta", "location": "Bangalore"}
    uniq, removed = dedupe([a, dup_id, dup_content, other])
    assert [p["id"] for p in uniq] == ["1", "3"] and removed == 2


def test_relevance_filter():
    ps = [{"title": t} for t in ["Senior Data Analyst - Reporting", "Data Engineer", "Analyst, Data", "Marketing Manager"]]
    kept = [p["title"] for p in filter_relevant(ps, ["Data Analyst"])]
    assert kept == ["Senior Data Analyst - Reporting", "Analyst, Data"]


def test_demand_stats():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)
    ps = [{"title": "Senior Data Analyst", "company": "A", "location": "X", "created": "2026-12-12T00:00:00Z"},
          {"title": "Data Analyst", "company": "A", "location": "X", "created": "2026-11-01T00:00:00Z"},
          {"title": "Data Analyst", "company": "", "location": "X", "created": "garbage"}]
    d = analyse_demand(ps, 120, now=now)
    assert d["postings_analysed"] == 3 and d["with_valid_date"] == 2
    assert d["posted_last_7d"] == 1 and d["top_employers"] == [("A", 2)]
    assert d["top_titles"][0] == ("data analyst", 3)     # seniority stripped
    assert d["api_total_matches_primary_query"] == 120
