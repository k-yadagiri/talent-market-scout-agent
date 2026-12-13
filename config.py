"""Central configuration: environment variables + tunable constants.

Everything that is a "knob" lives here so you can explain it in one place.
Secrets (API keys) are read ONLY from environment variables / a local .env
file. They are never hard-coded and .env is git-ignored.
"""
import os

from dotenv import load_dotenv

load_dotenv()  # reads .env into os.environ (no-op if the file does not exist)


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# --- Secrets -----------------------------------------------------------------
def adzuna_credentials() -> tuple[str, str]:
    """Read at call time (not import time) so tests / the UI can set env vars late."""
    return env("ADZUNA_APP_ID"), env("ADZUNA_APP_KEY")

# --- LLM ---------------------------------------------------------------------
PROVIDER_ALIASES = {"google": "gemini", "google_genai": "gemini", "google-genai": "gemini", "claude": "anthropic"}
# provider -> the env var that must hold its API key
PROVIDER_KEY_VAR = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GOOGLE_API_KEY"}


def llm_provider() -> str:
    p = env("LLM_PROVIDER", "anthropic").lower()
    return PROVIDER_ALIASES.get(p, p)


def llm_model() -> str:
    return env("LLM_MODEL", "")  # empty -> provider default (see agent/llm.py)

# --- Agent behaviour ---------------------------------------------------------
MAX_CLARIFY_ROUNDS = 2      # after this many question rounds we stop asking and proceed with assumptions
MAX_RETRIES = 2             # spec: broaden + re-fetch AT MOST twice
MIN_POSTINGS = int(env("MIN_POSTINGS", "30"))   # "enough postings" threshold
TARGET_POSTINGS = int(env("TARGET_POSTINGS", "100"))
MAX_TOOL_ROUNDS = 4         # max LLM<->tool loop iterations inside ONE fetch node
MAX_TOOL_CALLS_PER_FETCH = 6  # hard cap on Adzuna calls per fetch node (protects API quota)
BATCH_SIZE = int(env("BATCH_SIZE", "40"))  # postings per LLM skill-extraction batch
DESCRIPTION_CHARS = 600     # Adzuna descriptions are already truncated (~500 chars)

# --- Confidence thresholds (see README "Confidence tags") --------------------
# Based on the number of postings that actually back a claim.
CONF_HIGH = 30
CONF_MEDIUM = 10

# --- Adzuna ------------------------------------------------------------------
ADZUNA_BASE = "https://api.adzuna.com/v1/api/jobs"
ADZUNA_TIMEOUT = 20
ADZUNA_MAX_ATTEMPTS = 3
ADZUNA_PAGE_SIZE = 50  # Adzuna maximum

# Adzuna country code -> currency of the salaries it returns.
COUNTRY_CURRENCY = {
    "gb": "GBP", "us": "USD", "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL",
    "ca": "CAD", "ch": "CHF", "de": "EUR", "es": "EUR", "fr": "EUR", "in": "INR",
    "it": "EUR", "mx": "MXN", "nl": "EUR", "nz": "NZD", "pl": "PLN", "sg": "SGD",
    "za": "ZAR",
}
DEFAULT_COUNTRY = env("ADZUNA_DEFAULT_COUNTRY", "us").lower()

# Below these annual figures a salary is "implausible as annual" (probably an
# hourly/monthly rate we cannot unit-verify) and is EXCLUDED rather than guessed.
MIN_PLAUSIBLE_ANNUAL = {
    "USD": 10_000, "GBP": 8_000, "EUR": 8_000, "INR": 100_000, "AUD": 10_000,
    "CAD": 10_000, "NZD": 10_000, "CHF": 15_000, "BRL": 10_000, "MXN": 30_000,
    "PLN": 15_000, "SGD": 10_000, "ZAR": 30_000,
}
