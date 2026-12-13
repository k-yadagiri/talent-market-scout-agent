"""Jobs API integration (Adzuna) exposed as a LangChain @tool.

Design notes (good interview material):
  * The LLM is bound to `search_jobs` and DECIDES the arguments (title, place, days, pages).
  * The tool returns TWO things (`response_format="content_and_artifact"`):
        content  -> a SHORT JSON summary the model reads (keeps the context window small)
        artifact -> the FULL list of normalised postings, which our graph node collects directly
    So hundreds of postings never pass through the model's context.
  * Failure handling: timeouts / 429 / 5xx are retried with backoff; if it still fails we
    return an error summary (never raise into the graph) so the agent can continue.
  * Adzuna fields we rely on: id, title, company.display_name, location.display_name,
    created, description (truncated by Adzuna), salary_min/max, salary_is_predicted.
"""
import json
import time
from typing import Any, Optional

import requests
from langchain_core.tools import tool

import config
from services.cleaning import strip_html


class JobsApiError(Exception):
    """Raised for any unrecoverable jobs-API problem (auth, timeout, repeated 5xx...)."""


# ───────────────────────── low-level HTTP ─────────────────────────────────
def _get_with_retry(url: str, params: dict) -> dict:
    """GET with retry/backoff on timeouts, 429 and 5xx. Raises JobsApiError otherwise."""
    last = "unknown error"
    for attempt in range(1, config.ADZUNA_MAX_ATTEMPTS + 1):
        try:
            resp = requests.get(url, params=params, timeout=config.ADZUNA_TIMEOUT)
        except (requests.Timeout, requests.ConnectionError) as exc:
            last = f"network error: {type(exc).__name__}"
        else:
            if resp.status_code == 200:
                try:
                    return resp.json()
                except ValueError:
                    raise JobsApiError("Adzuna returned invalid JSON")
            if resp.status_code in (401, 403):
                raise JobsApiError("Adzuna rejected the credentials (HTTP %d). Check ADZUNA_APP_ID/ADZUNA_APP_KEY." % resp.status_code)
            if resp.status_code == 429 or resp.status_code >= 500:
                last = f"HTTP {resp.status_code} (rate limit / server error)"
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit() and attempt < config.ADZUNA_MAX_ATTEMPTS:
                    time.sleep(min(int(retry_after), 10))
                    continue
            else:
                raise JobsApiError(f"Adzuna returned HTTP {resp.status_code}")
        if attempt < config.ADZUNA_MAX_ATTEMPTS:
            time.sleep(2 ** (attempt - 1))  # 1s, 2s backoff
    raise JobsApiError(f"Adzuna failed after {config.ADZUNA_MAX_ATTEMPTS} attempts: {last}")


def normalise_result(raw: dict) -> dict:
    """Map one Adzuna result to OUR posting schema (so the rest of the code is API-agnostic)."""
    def num(v: Any) -> Optional[float]:
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None

    return {
        "id": str(raw.get("id", "")),
        "title": strip_html(raw.get("title", "")),
        "company": strip_html((raw.get("company") or {}).get("display_name", "")),
        "location": strip_html((raw.get("location") or {}).get("display_name", "")),
        "created": raw.get("created", ""),
        "description": strip_html(raw.get("description", "")),
        "salary_min": num(raw.get("salary_min")),
        "salary_max": num(raw.get("salary_max")),
        # Adzuna sets "1" when the salary is its OWN estimate, not stated by the employer.
        "salary_is_predicted": str(raw.get("salary_is_predicted", "0")) == "1",
        "contract_time": raw.get("contract_time"),
        "category": (raw.get("category") or {}).get("label"),
        "url": raw.get("redirect_url", ""),
    }


def fetch_postings(what: str, where: str, country: str, max_days_old: int,
                   max_pages: int, distance_km: int = 0) -> tuple[list[dict], Optional[int]]:
    """Fetch up to `max_pages` pages (50 results each). Returns (postings, total_matches)."""
    app_id, app_key = config.adzuna_credentials()
    if not app_id or not app_key:
        raise JobsApiError("Missing ADZUNA_APP_ID / ADZUNA_APP_KEY (see .env.example).")
    if country not in config.COUNTRY_CURRENCY:
        raise JobsApiError(f"Unsupported Adzuna country code '{country}'.")

    postings: list[dict] = []
    total: Optional[int] = None
    for page in range(1, max_pages + 1):
        params = {
            "app_id": app_id, "app_key": app_key,
            "results_per_page": config.ADZUNA_PAGE_SIZE,
            "what": what, "max_days_old": max_days_old,
            "content-type": "application/json",
        }
        if where:
            params["where"] = where
            if distance_km:
                params["distance"] = distance_km
        try:
            data = _get_with_retry(f"{config.ADZUNA_BASE}/{country}/search/{page}", params)
        except JobsApiError:
            if postings:      # keep the pages we already got instead of losing everything
                break
            raise
        total = data.get("count", total)
        results = data.get("results") or []
        postings.extend(normalise_result(r) for r in results)
        if len(results) < config.ADZUNA_PAGE_SIZE:
            break                       # last page reached
    return postings, total


# ───────────────────────── the LangChain tool ─────────────────────────────
@tool(response_format="content_and_artifact")
def search_jobs(what: str, where: str = "", country: str = "us", max_days_old: int = 30,
                max_pages: int = 2, distance_km: int = 0) -> tuple[str, dict]:
    """Search REAL job postings on Adzuna.

    Args:
        what: job title keywords, e.g. "data analyst". All words must match.
        where: city / state / region, e.g. "Bangalore" or "Texas". Empty = whole country.
        country: Adzuna country code: gb us at au be br ca ch de es fr in it mx nl nz pl sg za.
        max_days_old: only postings created within this many days (1-365).
        max_pages: pages of 50 results to fetch (1-5). More pages = more postings = more API quota.
        distance_km: optional search radius around `where` in km (0 = default).

    Returns a short summary; the full postings are attached out-of-band as an artifact.
    """
    country = (country or "us").lower()
    max_pages = max(1, min(int(max_pages), 5))
    max_days_old = max(1, min(int(max_days_old), 365))
    log = {"query": what, "where": where, "country": country, "max_days_old": max_days_old,
           "returned": 0, "total_matches": None, "error": None}
    postings: list[dict] = []
    try:
        postings, total = fetch_postings(what, where, country, max_days_old, max_pages, int(distance_km or 0))
        log["returned"], log["total_matches"] = len(postings), total
    except JobsApiError as exc:
        log["error"] = str(exc)
    summary = {
        "returned": log["returned"], "total_matches_in_api": log["total_matches"], "error": log["error"],
        "sample_titles": [p["title"] for p in postings[:5]],
    }
    return json.dumps(summary), {"postings": postings, "log": log}
