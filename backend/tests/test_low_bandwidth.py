"""Low-bandwidth behaviour (manual Part XII): small pages, compressed responses, sensible caching, and nothing heavy unless asked for."""
import gzip
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_settings

FRONT = Path(__file__).resolve().parents[2] / "frontend"
PAGES = sorted(p.name for p in FRONT.glob("*.html"))

# Compressed bytes a page needs before it works: its own HTML, the stylesheets and the scripts it names. The words of the site
# (locales/en.json) are fetched once and cached. The globe library is separate and only the home page can ask for it.
PAGE_BUDGET = 40_000
LOCALE_BUDGET = 40_000


def compressed(path):
    return len(gzip.compress(path.read_bytes(), 6))


def files_of(page):
    soup = BeautifulSoup((FRONT / page).read_text(encoding="utf-8"), "html.parser")
    names = [l["href"] for l in soup.find_all("link", rel="stylesheet")] + [s["src"] for s in soup.find_all("script", src=True)]
    return [FRONT / page] + [FRONT / n for n in names]


@pytest.mark.parametrize("page", PAGES)
def test_every_page_fits_its_weight_budget(page):
    total = sum(compressed(f) for f in files_of(page))
    assert total <= PAGE_BUDGET, f"{page} needs {total} bytes compressed (budget {PAGE_BUDGET})"


def test_the_words_of_the_site_fit_their_budget():
    assert compressed(FRONT / "locales/en.json") <= LOCALE_BUDGET


@pytest.mark.parametrize("page", PAGES)
def test_no_page_names_the_globe_library_or_map_data_in_its_markup(page):
    """The 1.8 MB globe library and the map data are fetched by script, and only on the home page and only if the person's browser allows it."""
    markup = (FRONT / page).read_text(encoding="utf-8")
    assert "vendor/" not in markup and "countries-110m" not in markup


def test_only_the_globe_scripts_know_about_the_heavy_files():
    for path in (FRONT / "js").rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        if "vendor/globe.gl" in text or "countries-110m" in text:
            assert path.name in ("globe.js", "home.js", "intro.js"), path


def test_scripts_are_deferred_so_text_appears_first():
    for page in PAGES:
        soup = BeautifulSoup((FRONT / page).read_text(encoding="utf-8"), "html.parser")
        for script in soup.find_all("script", src=True):
            assert script.has_attr("defer") or script["src"] == "js/boot.js", (page, script["src"])


# --------------------------------------------------------------------------------------------- over the wire
@pytest.fixture()
def site(engine, seeded):
    return TestClient(create_app(make_settings(serve_frontend=True), engine=engine), base_url="http://testserver")


@pytest.mark.parametrize("path", ["/", "/index.html", "/css/app.css", "/js/ga.js", "/js/pages/explore.js", "/locales/en.json",
                                  "/data/countries-110m.geo.json", "/vendor/globe.gl.min.js", "/api/countries"])
def test_text_and_data_are_compressed_when_the_browser_accepts_it(site, path):
    plain = site.get(path, headers={"Accept-Encoding": "identity"})
    packed = site.get(path, headers={"Accept-Encoding": "gzip"})
    assert plain.status_code == packed.status_code == 200
    assert "content-encoding" not in plain.headers
    assert packed.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in packed.headers["vary"].lower()
    assert packed.content == plain.content            # the client decodes it; the bytes are the same
    sent = packed.headers.get("content-length")   # the length on the wire (the client already decoded the body)
    assert sent is None or int(sent) < len(plain.content) * 0.6


def test_answers_that_depend_on_who_is_signed_in_are_never_compressed(app, people):
    """Compression of secrets that sit next to text an attacker can influence is the BREACH attack; private routes stay uncompressed."""
    ada = people("Ada Reader")
    ada.new_post(title="A question about clean water", content="How do rural clinics keep supplies safe from contamination? " * 20)
    for path in ("/api/auth/me", "/api/account/export", "/api/community/posts", "/api/account/notices"):
        r = ada.get(path, headers={"Accept-Encoding": "gzip"})
        assert "content-encoding" not in r.headers, path
        assert r.headers["cache-control"] == "no-store"


def test_pages_are_checked_with_the_server_each_time_and_big_files_are_kept(site):
    for path in ("/", "/index.html", "/issues.html", "/locales/en.json", "/js/ga.js", "/css/app.css"):
        assert site.get(path).headers["cache-control"] == "no-cache", path
    for path in ("/vendor/globe.gl.min.js", "/data/countries-110m.geo.json"):
        value = site.get(path).headers["cache-control"]
        assert "public" in value and int(re.search(r"max-age=(\d+)", value).group(1)) >= 86400, path


def test_a_file_that_has_not_changed_is_answered_with_no_body(site):
    first = site.get("/js/ga.js")
    etag = first.headers["etag"]
    again = site.get("/js/ga.js", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""


def test_public_data_is_not_cached_by_the_browser_so_a_suspended_listing_vanishes_at_once(site):
    """Listings can be suspended for safety reasons. The API therefore never tells browsers or caches to keep an old list."""
    for path in ("/api/organizations", "/api/organizations/filters", "/api/countries"):
        value = site.get(path).headers.get("cache-control", "")
        assert "max-age" not in value or "max-age=0" in value, path
        assert "public" not in value, path
