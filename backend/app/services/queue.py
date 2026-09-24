"""A small Redis list queue.

Deliberately not Celery/RQ: the platform has three job kinds and a single
worker process. A list plus BRPOP is the whole requirement, and it is easy to
reason about when something goes wrong at 10am on exam day.
"""

from __future__ import annotations

import json

import redis

from app.config import settings

QUEUE_KEY = "assessment:jobs"


def client() -> redis.Redis:
    return redis.from_url(settings.redis_url, decode_responses=True)


def enqueue(job_id: int) -> None:
    client().lpush(QUEUE_KEY, json.dumps({"job_id": job_id}))


def dequeue(timeout: int = 5) -> int | None:
    item = client().brpop(QUEUE_KEY, timeout=timeout)
    if not item:
        return None
    return json.loads(item[1])["job_id"]


def depth() -> int:
    try:
        return client().llen(QUEUE_KEY)
    except Exception:
        return 0
