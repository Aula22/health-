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


@pytest.fixture(scope="session")
def base_url(tmp_path_factory):
    db_url = os.environ.get("GA_E2E_DATABASE_URL") or f"sqlite:///{tmp_path_factory.mktemp('db') / 'e2e.db'}"
    env = {**os.environ, "GA_DATABASE_URL": db_url, "GA_ENVIRONMENT": "development"}
    for command in ("init-db", "seed"):
        subprocess.run([sys.executable, "-m", "app.cli", command], cwd=BACKEND, env=env, check=True, capture_output=True)
    port = _free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", str(port), "--log-level", "warning"],
        cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=1)
            break
        except Exception:
            time.sleep(0.2)
    else:
        server.kill()
        raise RuntimeError("server did not start: " + server.stdout.read().decode())
    yield url
    server.terminate()
    server.wait(timeout=10)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


INTRO_SEEN = "window.localStorage.setItem('ga.introSeen', '1');"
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
