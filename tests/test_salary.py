
from services.salary import analyse_salaries, percentile, to_annual


def P(smin=None, smax=None, predicted=False, text=""):
    return {"title": "Data Analyst", "description": text, "salary_min": smin, "salary_max": smax,
            "salary_is_predicted": predicted}


def test_percentile_interpolates():
    v = [1, 2, 3, 4, 5]
    assert percentile(v, 50) == 3 and percentile(v, 25) == 2 and percentile(v, 75) == 4
    assert percentile([10], 90) == 10
    assert percentile([0, 10], 50) == 5


def test_basic_stats_and_disclosure_rate():
    postings = [P(50000, 70000), P(60000, 80000), P(70000, 90000), P(), P()]
    s = analyse_salaries(postings, "USD")
    assert s["postings_total"] == 5 and s["disclosed_by_employer"] == 3
    assert s["disclosure_rate_pct"] == 60.0
    assert s["median"] == 70000                      # midpoints 60k, 70k, 80k
    assert s["p25"] == 65000 and s["p75"] == 75000
    assert s["min"] == 50000 and s["max"] == 90000


def test_predicted_salaries_are_not_counted_as_disclosed():
    s = analyse_salaries([P(50000, 60000, predicted=True), P(80000, 90000)], "USD")
    assert s["disclosed_by_employer"] == 1 and s["estimated_by_adzuna_ignored"] == 1
    assert s["median"] == 85000


def test_no_salary_data_at_all():
    s = analyse_salaries([P(), P()], "USD")
    assert s["median"] is None and s["postings_used"] == 0 and s["disclosure_rate_pct"] == 0.0


def test_empty_postings():
    assert analyse_salaries([], "USD")["disclosure_rate_pct"] == 0.0


def test_hourly_converted_when_text_says_so():
    annual, why = to_annual(25, "Pay: $25 per hour", "USD")
    assert annual == 25 * 2080 and why == "converted_hourly"


def test_monthly_converted():
    assert to_annual(50000, "INR 50000 per month", "INR")[0] == 600000


def test_implausible_small_number_excluded_not_guessed():
    s = analyse_salaries([P(25, 30), P(60000, 70000)], "USD")
    assert s["unusable_unit_or_value"] == 1 and s["postings_used"] == 1


def test_single_sided_salary_uses_that_value():
    s = analyse_salaries([P(smin=90000)], "USD")
    assert s["median"] == 90000


def test_outlier_excluded_with_enough_data():
    postings = [P(60000 + i * 1000, 70000 + i * 1000) for i in range(9)] + [P(9_000_000, 9_500_000)]
    s = analyse_salaries(postings, "USD")
    assert s["outliers_excluded"] == 1 and s["max"] < 200000


def test_inr_floor_differs_from_usd():
    assert to_annual(300000, "", "INR")[0] == 300000
    assert to_annual(300000, "", "USD")[0] == 300000
    assert to_annual(50000, "", "INR")[0] is None
