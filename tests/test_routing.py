"""Routing = the two required decisions (+ plan approval + batch fan-out). Pure functions, so simple tests."""
import config
from agent.routing import dispatch_batches, enough_postings, make_batches, route_after_fetch, route_after_intake, route_after_plan


def test_clear_request_skips_pause():
    assert route_after_intake({"request_is_clear": True}) == "plan_search"


def test_unclear_request_goes_to_clarify():
    assert route_after_intake({"request_is_clear": False}) == "clarify"


def test_abort_goes_straight_to_brief():
    assert route_after_intake({"request_is_clear": False, "abort": True}) == "write_brief"


def test_plan_approval_is_optional():
    assert route_after_plan({"require_plan_approval": True}) == "review_plan"
    assert route_after_plan({}) == "fetch_postings"


def _state(n, retries, minimum=30):
    return {"postings": [{}] * n, "retry_count": retries, "plan": {"min_postings": minimum}}


def test_enough_postings_continues():
    assert route_after_fetch(_state(30, 0)) == "compute_stats"


def test_too_few_postings_broadens():
    assert route_after_fetch(_state(5, 0)) == "broaden_search"
    assert route_after_fetch(_state(5, 1)) == "broaden_search"


def test_retries_capped_at_two_then_continue():
    assert config.MAX_RETRIES == 2
    assert route_after_fetch(_state(5, 2)) == "compute_stats"
    assert not enough_postings(_state(5, 2))


def test_zero_postings_after_retries_still_continues():
    assert route_after_fetch(_state(0, 2)) == "compute_stats"


def test_dispatch_no_postings_skips_analysis():
    assert dispatch_batches({"postings": []}) == "write_brief"


def test_dispatch_batches_over_200_postings():
    postings = [{"pid": f"P{i}", "title": "t", "company": "c", "description": "d"} for i in range(450)]
    sends = dispatch_batches({"postings": postings, "resolved": {"role": "x"}})
    assert len(sends) == -(-450 // config.BATCH_SIZE)           # ceil(450 / BATCH_SIZE)
    assert sum(len(s.arg["items"]) for s in sends) == 450       # nothing lost, nothing duplicated
    assert all(s.node == "extract_skills_batch" for s in sends)


def test_make_batches():
    assert [len(b) for b in make_batches(list(range(95)), 40)] == [40, 40, 15]
