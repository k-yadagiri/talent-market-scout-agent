"""Pydantic models.

Two families:
  1. *LLM-facing* schemas  -> what the model is asked to return via
     `llm.with_structured_output(...)` (IntakeResult, SearchPlan, BatchSkills, BriefDraft).
  2. *Final output* schemas -> MarketBrief and friends. This is the JSON we ship.

Why two families? The model only writes language (summary, wording, choices).
Numbers, counts and confidence tags are filled in by Python from real postings,
so the final brief can never contain a number the model made up.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

Confidence = Literal["High", "Medium", "Low"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill", "Insufficient data"]


# ───────────────────────── LLM-facing schemas ──────────────────────────────
class IntakeResult(BaseModel):
    """Step 1/2: the model interprets the request and decides if it is clear."""
    role: str = Field(description="Normalised job role, e.g. 'Data Analyst'. Empty string if unknown.")
    location: str = Field(description="Normalised location, e.g. 'Bangalore'. Empty string if unknown.")
    seniority: Optional[str] = Field(default=None, description="e.g. 'senior', 'entry level', or null")
    work_mode: Optional[str] = Field(default=None, description="'remote', 'on-site', 'hybrid' or null")
    currency: Optional[str] = Field(default=None, description="ISO currency code if the user asked for one, else null")
    is_clear: bool = Field(description="True only if role AND location are specific enough to search.")
    questions: list[str] = Field(default_factory=list,
                                 description="1-3 short clarifying questions. Empty if is_clear.")
    reasoning: str = Field(default="", description="One sentence on why the request is/isn't clear.")


class SearchPlan(BaseModel):
    """Step 3: a simple, inspectable search plan."""
    title_variants: list[str] = Field(min_length=1, max_length=5,
                                      description="Job-title variants to search, most specific first.")
    related_titles: list[str] = Field(default_factory=list, max_length=4,
                                      description="Adjacent titles used ONLY if we must broaden the search.")
    location: str = Field(description="Location string passed to the jobs API 'where' parameter.")
    broader_location: str = Field(default="",
                                  description="Wider area (state/region) for the final retry; '' = whole country.")
    country_code: str = Field(description="Adzuna country code, e.g. 'in', 'us', 'gb'.")
    max_days_old: int = Field(default=30, ge=1, le=365)
    target_postings: int = Field(default=100, ge=10, le=300)
    min_postings: int = Field(default=30, ge=1, description="Below this we consider the fetch 'not enough'.")
    broaden_level: int = Field(default=0, ge=0, le=2, description="0=original, 1=wider dates+related titles, 2=wider location")
    distance_km: int = Field(default=0, ge=0, le=200, description="Search radius around 'location' (0 = API default).")

    @property
    def active_titles(self) -> list[str]:
        """Titles that count as 'relevant'. Related titles join once we broaden."""
        return self.title_variants + (self.related_titles if self.broaden_level >= 1 else [])


class PostingSkills(BaseModel):
    pid: str = Field(description="The posting id given in the input, copied exactly.")
    skills: list[str] = Field(default_factory=list,
                              description="Concrete hard skills/tools/technologies/certifications named in the posting.")


class BatchSkills(BaseModel):
    postings: list[PostingSkills]


class InsightDraft(BaseModel):
    fact_id: str = Field(description="id of the fact this insight is based on, e.g. 'F_SALARY'")
    statement: str = Field(description="One or two sentences. Reuse the fact's numbers EXACTLY; add no new numbers.")


class BriefDraft(BaseModel):
    """Step 5: the model's *language* contribution to the brief."""
    summary: str = Field(description="2-3 sentences on the market for this role and location. Numbers copied from facts only.")
    insights: list[InsightDraft] = Field(min_length=3, max_length=9)
    suggested_job_title: str
    lead_skills: list[str] = Field(description="5-8 skills to lead the job description with. Must come from the skill facts.")
    recommendation_rationale: str = Field(description="One or two sentences. No new numbers.")
    outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    outlook_reason: str = Field(description="ONE line justifying the outlook using only the provided signals.")


# ───────────────────────── Final output schemas ────────────────────────────
class Insight(BaseModel):
    category: str
    statement: str
    confidence: Confidence
    supporting_postings: int = Field(description="Number of postings behind this insight")
    out_of: int = Field(description="Number of postings examined for this insight")
    confidence_reason: str
    fact_id: str


class SalaryBand(BaseModel):
    currency: str
    period: Literal["annual"] = "annual"
    low_p25: float
    median: float
    high_p75: float
    postings_used: int


class Recommendations(BaseModel):
    suggested_job_title: str
    salary_band: Optional[SalaryBand] = Field(
        default=None, description="None when too few postings disclose usable pay.")
    salary_note: str = ""
    lead_skills: list[str]
    rationale: str


class HiringOutlook(BaseModel):
    rating: Outlook
    reason: str
    confidence: Confidence


class QA(BaseModel):
    question: str
    answer: str


class SearchLogEntry(BaseModel):
    query: str
    where: str
    country: str
    max_days_old: int
    returned: int
    total_matches: Optional[int] = None
    error: Optional[str] = None


class RunNotes(BaseModel):
    resolved_request: dict
    questions_and_answers: list[QA]
    searches: list[SearchLogEntry]
    retries_used: int
    postings_fetched_unique: int
    postings_relevant_analysed: int
    postings_with_skills_extracted: int
    assumptions: list[str]
    warnings: list[str]


class MarketBrief(BaseModel):
    role: str
    location: str
    generated_at: str
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    data_quality_notes: list[str]
    metrics: dict = Field(description="The raw computed numbers (demand, salary, skills) every insight is derived from.")
    run_notes: RunNotes
