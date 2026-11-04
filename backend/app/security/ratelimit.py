"""Fixed-window rate limits keyed by (bucket, user-or-IP). Upstash REST when configured,
otherwise in-memory (per instance — fine for dev and as a soft limit)."""

from __future__ import annotations

import threading
import time

import httpx
from fastapi import HTTPException, Request

from app.config import get_settings

# bucket → (limit per window by tier, window seconds). None = not allowed / not limited here.
LIMITS: dict[str, tuple[dict[str, int], int]] = {
    "resume.ingest": ({"guest": 5, "free": 20, "pro": 40}, 3600),
    "resume.match": ({"guest": 5, "free": 20, "pro": 40}, 3600),
    "jobs.search": ({"guest": 30, "free": 60, "pro": 120}, 3600),
    "jobs.rank": ({"pro": 20}, 3600),
    "interview.turn": ({"pro": 200}, 3600),
    "interview.token": ({"pro": 6}, 3600),
    "interview.score": ({"pro": 10}, 3600),
    "help.chat": ({"free": 30, "pro": 60}, 3600),
    "auth.login": ({"guest": 20, "free": 20, "pro": 20}, 3600),
    "auth.email": ({"guest": 5, "free": 5, "pro": 5}, 3600),
    "admin": ({"pro": 30}, 3600),
}


def client_ip(request: Request) -> str:
    # Vercel sets x-forwarded-for; the first hop is the client. Locally fall back to the socket.
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() or request.headers.get("x-real-ip") or
            (request.client.host if request.client else "unknown"))


class _Memory:
    def __init__(self):
        self._hits: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def incr(self, key: str, window: int) -> int:
        now = time.time()
        with self._lock:
            n, start = self._hits.get(key, (0, now))
            if now - start >= window:
                n, start = 0, now
            n += 1
            self._hits[key] = (n, start)
            if len(self._hits) > 50_000:  # crude bound
                self._hits.clear()
            return n


class _Upstash:
    def __init__(self, url: str, token: str):
        self._c = httpx.Client(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=2.0)

    def incr(self, key: str, window: int) -> int:
        slot = int(time.time() // window)
        k = f"rl:{key}:{slot}"
        r = self._c.post("/pipeline", json=[["INCR", k], ["EXPIRE", k, str(window)]])
        r.raise_for_status()
        return int(r.json()[0]["result"])


_backend: _Memory | _Upstash | None = None


def _get_backend():
    global _backend
    if _backend is None:
        s = get_settings()
        _backend = (
            _Upstash(s.upstash_redis_rest_url, s.upstash_redis_rest_token)
            if s.upstash_redis_rest_url and s.upstash_redis_rest_token
            else _Memory()
        )
    return _backend


def hit(request: Request, bucket: str, tier: str, user_id: str | None) -> None:
    """Raise 429 when over the limit. Counts per user AND per IP (stops cookie-clearing resets)."""
    limits, window = LIMITS[bucket]
    limit = limits.get(tier)
    if limit is None:
        raise HTTPException(402 if tier != "guest" else 401, "Not available on your plan.")
    keys = [f"{bucket}:ip:{client_ip(request)}"] + ([f"{bucket}:u:{user_id}"] if user_id else [])
    try:
        over = any(_get_backend().incr(k, window) > limit * (3 if ":ip:" in k else 1) for k in keys)
    except Exception:
        return  # limiter outage must not take the site down
    if over:
        raise HTTPException(429, "Slow down a bit — try again in a few minutes.", headers={"Retry-After": "300"})
