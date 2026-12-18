"""The site on a slow or metered connection, in a real browser (manual Part XII).

The network is slowed with Chromium's own throttling (about 400 kbit/s and 400 ms round trip, a poor mobile link) and the bytes
that really crossed the wire are counted, so compression and caching are tested as a visitor would meet them.
"""
import re

import pytest
from playwright.sync_api import expect

from conftest import INTRO_SEEN

SLOW = {"offline": False, "latency": 400, "downloadThroughput": 50_000, "uploadThroughput": 25_000}   # bytes per second
SAVE_DATA = "Object.defineProperty(navigator, 'connection', {value: {saveData: true, effectiveType: '4g'}, configurable: true});"
SLOW_2G = "Object.defineProperty(navigator, 'connection', {value: {saveData: false, effectiveType: '2g'}, configurable: true});"


@pytest.fixture()
def slow_page(browser):
    """Yields (page, bytes_so_far, urls). The page starts with an empty cache each time."""
    context = browser.new_context(viewport={"width": 390, "height": 800})
    context.add_init_script(INTRO_SEEN)
    page = context.new_page()
    cdp = context.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", SLOW)
    total, urls = [0], []
    cdp.on("Network.loadingFinished", lambda event: total.__setitem__(0, total[0] + event["encodedDataLength"]))
    page.on("request", lambda request: urls.append(request.url))
    yield page, (lambda: total[0]), urls
    context.close()


def test_the_country_list_arrives_fast_and_small_on_a_slow_link(slow_page, base_url):
    page, bytes_so_far, _ = slow_page
    page.goto(f"{base_url}/explore.html")
    expect(page.locator(".country-list a").first).to_be_visible(timeout=20_000)
    assert bytes_so_far() < 90_000, f"{bytes_so_far()} bytes crossed the wire"


@pytest.mark.parametrize("path", ["issues.html", "help.html", "search.html?q=water", "about.html", "community.html", "login.html"])
def test_other_pages_are_light_too(slow_page, base_url, path):
    page, bytes_so_far, _ = slow_page
    page.goto(f"{base_url}/{path}")
    expect(page.get_by_role("heading", level=1).first).to_be_visible(timeout=20_000)
    page.wait_for_load_state("networkidle")
    assert bytes_so_far() < 80_000, f"{path}: {bytes_so_far()} bytes crossed the wire"


def test_a_second_visit_asks_the_server_only_whether_anything_changed(browser, base_url):
    context = browser.new_context()
    context.add_init_script(INTRO_SEEN)
    page = context.new_page()
    cdp = context.new_cdp_session(page)
    cdp.send("Network.enable")
    page.goto(f"{base_url}/issues.html")
    page.wait_for_load_state("networkidle")
    sizes = []
    cdp.on("Network.loadingFinished", lambda event: sizes.append(event["encodedDataLength"]))
    page.reload()
    page.wait_for_load_state("networkidle")
    assert sum(sizes) < 8_000, f"a repeat visit moved {sum(sizes)} bytes"
    context.close()


@pytest.mark.parametrize("script", [SAVE_DATA, SLOW_2G], ids=["data-saver", "2g"])
def test_data_saver_and_2g_do_not_download_the_globe_or_start_the_intro(browser, base_url, script):
    context = browser.new_context(viewport={"width": 390, "height": 800})
    context.add_init_script(script)             # a first visit: the intro has not been seen
    page = context.new_page()
    urls = []
    page.on("request", lambda request: urls.append(request.url))
    page.goto(f"{base_url}/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert not [u for u in urls if "vendor/globe" in u or "countries-110m" in u], urls
    expect(page.locator("#intro")).to_be_hidden()
    expect(page.get_by_role("button", name="Load the interactive globe")).to_be_visible()
    expect(page.locator("#globe-note")).to_contain_text("The globe is paused to save data.")
    context.close()


def test_asking_for_the_globe_downloads_it_only_then(browser, base_url):
    context = browser.new_context(viewport={"width": 390, "height": 800})
    context.add_init_script(SAVE_DATA)
    page = context.new_page()
    urls = []
    page.on("request", lambda request: urls.append(request.url))
    page.goto(f"{base_url}/")
    page.wait_for_load_state("networkidle")
    assert not [u for u in urls if "vendor/globe" in u]
    page.get_by_role("button", name="Load the interactive globe").click()
    page.wait_for_function("window.GAGlobe !== undefined")
    expect(page.locator("#globe canvas")).to_be_attached(timeout=30_000)
    assert [u for u in urls if "vendor/globe" in u]
    context.close()
