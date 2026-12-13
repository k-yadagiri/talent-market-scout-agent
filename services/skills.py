"""Skill normalisation + counting. The LLM *extracts* skills per posting (language understanding);
this module *merges spelling variants and counts* (arithmetic) so counts are exact.

Counting rule: a skill counts ONCE per posting (we use a set per posting).
"""
import re
from collections import Counter
from difflib import get_close_matches

# Canonical name -> aliases. Matching key ignores case, spaces, hyphens, dots, underscores.
_CANON: dict[str, list[str]] = {
    "PostgreSQL": ["postgres", "postgresql", "postgre sql", "psql"],
    "MySQL": ["my sql", "mysql"],
    "SQL Server": ["ms sql server", "mssql", "microsoft sql server", "sql server", "t-sql", "tsql"],
    "SQL": ["sql", "structured query language", "sql queries"],
    "NoSQL": ["nosql", "no sql"],
    "MongoDB": ["mongo", "mongodb", "mongo db"],
    "Excel": ["excel", "ms excel", "microsoft excel", "advanced excel"],
    "Power BI": ["power bi", "powerbi", "microsoft power bi", "ms power bi"],
    "Tableau": ["tableau", "tableau desktop"],
    "Python": ["python", "python3", "python 3"],
    "R": ["r", "r programming", "r language"],
    "JavaScript": ["javascript", "js", "java script", "ecmascript", "es6"],
    "TypeScript": ["typescript", "ts"],
    "Node.js": ["node", "node.js", "nodejs", "node js"],
    "React": ["react", "react.js", "reactjs", "react js"],
    "Angular": ["angular", "angularjs", "angular.js"],
    "Java": ["java", "core java"],
    "C#": ["c#", "c sharp", "csharp"],
    "C++": ["c++", "cpp"],
    ".NET": [".net", "dotnet", "dot net", ".net core", "asp.net"],
    "Go": ["go", "golang"],
    "AWS": ["aws", "amazon web services", "amazon aws"],
    "Azure": ["azure", "microsoft azure", "ms azure"],
    "GCP": ["gcp", "google cloud", "google cloud platform"],
    "Kubernetes": ["kubernetes", "k8s"],
    "Docker": ["docker", "containers", "containerization"],
    "Git": ["git", "github", "version control"],
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning", "dl"],
    "scikit-learn": ["scikit-learn", "scikit learn", "sklearn"],
    "TensorFlow": ["tensorflow", "tf"],
    "PyTorch": ["pytorch", "torch"],
    "Pandas": ["pandas"],
    "NumPy": ["numpy"],
    "Apache Spark": ["spark", "apache spark", "pyspark"],
    "Hadoop": ["hadoop", "apache hadoop"],
    "Airflow": ["airflow", "apache airflow"],
    "Snowflake": ["snowflake"],
    "ETL": ["etl", "elt", "etl/elt", "data pipelines"],
    "Statistics": ["statistics", "statistical analysis", "statistical modeling", "statistical modelling"],
    "A/B Testing": ["a/b testing", "ab testing", "a b testing", "experimentation"],
    "Data Visualization": ["data visualization", "data visualisation", "dashboards", "dashboarding", "data viz"],
    "Looker": ["looker", "looker studio", "google data studio"],
    "Google Analytics": ["google analytics", "ga4"],
    "VBA": ["vba", "excel vba", "macros"],
    "Jira": ["jira"],
    "REST APIs": ["rest", "rest api", "rest apis", "restful apis", "restful api"],
    "CI/CD": ["ci/cd", "cicd", "ci cd", "continuous integration"],
    "Linux": ["linux", "unix", "linux/unix"],
    "Agile": ["agile", "scrum", "agile/scrum"],
}


def _key(s: str) -> str:
    return re.sub(r"[\s\-_.]", "", s.lower().strip())


_ALIAS_TO_CANON: dict[str, str] = {}
for _canon, _aliases in _CANON.items():
    _ALIAS_TO_CANON[_key(_canon)] = _canon
    for _a in _aliases:
        _ALIAS_TO_CANON[_key(_a)] = _canon


def canonical_skill(raw: str, seen_keys: dict[str, str] | None = None) -> str:
    """Map a raw skill string to its canonical display name.
    1) exact alias table  2) fuzzy match (typos only, cutoff 0.9) against skills seen so far
    3) otherwise keep the first-seen spelling."""
    raw = raw.strip().strip(".,;:")
    if not raw:
        return ""
    k = _key(raw)
    if k in _ALIAS_TO_CANON:
        return _ALIAS_TO_CANON[k]
    if seen_keys is not None:
        if k in seen_keys:
            return seen_keys[k]
        if len(k) >= 5:
            close = get_close_matches(k, list(seen_keys), n=1, cutoff=0.9)
            if close:
                return seen_keys[close[0]]
        seen_keys[k] = raw
    return raw


def count_skills(extractions: list[dict], top_n: int = 15) -> dict:
    """extractions: [{pid, skills:[...]}]  ->  counts with each skill counted ONCE per posting."""
    seen: dict[str, str] = {}
    counter: Counter = Counter()
    merged_examples: dict[str, set] = {}
    for item in extractions:
        per_posting = set()
        for raw in item.get("skills", []):
            canon = canonical_skill(raw, seen)
            if canon:
                per_posting.add(canon)
                merged_examples.setdefault(canon, set()).add(raw.strip())
        counter.update(per_posting)               # <- once per posting
    n = len(extractions)
    top = [{"skill": s, "postings": c, "pct": round(100 * c / n, 1) if n else 0.0,
            "variants_merged": sorted(merged_examples[s])[:6]}
           for s, c in counter.most_common(top_n)]
    return {"postings_with_extraction": n, "distinct_skills": len(counter), "top_skills": top}
