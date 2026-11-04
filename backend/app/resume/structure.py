"""Resume text → sections → retrieval chunks. Heuristic and deterministic (no LLM)."""

from __future__ import annotations

import re
from dataclasses import dataclass

SECTION_ALIASES = {
    "summary": ("summary", "profile", "objective", "about"),
    "education": ("education", "academics", "coursework", "relevant coursework"),
    "experience": ("experience", "work experience", "professional experience", "employment", "work history"),
    "projects": ("projects", "academic projects", "personal projects", "research"),
    "skills": ("skills", "technical skills", "core competencies", "tools", "technologies"),
    "leadership": ("leadership", "activities", "involvement", "extracurricular", "volunteer", "volunteering"),
    "awards": ("awards", "honors", "certifications", "certificates"),
}
_HEAD = {alias: key for key, aliases in SECTION_ALIASES.items() for alias in aliases}
_BULLET = re.compile(r"^\s*(?:[•\-\*–●◦▪➢►]|\d+[.)])\s+")


@dataclass
class Chunk:
    kind: str  # bullet|section
    section: str
    text: str


def _heading(line: str) -> str | None:
    clean = re.sub(r"[^a-z ]", "", line.lower()).strip()
    if not clean or len(clean) > 40:
        return None
    return _HEAD.get(clean)


def split_sections(text: str) -> dict[str, str]:
    out: dict[str, list[str]] = {"header": []}
    cur = "header"
    for line in text.splitlines():
        h = _heading(line)
        if h:
            cur = h
            out.setdefault(cur, [])
            continue
        out.setdefault(cur, []).append(line)
    return {k: "\n".join(v).strip() for k, v in out.items() if "\n".join(v).strip()}


def bullets(section_text: str) -> list[str]:
    """Bullet lines; wrapped continuation lines are joined onto the previous bullet."""
    items: list[str] = []
    for line in section_text.splitlines():
        s = line.strip()
        if not s:
            continue
        if _BULLET.match(s):
            items.append(_BULLET.sub("", s))
        elif items and (s[0].islower() or len(s) < 60 and not s.endswith(":")) and not re.search(r"\b(19|20)\d\d\b", s):
            items[-1] += " " + s
        # else: role/company/date line — kept in the section chunk, not as a bullet
    return [b for b in items if len(b.split()) >= 4]


def chunk(sections: dict[str, str], max_words: int = 220) -> list[Chunk]:
    out: list[Chunk] = []
    for name, body in sections.items():
        if name == "header":
            continue  # name/contact info: not useful evidence, and keeps PII out of prompts
        words = body.split()
        for i in range(0, len(words), max_words):
            out.append(Chunk("section", name, " ".join(words[i : i + max_words])))
        out.extend(Chunk("bullet", name, b) for b in bullets(body))
    return out


def all_bullets(sections: dict[str, str]) -> list[tuple[str, str]]:
    return [(name, b) for name in ("experience", "projects", "leadership") for b in bullets(sections.get(name, ""))]
