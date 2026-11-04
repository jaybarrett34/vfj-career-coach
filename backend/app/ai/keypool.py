"""Gemini API key pool: 1..N keys, round-robin or failover, 429 cooldown, auth-failure disabling.

State is per process (each serverless instance rotates on its own). Keys never leave this
module except to construct SDK clients; logs and status() only show a fingerprint.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

log = logging.getLogger("vfj.keypool")
T = TypeVar("T")


class NoHealthyKeyError(RuntimeError):
    def __init__(self, purpose: str, retry_in_s: float | None):
        self.purpose, self.retry_in_s = purpose, retry_in_s
        msg = (
            f"No usable Gemini key for {purpose}"
            if retry_in_s is None
            else f"All Gemini keys for {purpose} are rate-limited; retry in {int(retry_in_s) + 1}s"
        )
        super().__init__(msg)


def status_of(err: BaseException) -> int | None:
    """HTTP-ish status from google-genai APIError, httpx errors, or message text."""
    for attr in ("code", "status_code", "status"):
        v = getattr(err, attr, None)
        if isinstance(v, int):
            return v
    resp = getattr(err, "response", None)
    if resp is not None and isinstance(getattr(resp, "status_code", None), int):
        return resp.status_code
    if "RESOURCE_EXHAUSTED" in str(err) or " 429" in str(err):
        return 429
    return None


@dataclass
class _Key:
    key: str
    id: str
    cool_until: float = 0.0
    disabled: bool = False


class KeyPool:
    def __init__(
        self,
        purpose: str,
        keys: list[str],
        strategy: str = "round_robin",
        cooldown_s: float = 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.purpose, self.strategy, self.cooldown_s, self._clock = purpose, strategy, cooldown_s, clock
        self._keys = [_Key(k, f"key#{i + 1}(…{k[-4:]})") for i, k in enumerate(dict.fromkeys(keys))]
        self._rr = itertools.count()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._keys)

    def _order(self) -> list[_Key]:
        n = len(self._keys)
        start = next(self._rr) % n if self.strategy == "round_robin" and n else 0
        return [self._keys[(start + i) % n] for i in range(n)]

    def _usable(self, k: _Key) -> bool:
        return not k.disabled and k.cool_until <= self._clock()

    def acquire(self) -> tuple[str, str]:
        """(key, id) of the next usable key, for callers that can't be wrapped (e.g. token minting)."""
        with self._lock:
            for k in self._order() if self._keys else []:
                if self._usable(k):
                    return k.key, k.id
        raise NoHealthyKeyError(self.purpose, self._soonest())

    def report(self, key_id: str, err: BaseException) -> None:
        code = status_of(err)
        with self._lock:
            for k in self._keys:
                if k.id == key_id:
                    if code == 429:
                        k.cool_until = self._clock() + self.cooldown_s
                    elif code in (401, 403):
                        k.disabled = True

    def call(self, fn: Callable[[str], T]) -> T:
        """Run fn(key). 429 → cool + next key; 401/403 → disable + next key; anything else raises."""
        if not self._keys:
            raise NoHealthyKeyError(self.purpose, None)
        with self._lock:
            order = self._order()
        last: BaseException | None = None
        for k in order:
            if not self._usable(k):
                continue
            try:
                return fn(k.key)
            except Exception as e:  # noqa: BLE001 - classified below
                code = status_of(e)
                if code not in (429, 401, 403):
                    raise
                self.report(k.id, e)
                last = e
                log.warning("keypool %s %s -> %s; trying next key", self.purpose, k.id, code)
        raise NoHealthyKeyError(self.purpose, self._soonest()) from last

    def _soonest(self) -> float | None:
        live = [k for k in self._keys if not k.disabled]
        if not live:
            return None
        return max(0.0, min(k.cool_until for k in live) - self._clock())

    def status(self) -> list[dict]:
        now = self._clock()
        return [
            {
                "id": k.id,
                "state": "disabled" if k.disabled else "cooling" if k.cool_until > now else "ok",
                "cools_in_s": max(0, int(k.cool_until - now)),
            }
            for k in self._keys
        ]


_pools: dict[str, KeyPool] = {}
_pools_lock = threading.Lock()


def get_pool(purpose: str) -> KeyPool:
    """Process-wide pool for TEXT / EMBED / LIVE, built from settings on first use."""
    from app.config import get_settings

    with _pools_lock:
        if purpose not in _pools:
            s = get_settings()
            _pools[purpose] = KeyPool(purpose, s.keys_for(purpose), s.gemini_key_strategy, s.gemini_key_cooldown_s)
        return _pools[purpose]
