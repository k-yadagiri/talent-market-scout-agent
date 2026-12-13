"""Demand & volume analysis - pure Python."""
import re
import statistics
from collections import Counter
from datetime import datetime, timezone
from typing import Optional

from services.cleaning import parse_date

_SENIORITY = re.compile(r"\b(senior|sr|junior|jr|lead|principal|staff|associate|intern|trainee|i{1,3}|iv)\b\.?", re.I)


def analyse_demand(postings: list[dict], total_matches: Optional[int], now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    n = len(postings)
    ages = []
    for p in postings:
        dt = parse_date(p.get("created", ""))
        if dt:
            ages.append(max((now - dt).total_seconds() / 86400, 0))

    def within(days: int) -> int:
        return sum(1 for a in ages if a <= days)

    employers = Counter(p["company"] for p in postings if p.get("company"))
    titles = Counter(re.sub(r"\s+", " ", _SENIORITY.sub("", p.get("title", ""))).strip(" -,").lower()
                     for p in postings if p.get("title"))
    locations = Counter(p["location"] for p in postings if p.get("location"))
    named = sum(employers.values())
    top5 = sum(c for _, c in employers.most_common(5))
    return {
        "postings_analysed": n,
        "api_total_matches_primary_query": total_matches,
        "with_valid_date": len(ages),
        "posted_last_7d": within(7), "posted_last_14d": within(14), "posted_last_30d": within(30),
        "pct_last_14d": round(100 * within(14) / len(ages), 1) if ages else None,
        "median_age_days": round(statistics.median(ages), 1) if ages else None,
        "postings_with_employer": named,
        "distinct_employers": len(employers),
        "top_employers": employers.most_common(10),
        "top5_employer_share_pct": round(100 * top5 / named, 1) if named else None,
        "top_titles": titles.most_common(5),
        "top_locations": locations.most_common(5),
    }
