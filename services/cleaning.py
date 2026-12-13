"""Data cleaning: HTML stripping, de-duplication, relevance filtering, dates."""
import html
import re
from datetime import datetime, timezone
from typing import Optional

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_STOP = {"and", "of", "the", "for", "a", "an", "in", "at", "to", "with", "-", "/", "&"}


def strip_html(text: str) -> str:
    """Adzuna wraps search matches in <strong> tags and uses HTML entities."""
    return _WS.sub(" ", html.unescape(_TAG.sub("", text or ""))).strip()


def _tokens(text: str) -> set[str]:
    out = set()
    for tok in re.findall(r"[a-z0-9+#.]+", text.lower()):
        tok = tok.strip(".")
        if tok and tok not in _STOP:
            out.add(tok[:-1] if len(tok) > 3 and tok.endswith("s") else tok)  # crude plural strip
    return out


def dedupe(postings: list[dict]) -> tuple[list[dict], int]:
    """Remove duplicates. Two keys: (1) the API id, (2) normalised title+company+location
    (the same job is often re-posted under a new id). Returns (unique, n_removed)."""
    seen_ids, seen_keys, unique = set(), set(), []
    for p in postings:
        pid = p.get("id")
        key = (p.get("title", "").lower().strip(), p.get("company", "").lower().strip(),
               p.get("location", "").lower().strip())
        if (pid and pid in seen_ids) or key in seen_keys:
            continue
        if pid:
            seen_ids.add(pid)
        seen_keys.add(key)
        unique.append(p)
    return unique, len(postings) - len(unique)


def filter_relevant(postings: list[dict], titles: list[str]) -> list[dict]:
    """Keep postings whose TITLE contains every significant word of at least one wanted title.
    "Data Analyst" matches "Senior Data Analyst - Reporting" but not "Data Engineer".
    Adzuna's keyword search is fuzzy (it also searches descriptions), so this step matters."""
    wanted = [t for t in (_tokens(t) for t in titles) if t]
    if not wanted:
        return list(postings)
    return [p for p in postings if any(w <= _tokens(p.get("title", "")) for w in wanted)]


def assign_pids(postings: list[dict]) -> list[dict]:
    """Stable short ids ("P0", "P1"...) used to refer to postings in prompts and evidence."""
    for i, p in enumerate(postings):
        p["pid"] = f"P{i}"
    return postings


def parse_date(value: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None
