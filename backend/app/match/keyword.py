"""Deterministic keyword match (Guest/Free, and the fallback when AI is unavailable).

JD terms come from a curated skills lexicon (+ synonyms), weighted by frequency and by whether
they sit in a "required" sentence. No network, no LLM — fast and predictable."""

from __future__ import annotations

import re
from dataclasses import dataclass

# canonical term → alternative spellings
LEXICON: dict[str, tuple[str, ...]] = {
    # data / analytics
    "SQL": ("sql", "postgresql", "mysql", "t-sql"), "Python": ("python", "pandas", "numpy"), "R": (r"\br\b",),
    "Excel": ("excel", "spreadsheets", "vlookup", "pivot tables"), "Tableau": ("tableau",), "Power BI": ("power bi", "powerbi"),
    "Looker": ("looker",), "dbt": ("dbt",), "Airflow": ("airflow",), "Spark": ("spark", "pyspark"), "Snowflake": ("snowflake",),
    "BigQuery": ("bigquery",), "statistics": ("statistics", "statistical", "regression", "hypothesis testing"),
    "A/B testing": ("a/b test", "ab test", "experimentation", "split test"), "data visualization": ("data visualization", "dashboards", "dashboard"),
    "machine learning": ("machine learning", "ml models", "scikit-learn", "sklearn"), "data cleaning": ("data cleaning", "data wrangling", "etl"),
    "SPSS": ("spss",), "Stata": ("stata",), "MATLAB": ("matlab",), "SAS": ("\\bsas\\b",),
    # software
    "JavaScript": ("javascript", r"\bjs\b"), "TypeScript": ("typescript",), "React": ("react", "react.js", "reactjs"),
    "Node.js": ("node.js", "nodejs", r"\bnode\b"), "Java": (r"\bjava\b",), "C++": ("c\\+\\+",), "C#": ("c#",), "Go": (r"\bgolang\b",),
    "AWS": ("aws", "amazon web services"), "GCP": ("gcp", "google cloud"), "Azure": ("azure",), "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s"), "Git": (r"\bgit\b", "github", "gitlab"), "REST APIs": ("rest api", "restful", "apis"),
    "Linux": ("linux", "unix", "bash"), "CI/CD": ("ci/cd", "continuous integration"), "HTML/CSS": ("html", "css"),
    # design / research
    "Figma": ("figma",), "user research": ("user research", "usability", "user interviews", "interviews"),
    "survey design": ("survey design", "surveys", "qualtrics"), "prototyping": ("prototyping", "prototype", "wireframes", "wireframing"),
    "Adobe Creative Suite": ("photoshop", "illustrator", "indesign", "adobe creative"), "portfolio": ("portfolio",),
    # business
    "financial modeling": ("financial model", "financial modeling", "dcf", "valuation"), "accounting": ("accounting", "gaap"),
    "project management": ("project management", "managed projects", "timelines"), "Agile": ("agile", "scrum", "kanban", "jira"),
    "stakeholder communication": ("stakeholder", "stakeholders", "cross-functional", "presented findings"),
    "Salesforce": ("salesforce", "crm"), "market research": ("market research", "competitive analysis"),
    "copywriting": ("copywriting", "copy writing", "writing samples", "content writing"), "social media": ("social media", "instagram", "tiktok", "paid social"),
    "SEO": ("seo", "search engine optimization"), "Google Analytics": ("google analytics", r"\bga4\b"), "paid ads": ("paid ads", "google ads", "ppc", "paid media"),
    "content calendar": ("content calendar", "editorial calendar"), "Canva": ("canva",), "customer service": ("customer service", "customer support"),
    "sales": (r"\bsales\b", "business development"), "operations": ("operations", "logistics", "supply chain"),
    # science / health
    "lab methods": ("lab methods", "laboratory", "pcr", "western blot", "cell culture", "bench"), "IRB": ("irb", "human subjects"),
    "literature review": ("literature review", "systematic review"), "clinical research": ("clinical research", "clinical trials", "gcp training"),
    "healthcare": ("healthcare", "health care", "clinical", "patient"), "public policy": ("public policy", "policy analysis"),
    "GIS": (r"\bgis\b", "arcgis", "qgis"),
    # general
    "leadership": ("led ", "leadership", "president", "captain"), "teamwork": ("collaborat", "team"),
    "communication": ("communication", "presentations", "public speaking"), "problem solving": ("problem solving", "problem-solving"),
    "Spanish": ("spanish",), "Mandarin": ("mandarin", "chinese"),
}
SOFT = {"leadership", "teamwork", "communication", "problem solving"}
REQ_CUES = re.compile(r"\b(required|requirements|must|minimum|qualifications|you have|you bring|need)\b", re.I)
PREF_CUES = re.compile(r"\b(preferred|nice to have|bonus|plus|ideally)\b", re.I)
_SENT = re.compile(r"(?<=[.!?\n])\s+")


