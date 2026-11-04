"""Active target profile helpers. Rows tagged with a profile show only under that profile;
rows with no profile (e.g. created before any profile existed) show under every profile."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Profile


def active_profile_id(db: Session, user_id: str | None) -> str | None:
    if not user_id:
        return None
    return db.scalar(select(Profile.id).where(Profile.user_id == user_id, Profile.is_active.is_(True)))


def scoped(model, user_id: str, profile_id: str | None):
    """Filter clause: this user's rows for the profile (plus unscoped rows)."""
    clause = model.user_id == user_id
    if profile_id:
        clause = clause & or_(model.profile_id == profile_id, model.profile_id.is_(None))
    return clause
