"""Security checks that look at the whole API at once (manual Part XIII, Phase 6).

The per-feature tests (passwords, lockout, CSRF, screening, moderation limits) live next to those features. This file asks the
questions that cut across them: does every route have a deliberate access rule, can a planted cookie be used, does anything
outside the frontend folder get served, do error pages leak, are big bodies refused, and so on.
"""
import re
import subprocess
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import models
from app.main import create_app
from app.routers import admin, auth, community, countries, health, media, moderation, organizations, privacy, profile, sources
from tests.conftest import Person, make_settings

ROOT = Path(__file__).resolve().parents[2]
ROUTERS = (health, countries, profile, sources, media, organizations, auth, community, moderation, admin, privacy)
LEVELS = ("admin", "moderator", "writer", "signed_in", "current_user")  # strongest first; no guard at all means public


def code(response):
    return response.json()["detail"]["code"]


def _guards(dependant, found):
    for sub in dependant.dependencies:
        found.add(getattr(sub.call, "__name__", ""))
        _guards(sub, found)


def all_routes():
    rows = {}
    for module in ROUTERS:
        for route in module.router.routes:
            if not isinstance(route, APIRoute):
                continue
            found = set()
            _guards(route.dependant, found)
            level = next((g for g in LEVELS if g in found), "public")
            for method in route.methods:
                rows[(method, "/api" + route.path)] = level
    return rows


# What each route is meant to require. A new route must be added here on purpose; the test below fails until it is.
#   public       anyone, including visitors
#   current_user anyone; signed-in people may see a little more (their own held posts, their own reactions)
#   signed_in    needs an account, even a suspended one (so people can still read notices, appeal and delete their account)
#   writer       an account that may write: active, and address confirmed when the site can send mail
#   moderator    moderators and administrators
#   admin        administrators only
INTENDED = {
    ("GET", "/api/health"): "public", ("GET", "/api/countries"): "public", ("GET", "/api/countries/{code}"): "public",
    ("GET", "/api/countries/{code}/profile"): "public", ("GET", "/api/indicators"): "public", ("GET", "/api/compare"): "public",
    ("GET", "/api/sources"): "public", ("GET", "/api/media/intro"): "public",
    ("GET", "/api/organizations"): "public", ("GET", "/api/organizations/filters"): "public", ("GET", "/api/organizations/{slug}"): "public",
    ("POST", "/api/organizations/{slug}/reports"): "public",   # anonymous on purpose: reports must need no account
    ("GET", "/api/auth/me"): "current_user", ("POST", "/api/auth/register"): "public", ("POST", "/api/auth/login"): "public",
    ("POST", "/api/auth/logout"): "signed_in", ("POST", "/api/auth/verify-email"): "public",
    ("POST", "/api/auth/resend-verification"): "signed_in", ("POST", "/api/auth/forgot-password"): "public",
    ("POST", "/api/auth/reset-password"): "public",
    ("POST", "/api/account/display-name"): "signed_in", ("POST", "/api/account/password"): "signed_in",
    ("POST", "/api/account/email"): "signed_in", ("POST", "/api/account/sign-out-everywhere"): "signed_in",
    ("POST", "/api/account/delete"): "signed_in", ("GET", "/api/account/export"): "signed_in",
    ("GET", "/api/account/notices"): "signed_in", ("POST", "/api/account/appeals"): "signed_in",
    ("GET", "/api/community/categories"): "public", ("GET", "/api/community/posts"): "current_user",
    ("GET", "/api/community/posts/{post_id}"): "current_user", ("POST", "/api/community/posts"): "writer",
    ("PUT", "/api/community/posts/{post_id}"): "writer", ("DELETE", "/api/community/posts/{post_id}"): "signed_in",
    ("POST", "/api/community/posts/{post_id}/comments"): "writer", ("PUT", "/api/community/comments/{comment_id}"): "writer",
    ("DELETE", "/api/community/comments/{comment_id}"): "signed_in",
    ("PUT", "/api/community/{kind}/{item_id}/reaction"): "writer", ("DELETE", "/api/community/{kind}/{item_id}/reaction"): "signed_in",
    ("POST", "/api/community/{kind}/{item_id}/reports"): "writer",
    ("GET", "/api/moderation/queue"): "moderator", ("POST", "/api/moderation/content/{kind}/{item_id}/action"): "moderator",
    ("POST", "/api/moderation/reports/{report_id}/resolve"): "moderator", ("POST", "/api/moderation/users/{user_id}/sanction"): "moderator",
    ("GET", "/api/moderation/appeals"): "moderator", ("POST", "/api/moderation/appeals/{appeal_id}/decide"): "moderator",
    ("GET", "/api/moderation/actions"): "moderator",
    ("GET", "/api/admin/overview"): "admin", ("GET", "/api/admin/health"): "admin", ("GET", "/api/admin/users"): "admin",
    ("GET", "/api/admin/users/{user_id}"): "admin", ("POST", "/api/admin/users/{user_id}/role"): "admin",
    ("GET", "/api/admin/organizations"): "admin", ("POST", "/api/admin/organizations/{slug}/status"): "admin",
    ("POST", "/api/admin/organizations/{slug}/checks"): "admin", ("GET", "/api/admin/listing-reports"): "admin",
    ("POST", "/api/admin/listing-reports/{report_id}"): "admin", ("GET", "/api/admin/privacy-requests"): "admin",
    ("POST", "/api/admin/privacy-requests/{request_id}"): "admin", ("GET", "/api/admin/audit"): "admin",
    ("GET", "/api/admin/data-review"): "admin", ("POST", "/api/privacy-requests"): "public",
}


