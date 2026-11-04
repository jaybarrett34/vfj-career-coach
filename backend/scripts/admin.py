"""Manage dev accounts on a deployed VFJ (or local) through the locked admin API.

    export VFJ_URL=https://your-domain          # or http://localhost:8000
    export ADMIN_SECRET=...                     # the same value set in the Vercel dashboard
    uv run python scripts/admin.py create alex 'a-long-password' pro
    uv run python scripts/admin.py create sam 'another-password' free
    uv run python scripts/admin.py list
    uv run python scripts/admin.py delete alex

`create` on an existing username resets its password/tier and signs it out everywhere.
"""

import os
import sys

import httpx

url, secret = os.environ.get("VFJ_URL", "http://localhost:8000").rstrip("/"), os.environ.get("ADMIN_SECRET", "")
if len(secret) < 32:
    sys.exit("Set ADMIN_SECRET (>= 32 chars, same as the server's).")
h = {"Authorization": f"Bearer {secret}", "Origin": url}
cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "list"), sys.argv[2:]
with httpx.Client(base_url=url, headers=h, timeout=20) as c:
    if cmd == "list":
        r = c.get("/api/admin/users")
    elif cmd == "create" and len(args) >= 2:
        r = c.post("/api/admin/users", json={"username": args[0], "password": args[1], "tier": (args[2] if len(args) > 2 else "pro")})
    elif cmd == "delete" and args:
        r = c.delete(f"/api/admin/users/{args[0]}")
    else:
        sys.exit(__doc__)
    if r.status_code == 404 and cmd != "delete":
        sys.exit("404: the admin API is off (ADMIN_SECRET unset on the server) or the secret is wrong.")
    print(r.status_code, r.json())
