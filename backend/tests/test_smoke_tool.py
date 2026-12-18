"""tools/smoke_test.py, the read-only check to run against a deployed site, on a real server started the way production starts it."""
import functools
import http.server
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(ROOT / "tools"))
import export_static  # noqa: E402
import smoke_test  # noqa: E402


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture()
def start(tmp_path):
    started = []

    def run(environment: str, *server_flags: str) -> str:
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("GA_")}, "GA_DATABASE_URL": f"sqlite:///{tmp_path / 'smoke.db'}", "GA_ENVIRONMENT": environment}
        for command in ("init-db", "seed"):
            subprocess.run([sys.executable, "-m", "app.cli", command], cwd=BACKEND, env=env, check=True, capture_output=True)
        port = _free_port()
        started.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", str(port),
                                         "--log-level", "warning", *server_flags], cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=1)
                return base
            except Exception:
                time.sleep(0.1)
        raise AssertionError("the server did not start")

    yield run
    for process in started:
        process.terminate()
        process.wait(timeout=10)


def failed(results):
    return [what for ok, what in results if not ok]


def test_a_site_started_like_production_passes_every_check(start):
    base = start("production", "--no-server-header")
    results = smoke_test.run(base, allow_http=True)
    assert failed(results) == [] and len(results) >= 20


def test_https_is_required_unless_the_person_says_otherwise(start):
    base = start("production", "--no-server-header")
    assert failed(smoke_test.run(base, allow_http=False)) == ["the address uses https (http)"]


def test_a_development_server_is_caught_publishing_its_documentation_and_its_name(start):
    base = start("development")
    problems = failed(smoke_test.run(base, allow_http=True))
    assert "/api/docs is not published (status 200)" in problems
    assert "/api/openapi.json is not published (status 200)" in problems
    assert "the server does not announce its software (uvicorn)" in problems


def test_an_unreachable_address_is_a_plain_error():
    with pytest.raises(OSError):
        smoke_test.run("http://127.0.0.1:1", allow_http=True)


# ---- the public website (plain files) ----------------------------------------------------------------------------------------------
class SiteHandler(http.server.SimpleHTTPRequestHandler):
    """Serves a folder like GitHub Pages: a missing file is a 404 that shows the site's own 404.html."""

    def send_error(self, code, message=None, explain=None):
        page = Path(self.directory) / "404.html"
        if code != 404 or not page.exists():
            return super().send_error(code, message, explain)
        body = page.read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def built_site(tmp_path_factory):
    """The public website built for an address on this computer, and the address."""
    port = _free_port()
    out = tmp_path_factory.mktemp("smoke-site") / "_site"
    export_static.export(out, site_url=f"http://127.0.0.1:{port}")
    return out, port


@pytest.fixture()
def serve(built_site):
    servers = []

    def run(directory=None, port=None) -> str:
        directory = directory or built_site[0]
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port or built_site[1]), functools.partial(SiteHandler, directory=str(directory)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield run
    for server in servers:
        server.shutdown()
        server.server_close()


def test_the_public_website_passes_every_check_when_it_is_served_at_the_address_it_was_built_for(serve):
    results = smoke_test.run_static(serve(), allow_http=True)
    assert failed(results) == [] and len(results) >= 20


def test_https_is_required_for_the_public_website_unless_the_person_says_otherwise(serve):
    assert failed(smoke_test.run_static(serve(), allow_http=False)) == ["the address uses https (http)"]


def test_a_site_served_at_another_address_than_it_was_built_for_is_caught(serve):
    other = serve(port=_free_port())                      # the same files, but asked for at a different address
    problems = " ".join(failed(smoke_test.run_static(other, allow_http=True)))
    assert "names its own address as canonical" in problems and "sitemap lists every page and country under this address" in problems


def test_an_account_page_left_in_the_site_is_caught(built_site, serve, tmp_path):
    copy = tmp_path / "copy"
    shutil.copytree(built_site[0], copy)
    (copy / "login.html").write_text("<html><body>Global Awareness Sign in</body></html>", encoding="utf-8")
    problems = failed(smoke_test.run_static(serve(copy), allow_http=True))
    assert "/login.html does not exist (status 200)" in problems


def test_a_site_without_its_own_404_page_is_caught(built_site, serve, tmp_path):
    copy = tmp_path / "copy"
    shutil.copytree(built_site[0], copy)
    (copy / "404.html").unlink()
    assert "a missing page gets the site's own 404 page (status 404)" in failed(smoke_test.run_static(serve(copy), allow_http=True))
