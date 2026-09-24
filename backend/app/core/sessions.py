"""Server-side session revocation.

The session token is a JWT, so it is valid until it expires no matter what the
browser does with the cookie. Deleting the cookie is not logging out if the
token was ever copied. Logout therefore records the token's session id in a
denylist with a TTL equal to the token's remaining life.
"""

from __future__ import annotations

from app.config import settings
from app.core.rate_limit import get_redis

PREFIX = "revoked_sid:"
_memory: set[str] = set()


def revoke(session_id: str, ttl_seconds: int | None = None) -> None:
    ttl = ttl_seconds or settings.access_token_minutes * 60
    client = get_redis()
    if client is not None:
        try:
            client.setex(f"{PREFIX}{session_id}", max(ttl, 1), "1")
            return
        except Exception:
            pass
    _memory.add(session_id)


def is_revoked(session_id: str) -> bool:
    client = get_redis()
    if client is not None:
        try:
            return client.exists(f"{PREFIX}{session_id}") == 1
        except Exception:
            pass
    return session_id in _memory
