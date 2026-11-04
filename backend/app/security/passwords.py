"""Password hashing with stdlib scrypt (no extra dependency). Format: scrypt$n$r$p$salt_hex$hash_hex."""

import hashlib
import hmac
import secrets

_N, _R, _P = 2**14, 8, 1


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${h.hex()}"


def verify_password(pw: str, stored: str | None) -> bool:
    try:
        _, n, r, p, salt, h = (stored or "").split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        # Unknown user: still burn comparable time so timing doesn't reveal which usernames exist.
        hashlib.scrypt(pw.encode(), salt=b"x" * 16, n=_N, r=_R, p=_P, dklen=32)
        return False
