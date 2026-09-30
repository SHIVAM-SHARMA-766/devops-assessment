"""Fixed-window rate limiting backed by Redis, with a safe in-memory fallback."""

from __future__ import annotations

import time

import redis

from app.config import settings

_redis: redis.Redis | None = None
_memory: dict[str, tuple[int, float]] = {}


def get_redis() -> redis.Redis | None:
    global _redis
    if _redis is None:
        try:
            _redis = redis.from_url(settings.redis_url, decode_responses=True)
            _redis.ping()
        except Exception:
            _redis = None
    return _redis


def parse(spec: str) -> tuple[int, int]:
    limit, _, window = spec.partition("/")
    return int(limit), int(window)


def hit(key: str, spec: str) -> bool:
    """Return True if the call is allowed.

    An empty spec is no limit at all. That is a real setting rather than an
    oversight: the per-IP limits ship off, because the address they would count
    is an exam hall's NAT and the people behind it are the ones sitting the
    paper.
    """
    if not (spec or "").strip() or spec.strip() in {"0", "off", "none"}:
        return True
    limit, window = parse(spec)
    client = get_redis()
    if client is not None:
        try:
            bucket = f"rl:{key}:{int(time.time()) // window}"
            count = client.incr(bucket)
            if count == 1:
                client.expire(bucket, window)
            return count <= limit
        except Exception:
            pass  # fall through to memory

    now = time.time()
    count, started = _memory.get(key, (0, now))
    if now - started >= window:
        count, started = 0, now
    count += 1
    _memory[key] = (count, started)
    return count <= limit


def reset(key: str) -> None:
    client = get_redis()
    if client is not None:
        try:
            for k in client.scan_iter(f"rl:{key}:*"):
                client.delete(k)
        except Exception:
            pass
    _memory.pop(key, None)
