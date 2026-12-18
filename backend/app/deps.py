"""Shared request helpers: who is signed in, who may do what, same-origin checks and rate limits."""
from __future__ import annotations

from urllib.parse import urlparse

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from . import accounts
from .config import Settings
from .database import get_db
from .errors import ApiError
from .security import same_secret

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def client_of(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limit(request: Request, name: str, key: str) -> None:
    limiter = request.app.state.limiters[name]
    if not limiter.allow(key):
        error = ApiError("too_many_requests")
        error.headers = {"Retry-After": str(limiter.retry_after(key))}
        raise error


def origin_allowed(request: Request) -> bool:
    """Browsers add an Origin header to cross-site requests. If it is not this site (or a configured one), refuse."""
    origin = request.headers.get("origin")
    if origin is None:
        return True
    if origin in settings_of(request).cors_origins:
        return True
    return urlparse(origin).netloc == request.headers.get("host", "")


def same_origin(request: Request) -> None:
    if request.method in UNSAFE and not origin_allowed(request):
        raise ApiError("origin_not_allowed")


def current_user(request: Request, db: Session = Depends(get_db)) -> accounts.Current | None:
    settings = settings_of(request)
    return accounts.load_session(db, settings, request.cookies.get(settings.session_cookie_name))


def signed_in(request: Request, current: accounts.Current | None = Depends(current_user)) -> accounts.Current:
    """A signed-in person. Anything that changes data also needs the CSRF token and a same-site origin."""
    if current is None:
        raise ApiError("not_signed_in")
    if request.method in UNSAFE:
        same_origin(request)
        sent = request.headers.get("x-csrf-token", "")
        if not sent or not same_secret(sent, current.session.csrf_token):
            raise ApiError("csrf_failed")
    return current


def writer(request: Request, current: accounts.Current = Depends(signed_in)) -> accounts.Current:
    """May post, comment, react and report: active account, address verified when the site can send mail."""
    settings = settings_of(request)
    if accounts.is_restricted(current.user):
        raise ApiError("account_restricted")
    if accounts.needs_verification(settings, current.user):
        raise ApiError("email_not_verified")
    return current


def moderator(current: accounts.Current = Depends(signed_in)) -> accounts.Current:
    if current.user.role not in ("moderator", "admin") or current.user.status != "active":
        raise ApiError("forbidden")
    return current


def admin(current: accounts.Current = Depends(signed_in)) -> accounts.Current:
    if current.user.role != "admin" or current.user.status != "active":
        raise ApiError("forbidden")
    return current
