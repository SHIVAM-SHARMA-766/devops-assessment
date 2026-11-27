from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://assessment:assessment@db:5432/assessment"
    redis_url: str = "redis://cache:6379/0"

    # If set, /metrics requires this as a bearer token, so the scrape endpoint
    # is not readable by anyone who reaches the edge. Empty leaves it open,
    # which is fine when only an internal Prometheus on the app network scrapes
    # the api service directly.
    metrics_token: str = ""

    secret_key: str = "dev-only-not-for-production"
    # Separate from secret_key: rotating session keys should not invalidate
    # every already-planted practical flag.
    flag_secret: str = "dev-only-not-for-production"

    access_token_minutes: int = 60 * 12
    cookie_secure: bool = False
    cookie_name: str = "assessment_session"
    csrf_cookie_name: str = "assessment_csrf"

    cors_origins: str = "http://localhost:5173"

    admin_email: str = "admin@example.com"
    admin_password: str = "change-me"

    sandbox_network: str = "assessment_sandbox"
    sandbox_subnet: str = "172.31.0.0/16"
    sandbox_idle_seconds: int = 900
    sandbox_mem_mb: int = 256
    sandbox_cpus: float = 0.5
    sandbox_pids: int = 128
    # The most lab containers allowed to run at once. A full host queues the
    # next candidate's machine instead of piling another container on until it
    # OOMs — the candidate waits rather than the host falling over. 0 disables
    # the cap. This is the capacity knob: raise it when the host is bigger, or
    # when lab starts are spread across more than one worker node.
    sandbox_max_concurrent: int = 50
    # Warm pool. How many spare lab containers to keep booted and waiting PER
    # image a live exam is using, so a candidate opening a lab is handed a
    # machine that is already up instead of waiting for one to start. 0 is off
    # (the default — no behaviour change). Warm containers count against
    # sandbox_max_concurrent like any other, so the pool never pushes total
    # containers past the cap; size it with the cap and the host's memory in
    # mind (each warm container holds sandbox_mem_mb).
    sandbox_warm_pool: int = 0

    # Which worker node this process is, and how to reach the others' terminals.
    # See docs/adr-0001. A lab is reachable only from the node that created it;
    # the worker stamps that node's id on the session, and the terminal proxy
    # routes to it. One node (the default "local") means every lab is local and
    # this is exactly today's behaviour — the remote branch is never taken.
    #
    # node_terminal_edges maps another node's id to the ws base URL of its
    # terminal forwarder, which proxies on to ttyd for a container on that node.
    # The contract is {base}/ws/{internal_host}. Empty until a second node
    # exists; a session on a node with no edge here is closed with a clear error
    # rather than left hanging.
    node_id: str = "local"
    node_terminal_edges: dict[str, str] = {}

    run_timeout_seconds: int = 10
    run_max_output_bytes: int = 64_000

    # Candidate documents: CVs, marksheets, ID. Outside the image, outside
    # anything the web server serves, and only ever handed to an admin.
    upload_dir: str = "/srv/uploads"
    upload_max_mb: int = 8
    upload_max_per_registration: int = 6

    # Brute force is an attack on an ACCOUNT, so the limit that matters is per
    # email — and it costs a shared address nothing, because every candidate has
    # their own.
    rate_limit_login_email: str = "10/60"

    # The per-IP limits are OFF, because an exam hall is one address. Two
    # hundred candidates behind a college's NAT made roughly five hundred
    # requests between them in the first few minutes, against a hundred per five
    # minutes — so the limiter's own success case was half the room locked out
    # of an exam that had already started. Blank means no limit; set a spec like
    # "200/60" if this ever faces the open internet rather than a hall.
    rate_limit_login_ip: str = ""
    rate_limit_register_ip: str = ""

    # Per candidate, not per address: this one stops somebody hammering Run,
    # and a lab full of people sharing an address is not that.
    rate_limit_execute: str = "30/60"

    # DEBUG adds library noise; INFO is one line per request plus whatever
    # the application says deliberately.
    log_level: str = "INFO"

    # What a browser uses to find a route to the other browser. A hall where
    # the invigilator and the candidates are on one network needs none of it —
    # they find each other directly — so this is allowed to be empty, and an
    # installation with no way out should set it that way rather than waiting
    # for a server it cannot reach.
    stun_urls: str = "stun:stun.l.google.com:19302"

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
