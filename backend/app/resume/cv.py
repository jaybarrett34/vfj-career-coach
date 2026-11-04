"""The CV: everything a user has told us about their experience — every resume they uploaded or pasted
plus hand-added experience entries (stored as Resume rows with source="entry"). The whole CV is the
basis for AI context: ranking evidence, interview prompts, coach summaries and match evidence."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Resume, ResumeChunk
from app.resume.service import ensure_embedded


@dataclass
class CV:
    docs: list[Resume]
    chunks: list[ResumeChunk]
    text: str
    sha: str  # changes whenever any CV item changes → invalidates cached AI rankings

    @property
    def empty(self) -> bool:
        return not self.docs


def load(db: Session, user_id: str | None, embed: bool = False) -> CV:
    if not user_id:
        return CV([], [], "", "")
    docs = list(db.scalars(select(Resume).where(Resume.user_id == user_id).order_by(Resume.created_at)))
    if embed:
        for d in docs:
            ensure_embedded(db, d)
    chunks = list(db.scalars(select(ResumeChunk).where(ResumeChunk.user_id == user_id)))
    resumes = [d for d in docs if d.source != "entry"]
    entries = [d for d in docs if d.source == "entry"]
    parts = [d.text for d in resumes[-2:]]  # latest two full resumes
    if entries:
        parts.append("ADDITIONAL EXPERIENCE (added by the student)\n" + "\n\n".join(e.text for e in entries))
    sha = hashlib.sha256("|".join(d.sha256 for d in docs).encode()).hexdigest() if docs else ""
    return CV(docs, chunks, "\n\n".join(parts), sha)
