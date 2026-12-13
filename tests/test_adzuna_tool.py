"""Jobs API tool tests - HTTP is mocked (the sandbox cannot reach Adzuna), so these test OUR handling
of responses/errors, not Adzuna itself."""
import json


from tests.fakes import make_results
from tools.adzuna import fetch_postings, normalise_result, search_jobs


def call(**kw):
    args = {"what": "data analyst", "where": "Bangalore", "country": "in", "max_days_old": 30, "max_pages": 2}
    args.update(kw)
    msg = search_jobs.invoke({"name": "search_jobs", "id": "1", "type": "tool_call", "args": args})
    return json.loads(msg.content), msg.artifact


def test_tool_returns_summary_and_full_artifact(install_api):
    fake = install_api(make_results(120))
    summary, artifact = call(max_pages=3)
    assert summary["returned"] == 120 and summary["total_matches_in_api"] == 120 and summary["error"] is None
    assert len(artifact["postings"]) == 120                       # full data goes in the artifact
    assert len(summary["sample_titles"]) == 5                     # model only sees a small sample
    assert len(fake.requests) == 3                                # 50 + 50 + 20 -> stops at a short page
    assert fake.requests[0]["what"] == "data analyst" and fake.requests[0]["where"] == "Bangalore"
    assert "/in/search/1" in fake.requests[0]["url"]


def test_normalisation_strips_html_and_flags_predicted():
    p = normalise_result({"id": 7, "title": "<strong>Data</strong> Analyst", "company": {"display_name": "Acme"},
                          "salary_min": "100", "salary_max": None, "salary_is_predicted": "1"})
    assert p["title"] == "Data Analyst" and p["salary_is_predicted"] is True and p["salary_min"] == 100.0
    assert p["salary_max"] is None and p["id"] == "7"


def test_missing_salary_fields_do_not_crash():
    assert normalise_result({"id": 1, "title": "x"})["salary_min"] is None


def test_retries_rate_limit_then_succeeds(install_api):
    fake = install_api(make_results(10), fail_first=2)
    summary, _ = call()
    assert summary["returned"] == 10 and summary["error"] is None and len(fake.requests) == 3


def test_gives_up_after_max_attempts_without_raising(install_api):
    install_api(make_results(10), fail_first=99)
    summary, artifact = call()
    assert summary["returned"] == 0 and "failed after" in summary["error"] and artifact["postings"] == []


def test_bad_credentials_reported(install_api):
    install_api([], status=401)
    summary, _ = call()
    assert "rejected the credentials" in summary["error"]


def test_missing_credentials(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    summary, _ = call()
    assert "Missing ADZUNA_APP_ID" in summary["error"]


def test_unsupported_country(install_api):
    install_api([])
    summary, _ = call(country="zz")
    assert "Unsupported" in summary["error"]


def test_arguments_are_clamped(install_api):
    fake = install_api(make_results(5))
    call(max_pages=99, max_days_old=9999)
    assert fake.requests[0]["max_days_old"] == 365 and len(fake.requests) == 1


def test_partial_results_kept_if_later_page_fails(install_api, monkeypatch):
    import tools.adzuna as a
    results = make_results(50)
    state = {"n": 0}

    def flaky(url, params=None, timeout=None):
        from tests.fakes import _Resp
        state["n"] += 1
        return _Resp(200, {"count": 200, "results": results}) if state["n"] == 1 else _Resp(500, {})
    monkeypatch.setattr(a.requests, "get", flaky)
    postings, total = fetch_postings("x", "y", "us", 30, 3)
    assert len(postings) == 50 and total == 200
