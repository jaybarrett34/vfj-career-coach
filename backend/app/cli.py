"""Server-side account console. There is NO HTTP route for any of this: it runs on a machine that has the
database URL and talks to the database directly. Passwords are typed into a hidden prompt and stored only as
scrypt hashes.

Two ways to give the team accounts:

A) Vercel dashboard (recommended; survives database resets)
     uv run python -m app.cli team-entry alex pro      # prompts for alex's password, prints alex:scrypt$...:pro
   Put the printed entries, comma-separated, in TEAM_ACCOUNTS (Settings → Environment Variables → Sensitive)
   and redeploy. Accounts are created/updated on startup; the dashboard is the source of truth.

B) Direct to a database (local, or production after `vercel env pull .env.production.local`)
     DATABASE_URL=postgres://... uv run python -m app.cli create-user alex pro
     uv run python -m app.cli list-users | reset-password alex | set-tier alex free | delete-user alex
"""

from __future__ import annotations

import argparse
import getpass
import sys
from urllib.parse import urlparse

from sqlalchemy import select

from app.config import get_settings
from app.db import init_db, session_scope
from app.models import User
from app.security.identity import revoke_all
from app.security.passwords import hash_password

COMMON = {"password", "password1", "password123", "12345678", "123456789", "qwerty123", "letmein1", "welcome1", "admin123"}


def _ask_password(username: str) -> str:
    for _ in range(3):
        pw = getpass.getpass(f"Password for {username} (hidden): ")
        if len(pw) < 8 or pw.lower() in COMMON or username in pw.lower() or len(set(pw)) < 4:
            print("  Needs 8+ characters, not common, and not containing the username. Try again.")
            continue
        if getpass.getpass("Repeat password: ") != pw:
            print("  Passwords didn't match. Try again.")
            continue
        return pw
    sys.exit("Giving up.")


def _target() -> str:
    url = get_settings().db_url
    if url.startswith("sqlite"):
        return f"local SQLite ({url.split('///')[-1]})"
    return f"Postgres at {urlparse(url.replace('+psycopg', '')).hostname}"


def _confirm(action: str) -> None:
    t = _target()
    if "Postgres" in t and input(f"{action} on {t}. Type 'yes' to continue: ").strip() != "yes":
        sys.exit("Cancelled.")


def cmd_team_entry(a):
    pw = _ask_password(a.username)
    print(f"\n{a.username.lower()}:{hash_password(pw)}:{a.tier}")
    print("\nAdd this entry to TEAM_ACCOUNTS in Vercel (comma-separate several), mark it Sensitive, then redeploy.")


def cmd_create(a):
    _confirm(f"Create {a.username} ({a.tier})")
    init_db()
    with session_scope() as db:
        if db.scalar(select(User).where(User.username == a.username.lower())):
            sys.exit(f"{a.username} already exists (use reset-password or set-tier).")
        u = User(kind="user", username=a.username.lower(), name=a.username.lower(), password_hash=hash_password(_ask_password(a.username)))
        u.tier, u.tier_source = ("pro", "admin") if a.tier == "pro" else ("free", "none")
        db.add(u)
    print(f"Created {a.username} ({a.tier}) on {_target()}.")


def _get(db, username):
    u = db.scalar(select(User).where(User.username == username.lower(), User.kind == "user"))
    if not u:
        sys.exit(f"No account named {username}.")
    return u


def cmd_reset(a):
    _confirm(f"Reset password for {a.username}")
    init_db()
    with session_scope() as db:
        u = _get(db, a.username)
        u.password_hash = hash_password(_ask_password(a.username))
        revoke_all(db, u.id)
    print(f"Password reset; {a.username} was signed out everywhere.")


def cmd_tier(a):
    _confirm(f"Set {a.username} to {a.tier}")
    init_db()
    with session_scope() as db:
        u = _get(db, a.username)
        u.tier, u.tier_source = ("pro", "admin") if a.tier == "pro" else ("free", "none")
    print(f"{a.username} is now {a.tier}.")


def cmd_delete(a):
    _confirm(f"DELETE {a.username} and all their data")
    init_db()
    with session_scope() as db:
        db.delete(_get(db, a.username))
    print(f"Deleted {a.username}.")


def cmd_list(a):
    init_db()
    with session_scope() as db:
        print(f"Accounts on {_target()}:")
        for u in db.scalars(select(User).where(User.kind == "user").order_by(User.created_at)):
            since = u.created_at.strftime('%Y-%m-%d') if u.created_at else '?'
            print(f"  {u.username or '?':20} {u.tier or '?':4} {('(managed)' if u.tier_source == 'admin' else ''):10} since {since}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, takes_tier in [("team-entry", cmd_team_entry, True), ("create-user", cmd_create, True),
                                 ("reset-password", cmd_reset, False), ("set-tier", cmd_tier, True),
                                 ("delete-user", cmd_delete, False), ("list-users", cmd_list, None)]:
        sp = sub.add_parser(name)
        sp.set_defaults(fn=fn)
        if takes_tier is not None:
            sp.add_argument("username")
        if takes_tier:
            sp.add_argument("tier", nargs="?" if name != "set-tier" else None, default="pro", choices=["free", "pro"])
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
