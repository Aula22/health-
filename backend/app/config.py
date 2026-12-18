from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_FRONTEND_DIR = BACKEND_DIR.parent / "frontend"


class Settings(BaseSettings):
    """Configuration comes from GA_* environment variables or backend/.env.

    Secrets (database password etc.) live only in the environment, never in code.
    """

    model_config = SettingsConfigDict(env_file=".env", env_prefix="GA_", extra="ignore")

    environment: str = "development"
    database_url: str = "sqlite:///./global_awareness_dev.db"
    cors_origins: list[str] = []
    serve_frontend: bool = True
    frontend_dir: Path = DEFAULT_FRONTEND_DIR
    reports_per_hour_per_client: int = 5
    reports_per_hour_overall: int = 200

    # --- accounts and community (Phase 5) ---
    insecure_fast_password_hash: bool = False  # tests only: the app refuses to start with this in production
    session_lifetime_days: int = 14
    session_idle_days: int = 7
    cookie_secure: bool | None = None  # None = on in production, off for local http
    public_base_url: str = ""  # used in e-mail links, e.g. https://www.example.org
    smtp_host: str = ""  # empty = this server sends no e-mail (verification and password reset are then unavailable)
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""  # a secret: environment only
    smtp_from: str = ""
    smtp_security: str = "starttls"  # starttls | ssl | none
    registrations_per_hour_per_client: int = 5
    logins_per_10min_per_client: int = 30
    posts_per_hour_per_user: int = 6
    comments_per_hour_per_user: int = 30
    reactions_per_hour_per_user: int = 120
    content_reports_per_hour_per_user: int = 20
    privacy_requests_per_day_per_client: int = 3
    max_request_bytes: int = 131072  # largest accepted body of an API write; the longest post is 10,000 characters
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def secure_cookies(self) -> bool:
        return self.is_production if self.cookie_secure is None else self.cookie_secure

    @property
    def session_cookie_name(self) -> str:
        # The __Host- prefix makes browsers refuse the cookie unless it is Secure, host-only and Path=/.
        return "__Host-ga_session" if self.secure_cookies else "ga_session"
