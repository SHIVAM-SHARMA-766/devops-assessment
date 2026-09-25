"""A small Redis list queue, in two lanes.

Deliberately not Celery/RQ: the platform has three job kinds and a single
worker process. A list plus BRPOP is the whole requirement, and it is easy to
reason about when something goes wrong at 10am on exam day.

Two lanes, because the jobs are not alike. Starting a sandbox is a docker API
call that takes a fraction of a second; compiling and running Java against ten
test cases takes ten. One lane meant a candidate opening a terminal waited
behind whatever code three other people had just submitted, and what they saw
for those thirty seconds was the word "connecting".
"""

from __future__ import annotations

import json

import redis

from app.config import settings

LANES = {
    "default": "assessment:jobs",       # run, grade — seconds each
    "sandbox": "assessment:jobs:sandbox",  # start, reset — milliseconds each
}

# The original key, kept as the default lane so a queue that already has items
# in it when this ships is still drained.
QUEUE_KEY = LANES["default"]


def client() -> redis.Redis:
    return redis.from_url(settings.redis_url, decode_responses=True)


def enqueue(job_id: int, lane: str = "default") -> None:
    client().lpush(LANES[lane], json.dumps({"job_id": job_id}))


def dequeue(timeout: int = 5, lane: str = "default") -> int | None:
    item = client().brpop(LANES[lane], timeout=timeout)
    if not item:
        return None
    return json.loads(item[1])["job_id"]


def depth(lane: str = "default") -> int:
    try:
        return client().llen(LANES[lane])
    except Exception:
        return 0
