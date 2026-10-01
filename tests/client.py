"""Thin API client used by every test. Handles cookies and CSRF like a browser."""
from __future__ import annotations

import os

import httpx

BASE = os.environ.get("API_BASE", "http://127.0.0.1:8001") + "/api/v1"


class Api:
    def __init__(self) -> None:
        # No connection reuse. uvicorn closes an idle keep-alive connection
        # after five seconds, and a suite that spends longer than that running
        # a container then reuses a socket the server has already closed —
        # which surfaces as "Server disconnected without sending a response"
        # and looks exactly like the application crashing. A new connection per
        # request costs nothing on localhost and removes the whole class.
        self.http = httpx.Client(
            base_url=BASE, timeout=60.0, follow_redirects=False,
            limits=httpx.Limits(max_keepalive_connections=0))

    @property
    def csrf(self) -> str | None:
        return self.http.cookies.get("assessment_csrf")

    def _headers(self, extra: dict | None = None) -> dict:
        headers = {"X-CSRF-Token": self.csrf or ""}
        if extra:
            headers |= extra
        return headers

    def get(self, path, **kw):
        return self.http.get(path, **kw)

    def post(self, path, **kw):
        kw["headers"] = self._headers(kw.pop("headers", None))
        return self.http.post(path, **kw)

    def put(self, path, **kw):
        kw["headers"] = self._headers(kw.pop("headers", None))
        return self.http.put(path, **kw)

    def delete(self, path, **kw):
        kw["headers"] = self._headers(kw.pop("headers", None))
        return self.http.delete(path, **kw)

    # -- convenience ------------------------------------------------------- #
    def login(self, email: str, password: str, exam_code: str | None = None):
        body = {"email": email, "password": password}
        if exam_code:
            body["exam_code"] = exam_code
        return self.post("/auth/login", json=body)

    def close(self):
        self.http.close()


def admin() -> Api:
    """Log in as the bootstrap admin, tolerating the per-account rate limit.

    Every suite logs in as the same admin, so a full regression run legitimately
    trips the per-email limiter. Backing off is the honest thing to do; raising
    the limit to suit the tests would be testing a system we do not ship.
    """
    import time

    email = os.environ.get("ADMIN_EMAIL", "admin@example.com")
    password = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")
    for attempt in range(8):
        api = Api()
        resp = api.login(email, password)
        if resp.status_code == 200:
            return api
        api.close()
        if resp.status_code != 429:
            raise AssertionError(f"admin login failed: {resp.status_code} {resp.text[:300]}")
        time.sleep(8)
    raise AssertionError("admin login rate limited for too long")
