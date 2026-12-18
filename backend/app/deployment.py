"""Checks that a live deployment is configured safely (`python -m app.cli check-config`).

`create_app` already refuses the one setting that must never reach production (the fast test password hash). Everything else here is
advice that a person running the site needs in plain words, so it is a separate command that the Docker image runs before it starts
the server: an error stops the start, a warning is printed and the start goes on.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.engine import Engine, make_url

from .config import Settings

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}
SCHEMA_PRIVILEGES = {"ALL PRIVILEGES", "ALL", "CREATE", "ALTER", "DROP", "INDEX", "GRANT OPTION", "CREATE USER", "REFERENCES", "TRIGGER", "SUPER"}


@dataclass(frozen=True)
class Problem:
    level: str      # "error" stops the start, "warning" does not
    setting: str
    message: str


def check(settings: Settings) -> list[Problem]:
    problems: list[Problem] = []

    def error(setting: str, message: str) -> None:
        problems.append(Problem("error", setting, message))

    def warning(setting: str, message: str) -> None:
        problems.append(Problem("warning", setting, message))

    if not settings.is_production:
        error("GA_ENVIRONMENT", "must be 'production' on the live site (it turns on secure cookies, HSTS and hides the API documentation)")
    if settings.insecure_fast_password_hash:
        error("GA_INSECURE_FAST_PASSWORD_HASH", "is for automated tests only: it makes passwords cheap to crack. Remove it")
    if settings.cookie_secure is False:
        error("GA_COOKIE_SECURE", "is false: the sign-in cookie would travel without encryption. Remove the setting (production turns it on)")

    try:
        url = make_url(settings.database_url)
    except Exception:
        url = None
        error("GA_DATABASE_URL", "is not a valid database address")
    if url is not None:
        if url.get_backend_name() == "sqlite":
            error("GA_DATABASE_URL", "is a SQLite file. The live site needs MySQL 8.0.13+ or MariaDB 10.5+ (SQLite is for development)")
        else:
            if url.username in (None, ""):
                error("GA_DATABASE_URL", "names no database user")
            elif url.username.lower() == "root":
                error("GA_DATABASE_URL", "uses the root account. Use an account that may only SELECT, INSERT, UPDATE and DELETE (docs/SECURITY.md)")
            if not url.password:
                error("GA_DATABASE_URL", "has no password")
            if "utf8mb4" not in str(url.query.get("charset", "")).lower():
                warning("GA_DATABASE_URL", "does not say charset=utf8mb4: names and posts in many languages may not be stored correctly")

    base = urlparse(settings.public_base_url)
    if not settings.public_base_url:
        error("GA_PUBLIC_BASE_URL", "is empty: the links in confirmation and reset e-mails would be wrong. Use the site's address, for example https://www.example.org")
    elif base.scheme != "https" or (base.hostname or "") in LOCAL_HOSTS:
        error("GA_PUBLIC_BASE_URL", f"is '{settings.public_base_url}': it must be the public https address of the site")

    for origin in settings.cors_origins:
        if origin == "*" or urlparse(origin).scheme != "https":
            error("GA_CORS_ORIGINS", f"contains '{origin}': only specific https sites may be named (cookie sign-in needs the pages and the API on one site name)")

    if not settings.email_enabled:
        warning("GA_SMTP_HOST / GA_SMTP_FROM", "are not set: the site sends no e-mail, so nobody can confirm an address or reset a password")
    elif settings.smtp_security == "none" and (settings.smtp_user or settings.smtp_password) and (settings.smtp_host not in LOCAL_HOSTS):
        error("GA_SMTP_SECURITY", "is 'none' while a mail password is set: the password would travel unencrypted. Use starttls or ssl")
    if settings.smtp_security not in ("starttls", "ssl", "none"):
        error("GA_SMTP_SECURITY", f"is '{settings.smtp_security}': use starttls, ssl or none")

    if not settings.serve_frontend:
        warning("GA_SERVE_FRONTEND", "is off: the pages must come from the same site name as the API, or signing in will not work")
    if settings.max_failed_logins < 1 or settings.lockout_minutes < 1:
        error("GA_MAX_FAILED_LOGINS / GA_LOCKOUT_MINUTES", "must be at least 1")
    return problems


def database_privilege_problems(engine: Engine) -> list[Problem]:
    """Asks the database what the application account may do and warns when it can change the schema (MySQL and MariaDB only)."""
    if engine.dialect.name not in ("mysql", "mariadb"):
        return []
    with engine.connect() as connection:
        grants = [row[0] for row in connection.execute(text("SHOW GRANTS FOR CURRENT_USER()"))]
    found: set[str] = set()
    for line in grants:
        match = re.match(r"GRANT (.+?) ON ", line, re.IGNORECASE)
        if match:
            found |= {p.strip().upper() for p in re.split(r",\s*(?![^()]*\))", match.group(1))} & SCHEMA_PRIVILEGES
        if re.search(r"WITH GRANT OPTION\s*$", line, re.IGNORECASE):
            found.add("GRANT OPTION")
    if not found:
        return []
    return [Problem("warning", "database account", "may change the database structure (" + ", ".join(sorted(found)) + "). The running site needs only "
                    "SELECT, INSERT, UPDATE and DELETE: give the web application a separate account (docs/SECURITY.md section 2)")]
