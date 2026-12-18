"""Behind a reverse proxy the application must tell visitors apart by their real address, and must not believe anyone else about it.

The Docker setup starts uvicorn with `--proxy-headers --forwarded-allow-ips <the proxy's address>`. These tests start a real uvicorn
process the same way and send real requests, because the behaviour lives in how the server and the application are put together.
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).resolve().parent.parent
LIMIT = 2


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture()
def server(tmp_path):
    started = []

    def start(forwarded_allow_ips: str) -> str:
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("GA_")},
               "GA_DATABASE_URL": f"sqlite:///{tmp_path / 'proxy.db'}", "GA_SERVE_FRONTEND": "false",
               "GA_INSECURE_FAST_PASSWORD_HASH": "true", "GA_LOGINS_PER_10MIN_PER_CLIENT": str(LIMIT)}
        subprocess.run([sys.executable, "-m", "app.cli", "init-db"], cwd=BACKEND, env=env, check=True, capture_output=True)
        port = _free_port()
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", str(port),
                                    "--proxy-headers", "--forwarded-allow-ips", forwarded_allow_ips],
                                   cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started.append(process)
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                    return base
            except httpx.HTTPError:
                time.sleep(0.1)
        raise AssertionError("the server did not start")

    yield start
    for process in started:
        process.terminate()
        process.wait(timeout=10)


def attempt(base: str, visitor: str) -> int:
    return httpx.post(base + "/api/auth/login", json={"email": "nobody@example.org", "password": "Wrong-Password-99"},
                      headers={"X-Forwarded-For": visitor}, timeout=5).status_code


def test_a_trusted_proxy_lets_each_visitor_have_their_own_limit(server):
    base = server("127.0.0.1")       # the proxy is the machine that connects
    assert [attempt(base, "203.0.113.5") for _ in range(LIMIT)] == [401] * LIMIT
    assert attempt(base, "203.0.113.5") == 429                 # this visitor used theirs up...
    assert attempt(base, "203.0.113.77") == 401                # ...and a different visitor is not punished for it


def test_an_address_claimed_by_anyone_but_the_trusted_proxy_is_ignored(server):
    base = server("10.255.255.254")  # the machine that connects (127.0.0.1) is not the trusted proxy
    assert [attempt(base, "203.0.113.5"), attempt(base, "203.0.113.6")] == [401, 401]
    assert attempt(base, "203.0.113.7") == 429                 # changing the claimed address does not reset the limit


def test_a_forged_first_address_in_the_chain_does_not_buy_a_fresh_limit(server):
    """A proxy appends the address it saw to the end of the chain, so only the last address that is not a trusted proxy is believed."""
    base = server("127.0.0.1")
    assert [attempt(base, f"10.{n}.0.1, 198.51.100.1") for n in range(LIMIT)] == [401] * LIMIT   # a different forged first address each time
    assert attempt(base, "10.99.0.1, 198.51.100.1") == 429                                         # the real one (last) ran out
    assert attempt(base, "10.99.0.1, 198.51.100.2") == 401                                         # another real visitor is unaffected
