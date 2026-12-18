import logging

from fastapi import FastAPI
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from . import __version__
from .config import Settings
from .database import make_engine
from .deps import UNSAFE, origin_allowed
from .errors import ERRORS
from .middleware import BodyLimit, SelectiveGZip
from .ratelimit import RateLimiter
from .routers import admin, auth, community, countries, health, media, moderation, organizations, privacy, profile, sources

API_CSP = "default-src 'none'; frame-ancestors 'none'"
# globe.gl injects three small <style> blocks when it starts. Rather than allow 'unsafe-inline', the
# CSP lists the SHA-256 of exactly those blocks (plus the empty string, which Chrome checks as the
# element is created and which can style nothing). A test recomputes these from the vendored library,
# so upgrading globe.gl fails loudly until the hashes are reviewed and updated here.
GLOBE_STYLE_HASHES = (
    "47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=",  # empty style element
    "GRFgt45UbKYCV14/Fqy6H9EB3zlAwSnH4xbsYt03Q6M=",  # .scene-container .clickable
    "9xjtvxMT1ApHlgn9ohbh2FNfvK5Tqtzy94BjfXBeMSY=",  # .float-tooltip-kap
    "yfc2FhpkFR0EAy3T+zDsaAFGXSP9B3ELNvaJKDzNhkk=",  # .scene-nav-info
)
_STYLE_SRC = " ".join(["'self'"] + [f"'sha256-{h}'" for h in GLOBE_STYLE_HASHES])
PAGE_CSP = (
    f"default-src 'self'; script-src 'self'; style-src {_STYLE_SRC}; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
DOC_PATHS = {"/api/docs", "/api/openapi.json"}  # development only
# Responses that depend on who is signed in must never be stored by a browser or a shared cache.
PRIVATE_PREFIXES = ("/api/auth", "/api/account", "/api/community", "/api/moderation", "/api/admin", "/api/privacy-requests")
HOUR, DAY = 3600, 86400
# Heavy files that change only when a library is upgraded may be kept by browsers for a day. Everything else (pages, scripts, styles,
# words, photos) is checked with the server on every visit: a changed file is fetched, an unchanged one costs a short "not modified" answer.
KEEP_A_DAY = ("/vendor/", "/data/")
log = logging.getLogger("global_awareness")


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = engine or make_engine(settings.database_url)

    app = FastAPI(
        title="Global Awareness API",
        version=__version__,
        docs_url=None if settings.is_production else "/api/docs",
        openapi_url=None if settings.is_production else "/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    app.state.report_limiter = RateLimiter(settings.reports_per_hour_per_client, 3600)
    app.state.report_limiter_overall = RateLimiter(settings.reports_per_hour_overall, 3600)
    app.state.limiters = {
        "register": RateLimiter(settings.registrations_per_hour_per_client, HOUR),
        "login": RateLimiter(settings.logins_per_10min_per_client, 600),
        "token": RateLimiter(30, HOUR),  # trying verification or reset tokens
        "forgot": RateLimiter(5, HOUR),  # asking for a verification or reset e-mail
        "appeal": RateLimiter(10, DAY),
        "post": RateLimiter(settings.posts_per_hour_per_user, HOUR),
        "comment": RateLimiter(settings.comments_per_hour_per_user, HOUR),
        "reaction": RateLimiter(settings.reactions_per_hour_per_user, HOUR),
        "content_report": RateLimiter(settings.content_reports_per_hour_per_user, HOUR),
        "privacy": RateLimiter(settings.privacy_requests_per_day_per_client, DAY),
    }
    if settings.is_production and settings.insecure_fast_password_hash:
        raise RuntimeError("insecure_fast_password_hash is for automated tests only and must not be set in production")

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],  # POST only exists for anonymous listing reports
            allow_headers=["Accept", "Content-Type"],
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Account and community routes carry passwords and private text: never echo the submitted values back.
        if request.url.path.startswith(PRIVATE_PREFIXES):
            code = "request_invalid"
            fields = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
            return JSONResponse({"detail": {"code": code, "message": ERRORS[code][1], "fields": fields}}, status_code=ERRORS[code][0])
        return await request_validation_exception_handler(request, exc)

    app.add_middleware(BodyLimit, max_bytes=settings.max_request_bytes)

    @app.middleware("http")
    async def security_headers(request, call_next):
        path = request.url.path
        if request.method in UNSAFE and path.startswith("/api/") and not origin_allowed(request):
            code = "origin_not_allowed"
            response = JSONResponse({"detail": {"code": code, "message": ERRORS[code][1]}}, status_code=ERRORS[code][0])
        else:
            try:
                response = await call_next(request)
            except Exception:
                # Log what happened (the path only: never the query, body or cookies) and tell the person nothing about the inside.
                log.exception("Unhandled error on %s %s", request.method, path)
                response = JSONResponse({"detail": {"code": "server_error", "message": ERRORS["server_error"][1]}}, status_code=500)
        if not path.startswith("/api/") and response.status_code in (200, 304):
            response.headers.setdefault("Cache-Control", "public, max-age=86400" if path.startswith(KEEP_A_DAY) else "no-cache")
        if path.startswith(PRIVATE_PREFIXES):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Vary"] = "Cookie"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if path not in DOC_PATHS:
            csp = API_CSP if path.startswith("/api/") else PAGE_CSP
            response.headers.setdefault("Content-Security-Policy", csp)
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    app.add_middleware(SelectiveGZip, private_prefixes=PRIVATE_PREFIXES)

    app.include_router(health.router, prefix="/api")
    app.include_router(countries.router, prefix="/api")
    app.include_router(profile.router, prefix="/api")
    app.include_router(sources.router, prefix="/api")
    app.include_router(media.router, prefix="/api")
    app.include_router(organizations.router, prefix="/api")
    for router in (auth.router, community.router, moderation.router, admin.router, privacy.router):
        app.include_router(router, prefix="/api")

    if settings.serve_frontend and settings.frontend_dir.is_dir():
        # Mounted last so /api/* routes win. In production the frontend may be hosted
        # separately (see docs/ARCHITECTURE.md); this keeps local development to one process.
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")

    return app
