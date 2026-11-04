"""Job search, saved roles, and the Pro ranking / discovery agent (SSE)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db, session_scope
from app.jobs import agent
from app.jobs import service as jobs
from app.jobs.providers import SOURCE_LABEL
from app.models import Job, JobRanking, Profile, SavedJob, SearchHistory
from app.profiles import active_profile_id, scoped
from app.resume import cv
from app.resume import service as resumes
from app.security import ratelimit
from app.security.identity import Viewer, get_viewer, require_feature
from app.sse import stream

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _saved_ids(db: Session, user_id: str | None) -> set[str]:
    if not user_id:
        return set()
    return set(db.scalars(select(SavedJob.job_id).where(SavedJob.user_id == user_id)))


@router.get("/search")
def search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=80),
    type: str = Query("All", max_length=24),
    remote: bool = False,
    db: Session = Depends(get_db),
    v: Viewer = Depends(get_viewer),
):
    ratelimit.hit(request, "jobs.search", v.tier, v.user_id)
    found, sources = jobs.search(db, q)
    saved = _saved_ids(db, v.user_id)
    rows = [j for j in found if (type == "All" or j.type == type) and (not remote or j.remote)]
    if v.user_id:  # remembered per target profile so the screen restores on reload
        db.add(SearchHistory(user_id=v.user_id, profile_id=active_profile_id(db, v.user_id), q=q[:80],
                             job_ids=[j.id for j in found][:60], sources=[SOURCE_LABEL.get(s, s) for s in sources]))
    return {"q": q, "sources": [SOURCE_LABEL.get(s, s) for s in sources], "count": len(rows),
            "jobs": [jobs.to_api(j, j.id in saved) for j in rows]}


@router.get("/last")
def last_search(db: Session = Depends(get_db), v: Viewer = Depends(get_viewer)):
    """The most recent search for the active profile, with this resume's AI ranks attached."""
    if not v.user_id:
        return None
    pid = active_profile_id(db, v.user_id)
    h = db.scalar(select(SearchHistory).where(scoped(SearchHistory, v.user_id, pid))
                  .order_by(SearchHistory.created_at.desc()).limit(1))
    if not h:
        return None
    saved = _saved_ids(db, v.user_id)
    c = cv.load(db, v.user_id)
    ranks = {}
    if not c.empty:
        ranks = {r.job_id: r for r in db.scalars(select(JobRanking).where(
            JobRanking.user_id == v.user_id, JobRanking.resume_sha == c.sha, JobRanking.job_id.in_(h.job_ids)))}
    out = []
    for jid in h.job_ids:
        j = db.get(Job, jid)
        if not j:
            continue
        row = jobs.to_api(j, jid in saved)
        if jid in ranks:
            r = ranks[jid]
            row |= {"fit": r.fit, "reason": r.reason, "matched": r.matched, "gaps": r.gaps}
        out.append(row)
    return {"q": h.q, "sources": h.sources, "jobs": out}


@router.get("/feed")
def feed(n: int = Query(8, ge=1, le=24), db: Session = Depends(get_db)):
    """Real recent postings: the landing 'Discover roles' strip and the Jobs page before a first search."""
    return [jobs.to_api(j) for j in jobs.recent(db, n)]


@router.get("/saved")
def saved(db: Session = Depends(get_db), v: Viewer = Depends(require_feature("jobs.save"))):
    ids = _saved_ids(db, v.user_id)
    return [jobs.to_api(j, True) for j in (db.get(Job, i) for i in ids) if j]


@router.put("/{job_id}/save")
def save(job_id: str, db: Session = Depends(get_db), v: Viewer = Depends(require_feature("jobs.save"))):
    if not db.get(Job, job_id):
        raise HTTPException(404, "Job not found.")
    db.merge(SavedJob(user_id=v.user_id, job_id=job_id))
    return {"saved": True}


@router.delete("/{job_id}/save")
def unsave(job_id: str, db: Session = Depends(get_db), v: Viewer = Depends(require_feature("jobs.save"))):
    row = db.get(SavedJob, (v.user_id, job_id))
    if row:
        db.delete(row)
    return {"saved": False}


@router.get("/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db), v: Viewer = Depends(get_viewer)):
    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(404, "Job not found.")
    return {**jobs.to_api(j, job_id in _saved_ids(db, v.user_id)), "description": j.description}


class RankIn(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=30)
    profile_id: str | None = None


def _context(db: Session, v: Viewer, profile_id: str | None):
    resume = resumes.latest(db, v.user_id)
    if not resume:
        raise HTTPException(422, "Upload your resume in Resume Review first — ranking compares jobs to it.")
    resumes.ensure_embedded(db, resume)
    q = select(Profile).where(Profile.user_id == v.user_id)
    q = q.where(Profile.id == profile_id) if profile_id else q.where(Profile.is_active.is_(True))
    return resume, db.scalar(q)


@router.post("/rank")
def rank(body: RankIn, request: Request, db: Session = Depends(get_db), v: Viewer = Depends(require_feature("jobs.rank"))):
    ratelimit.hit(request, "jobs.rank", v.tier, v.user_id)
    resume, profile = _context(db, v, body.profile_id)
    db.commit()
    uid = v.user_id

    def events():  # own session: the request's session closes before the stream finishes
        with session_scope() as s2:
            yield from agent.rank(s2, uid, resume, profile, body.job_ids)

    return stream(events())


@router.post("/discover")
def discover(request: Request, profile_id: str | None = None, q: str = Query("", max_length=80), db: Session = Depends(get_db),
             v: Viewer = Depends(require_feature("jobs.discover"))):
    ratelimit.hit(request, "jobs.rank", v.tier, v.user_id)
    resume, profile = _context(db, v, profile_id)
    db.commit()
    uid = v.user_id

    def events():
        with session_scope() as s2:
            yield from agent.discover(s2, uid, resume, profile, q)

    return stream(events())
