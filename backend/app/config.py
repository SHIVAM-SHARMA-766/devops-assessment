from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://assessment:assessment@db:5432/assessment"
    redis_url: str = "redis://cache:6379/0"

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

    run_timeout_seconds: int = 10
    run_max_output_bytes: int = 64_000

    # Candidate documents: CVs, marksheets, ID. Outside the image, outside
    # anything the web server serves, and only ever handed to an admin.
    upload_dir: str = "/srv/uploads"
    upload_max_mb: int = 8
    upload_max_per_registration: int = 6

    # Brute force is an attack on an ACCOUNT, so the tight limit is per email.
    # The per-IP limit has to stay generous: 200 candidates sitting in one lab
    # share a single NAT address, and locking that out mid-exam would be an
    # outage of our own making.
    rate_limit_login_email: str = "10/60"
    rate_limit_login_ip: str = "200/60"
    rate_limit_register_ip: str = "100/300"
    rate_limit_execute: str = "30/60"

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
