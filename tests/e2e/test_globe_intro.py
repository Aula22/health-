"""Browser tests for the home-page globe, the country finder and the first-visit intro.

Photo data and images in this file are labelled TEST FIXTURES served through route mocks. They are not
real photographs and never touch the database; the database-to-API chain is covered in backend/tests/test_media.py.
"""
import base64
import hashlib
import json
import re
import struct
import zlib

import pytest
from playwright.sync_api import expect

from conftest import INTRO_SEEN, real_problems

SLOW = 20000  # software-rendered WebGL can take a few seconds to start
FAST_TOUR = "window.GA_CONFIG = {introTimeScale: 10};"  # the reel and the tour run 10 times faster
NO_WEBGL = "HTMLCanvasElement.prototype.getContext = function () { return null; };"
SAVE_DATA = "Object.defineProperty(navigator, 'connection', {value: {saveData: true}, configurable: true});"
TAGLINE = "Global Awareness towards causes that matter"
IN_ORDER = "window.GA_INTRO_RANDOM = function () { return 0.999999; };"  # the intro shuffles which photographs it shows; this keeps a list in the order given


@pytest.fixture()
def make_page(make_page):
    """Every page here keeps the fixture photographs in the order the test gave them (the shuffle itself is tested separately)."""
    def make(init=(), **options):
        return make_page(init=[IN_ORDER, *init], **options)
    return make


def png(width=64, height=48, rgb=(90, 120, 130)):
    row = b"\x00" + bytes(rgb) * width
    raw = zlib.compress(row * height)
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


FIXTURE_PNG = png()


def fixture_photo(n, iso="KE", name="Kenya", **overrides):
    photo = {
        "slug": f"test-{n}", "url": f"media/test-photo-{n}.png", "caption": f"TEST FIXTURE caption {n}",
        "alt_text": f"TEST FIXTURE image {n}", "credit": "Test Fixture Credit",
        "license_name": "CC BY 2.0", "license_url": "https://creativecommons.org/licenses/by/2.0/",
        "source_url": "https://commons.wikimedia.org/wiki/File:Example.jpg", "taken_year": 2012,
        "theme": "water", "country_iso2": iso, "country_name": name,
    }
    photo.update(overrides)
    return photo


PHOTOS = [fixture_photo(1, "CD", "Congo (the Democratic Republic of the)"), fixture_photo(2, "IN", "India"), fixture_photo(3, "KE", "Kenya")]


def mock_photos(page, photos, status=200, broken=()):
    page.route("**/api/media/intro", lambda r: r.fulfill(status=status, content_type="application/json", body=json.dumps(photos)))

    def image(route):
        name = route.request.url.rsplit("/", 1)[1]
        if name in broken:
            route.fulfill(status=404, body="")
        else:
            route.fulfill(status=200, content_type="image/png", body=FIXTURE_PNG)
    page.route("**/media/test-photo-*", image)


def open_home(page, base_url):
    page.goto(base_url + "/")


def pov(page):
    return page.evaluate("() => window.GA.globe.world.pointOfView()")


def settled_pov(page, timeout_ms=20000):  # software rendering can manage only ~5 frames a second, and the camera's glide is per frame
    """The camera position once it has stopped moving (software rendering makes tweens slow and uneven)."""
    last, waited = None, 0
    while waited < timeout_ms:
        page.wait_for_timeout(250)
        waited += 250
        now = pov(page)
        if last is not None and all(abs(now[k] - last[k]) < 0.01 for k in ("lat", "lng", "altitude")):
            return now
        last = now
    raise AssertionError(f"camera never settled: {last}")


def wait_for_globe(page):
    expect(page.locator(".globe-controls")).to_be_visible(timeout=SLOW)
    expect(page.locator("#globe canvas")).to_have_count(1)


# =============================================================================================
# The globe on the home page
# =============================================================================================

def test_globe_draws_and_the_finder_lists_every_country(page, base_url):
    total = page.request.get(base_url + "/api/countries?limit=300").json()["total"]
    open_home(page, base_url)
    wait_for_globe(page)
    expect(page.locator("#globe-country option")).to_have_count(total + 1)  # + the placeholder
    expect(page.locator("#globe")).to_have_attribute("role", "group")
    assert real_problems(page) == []