def fill(path):
    path = path.replace("{kind}", "post").replace("{code}", "KE")
    return re.sub(r"\{[a-z_]+\}", "1", path)


# --------------------------------------------------------------------------------- every route has a deliberate rule
def test_every_route_has_an_intended_access_rule_and_no_more_or_less():
    assert all_routes() == INTENDED


def test_the_only_open_write_routes_are_the_ones_that_must_be_anonymous_or_start_an_account():
    open_writes = {(m, p) for (m, p), level in INTENDED.items() if level == "public" and m != "GET"}
    assert open_writes == {
        ("POST", "/api/organizations/{slug}/reports"), ("POST", "/api/auth/register"), ("POST", "/api/auth/login"),
        ("POST", "/api/auth/verify-email"), ("POST", "/api/auth/forgot-password"), ("POST", "/api/auth/reset-password"),
        ("POST", "/api/privacy-requests"),
    }


def test_visitors_ordinary_members_and_moderators_get_exactly_the_access_intended(app, people, visitor):
    member, mod = people("Ada Reader"), people("Kind Reviewer", role="moderator")
    for (method, path), level in INTENDED.items():
        if level in ("public", "current_user"):
            continue
        url = fill(path)
        sent = {"json": {}} if method in ("POST", "PUT") else {}
        assert visitor.call(method, url, **sent).status_code == 401, (method, path)
        if level in ("moderator", "admin"):
            assert member.call(method, url, **sent).status_code == 403, (method, path)
        if level == "admin":
            assert mod.call(method, url, **sent).status_code == 403, (method, path)


@pytest.mark.parametrize("method,path", sorted(k for k in INTENDED if k[0] != "GET"))
def test_no_state_changing_route_accepts_another_site_as_origin(app, method, path):
    """The origin check sits in front of every route, so a page on another site cannot make a browser change anything."""
    client = TestClient(app, base_url="http://testserver")
    r = client.request(method, fill(path), json={}, headers={"Origin": "https://evil.example.net"})
    assert r.status_code == 403 and code(r) == "origin_not_allowed"


