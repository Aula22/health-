from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from . import __version__
from .config import Settings
from .database import make_engine
from .ratelimit import RateLimiter
from .routers import countries, health, media, organizations, profile, sources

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

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],  # POST only exists for anonymous listing reports
            allow_headers=["Accept", "Content-Type"],
        )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        path = request.url.path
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

    app.include_router(health.router, prefix="/api")
    app.include_router(countries.router, prefix="/api")
    app.include_router(profile.router, prefix="/api")
    app.include_router(sources.router, prefix="/api")
    app.include_router(media.router, prefix="/api")
    app.include_router(organizations.router, prefix="/api")

    if settings.serve_frontend and settings.frontend_dir.is_dir():
        # Mounted last so /api/* routes win. In production the frontend may be hosted
        # separately (see docs/ARCHITECTURE.md); this keeps local development to one process.
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")

    return app