def test_clicking_a_country_on_the_globe_opens_its_profile(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    page.locator("#globe-country").select_option(label="Kenya")
    expect(page.locator("#finder-status")).to_have_text("Kenya is highlighted on the globe.")
    page.wait_for_timeout(1300)  # the globe turns to Kenya
    box = page.locator("#globe").bounding_box()
    point = page.evaluate("() => window.GA.globe.screenPoint('KE')")
    x, y = box["x"] + point["x"], box["y"] + point["y"]
    page.mouse.move(x - 4, y - 4)
    page.mouse.move(x, y, steps=3)
    expect(page.locator(".globe-tip")).to_have_text("Kenya")  # hover label
    page.mouse.click(x, y)
    expect(page).to_have_url(re.compile(r"country\.html\?code=KE$"))
    expect(page.get_by_role("heading", level=1)).to_have_text("Kenya")


def test_dragging_the_globe_does_not_open_a_country_and_stops_the_spin(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    page.locator("#globe-country").select_option(label="Kenya")
    page.wait_for_timeout(1300)
    box = page.locator("#globe").bounding_box()
    point = page.evaluate("() => window.GA.globe.screenPoint('KE')")
    x, y = box["x"] + point["x"], box["y"] + point["y"]
    before = pov(page)["lng"]
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 90, y + 10, steps=8)
    page.mouse.up()
    page.wait_for_timeout(500)
    assert "country.html" not in page.url
    assert abs(pov(page)["lng"] - before) > 5  # it did rotate
    assert page.evaluate("() => window.GA.globe.isRotating()") is False
    expect(page.locator("[data-globe=pause]")).to_have_text("Resume rotation")


def test_finder_selects_highlights_and_opens_the_profile(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    page.locator("#globe-country").select_option(label="Kenya")
    assert page.evaluate("() => window.GA.globe.getSelected()") == "KE"
    page.get_by_role("button", name="Open profile").click()
    expect(page).to_have_url(re.compile(r"country\.html\?code=KE$"))
    expect(page.get_by_role("heading", level=1)).to_have_text("Kenya")


def test_finder_is_honest_about_countries_too_small_to_draw(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    page.locator("#globe-country").select_option(label="Malta")
    expect(page.locator("#finder-status")).to_have_text("Malta is too small to draw on this globe. Use Open profile to continue.")
    page.get_by_role("button", name="Open profile").click()
    expect(page).to_have_url(re.compile(r"code=MT$"))
    expect(page.get_by_role("heading", level=1)).to_have_text("Malta")


def test_finder_asks_for_a_choice_instead_of_doing_nothing(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    page.get_by_role("button", name="Open profile").click()
    expect(page.locator("#finder-status")).to_have_text("Choose a country first.")
    expect(page.locator("#globe-country")).to_be_focused()
    assert "country.html" not in page.url


def test_globe_controls_work_from_the_keyboard(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    pause = page.locator("[data-globe=pause]")
    pause.focus()
    page.keyboard.press("Enter")
    expect(pause).to_have_text("Resume rotation")
    assert page.evaluate("() => window.GA.globe.isRotating()") is False
    page.keyboard.press("Enter")
    expect(pause).to_have_text("Pause rotation")
    assert page.evaluate("() => window.GA.globe.isRotating()") is True
    pause.click()  # stop the spin so positions can be compared

    start = settled_pov(page)
    page.locator("[data-globe=right]").focus()
    page.keyboard.press("Enter")
    after = settled_pov(page)
    assert abs((after["lng"] - start["lng"]) - 25) < 0.5

    page.locator("[data-globe=up]").focus()
    page.keyboard.press("Space")
    up = settled_pov(page)
    assert abs((up["lat"] - after["lat"]) - 20) < 0.5

    page.locator("[data-globe=zoomin]").focus()
    page.keyboard.press("Enter")
    closer = settled_pov(page)
    assert closer["altitude"] < up["altitude"]
    page.locator("[data-globe=zoomout]").focus()
    page.keyboard.press("Enter")
    assert abs(settled_pov(page)["altitude"] - up["altitude"]) < 0.02


def test_every_globe_control_has_a_name_and_is_a_real_button(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    buttons = page.locator(".globe-controls button")
    assert buttons.count() == 7
    for button in buttons.all():
        assert button.inner_text().strip()
        assert button.evaluate("b => b.tagName") == "BUTTON"


def test_globe_is_not_the_only_way_in_it_can_be_skipped(page, base_url):
    open_home(page, base_url)
    wait_for_globe(page)
    page.locator("#globe-title").click()  # a click sets where the next Tab press starts from
    page.keyboard.press("Tab")
    expect(page.get_by_role("link", name="Skip the globe")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"#after-globe$"))


def test_reduced_motion_means_no_spin_and_no_pause_button(make_page, base_url):
    page = make_page(init=[INTRO_SEEN], reduced_motion="reduce")
    open_home(page, base_url)
    wait_for_globe(page)
    assert page.evaluate("() => window.GA.globe.isRotating()") is False
    expect(page.locator("[data-globe=pause]")).to_be_hidden()
    page.wait_for_timeout(600)
    start = pov(page)
    page.wait_for_timeout(600)
    assert pov(page) == start  # nothing moves by itself
    page.locator("[data-globe=left]").click()  # but the person can still move it
    assert abs(pov(page)["lng"] - start["lng"]) > 20


# ---- fallbacks ------------------------------------------------------------------------------

def test_without_webgl_the_finder_and_browse_link_still_work(make_page, base_url):
    page = make_page(init=[INTRO_SEEN, NO_WEBGL])
    open_home(page, base_url)
    expect(page.locator("#globe-note")).to_have_text(
        "The 3D globe is not available on this device or connection. Use the country finder below, or browse the full list.")
    expect(page.locator("#globe")).to_be_hidden()
    expect(page.locator("#globe-finder")).to_be_visible()
    page.locator("#globe-country").select_option(label="Kenya")
    expect(page.locator("#finder-status")).to_have_text("")  # nothing to highlight, nothing to claim
    page.get_by_role("button", name="Open profile").click()
    expect(page).to_have_url(re.compile(r"code=KE$"))
    assert real_problems(page) == []


def test_if_the_globe_script_fails_to_load_people_are_told_and_can_continue(make_page, base_url):
    page = make_page(init=[INTRO_SEEN])
    page.route("**/vendor/globe.gl.min.js", lambda r: r.abort())
    open_home(page, base_url)
    expect(page.locator("#globe-note")).to_have_text(
        "The globe could not be loaded. Use the country finder below, or browse the full list.", timeout=SLOW)
    page.locator("#globe-country").select_option(label="Kenya")
    page.get_by_role("button", name="Open profile").click()
    expect(page).to_have_url(re.compile(r"code=KE$"))


def test_if_the_boundary_data_fails_to_load_people_are_told_and_can_continue(make_page, base_url):
    page = make_page(init=[INTRO_SEEN])
    page.route("**/data/countries-110m.geo.json", lambda r: r.fulfill(status=500, body="nope"))
    open_home(page, base_url)
    expect(page.locator("#globe-note")).to_contain_text("The globe could not be loaded", timeout=SLOW)
    expect(page.locator("#globe-finder")).to_be_visible()


def test_data_saver_waits_for_the_person_to_ask_for_the_globe(make_page, base_url):
    page = make_page(init=[SAVE_DATA])
    requested = []
    page.on("request", lambda r: requested.append(r.url) if "globe.gl" in r.url or "countries-110m" in r.url else None)
    open_home(page, base_url)
    expect(page.locator("#globe-note")).to_contain_text("The globe is paused to save data.")
    expect(page.locator("#intro")).to_be_hidden()  # the intro is not forced on a metered connection
    page.wait_for_timeout(800)
    assert requested == []  # nothing heavy downloaded yet
    page.get_by_role("button", name="Load the interactive globe").click()
    wait_for_globe(page)
    assert any("globe.gl" in url for url in requested)
    page.get_by_role("button", name="Replay the intro").click()  # the intro stays available on request
    expect(page.locator("#intro")).to_be_visible()


# ---- small screens --------------------------------------------------------------------------

def test_globe_page_fits_a_small_phone_and_targets_are_large_enough(make_page, base_url):
    page = make_page(init=[INTRO_SEEN], viewport={"width": 320, "height": 640}, has_touch=True, is_mobile=True)
    open_home(page, base_url)
    expect(page.locator("#globe canvas")).to_have_count(0)  # below the fold: nothing heavy is downloaded yet
    page.locator("#globe").scroll_into_view_if_needed()
    wait_for_globe(page)
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0
    canvas = page.locator("#globe canvas").bounding_box()
    assert canvas["x"] >= 0 and canvas["x"] + canvas["width"] <= 320
    for button in page.locator(".globe-controls button").all():
        assert button.bounding_box()["height"] >= 44
    assert page.locator("#globe").evaluate("g => getComputedStyle(g).touchAction") == "none"  # a drag rotates, it does not scroll


# =============================================================================================
# The first-visit intro: an automatic tour (one full turn of the globe, photographs on it, then the home page)
# =============================================================================================

STORAGE_BLOCKED = ("Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked'); }});"
                   "Object.defineProperty(window, 'sessionStorage', {get() { throw new Error('blocked'); }});")
WATCH_ENDING = ("window.__sawEnding = false;"
                "new MutationObserver(() => { const i = document.getElementById('intro');"
                " if (i && i.classList.contains('is-ending')) window.__sawEnding = true; })"
                ".observe(document, {subtree: true, attributes: true, attributeFilter: ['class']});")


def status(page):
    return page.evaluate("() => window.GAIntro ? window.GAIntro.status() : null")


def wait_for_mode(page, mode, timeout_ms=SLOW):
    waited = 0
    while waited < timeout_ms:
        current = status(page)
        if current and current["mode"] == mode:
            return current
        page.wait_for_timeout(200)
        waited += 200
    raise AssertionError(f"intro never reached mode {mode!r}: {status(page)}")


def wait_for_modes(page, modes, timeout_ms=SLOW):
    waited = 0
    while waited < timeout_ms:
        current = status(page)
        if current and current["mode"] in modes:
            return current
        page.wait_for_timeout(200)
        waited += 200
    raise AssertionError(f"intro never reached any of {modes}: {status(page)}")


def to_tour(page):
    """From wherever the intro is (reel or tour), get to the tour: the reel is skipped through a test hook."""
    if wait_for_modes(page, ("reel", "tour"))["mode"] == "reel":
        page.evaluate("() => window.GAIntro._skipReel()")
    return wait_for_mode(page, "tour")


def start_tour(page, base_url, photos=PHOTOS, paused=True):
    """Open the home page as a first visit and get to the globe tour. The photo reel that plays first is skipped
    through a test hook (it has its own tests below), so these tests do not each wait for a 15 second reel."""
    mock_photos(page, photos)
    open_home(page, base_url)
    current = to_tour(page)
    if paused:
        page.get_by_role("button", name="Pause animation").click()
    return current


def seek(page, seconds):
    page.evaluate("(t) => window.GAIntro._seek(t)", seconds)


def seek_dwell(page, k):
    """Jump to the middle of the k-th photograph's rest (in the order the tour visits them)."""
    d = status(page)["dwells"][k]
    seek(page, (d["t0"] + d["t1"]) / 2)
    return d


def visit_all(page):
    """Move the camera over every photograph once. The globe library only puts a pin on the page once it has
    been in view, so DOM checks on pins start here; the tour does this by itself as it turns."""
    for k in range(len(status(page)["dwells"])):
        seek_dwell(page, k)
        page.wait_for_timeout(300)
    seek(page, 0)


def active_card(page):
    return page.locator(".intro-card.is-active")


def lng_step(a, b):
    return (b - a) % 360


def test_first_visit_starts_an_automatic_tour_in_a_modal_dialog(make_page, base_url):
    page = make_page(init=[FAST_TOUR])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    dialog = page.get_by_role("dialog", name=TAGLINE)
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("aria-modal", "true")
    expect(page.locator("#intro-skip")).to_be_focused()
    for selector in ("header", "main", "footer"):
        assert page.evaluate(f"() => document.querySelector('{selector}').inert") is True, selector
    expect(page.locator("#intro-globe canvas")).to_have_count(1, timeout=SLOW)
    current = to_tour(page)
    assert current["photos"] == 3
    assert page.locator(".intro-card").count() == 3
    # It is a tour, not a slideshow: nothing to click through, nothing that must be pressed to get to the site.
    for gone in ("#intro-enter", "#intro-next", "#intro-prev", "#intro-counter"):
        assert page.locator(gone).count() == 0, gone
    expect(page.get_by_role("button", name=re.compile("Pause animation|Play animation"))).to_be_visible()
    assert real_problems(page) == []


def test_the_camera_turns_east_through_exactly_one_full_turn(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    duration = status(page)["duration"]
    assert duration > 0
    seek(page, 0)
    first = status(page)["pov"]["lng"]
    last, travelled = first, 0.0
    for step in range(1, 41):
        seek(page, duration * step / 40)
        now = status(page)["pov"]["lng"]
        delta = lng_step(last, now)
        assert delta < 180, (step, last, now)  # always a small step east, never a jump or a turn back
        travelled += delta
        last = now
    assert abs(travelled - 360) < 1.5, travelled  # one full turn, no more and no less
    assert lng_step(first, last) < 1.5 or lng_step(last, first) < 1.5  # and back where it started


@pytest.mark.parametrize("stops", [
    [],
    [{"lat": 0, "lng": 10}],
    [{"lat": 22, "lng": 79}] * 3,
    [{"lat": 22, "lng": 79}, {"lat": 0, "lng": 38}, {"lat": -3, "lng": 24}],
    [{"lat": 10, "lng": 170}, {"lat": 5, "lng": -175}, {"lat": -20, "lng": 178}],     # either side of the date line
    [{"lat": 0, "lng": lng} for lng in (0, 60, 120, 180, -120, -60)],                 # the busiest, evenly spread tour
    [{"lat": 80, "lng": 30}, {"lat": -80, "lng": -30}],                               # polar countries stay in view
    [{"lat": 0, "lng": 10}, {"lat": 0, "lng": 20}, {"lat": 0, "lng": 358}],           # bunched either side of 0 degrees
], ids=["none", "one", "same-country-x3", "three", "date-line", "six-spread", "polar", "bunched"])
def test_the_camera_path_is_one_continuous_eastward_turn(page, base_url, stops):
    page.goto(base_url + "/")
    expect(page.locator(".globe-controls")).to_be_visible(timeout=SLOW)
    plan = page.evaluate("(s) => window.GAIntro._plan(s)", stops)
    segs = plan["segments"]
    assert plan["end"] - plan["start"] == 360
    assert segs[0]["t0"] == 0 and segs[0]["lng0"] == plan["start"] and segs[-1]["lng1"] == plan["end"]
    for a, b in zip(segs, segs[1:]):
        assert abs(a["t1"] - b["t0"]) < 1e-9 and abs(a["lng1"] - b["lng0"]) < 1e-9, (a, b)  # no jumps
    for s in segs:
        assert s["lng1"] >= s["lng0"] and s["t1"] > s["t0"]  # only ever eastward, always taking time
        assert -35 <= s["lat0"] <= 35 and -35 <= s["lat1"] <= 35 or not stops  # never aims at a pole
    assert abs(plan["duration"] - segs[-1]["t1"]) < 1e-9
    dwells = [s for s in segs if s["kind"] == "dwell"]
    assert len(dwells) == len(stops) and sorted(plan["order"]) == list(range(len(stops)))
    for d in dwells:
        wanted = stops[d["stop"]]["lng"]
        assert 0 <= (d["lng0"] - wanted) % 360 <= 2 * len(stops) + 0.01, (d, wanted)  # rests on its own country
    assert plan["duration"] < 20  # the globe's turn is a short part of the intro (it never rests on more than three photographs)
    if stops:  # it starts inside the widest empty stretch, so there is a real approach to the first photograph and a real turn after the last
        # (with six photographs 60 degrees apart the widest stretch is 60, half of it is 30, less the 2 degrees the last rest drifts)
        assert segs[0]["kind"] == "move" and segs[0]["lng1"] - segs[0]["lng0"] >= 25, segs[0]
        assert segs[-1]["kind"] == "move" and segs[-1]["lng1"] - segs[-1]["lng0"] >= 25, segs[-1]


def test_the_tour_timing_can_be_sped_up_for_tests_and_nothing_else(make_page, base_url):
    normal = make_page()
    normal.goto(base_url + "/")
    fast = make_page(init=["window.GA_CONFIG = {introTimeScale: 4};"])
    fast.goto(base_url + "/")
    stops = [{"lat": 22, "lng": 79}, {"lat": 0, "lng": 38}]
    a = normal.evaluate("(s) => window.GAIntro._plan(s)", stops)
    b = fast.evaluate("(s) => window.GAIntro._plan(s)", stops)
    assert abs(a["duration"] / b["duration"] - 4) < 1e-6
    assert (a["start"], a["end"], a["order"]) == (b["start"], b["end"], b["order"])


def test_photographs_are_visited_in_the_order_the_globe_reaches_them(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    # Congo (23.7E), then Kenya (37.9E), then India (79.6E): the order of the globe's turn, not the order of the list.
    assert status(page)["order"] == [0, 2, 1]
    for k, expected in enumerate(["TEST FIXTURE caption 1", "TEST FIXTURE caption 3", "TEST FIXTURE caption 2"]):
        seek_dwell(page, k)
        expect(active_card(page)).to_have_count(1)
        expect(active_card(page).locator(".intro-caption")).to_have_text(expected)
    seek(page, 0)
    expect(active_card(page)).to_have_count(0)  # between photographs the globe simply turns


def test_each_photograph_is_credited_licensed_and_linked_while_it_is_showing(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    seek_dwell(page, 0)  # Congo
    card = active_card(page)
    expect(card).to_be_visible()
    expect(card.locator("img")).to_have_attribute("alt", "TEST FIXTURE image 1")
    expect(card.locator(".intro-caption")).to_have_text("TEST FIXTURE caption 1")
    expect(card.locator(".intro-meta")).to_have_text("Congo (the Democratic Republic of the) · taken 2012 · Photo: Test Fixture Credit")
    license_link = card.get_by_role("link", name=re.compile("License: CC BY 2.0"))
    expect(license_link).to_have_attribute("href", "https://creativecommons.org/licenses/by/2.0/")
    expect(license_link).to_have_attribute("target", "_blank")
    assert "noopener" in license_link.get_attribute("rel")
    expect(license_link).to_contain_text("(opens in a new tab)")
    expect(card.get_by_role("link", name=re.compile("View original"))).to_have_attribute("href", re.compile("^https://commons"))
    expect(card.get_by_role("link", name=re.compile("Open the Congo"))).to_have_attribute("href", "country.html?code=CD")
    # Only the photograph on show is visible, so only its links can be reached.
    assert page.locator(".intro-card:visible").count() == 1
    assert real_problems(page) == []


def test_a_screen_reader_is_told_about_each_photograph_once(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    live = page.locator("#intro-live")
    expect(live).to_have_attribute("role", "status")
    expect(live).to_have_text("")
    seek_dwell(page, 0)
    expect(live).to_have_text("Photo 1 of 3. Congo (the Democratic Republic of the). TEST FIXTURE caption 1")
    seek_dwell(page, 2)
    expect(live).to_have_text("Photo 3 of 3. India. TEST FIXTURE caption 2")
    visit_all(page)
    assert page.locator(".intro-pin[aria-hidden=true]").count() == 3  # the pins repeat the cards, so they stay silent
    assert page.locator(".intro-pin a, .intro-pin button").count() == 0


def test_every_photograph_is_pinned_on_the_globe_and_the_one_showing_is_marked(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    assert status(page)["pins"] == 3
    visit_all(page)
    pins = page.locator(".intro-pin")
    expect(pins).to_have_count(3)
    srcs = {pins.nth(i).locator("img").get_attribute("src") for i in range(3)}
    assert srcs == {f"media/test-photo-{n}.png" for n in (1, 2, 3)}
    assert page.locator(".intro-pin.is-active").count() == 0
    seek_dwell(page, 1)  # Kenya
    expect(page.locator(".intro-pin.is-active")).to_have_count(1)
    page.wait_for_timeout(1200)  # the globe slides aside while a photograph is showing
    canvas = page.locator("#intro-globe canvas").bounding_box()
    pin = page.locator(".intro-pin.is-active .intro-pin-dot").bounding_box()
    assert abs((pin["x"] + pin["width"] / 2) - (canvas["x"] + canvas["width"] / 2)) < 40  # the camera is on that country
    assert abs((pin["y"] + pin["height"] / 2) - (canvas["y"] + canvas["height"] / 2)) < 60
    assert pin["width"] >= 30  # big enough to recognise the picture
    seek(page, 0)  # looking at the far side of the world: the pins are not drawn floating over empty sky
    page.wait_for_timeout(600)
    shown = page.locator(".intro-pin .intro-pin-dot:visible").count()
    assert shown == 0, shown


def test_the_globe_makes_room_for_the_photograph_and_gives_it_back(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    holder = page.locator(".intro-globe-holder")
    page.wait_for_timeout(1200)
    resting = holder.bounding_box()["x"]
    seek_dwell(page, 0)
    page.wait_for_timeout(1500)
    assert holder.bounding_box()["x"] < resting - 100  # slid left to leave the right-hand side for the photograph
    card = active_card(page).bounding_box()
    globe = page.locator("#intro-globe canvas").bounding_box()
    assert card["x"] >= 0 and card["x"] + card["width"] <= 1280 and card["y"] >= 0 and card["y"] + card["height"] <= 800
    seek(page, 0)
    page.wait_for_timeout(1500)
    assert abs(holder.bounding_box()["x"] - resting) < 2


def test_the_progress_bar_follows_the_whole_intro_reel_and_tour_together(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)  # the reel was skipped, so the bar already shows the reel as done
    current = status(page)
    duration, reel = current["duration"], current["reel"]["duration"]

    def width():
        return float(page.evaluate("() => document.getElementById('intro-progress').style.width").rstrip("%"))

    seek(page, 0)
    assert abs(width() - 100 * reel / (reel + duration)) < 0.2
    seek(page, duration / 2)
    assert abs(width() - 100 * (reel + duration / 2) / (reel + duration)) < 0.2
    seek(page, duration)
    assert width() == 100
    assert page.locator(".intro-progress[aria-hidden=true]").count() == 1  # decoration only


def test_pause_freezes_the_tour_and_play_carries_on(make_page, base_url):
    page = make_page()
    start_tour(page, base_url, paused=False)
    expect(page.get_by_role("button", name="Pause animation")).to_be_visible()
    assert page.evaluate("() => window.GAIntro.isPlaying()") is True
    page.get_by_role("button", name="Pause animation").click()
    expect(page.get_by_role("button", name="Play animation")).to_be_visible()
    assert page.evaluate("() => window.GAIntro.isPlaying()") is False
    frozen = status(page)
    page.wait_for_timeout(1500)
    after = status(page)
    assert after["t"] == frozen["t"] and after["pov"] == frozen["pov"]
    page.get_by_role("button", name="Play animation").click()
    page.wait_for_timeout(1500)
    assert status(page)["t"] > frozen["t"]


def test_the_tour_ends_by_itself_fades_out_and_hands_over_to_the_home_page(make_page, base_url):
    page = make_page(init=[FAST_TOUR, WATCH_ENDING])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_visible()
    expect(page.locator("#intro")).to_be_hidden(timeout=40000)  # nobody pressed anything
    assert page.evaluate("() => window.__sawEnding") is True  # it faded rather than cutting away
    assert page.evaluate("() => document.documentElement.classList.contains('intro-open')") is False
    for selector in ("header", "main", "footer"):
        assert page.evaluate(f"() => document.querySelector('{selector}').inert") is False, selector
    expect(page.locator("main h1")).to_be_focused()
    expect(page.get_by_role("heading", level=1, name=TAGLINE)).to_be_visible()
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    wait_for_globe(page)  # the normal page, with its own globe
    assert page.locator("canvas").count() == 1  # the tour's globe is gone
    assert page.evaluate("() => window.GAIntro.isOpen()") is False
    # Back to the home page from another page of the site: it has played in this tab, so it stays out of the way.
    page.goto(base_url + "/explore.html")
    page.locator("a.brand").click()
    expect(page.locator(".globe-controls")).to_be_visible(timeout=SLOW)
    expect(page.locator("#intro")).to_be_hidden()
    assert real_problems(page) == []


def test_escape_and_skip_close_the_intro_at_any_point(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    seek_dwell(page, 1)
    page.keyboard.press("Escape")
    expect(page.locator("#intro")).to_be_hidden()
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    expect(page.locator("main h1")).to_be_focused()
    assert page.evaluate("() => document.documentElement.style.overflow") == ""  # scrolling is back

    other = make_page()
    start_tour(other, base_url, paused=False)
    other.get_by_role("button", name="Skip intro").click()
    expect(other.locator("#intro")).to_be_hidden()
    wait_for_globe(other)
    assert other.locator("canvas").count() == 1
    assert real_problems(other) == []


def test_skipping_while_the_tour_is_still_loading_leaves_a_clean_page(make_page, base_url):
    page = make_page()
    mock_photos(page, PHOTOS)
    held = []
    page.route("**/api/media/intro", lambda route: held.append(route))  # the photo list is slow to arrive
    open_home(page, base_url)
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    assert held and status(page)["mode"] == "loading"
    page.get_by_role("button", name="Skip intro").click()
    expect(page.locator("#intro")).to_be_hidden()
    held[0].fulfill(status=200, content_type="application/json", body=json.dumps(PHOTOS))  # ...and arrives after the skip
    wait_for_globe(page)
    page.wait_for_timeout(2500)  # long enough for the abandoned run to try to start, if it were going to
    current = status(page)
    assert current["mode"] == "closed" and current["pov"] is None and page.locator(".intro-card").count() == 0
    assert page.locator("canvas").count() == 1 and page.locator("#intro-globe canvas").count() == 0
    assert real_problems(page) == []


def test_intro_can_be_replayed_and_focus_returns_to_the_replay_button(make_page, base_url):
    page = make_page(init=[INTRO_SEEN])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    wait_for_globe(page)
    replay = page.get_by_role("button", name="Replay the intro")
    expect(page.locator(".hero-actions #replay-intro")).to_have_count(1)  # next to "Explore countries", where a returning visitor sees it
    replay.click()
    expect(page.locator("#intro")).to_be_visible()
    to_tour(page)
    assert page.locator(".intro-card").count() == 3
    page.keyboard.press("Escape")
    expect(page.locator("#intro")).to_be_hidden()
    expect(replay).to_be_focused()
    assert page.evaluate("() => window.GA.globe.world !== undefined")  # the page globe resumed, not rebuilt
    replay.click()  # and again: a second run starts cleanly
    to_tour(page)
    assert page.locator(".intro-card").count() == 3 and page.locator("#intro-globe canvas").count() == 1
    page.keyboard.press("Escape")
    assert real_problems(page) == []


def test_keyboard_focus_cannot_leave_the_open_intro(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    seek_dwell(page, 0)
    inside = "() => document.getElementById('intro').contains(document.activeElement)"
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate(inside)
    for _ in range(12):
        page.keyboard.press("Shift+Tab")
        assert page.evaluate(inside)


def test_reading_a_photographs_links_pauses_the_tour_so_they_do_not_vanish(make_page, base_url):
    page = make_page()
    start_tour(page, base_url, paused=False)
    seek_dwell(page, 0)
    assert page.evaluate("() => window.GAIntro.isPlaying()") is True
    active_card(page).get_by_role("link", name=re.compile("View original")).focus()
    assert page.evaluate("() => window.GAIntro.isPlaying()") is False
    expect(page.get_by_role("button", name="Play animation")).to_be_visible()
    held = status(page)["t"]
    page.wait_for_timeout(1000)
    assert status(page)["t"] == held


def test_with_no_approved_photos_it_is_one_calm_turn_of_the_globe_then_the_home_page(make_page, base_url):
    page = make_page(init=[FAST_TOUR])  # real API: nothing has been reviewed and approved in the test database
    open_home(page, base_url)
    expect(page.get_by_role("heading", name=TAGLINE, level=2)).to_be_visible()
    current = wait_for_mode(page, "tour")
    assert current["photos"] == 0 and current["pins"] == 0 and page.locator(".intro-card").count() == 0
    expect(page.locator("#intro")).to_be_hidden(timeout=40000)
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    wait_for_globe(page)
    assert real_problems(page) == []


def test_if_the_photo_service_is_down_the_intro_still_works(make_page, base_url):
    page = make_page(init=[FAST_TOUR])
    mock_photos(page, {"detail": "boom"}, status=500)
    open_home(page, base_url)
    wait_for_mode(page, "tour")
    assert status(page)["photos"] == 0
    expect(page.locator("#intro")).to_be_hidden(timeout=40000)
    assert [p for p in real_problems(page) if "Failed to load resource" not in p] == []


def test_a_photo_that_cannot_load_is_dropped_not_shown_broken(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)  # to get the page up; then check a second page with a broken image
    other = make_page()
    mock_photos(other, PHOTOS, broken={"test-photo-1.png"})
    open_home(other, base_url)
    wait_for_mode(other, "tour")
    assert status(other)["photos"] == 2
    texts = other.locator(".intro-card .intro-caption").evaluate_all("els => els.map(e => e.textContent)")  # cards not on show have no innerText
    assert sorted(texts) == ["TEST FIXTURE caption 2", "TEST FIXTURE caption 3"]
    assert status(other)["pins"] == 2


def test_if_every_photo_fails_to_load_the_tour_is_a_plain_turn_of_the_globe(make_page, base_url):
    page = make_page(init=[FAST_TOUR])
    mock_photos(page, PHOTOS[:2], broken={"test-photo-1.png", "test-photo-2.png"})
    open_home(page, base_url)
    wait_for_mode(page, "tour")
    assert status(page)["photos"] == 0 and page.locator(".intro-card").count() == 0
    expect(page.locator("#intro")).to_be_hidden(timeout=40000)


def test_a_country_the_globe_cannot_draw_is_left_out_of_the_tour_not_misplaced(make_page, base_url):
    page = make_page()
    start_tour(page, base_url, photos=[fixture_photo(1, "MV", "Maldives"), fixture_photo(2, "KE", "Kenya")])
    assert status(page)["photos"] == 1 and page.locator(".intro-card").count() == 1
    expect(page.locator(".intro-card .intro-caption")).to_have_text("TEST FIXTURE caption 2")


def test_a_long_list_of_photos_is_cut_down_and_spread_over_different_countries(make_page, base_url):
    many = ([fixture_photo(n, "IN", "India") for n in range(1, 8)]
            + [fixture_photo(8, "KE", "Kenya"), fixture_photo(9, "CD", "Congo")])
    page = make_page()
    start_tour(page, base_url, photos=many)
    assert status(page)["reel"]["photos"] == 4 and status(page)["photos"] == 3  # four in the reel, three on the globe
    countries = page.locator(".intro-card .intro-meta").evaluate_all("els => els.map(e => e.textContent)")
    assert any(c.startswith("Kenya") for c in countries) and any(c.startswith("Congo") for c in countries)
    assert status(page)["pins"] == 3  # one pin per country, not a pile on India


def test_hostile_photo_data_is_shown_as_text_and_unsafe_entries_are_ignored(make_page, base_url):
    hostile = fixture_photo(
        1, caption="<img src=x onerror=window.__pwned=1>", credit="<b>bold</b>",
        license_url="javascript:window.__pwned=2", source_url="data:text/html,<script>1</script>")
    others = [
        fixture_photo(2, url="https://evil.example/a.png"),          # not a local media file
        fixture_photo(3, url="media/../../etc/passwd"),              # path tricks
        fixture_photo(4, alt_text=""),                               # no alt text: never shown
        fixture_photo(5, url="media/test-photo-5.png;x"),            # odd characters
    ]
    page = make_page()
    start_tour(page, base_url, photos=[hostile] + others)
    assert status(page)["photos"] == 1
    seek_dwell(page, 0)
    card = active_card(page)
    expect(card.locator(".intro-caption")).to_have_text("<img src=x onerror=window.__pwned=1>")
    expect(card.locator(".intro-meta")).to_contain_text("Photo: <b>bold</b>")
    assert page.locator("#intro-cards .intro-caption img, #intro-cards .intro-meta b").count() == 0
    assert page.evaluate("() => window.__pwned") is None
    assert page.locator(".intro-links a[href^='javascript'], .intro-links a[href^='data']").count() == 0
    expect(card.locator(".intro-links")).to_contain_text("License: CC BY 2.0")  # still named, just not a link


# ---- the photo reel that plays before the globe --------------------------------------------------

MANY = [fixture_photo(n, iso, name) for n, (iso, name) in enumerate(
    [("KE", "Kenya"), ("IN", "India"), ("CD", "Congo"), ("BR", "Brazil"), ("BD", "Bangladesh"), ("GH", "Ghana"), ("PE", "Peru")], 1)]
WATCH_MODES = ("window.__modes = [];"
               "setInterval(() => { const s = window.GAIntro && window.GAIntro.status(); const m = window.__modes;"
               " if (s && m[m.length - 1] !== s.mode) m.push(s.mode); }, 25);")


def start_reel(page, base_url, photos=PHOTOS, paused=True):
    mock_photos(page, photos)
    open_home(page, base_url)
    current = wait_for_mode(page, "reel")
    if paused:
        page.get_by_role("button", name="Pause animation").click()
    return current


def seek_reel(page, seconds):
    page.evaluate("(t) => window.GAIntro._seekReel(t)", seconds)


def seek_slide(page, k):
    """Jump to the middle of the k-th reel photograph."""
    reel = status(page)["reel"]
    seek_reel(page, reel["duration"] * (k + 0.5) / reel["photos"])


def test_the_intro_opens_with_a_short_photo_reel_before_the_globe(make_page, base_url):
    page = make_page()
    current = start_reel(page, base_url, photos=MANY)
    reel = current["reel"]
    assert reel["photos"] == 4 and page.locator(".reel-slide").count() == 4
    assert 14 <= reel["duration"] <= 16  # "a video of 15 to 30 seconds", at the short end
    assert reel["duration"] + current["duration"] < 30  # reel and globe together stay well under half a minute
    assert current["t"] == 0  # the globe has not started its turn: the reel comes first
    expect(page.locator("#intro")).to_have_class(re.compile("is-reeling"))
    expect(page.locator("#intro-reel")).to_be_visible()
    expect(page.get_by_role("group", name="Photo reel")).to_be_visible()
    assert page.locator(".intro-card:visible").count() == 0
    assert real_problems(page) == []


def test_each_reel_photograph_is_credited_licensed_and_linked_while_it_is_on_screen(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=MANY)
    for k in range(4):
        seek_slide(page, k)
        assert status(page)["reel"]["current"] == k
        slide = page.locator(".reel-slide.is-current")
        expect(slide).to_have_count(1)
        expect(slide.locator("img")).to_have_attribute("alt", re.compile(r"^TEST FIXTURE image \d$"))
        expect(slide.locator(".intro-caption")).to_have_text(re.compile(r"^TEST FIXTURE caption \d$"))
        expect(slide.locator(".intro-meta")).to_have_text(re.compile(r"^.+ · taken 2012 · Photo: Test Fixture Credit$"))
        license_link = slide.get_by_role("link", name=re.compile("License: CC BY 2.0"))
        expect(license_link).to_have_attribute("href", "https://creativecommons.org/licenses/by/2.0/")
        expect(license_link).to_have_attribute("target", "_blank")
        assert "noopener" in license_link.get_attribute("rel")
        expect(slide.get_by_role("link", name=re.compile("View original"))).to_have_attribute("href", re.compile("^https://commons"))
        expect(slide.get_by_role("link", name=re.compile("Open the .+ profile"))).to_have_attribute("href", re.compile(r"^country\.html\?code=[A-Z]{2}$"))
        # Only the photograph on show is exposed: one caption on screen, the others hidden from view and from a screen reader.
        assert page.locator(".reel-slide figcaption:visible").count() == 1
        assert page.locator(".reel-slide[aria-hidden=true]").count() == 3
    assert real_problems(page) == []


def test_a_screen_reader_is_told_about_each_reel_photograph_once(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=MANY)
    live = page.locator("#intro-live")
    expect(live).to_have_text(re.compile(r"^Photo 1 of 4\. .+\. TEST FIXTURE caption \d$"))
    seek_slide(page, 2)
    expect(live).to_have_text(re.compile(r"^Photo 3 of 4\. "))


def test_the_reel_runs_through_its_photographs_in_turn_then_hands_over_to_the_globe(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=MANY)
    captions = []
    for k in range(4):
        seek_slide(page, k)
        captions.append(page.locator(".reel-slide.is-current .intro-caption").text_content())
    assert len(set(captions)) == 4  # four different photographs
    seek_reel(page, status(page)["reel"]["duration"] * 0.99)
    page.get_by_role("button", name="Play animation").click()
    current = wait_for_mode(page, "tour")  # the reel ended by itself
    assert current["reel"]["t"] == current["reel"]["duration"]
    expect(page.locator("#intro")).not_to_have_class(re.compile("is-reeling"))
    expect(page.locator("#intro-reel")).to_be_hidden()  # faded away, leaving the globe
    expect(page.locator("#intro-globe canvas")).to_be_visible()
    assert real_problems(page) == []


def test_the_whole_intro_runs_reel_then_globe_then_the_home_page_in_that_order(make_page, base_url):
    page = make_page(init=[FAST_TOUR, WATCH_MODES])
    mock_photos(page, MANY)
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_hidden(timeout=40000)
    modes = page.evaluate("() => window.__modes")
    assert modes[modes.index("reel"):] == ["reel", "tour", "ending", "closed"], modes
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    expect(page.locator("main h1")).to_be_focused()
    assert page.locator(".reel-slide").count() == 0 and page.locator("#intro-globe canvas").count() == 0  # cleaned up
    assert real_problems(page) == []


def test_pause_freezes_the_reel_and_play_carries_on(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=MANY, paused=False)
    assert page.evaluate("() => window.GAIntro.isPlaying()") is True
    page.get_by_role("button", name="Pause animation").click()
    expect(page.get_by_role("button", name="Play animation")).to_be_visible()
    assert page.evaluate("() => window.GAIntro.isPlaying()") is False
    frozen = status(page)["reel"]["t"]
    page.wait_for_timeout(1500)
    assert status(page)["reel"]["t"] == frozen
    page.get_by_role("button", name="Play animation").click()
    page.wait_for_timeout(1500)
    assert status(page)["reel"]["t"] > frozen


def test_reading_a_reel_photographs_links_pauses_the_reel(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=MANY, paused=False)
    assert page.evaluate("() => window.GAIntro.isPlaying()") is True
    page.locator(".reel-slide.is-current").get_by_role("link", name=re.compile("View original")).focus()
    assert page.evaluate("() => window.GAIntro.isPlaying()") is False
    held = status(page)["reel"]["t"]
    page.wait_for_timeout(1000)
    assert status(page)["reel"]["t"] == held


def test_skip_and_escape_work_during_the_reel_and_it_is_noted_for_this_tab(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=MANY)
    page.keyboard.press("Escape")
    expect(page.locator("#intro")).to_be_hidden()
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    assert page.locator(".reel-slide").count() == 0
    other = make_page()
    start_reel(other, base_url, photos=MANY, paused=False)
    other.get_by_role("button", name="Skip intro").click()
    expect(other.locator("#intro")).to_be_hidden()
    wait_for_globe(other)
    assert other.locator("canvas").count() == 1 and real_problems(other) == []


def test_the_reel_and_the_globe_show_different_photographs_when_there_are_enough(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=MANY)
    on_reel = set(page.locator(".reel-slide .intro-caption").evaluate_all("els => els.map(e => e.textContent)"))
    on_globe = set(page.locator(".intro-card .intro-caption").evaluate_all("els => els.map(e => e.textContent)"))
    assert len(on_reel) == 4 and len(on_globe) == 3
    assert not on_reel & on_globe  # seven photographs, seven different pictures: nothing is shown twice


def test_the_mix_of_photographs_changes_from_visit_to_visit_and_is_repeatable_for_a_given_shuffle(make_page, base_url):
    def reel_captions(shuffle):
        page = make_page(init=[f"window.GA_INTRO_RANDOM = function () {{ return {shuffle}; }};"])  # later scripts win over IN_ORDER
        start_reel(page, base_url, photos=MANY)
        return page.locator(".reel-slide .intro-caption").evaluate_all("els => els.map(e => e.textContent)")

    unshuffled, flipped = reel_captions(0.999999), reel_captions(0)
    assert unshuffled == reel_captions(0.999999)  # the same shuffle picks the same photographs
    assert set(flipped) != set(unshuffled)  # a different shuffle picks a different mix of the seven


def test_with_two_photographs_the_reel_and_the_globe_share_them(make_page, base_url):
    page = make_page()
    start_reel(page, base_url, photos=PHOTOS[:2])
    assert status(page)["reel"]["photos"] == 2 and status(page)["photos"] == 2
    assert page.locator(".reel-slide").count() == 2 and page.locator(".intro-card").count() == 2


def test_a_single_photograph_is_not_a_reel_it_goes_on_the_globe(make_page, base_url):
    page = make_page()
    start_tour(page, base_url, photos=PHOTOS[:1])
    current = status(page)
    assert current["reel"] is None and current["photos"] == 1
    assert page.locator(".reel-slide").count() == 0 and page.locator(".intro-card").count() == 1


def test_a_reel_that_cannot_load_a_photograph_drops_it_and_still_plays(make_page, base_url):
    page = make_page()
    mock_photos(page, PHOTOS, broken={"test-photo-2.png"})
    open_home(page, base_url)
    current = wait_for_mode(page, "reel")
    assert current["reel"]["photos"] == 2  # never a broken picture
    assert page.locator(".reel-slide img").count() == 2


def test_without_3d_the_reel_plays_and_then_the_intro_leaves(make_page, base_url):
    page = make_page(init=[NO_WEBGL])
    start_reel(page, base_url, photos=MANY, paused=False)
    current = status(page)
    assert current["pov"] is None and current["photos"] == 0 and page.locator("#intro canvas").count() == 0
    expect(page.locator("#intro-continue")).to_be_hidden()  # nothing to press: it is a short film, not a gallery
    page.evaluate("() => window.GAIntro._skipReel()")  # the end of the reel
    expect(page.locator("#intro")).to_be_hidden(timeout=10000)
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    assert real_problems(page) == []


def test_the_reel_fits_a_small_phone_without_sideways_scrolling(make_page, base_url):
    page = make_page(viewport={"width": 320, "height": 640}, has_touch=True, is_mobile=True)
    start_reel(page, base_url, photos=MANY)
    for k in range(4):
        seek_slide(page, k)
        page.wait_for_timeout(300)
        assert page.evaluate("() => { const i = document.getElementById('intro'); return i.scrollWidth - i.clientWidth; }") <= 0
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0
        caption = page.locator(".reel-slide.is-current figcaption").bounding_box()
        assert caption["x"] >= 0 and caption["x"] + caption["width"] <= 320
        links = page.locator(".reel-slide.is-current .intro-links").bounding_box()
        assert links["y"] + links["height"] <= 640 + 1  # the credits are on screen, not cut off
    for name in ("Skip intro", "Play animation"):
        box = page.get_by_role("button", name=name).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 320 and box["height"] >= 44, name


# ---- no motion / no 3D: the same photographs, standing still -----------------------------------

def test_with_reduced_motion_the_photographs_are_a_still_gallery_the_person_leaves_when_ready(make_page, base_url):
    page = make_page(reduced_motion="reduce")
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    wait_for_mode(page, "static")
    expect(page.locator("#intro-continue")).to_be_focused()
    assert page.locator(".intro-card:visible").count() == 3  # all of them at once, nothing timed
    assert page.locator("#intro canvas").count() == 0
    expect(page.locator("#intro-toggle")).to_be_hidden()  # nothing is moving, so nothing to pause
    expect(page.locator("#intro-progress")).to_be_hidden()
    assert page.locator(".reel-slide").count() == 0  # no reel either: nothing moves
    page.wait_for_timeout(2500)
    expect(page.locator("#intro")).to_be_visible()  # it never closes on its own
    first = page.locator(".intro-card").first
    expect(first.get_by_role("link", name=re.compile("License: CC BY 2.0"))).to_be_visible()
    expect(first.locator("img")).to_have_attribute("alt", "TEST FIXTURE image 1")
    page.get_by_role("button", name="Continue to the site").click()
    expect(page.locator("#intro")).to_be_hidden()
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    assert real_problems(page) == []


def test_reduced_motion_never_spins_the_intro_globe(make_page, base_url):
    page = make_page(reduced_motion="reduce")
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    wait_for_mode(page, "static")
    assert page.locator("canvas").count() == 0 and status(page)["pov"] is None


def test_reduced_motion_with_nothing_to_show_does_not_flash_an_empty_overlay_and_is_remembered(make_page, base_url):
    page = make_page(reduced_motion="reduce")  # real API: no approved photos
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_hidden()
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    expect(page.locator("main h1")).to_be_visible()


def test_without_webgl_and_with_nothing_to_show_it_leaves_quietly_and_tries_again_next_time(make_page, base_url):
    page = make_page(init=[NO_WEBGL])  # real API: no approved photos
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_hidden()
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") is None  # it showed nothing, so it asks again
    expect(page.locator("#globe-finder")).to_be_visible()
    assert real_problems(page) == []


def test_if_the_globe_script_fails_in_the_intro_the_photographs_still_appear_in_the_reel(make_page, base_url):
    page = make_page()
    page.route("**/vendor/globe.gl.min.js", lambda r: r.abort())
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    current = wait_for_mode(page, "reel")
    assert current["reel"]["photos"] == 3 and current["pov"] is None
    expect(page.locator(".reel-slide.is-current img")).to_be_visible()
    page.get_by_role("button", name="Skip intro").click()
    expect(page.locator("#intro")).to_be_hidden()


# ---- small screens, other pages, storage -------------------------------------------------------

def test_tour_fits_a_small_phone_without_sideways_scrolling(make_page, base_url):
    page = make_page(viewport={"width": 320, "height": 640}, has_touch=True, is_mobile=True)
    start_tour(page, base_url)
    for k in range(3):
        seek_dwell(page, k)
        page.wait_for_timeout(900)
        assert page.evaluate("() => { const i = document.getElementById('intro'); return i.scrollWidth - i.clientWidth; }") <= 0
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0
        card = active_card(page).bounding_box()
        assert card["x"] >= 0 and card["x"] + card["width"] <= 320
        globe = page.locator("#intro-globe canvas").bounding_box()
        assert globe["width"] > 0 and globe["height"] > 0
        links = active_card(page).locator(".intro-links").bounding_box()
        assert links["y"] + links["height"] <= 640 + 1  # the credits are on screen, not cut off below the fold
    for name in ("Skip intro", "Pause animation", "Play animation"):
        button = page.get_by_role("button", name=name)
        if button.count():
            box = button.bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= 320 and box["height"] >= 44, name


def test_following_a_photo_to_its_country_profile_counts_as_having_seen_the_intro(make_page, base_url):
    page = make_page()
    start_tour(page, base_url)
    seek_dwell(page, 0)
    active_card(page).get_by_role("link", name=re.compile("Open the Congo")).click()
    expect(page).to_have_url(re.compile(r"country\.html\?code=CD$"))
    page.goto(base_url + "/")
    expect(page.locator(".globe-controls")).to_be_visible(timeout=SLOW)
    expect(page.locator("#intro")).to_be_hidden()


def test_if_the_intro_script_never_starts_nobody_is_trapped_behind_the_overlay(make_page, base_url):
    page = make_page()
    page.route("**/js/intro.js", lambda r: r.abort())
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_hidden(timeout=15000)  # boot.js gives up after a few seconds
    wait_for_globe(page)
    page.get_by_role("link", name="Explore countries").first.click()
    expect(page).to_have_url(re.compile(r"explore\.html"))


def test_the_intro_does_not_appear_on_other_pages(make_page, base_url):
    page = make_page()
    page.goto(base_url + "/about.html")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    assert page.locator("#intro").count() == 0
    assert page.evaluate("() => document.documentElement.classList.contains('intro-open')") is False
    assert page.evaluate("getComputedStyle(document.documentElement).overflow") != "hidden"


def test_works_when_browser_storage_is_blocked(make_page, base_url):
    page = make_page(init=[STORAGE_BLOCKED, FAST_TOUR])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_visible()
    page.get_by_role("button", name="Skip intro").click()  # closing must not throw
    expect(page.locator("#intro")).to_be_hidden()
    wait_for_globe(page)
    assert real_problems(page) == []


# =============================================================================================
# Content-Security-Policy stays strict with the globe in place
# =============================================================================================

def test_csp_has_no_unsafe_directives_and_only_pins_the_globe_style_blocks(page, base_url):
    from app.main import GLOBE_STYLE_HASHES

    csp = page.request.get(base_url + "/index.html").headers["content-security-policy"]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    style_src = re.search(r"style-src ([^;]+)", csp).group(1).split()
    assert style_src[0] == "'self'"
    assert sorted(style_src[1:]) == sorted(f"'sha256-{h}'" for h in GLOBE_STYLE_HASHES)
    assert re.search(r"script-src 'self'(;|$)", csp)


def test_pinned_style_hashes_match_exactly_what_the_globe_library_injects(browser, base_url):
    """If globe.gl is upgraded its injected CSS may change; this fails until main.GLOBE_STYLE_HASHES is reviewed."""
    from app.main import GLOBE_STYLE_HASHES

    context = browser.new_context(bypass_csp=True)  # lets the styles through so they can be measured
    context.add_init_script(INTRO_SEEN)
    page = context.new_page()
    page.goto(base_url + "/")
    wait_for_globe(page)
    blocks = page.evaluate("() => Array.from(document.querySelectorAll('style')).map(s => s.textContent)")
    context.close()
    found = {base64.b64encode(hashlib.sha256(b.encode()).digest()).decode() for b in blocks if b}
    empty = base64.b64encode(hashlib.sha256(b"").digest()).decode()
    assert found == set(GLOBE_STYLE_HASHES) - {empty}
    assert empty in GLOBE_STYLE_HASHES


def test_the_tour_and_its_photo_pins_inject_no_styles_beyond_the_pinned_ones(browser, base_url):
    """The tour has its own globe and HTML pins. Neither may add a <style> block the CSP does not already pin."""
    from app.main import GLOBE_STYLE_HASHES

    context = browser.new_context(bypass_csp=True)  # lets any style through so it can be measured
    page = context.new_page()
    mock_photos(page, PHOTOS)
    page.goto(base_url + "/")
    to_tour(page)
    page.get_by_role("button", name="Pause animation").click()
    visit_all(page)
    blocks = page.evaluate("() => Array.from(document.querySelectorAll('style')).map(s => s.textContent)")
    pins = page.locator(".intro-pin").count()
    context.close()
    assert pins == 3
    found = {base64.b64encode(hashlib.sha256(b.encode()).digest()).decode() for b in blocks if b}
    assert found <= set(GLOBE_STYLE_HASHES), found - set(GLOBE_STYLE_HASHES)


def test_the_tour_and_home_page_talk_only_to_this_site(make_page, base_url):
    """No third-party hosts: no CDN scripts, fonts, map tiles, trackers or hot-linked photographs."""
    from urllib.parse import urlparse

    page = make_page(init=[FAST_TOUR])
    mock_photos(page, PHOTOS)
    seen = []
    page.on("request", lambda r: seen.append(r.url))
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_hidden(timeout=40000)
    wait_for_globe(page)
    hosts = {urlparse(u).netloc for u in seen if not u.startswith(("data:", "blob:"))}
    assert hosts == {urlparse(base_url).netloc}, hosts


# ---- when the intro plays, and how it copes with slow photographs ---------------------------------------------

def test_a_refresh_of_the_home_page_plays_the_intro_again(make_page, base_url):
    page = make_page()
    start_tour(page, base_url, paused=False)
    page.get_by_role("button", name="Skip intro").click()
    expect(page.locator("#intro")).to_be_hidden()
    assert page.evaluate("() => window.sessionStorage.getItem('ga.introSeen')") == "1"
    page.reload()                                           # opening the site again, by refreshing it
    expect(page.locator("#intro")).to_be_visible()
    current = to_tour(page)
    assert current["photos"] == 3 and page.locator(".intro-card").count() == 3
    page.get_by_role("button", name="Skip intro").click()
    expect(page.locator("#intro")).to_be_hidden()
    assert real_problems(page) == []


def test_a_new_tab_plays_the_intro_even_when_another_tab_has_already_seen_it(make_page, base_url):
    page = make_page()
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    page.get_by_role("button", name="Skip intro").click()
    expect(page.locator("#intro")).to_be_hidden()
    other = page.context.new_page()                         # the same browser, a new tab: its own session
    mock_photos(other, PHOTOS)
    open_home(other, base_url)
    expect(other.locator("#intro")).to_be_visible()
    expect(page.locator("#intro")).to_be_hidden()


def test_the_note_an_older_version_kept_for_good_no_longer_keeps_the_intro_away(make_page, base_url):
    page = make_page(init=["window.localStorage.setItem('ga.introSeen', '1');"])   # what an earlier visit left behind
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_visible()
    assert page.evaluate("() => window.localStorage.getItem('ga.introSeen')") is None   # and the old note is cleared away
    page.get_by_role("button", name="Skip intro").click()
    assert page.evaluate("() => window.localStorage.length") == 0                       # nothing is kept beyond this tab


def hold_photographs(page, photos):
    """The photograph list arrives at once; each picture then waits until the test lets it through, like a slow connection."""
    page.route("**/api/media/intro", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(photos)))
    held = []
    page.route("**/media/test-photo-*", lambda route: held.append(route))
    return held


def let_through(page, held, how_many):
    for _ in range(how_many):
        held.pop(0).fulfill(status=200, content_type="image/png", body=FIXTURE_PNG)
    page.wait_for_timeout(150)


def wait_until_asked_for(page, held, how_many):
    for _ in range(100):
        if len(held) >= how_many:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"only {len(held)} photographs were asked for, expected {how_many}")


def test_the_loading_message_shows_while_the_photographs_are_on_their_way_and_goes_when_they_are_here(make_page, base_url):
    page = make_page()
    held = []
    mock_photos(page, PHOTOS)
    page.route("**/api/media/intro", lambda route: held.append(route))
    open_home(page, base_url)
    wait_until_asked_for(page, held, 1)
    expect(page.locator("#intro-loading")).to_be_visible()
    expect(page.locator("#intro-loading")).to_have_text("Loading the photographs…")
    held[0].fulfill(status=200, content_type="application/json", body=json.dumps(PHOTOS))
    wait_for_modes(page, ("reel", "tour"))
    expect(page.locator("#intro-loading")).to_be_hidden()


def test_slow_photographs_are_fetched_a_few_at_a_time_and_the_intro_starts_with_what_has_arrived(make_page, base_url):
    page = make_page(init=["window.GA_CONFIG = {introTimeScale: 2};"])    # the 5 second wait becomes 2.5 seconds
    held = hold_photographs(page, MANY)
    open_home(page, base_url)
    wait_until_asked_for(page, held, 3)
    page.wait_for_timeout(300)
    assert len(held) == 3, "seven large photographs must not all be asked for at once"
    let_through(page, held, 3)                                  # reel, globe, reel: the first three in the order they are needed
    wait_until_asked_for(page, held, 3)
    let_through(page, held, 1)                                  # a fourth: now two for the reel and two for the globe have arrived...
    assert status(page)["mode"] == "loading"                    # ...but the intro gives the rest a moment before it starts without them
    expect(page.locator("#intro-loading")).to_be_visible()
    current = wait_for_modes(page, ("reel", "tour"), timeout_ms=8000)
    assert current["mode"] == "reel"
    assert current["reel"]["photos"] == 2 and current["photos"] == 2 and current["pins"] == 2
    assert page.locator(".reel-slide").count() == 2 and page.locator(".intro-card").count() == 2
    expect(page.locator("#intro-loading")).to_be_hidden()
    for image in page.locator(".reel-slide img").all():
        assert image.evaluate("i => i.complete && i.naturalWidth > 0"), "a photograph that has not arrived must never be put on screen"
    to_tour(page)
    assert status(page)["photos"] == 2
    let_through(page, held, len(held))
    page.keyboard.press("Escape")
    assert real_problems(page) == []


def test_when_no_photograph_arrives_at_all_the_intro_still_starts_and_the_globe_turns(make_page, base_url):
    page = make_page(init=["window.GA_CONFIG = {introTimeScale: 10};"])   # the 15 second limit becomes 1.5 seconds
    held = hold_photographs(page, MANY)
    open_home(page, base_url)
    wait_until_asked_for(page, held, 3)
    current = wait_for_mode(page, "tour")
    assert current["photos"] == 0 and current["reel"] is None
    expect(page.locator("#intro")).to_be_hidden(timeout=40000)
    wait_for_globe(page)
    assert real_problems(page) == []
