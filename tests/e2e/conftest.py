"""Starts the real application (API + database + frontend) for browser tests.

Uses a throwaway SQLite file by default. Set GA_E2E_DATABASE_URL to run against MySQL/MariaDB.
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

BACKEND = Path(__file__).resolve().parents[2] / "backend"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _launch(db_url):
    """Create tables and reference data in db_url, then start the real app on a free port."""
    env = {**os.environ, "GA_DATABASE_URL": db_url, "GA_ENVIRONMENT": "development"}
    for command in ("init-db", "seed"):
        subprocess.run([sys.executable, "-m", "app.cli", command], cwd=BACKEND, env=env, check=True, capture_output=True)
    return env


def _serve(env):
    port = _free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", str(port), "--log-level", "warning"],
        cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=1)
            return url, server
        except Exception:
            time.sleep(0.2)
    server.kill()
    raise RuntimeError("server did not start: " + server.stdout.read().decode())


@pytest.fixture(scope="session")
def base_url(tmp_path_factory):
    db_url = os.environ.get("GA_E2E_DATABASE_URL") or f"sqlite:///{tmp_path_factory.mktemp('db') / 'e2e.db'}"
    url, server = _serve(_launch(db_url))
    yield url
    server.terminate()
    server.wait(timeout=10)


@pytest.fixture(scope="session")
def loaded_url(tmp_path_factory):
    """A second server whose database was filled by the REAL loader from a SIMULATED World Bank API.

    The numbers are invented test fixtures (backend/tests/worldbank_fake.py). This database exists only for
    these tests; nothing from it can reach the project's real database.
    """
    import datetime as dt

    sys.path.insert(0, str(BACKEND / "tests"))
    from sqlalchemy.orm import Session

    from app.database import make_engine
    from worldbank_fake import load_into

    db_url = f"sqlite:///{tmp_path_factory.mktemp('loaded') / 'loaded.db'}"
    env = _launch(db_url)
    engine = make_engine(db_url)
    with Session(engine) as session:
        load_into(session, today=dt.datetime.now(dt.timezone.utc).date())
    engine.dispose()
    url, server = _serve(env)
    yield url
    server.terminate()
    server.wait(timeout=10)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


INTRO_SEEN = "window.sessionStorage.setItem('ga.introSeen', '1');"
# The globe makes the driver print performance notes (software rendering in CI); they are not site problems.
GL_NOISE = "GL Driver Message"


def real_problems(page):
    return [p for p in page.problems if GL_NOISE not in p]


@pytest.fixture()
def page(browser):
    """A desktop page that has already seen the first-visit intro (tests for the intro use `fresh_page`)."""
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.add_init_script(INTRO_SEEN)
    page = context.new_page()
    page.problems = []
    page.on("console", lambda m: page.problems.append(m.text) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    yield page
    context.close()


@pytest.fixture()
def mobile(browser):
    context = browser.new_context(viewport={"width": 375, "height": 740}, has_touch=True, is_mobile=True)
    context.add_init_script(INTRO_SEEN)
    page = context.new_page()
    page.problems = []
    page.on("console", lambda m: page.problems.append(m.text) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    yield page
    context.close()


@pytest.fixture()
def make_page(browser):
    """Builds pages in separate browser contexts. By default the intro has NOT been seen (a first visit)."""
    contexts = []

    def make(init=(), **options):
        options.setdefault("viewport", {"width": 1280, "height": 800})
        context = browser.new_context(**options)
        for script in init:
            context.add_init_script(script)
        page = context.new_page()
        page.problems = []
        page.on("console", lambda m: page.problems.append(m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: page.problems.append(str(e)))
        contexts.append(context)
        return page

    yield make
    for context in contexts:
        context.close()


@pytest.fixture(scope="session")
def directory_db(tmp_path_factory):
    """Database URL of a server filled with INVENTED charity listings (backend/tests/charity_fixtures.py)."""
    import datetime as dt

    sys.path.insert(0, str(BACKEND / "tests"))
    from sqlalchemy.orm import Session

    from app.database import make_engine
    from charity_fixtures import build_directory

    db_url = f"sqlite:///{tmp_path_factory.mktemp('directory') / 'directory.db'}"
    _launch(db_url)
    engine = make_engine(db_url)
    with Session(engine) as session:
        build_directory(session, dt.datetime.now(dt.timezone.utc).date())
    engine.dispose()
    return db_url


@pytest.fixture(scope="session")
def directory_url(directory_db):
    """A running server over `directory_db`. The report limit is raised so the real endpoint can be used by
    several tests; the limit itself is tested in the backend suite."""
    env = {**os.environ, "GA_DATABASE_URL": directory_db, "GA_ENVIRONMENT": "development",
           "GA_REPORTS_PER_HOUR_PER_CLIENT": "100"}
    url, server = _serve(env)
    yield url
    server.terminate()
    server.wait(timeout=10)


# ---- Phase 5: accounts and community --------------------------------------------------------------------
COMMUNITY_PASSWORD = "Violet-Harbor-Lantern-42"  # a test password for throw-away accounts; it protects nothing real


@pytest.fixture(scope="session")
def community(tmp_path_factory):
    """A server for the account and discussion tests (see community_helpers.Site). Its database holds only
    reference data. The fast password hasher and generous rate limits are on for these tests only (the app refuses
    the hasher in production). Set GA_E2E_COMMUNITY_DATABASE_URL to run these tests on MySQL/MariaDB."""
    from community_helpers import Site

    db_url = os.environ.get("GA_E2E_COMMUNITY_DATABASE_URL") or f"sqlite:///{tmp_path_factory.mktemp('community') / 'community.db'}"
    env = _launch(db_url)
    env.update({
        "GA_INSECURE_FAST_PASSWORD_HASH": "true", "GA_REGISTRATIONS_PER_HOUR_PER_CLIENT": "1000",
        "GA_LOGINS_PER_10MIN_PER_CLIENT": "1000", "GA_POSTS_PER_HOUR_PER_USER": "1000", "GA_COMMENTS_PER_HOUR_PER_USER": "1000",
        "GA_REACTIONS_PER_HOUR_PER_USER": "1000", "GA_CONTENT_REPORTS_PER_HOUR_PER_USER": "1000",
        "GA_PRIVACY_REQUESTS_PER_DAY_PER_CLIENT": "1000", "GA_MAX_FAILED_LOGINS": "1000",
    })
    url, server = _serve(env)
    yield Site(url, env, BACKEND)
    server.terminate()
    server.wait(timeout=10)
