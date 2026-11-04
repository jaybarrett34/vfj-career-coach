"""Tier → feature map. The single source of truth for gating; the UI mirrors GET /api/me."""

GUEST = frozenset({"jobs.search", "resume.keyword", "competition", "interview.setup.view"})
FREE = GUEST | {"jobs.save", "profiles", "help.chat", "settings", "billing"}
PRO = FREE | {
    "jobs.rank",
    "jobs.discover",
    "resume.ai",
    "interview.text",
    "interview.voice",
    "debrief.interview",
}

_BY_TIER = {"guest": GUEST, "free": FREE, "pro": PRO}


def features_for(tier: str) -> frozenset[str]:
    return _BY_TIER.get(tier, GUEST)

# How each Pro feature is named in error messages.
PRO_LABELS = {
    "interview.text": "Mock interviewing", "interview.voice": "The voice mock interview",
    "jobs.rank": "AI ranking", "jobs.discover": "AI search & rank", "resume.ai": "AI fitness review",
    "debrief.interview": "The interview debrief",
}
