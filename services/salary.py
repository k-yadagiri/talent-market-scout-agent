"""Salary analysis - pure Python, no LLM. Every number comes from posting fields.

Rules (the "messy data" handling the assessment asks about):
  * Only salaries the EMPLOYER stated count as "disclosed". Adzuna flags its own estimates with
    salary_is_predicted=1; those are ignored (reported separately) so we never present an estimate as evidence.
  * One currency (the country's) and one period (annual).
  * Unit detection: text like "per hour" / "per month" is converted to annual. If there is no hint
    and the number is implausibly small for an annual salary, the posting is EXCLUDED, not guessed.
  * Extreme outliers (>5x or <1/5 of the median, only when >= 8 data points) are excluded and counted.
"""
import re
from typing import Optional

import config

_HOURLY = re.compile(r"per hour|/\s?hr\b|/\s?hour|hourly|an hour", re.I)
_MONTHLY = re.compile(r"per month|/\s?month|monthly|a month", re.I)
_DAILY = re.compile(r"per day|/\s?day|daily rate|a day", re.I)
_WEEKLY = re.compile(r"per week|/\s?week|weekly|a week", re.I)
_MULT = [(_HOURLY, 2080, "hourly"), (_MONTHLY, 12, "monthly"), (_DAILY, 230, "daily"), (_WEEKLY, 52, "weekly")]


def percentile(sorted_vals: list[float], p: float) -> float:
    """Linear-interpolated percentile (p in 0..100) of an already-sorted list."""
    if not sorted_vals:
        raise ValueError("empty data")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def to_annual(value: float, text: str, currency: str) -> tuple[Optional[float], str]:
    """Return (annual_value or None, reason). Reason is 'ok' / 'converted_<unit>' / 'implausible'."""
    for pattern, mult, name in _MULT:
        if pattern.search(text or ""):
            return value * mult, f"converted_{name}"
    floor = config.MIN_PLAUSIBLE_ANNUAL.get(currency, 5_000)
    if value < floor:
        return None, "implausible"
    return value, "ok"


def analyse_salaries(postings: list[dict], currency: str) -> dict:
    n_total = len(postings)
    n_disclosed = n_predicted = n_unusable = n_outliers = 0
    mids: list[float] = []
    lows: list[float] = []
    highs: list[float] = []

    for p in postings:
        smin, smax = p.get("salary_min"), p.get("salary_max")
        if smin is None and smax is None:
            continue                                   # no salary at all
        if p.get("salary_is_predicted"):
            n_predicted += 1                           # Adzuna's own estimate -> not evidence
            continue
        n_disclosed += 1
        text = f"{p.get('title', '')} {p.get('description', '')}"
        pair = []
        for v in (smin, smax):
            if v is None or v <= 0:
                continue
            annual, _ = to_annual(v, text, currency)
            if annual is None:
                pair = []
                break
            pair.append(annual)
        if not pair:
            n_unusable += 1
            continue
        lo, hi = min(pair), max(pair)
        mids.append((lo + hi) / 2)
        lows.append(lo)
        highs.append(hi)

    if len(mids) >= 8:                                 # outlier guard only with enough data
        med = percentile(sorted(mids), 50)
        keep = [i for i, m in enumerate(mids) if med / 5 <= m <= med * 5]
        n_outliers = len(mids) - len(keep)
        mids, lows, highs = [mids[i] for i in keep], [lows[i] for i in keep], [highs[i] for i in keep]

    result = {
        "currency": currency, "period": "annual",
        "postings_total": n_total,
        "disclosed_by_employer": n_disclosed,
        "disclosure_rate_pct": round(100 * n_disclosed / n_total, 1) if n_total else 0.0,
        "estimated_by_adzuna_ignored": n_predicted,
        "unusable_unit_or_value": n_unusable,
        "outliers_excluded": n_outliers,
        "postings_used": len(mids),
        "median": None, "p25": None, "p75": None, "min": None, "max": None,
    }
    if mids:
        s = sorted(mids)
        result.update(median=round(percentile(s, 50)), p25=round(percentile(s, 25)),
                      p75=round(percentile(s, 75)), min=round(min(lows)), max=round(max(highs)))
    return result