# ------------------------------------------------------------------------------------------- sessions
def test_a_planted_cookie_is_never_adopted_at_sign_in(app, people):
    """Session fixation: an attacker who sets a cookie value in a victim's browser learns nothing from the victim signing in."""
    ada = people("Ada Reader")
    victim = Person(app, "Ada Reader", email=ada.email)
    planted = "attacker-chosen-value"
    victim.client.cookies.set("ga_session", planted, domain="testserver.local")
    assert victim.login().status_code == 200
    assert victim.client.cookies.get("ga_session") not in (None, planted)
    attacker = TestClient(app, base_url="http://testserver")
    attacker.cookies.set("ga_session", planted)
    assert attacker.get("/api/auth/me").json()["user"] is None


def test_a_copied_cookie_stops_working_when_the_person_signs_out(app, people):
    ada = people("Ada Reader")
    stolen = ada.client.cookies.get("ga_session")
    thief = TestClient(app, base_url="http://testserver")
    thief.cookies.set("ga_session", stolen)
    assert thief.get("/api/auth/me").json()["user"] is not None
    assert ada.post("/api/auth/logout").status_code in (200, 204)
    assert thief.get("/api/auth/me").json()["user"] is None


def test_the_session_cookie_cannot_be_read_by_scripts_or_sent_from_other_sites(app):
    person = Person(app, "Ada Reader")
    r = person.client.post("/api/auth/register", json={"email": person.email, "password": person.password,
                                                      "display_name": person.name, "accept_terms": True})
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "path=/" in header
    assert "domain=" not in header   # host-only: not shared with sibling sub-domains


def test_a_password_never_appears_in_any_response(app, people):
    ada = people("Ada Reader")
    for path in ("/api/auth/me", "/api/account/export", "/api/account/notices"):
        body = ada.get(path).text
        assert ada.password not in body and "argon2" not in body.lower() and "password_hash" not in body, path


# --------------------------------------------------------------------------------------------- injection
INJECTIONS = ["' OR '1'='1", "'; DROP TABLE users; --", "1 UNION SELECT NULL, NULL --", "\" OR \"\"=\"", "%' OR 1=1 --", "\\", "%", "_", "\x00",
              "' || (SELECT 1) || '", "admin'--", "${jndi:ldap://x}", "{{7*7}}", "<script>alert(1)</script>", "../../etc/passwd"]


@pytest.mark.parametrize("payload", INJECTIONS)
def test_query_parameters_are_data_never_code(app, engine, payload):
    client = TestClient(app, base_url="http://testserver", raise_server_exceptions=False)
    for path, name in [("/api/countries", "q"), ("/api/organizations", "q"), ("/api/organizations", "country"), ("/api/organizations", "issue"),
                       ("/api/organizations", "status"), ("/api/compare", "countries"), ("/api/compare", "indicator"),
                       ("/api/community/posts", "category"), ("/api/community/posts", "q")]:
        r = client.get(path, params={name: payload})
        assert r.status_code < 500, (path, name, payload, r.status_code)
        assert "Traceback" not in r.text and "sqlalchemy" not in r.text.lower() and "syntax" not in r.text.lower()
    from sqlalchemy import inspect
    assert set(models.Base.metadata.tables) <= set(inspect(engine).get_table_names())   # nothing was dropped


def test_a_search_made_of_sql_matches_nothing_instead_of_everything(app):
    client = TestClient(app, base_url="http://testserver")
    everything = client.get("/api/countries", params={"limit": 300}).json()["total"]
    assert everything > 200
    for payload in ("' OR '1'='1", "%' OR 1=1 --", "x' OR ''='"):
        assert client.get("/api/countries", params={"q": payload}).json()["total"] == 0


def test_text_with_markup_comes_back_as_json_text_that_browsers_will_not_run(app, people):
    ada = people("Ada Reader")
    r = ada.new_post(title="A <b>bold</b> question", content='Does <script>alert("x")</script> belong in a post about clean water?')
    assert r.status_code in (200, 201), r.text
    for path in ("/api/community/posts", "/api/auth/me", "/api/account/export"):
        response = ada.get(path)
        assert response.headers["content-type"].startswith("application/json")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "default-src 'none'" in response.headers["content-security-policy"]