def _patterns(term: str) -> list[re.Pattern]:
    alts = LEXICON.get(term, (re.escape(term.lower()),))
    return [re.compile(a if a.startswith("\\b") or "\\" in a else r"(?<![a-z])" + re.escape(a), re.I) for a in alts]


_PATS = {t: _patterns(t) for t in LEXICON}


def find(term: str, text: str) -> re.Match | None:
    for p in _PATS.get(term) or _patterns(term):
        m = p.search(text)
        if m:
            return m
    return None


@dataclass
class Term:
    term: str
    weight: float
    required: bool


def extract_terms(jd: str, limit: int = 14) -> list[Term]:
    sentences = _SENT.split(jd)
    found: dict[str, dict] = {}
    for s in sentences:
        req, pref = bool(REQ_CUES.search(s)), bool(PREF_CUES.search(s))
        for term in LEXICON:
            n = sum(len(p.findall(s)) for p in _PATS[term])
            if n:
                f = found.setdefault(term, {"n": 0, "req": False, "pref": False})
                f["n"] += n
                f["req"] |= req and not pref
                f["pref"] |= pref
    terms = []
    for term, f in found.items():
        w = min(1.0, 0.35 + 0.12 * f["n"] + (0.3 if f["req"] else 0) - (0.1 if f["pref"] else 0))
        if term in SOFT:
            w *= 0.5
        terms.append(Term(term, round(w, 2), f["req"] or not f["pref"]))
    terms.sort(key=lambda t: t.weight, reverse=True)
    return terms[:limit]


def evidence_line(term: str, resume: str) -> str | None:
    for line in resume.splitlines():
        if find(term, line):
            return line.strip()[:140]
    return None


def segments(jd: str, kinds: dict[str, str]) -> list[dict]:
    """Split JD into [{t, kind}] spans; kind ∈ have|implied|miss|None (prototype JD_SEGS shape)."""
    spans: list[tuple[int, int, str]] = []
    for term, kind in kinds.items():
        for p in _PATS.get(term) or _patterns(term):
            for m in p.finditer(jd):
                spans.append((m.start(), m.end(), kind))
    spans.sort()
    out, pos = [], 0
    for a, b, kind in spans:
        if a < pos:
            continue  # overlapping match
        if a > pos:
            out.append({"t": jd[pos:a], "kind": None})
        out.append({"t": jd[a:b], "kind": kind})
        pos = b
    if pos < len(jd):
        out.append({"t": jd[pos:], "kind": None})
    return out


def score(terms: list[dict]) -> int:
    """terms: [{weight, kind}] with have=1, implied=0.8 (AI only), miss=0."""
    tw = sum(t["weight"] for t in terms) or 1
    hw = sum(t["weight"] * (1 if t["kind"] == "have" else 0.8 if t["kind"] == "implied" else 0) for t in terms)
    return round(hw / tw * 100)


def keyword_report(resume: str, jd: str) -> dict:
    terms = extract_terms(jd)
    rows = []
    for t in terms:
        ev = evidence_line(t.term, resume)
        rows.append({"term": t.term, "weight": t.weight, "required": t.required, "kind": "have" if ev else "miss", "evidence": ev})
    req = [r for r in rows if r["required"]]
    pref = [r for r in rows if not r["required"]]
    pct = score(rows)
    return {
        "mode": "keyword",
        "matchPct": pct,
        "breakdown": [
            {"k": "Required terms", "v": score(req) if req else pct},
            {"k": "All terms", "v": pct},
            {"k": "Bonus terms", "v": score(pref) if pref else 0},
        ],
        "terms": [{"term": r["term"], "weight": r["weight"], "kind": r["kind"]} for r in rows],
        "segments": segments(jd, {r["term"]: r["kind"] for r in rows}),
        "skills": [
            {
                "skill": r["term"],
                "status": "Have" if r["kind"] == "have" else "Missing",
                "evidence": r["evidence"] or ("Required qualification" if r["required"] else "Preferred qualification"),
            }
            for r in rows
        ],
        "bullets": [],
    }
