"""Test env: throwaway SQLite, no real keys, AI calls raise AIUnavailable unless a test patches them."""

import os
import tempfile

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_db}", "VERCEL_ENV": "development", "GEMINI_API_KEYS": "",
    "GEMINI_KEYS_TEXT": "", "GEMINI_KEYS_EMBED": "", "GEMINI_KEYS_LIVE": "",
    "SEED_ACCOUNTS": "free:123:free,demo:123:pro", "CRON_SECRET": "cron-secret", "APP_ORIGIN": "http://testserver",
    "UPSTASH_REDIS_REST_URL": "", "RESEND_API_KEY": "", "BILLING_PROVIDER": "stub",  # tests exercise the demo billing lifecycle; prod default is "disabled"
    "STRIPE_SECRET_KEY": "",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.jobs import service as jobs_service  # noqa: E402
from app.jobs.providers import NormJob  # noqa: E402
from app.main import app  # noqa: E402

RESUME = """Jordan Lee
jordan@school.edu
EDUCATION
B.S. Information Science, State University, 2027
EXPERIENCE
Research Assistant, Survey Lab, 2025-2026
• Responsible for cleaning data for the lab.
• Built a Python pipeline that merged 3 survey waves (4,200 responses) and cut prep time from a day to an hour.
• Presented research findings at weekly meetings to the PI and 6 researchers.
PROJECTS
• Built SQL dashboards in Excel tracking club membership for 120 members.
SKILLS
Python, R, SQL, Excel, survey design, statistics
"""
JD = ("We're hiring an Associate Product Analyst. You'll use SQL and Python to clean and analyze data, build dashboards "
      "in Tableau, and present findings to stakeholders. Required: SQL, Excel, statistics, Tableau. Preferred: A/B "
      "testing, dbt. You will partner with product managers to design experiments and report on outcomes weekly.")


@pytest.fixture(autouse=True)
def offline_jobs(monkeypatch):
    """No network in tests: a fake provider returns a few postings (test doubles live only in tests/)."""
    monkeypatch.setattr(jobs_service, "PROVIDERS", {"test": lambda client, q: list(TEST_JOBS)})
    jobs_service._CACHE.clear()
    from app.jobs import simplify
    monkeypatch.setattr(simplify, "ensure_fresh", lambda db: None)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def sse(resp):
    import json
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


TEST_JOBS = [
    NormJob("test", "1", "Associate Product Analyst", "Acme", "Boston, MA", "Full-time", "Hybrid", False, None, "",
            "Use SQL and Python to build dashboards in Tableau. Required: SQL, Excel, statistics. Preferred: dbt.", ["SQL"]),
    NormJob("test", "2", "Data Analyst Intern", "Globex", "Remote", "Internship", "Remote", True, None, "",
            "Clean data with Python and SQL; present findings to stakeholders.", ["Python"]),
    NormJob("test", "3", "Research Analyst", "Initech", "Ithaca, NY", "Full-time", "On-site", False, None, "",
            "R, statistics and survey design for lab studies. Analyst role.", ["R"]),
]