def test_no_api_route_ever_answers_with_html(app, people):
    ada = people("Ada Reader")
    for path in ("/api/health", "/api/countries", "/api/countries/KE", "/api/organizations", "/api/community/posts", "/api/does-not-exist"):
        assert "text/html" not in ada.get(path).headers.get("content-type", ""), path


# ----------------------------------------------------------------------------- what the server hands out
@pytest.fixture()
def site(engine, seeded):
    return TestClient(create_app(make_settings(serve_frontend=True), engine=engine), base_url="http://testserver")


TRAVERSAL = ["/../backend/app/config.py", "/%2e%2e/backend/app/config.py", "/..%2fbackend%2fapp%2fconfig.py", "/%2e%2e%2f%2e%2e%2fetc/passwd",
             "/....//....//etc/passwd", "/.git/config", "/.env", "/backend/.env", "/locales/../../backend/app/config.py",
             "/js/..%5c..%5cbackend%5capp%5cconfig.py", "/%00.html", "/index.html%00.txt"]


@pytest.mark.parametrize("path", TRAVERSAL)
def test_nothing_outside_the_frontend_folder_is_served(site, path):
    r = site.get(path)
    assert r.status_code in (400, 404), (path, r.status_code)
    for secret in ("class Settings", "root:x:", "DATABASE_URL", "[core]"):
        assert secret not in r.text


def test_the_frontend_folder_holds_only_public_files():
    """Everything in this folder is served to anyone. No source maps, notes, databases, secrets or review material."""
    banned = {".env", ".db", ".sqlite", ".map", ".py", ".md", ".sql", ".log", ".bak", ".pem", ".key", ".zip", ".ini", ".cfg"}
    found = [p for p in (ROOT / "frontend").rglob("*") if p.is_file() and (p.suffix.lower() in banned or p.name.startswith("."))]
    assert not found, found


def test_every_kind_of_response_carries_the_security_headers(site, app):
    api = TestClient(app, base_url="http://testserver")
    responses = [site.get("/"), site.get("/index.html"), site.get("/js/ga.js"), site.get("/css/app.css"), site.get("/nope.html"),
                 api.get("/api/health"), api.get("/api/nope"), api.get("/api/countries", params={"limit": 0}), api.post("/api/auth/login", json={}),
                 api.request("DELETE", "/api/countries")]
    for r in responses:
        assert r.headers["x-content-type-options"] == "nosniff", r.url
        assert r.headers["x-frame-options"] == "DENY", r.url
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"], r.url
        assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin", r.url
        assert "camera=()" in r.headers["permissions-policy"], r.url


def test_page_policy_allows_no_inline_script_no_eval_and_no_other_hosts(site):
    csp = site.get("/").headers["content-security-policy"]
    directives = dict(part.strip().split(" ", 1) for part in csp.split(";") if part.strip())
    assert directives["script-src"] == "'self'"
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "http:" not in csp and "*" not in csp and "https:" not in csp
    for name in ("default-src", "connect-src", "img-src", "font-src"):
        assert directives[name].split()[0] == "'self'", name
    assert directives["object-src"] == "'none'" and directives["base-uri"] == "'self'" and directives["form-action"] == "'self'"


def test_the_site_makes_no_request_to_any_other_host_from_its_own_files():
    """Every script, style and page under frontend/ names only this site (links people click are the only exception)."""
    pattern = re.compile(r"""(?:src|href)=["'](https?:)?//|fetch\(\s*["']https?:|url\(\s*["']?https?:|@import\s+["']?https?:""")
    for path in (ROOT / "frontend").rglob("*"):
        if path.suffix in (".js", ".css") and "vendor" not in path.parts:
            assert not pattern.search(path.read_text(encoding="utf-8")), path
    for path in (ROOT / "frontend").glob("*.html"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=[\"']https?:", text), path


# --------------------------------------------------------------------------------------- errors and size
def test_an_internal_error_shows_nothing_about_the_inside(engine, seeded, monkeypatch):
    import app.routers.countries as countries_router
    monkeypatch.setattr(countries_router, "fold", lambda value: (_ for _ in ()).throw(RuntimeError("secret detail /srv/app/config.py")))
    client = TestClient(create_app(make_settings(), engine=engine), base_url="http://testserver", raise_server_exceptions=False)
    r = client.get("/api/countries", params={"q": "kenya"})
    assert r.status_code == 500
    assert "secret detail" not in r.text and "Traceback" not in r.text and "/srv/app" not in r.text
    assert r.headers["x-content-type-options"] == "nosniff"


def test_documentation_pages_and_the_schema_are_not_published_in_production(engine, seeded):
    prod = TestClient(create_app(make_settings(environment="production", insecure_fast_password_hash=False), engine=engine), base_url="https://testserver")
    for path in ("/api/docs", "/api/openapi.json", "/api/redoc"):
        assert prod.get(path).status_code == 404, path
    assert "max-age=" in prod.get("/api/health").headers["strict-transport-security"]


def test_an_oversized_request_is_refused_before_it_is_read(app, people):
    ada = people("Ada Reader")
    big = {"title": "A question about water", "content": "x" * 400_000, "category": "global_healthcare"}
    r = ada.post("/api/community/posts", big)
    assert r.status_code == 413 and code(r) == "payload_too_large"
    assert r.headers["x-content-type-options"] == "nosniff"
    anonymous = TestClient(app, base_url="http://testserver")
    r = anonymous.post("/api/privacy-requests", json={"kind": "access", "contact": "a@example.org", "details": "y" * 400_000})
    assert r.status_code == 413
    # an ordinary post at the site's own limits is still welcome
    ok = ada.new_post(title="A question about water", content=" ".join(f"w{i}" for i in range(1700)))   # about 9,000 characters
    assert ok.status_code in (200, 201), ok.text


def test_a_body_sent_in_chunks_without_a_length_is_still_limited(app, people):
    ada = people("Ada Reader")

    def pieces():
        for _ in range(60):
            yield b'{"title":"t","content":"' + b"x" * 5000 + b'"}'

    r = ada.client.post("/api/community/posts", content=pieces(), headers={"X-CSRF-Token": ada.csrf, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_a_huge_declared_length_is_refused_even_by_a_route_that_never_reads_a_body(app, people):
    """The declared length is judged first, so a route that ignores its body cannot be used to push bytes at the server."""
    ada = people("Ada Reader")
    r = ada.client.post("/api/auth/logout", content=b"x" * 400_000, headers={"X-CSRF-Token": ada.csrf})
    assert r.status_code == 413 and code(r) == "payload_too_large"
    assert ada.get("/api/auth/me").json()["user"] is not None, "the refused request must not have signed anybody out"


# ------------------------------------------------------------------------------------------------ repo
def _tracked_files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [ROOT / name for name in out if name]


def test_no_secret_key_material_is_committed():
    patterns = [r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY", r"ghp_[A-Za-z0-9]{30,}", r"github_pat_[A-Za-z0-9_]{30,}", r"AKIA[0-9A-Z]{16}",
                r"xox[baprs]-[A-Za-z0-9-]{10,}", r"sk-[A-Za-z0-9]{32,}", r"AIza[0-9A-Za-z_-]{35}"]
    for path in _tracked_files():
        if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".zip") or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in patterns:
            assert not re.search(pattern, text), f"{path.relative_to(ROOT)} looks like it holds a secret ({pattern})"


def test_environment_files_are_not_committed_except_the_example():
    names = [p.name for p in _tracked_files()]
    assert not [n for n in names if n.startswith(".env") and n != ".env.example"]
    assert not [n for n in names if n.endswith((".db", ".sqlite", ".sqlite3"))]
