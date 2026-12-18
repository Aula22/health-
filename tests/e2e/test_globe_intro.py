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
FAST_INTRO = "window.GA_CONFIG = {introIntervalMs: 300};"
NO_WEBGL = "HTMLCanvasElement.prototype.getContext = function () { return null; };"
SAVE_DATA = "Object.defineProperty(navigator, 'connection', {value: {saveData: true}, configurable: true});"
TAGLINE = "Global Awareness towards causes that matter"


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


def counter(page):
    return page.locator("#intro-counter")


def pov(page):
    return page.evaluate("() => window.GA.globe.world.pointOfView()")


def settled_pov(page, timeout_ms=6000):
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
# The first-visit intro
# =============================================================================================

def test_first_visit_shows_a_modal_intro_with_credited_photos(make_page, base_url):
    page = make_page(init=[FAST_INTRO])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    dialog = page.get_by_role("dialog", name=TAGLINE)
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("aria-modal", "true")
    expect(page.locator("#intro-enter")).to_be_focused()
    for selector in ("header", "main", "footer"):
        assert page.evaluate(f"() => document.querySelector('{selector}').inert") is True, selector
    expect(page.locator("#intro-img")).to_have_class(re.compile("is-loaded"))
    expect(page.locator("#intro-img")).to_have_attribute("alt", "TEST FIXTURE image 1")
    expect(page.locator("#intro-caption")).to_have_text("TEST FIXTURE caption 1")
    expect(page.locator("#intro-meta")).to_have_text("Congo (the Democratic Republic of the) · taken 2012 · Photo: Test Fixture Credit")
    license_link = page.get_by_role("link", name=re.compile("License: CC BY 2.0"))
    expect(license_link).to_have_attribute("href", "https://creativecommons.org/licenses/by/2.0/")
    expect(license_link).to_have_attribute("target", "_blank")
    assert "noopener" in license_link.get_attribute("rel")
    expect(license_link).to_contain_text("(opens in a new tab)")
    expect(page.get_by_role("link", name=re.compile("View original"))).to_have_attribute("href", re.compile("^https://commons"))
    expect(page.get_by_role("link", name=re.compile("Open the Congo"))).to_have_attribute("href", "country.html?code=CD")
    expect(counter(page)).to_have_text("Photo 1 of 3")
    assert real_problems(page) == []


def test_photos_can_be_stepped_through_by_hand_and_wrap_around(make_page, base_url):
    page = make_page(init=[INTRO_SEEN.replace("setItem", "removeItem") + "window.GA_CONFIG = {introIntervalMs: 600000};"])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(counter(page)).to_have_text("Photo 1 of 3")
    page.get_by_role("button", name="Next photo").click()
    expect(counter(page)).to_have_text("Photo 2 of 3")
    expect(page.locator("#intro-img")).to_have_attribute("alt", "TEST FIXTURE image 2")
    page.get_by_role("button", name="Next photo").click()
    page.get_by_role("button", name="Next photo").click()
    expect(counter(page)).to_have_text("Photo 1 of 3")
    page.get_by_role("button", name="Previous photo").click()
    expect(counter(page)).to_have_text("Photo 3 of 3")
    expect(page.locator("#intro-caption")).to_have_text("TEST FIXTURE caption 3")


def test_slideshow_advances_by_itself_and_can_be_paused_and_resumed(make_page, base_url):
    page = make_page(init=[FAST_INTRO])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(counter(page)).to_have_text("Photo 2 of 3", timeout=5000)  # advanced without any input
    expect(page.locator("#intro-photo")).to_have_attribute("aria-live", "off")  # not chattering at screen readers
    toggle = page.get_by_role("button", name="Pause animation")
    toggle.click()
    expect(page.get_by_role("button", name="Play animation")).to_be_visible()
    expect(page.locator("#intro-photo")).to_have_attribute("aria-live", "polite")
    frozen = counter(page).inner_text()
    page.wait_for_timeout(1500)  # five intervals
    assert counter(page).inner_text() == frozen
    assert page.evaluate("() => window.GAIntro.isPlaying()") is False
    page.get_by_role("button", name="Play animation").click()
    expect(counter(page)).not_to_have_text(frozen, timeout=5000)


def test_escape_closes_the_intro_restores_the_page_and_it_is_not_shown_again(make_page, base_url):
    page = make_page(init=[FAST_INTRO])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#intro")).to_be_hidden()
    assert page.evaluate("() => document.documentElement.classList.contains('intro-open')") is False
    for selector in ("header", "main", "footer"):
        assert page.evaluate(f"() => document.querySelector('{selector}').inert") is False, selector
    expect(page.locator("main h1")).to_be_focused()
    assert page.evaluate("() => window.localStorage.getItem('ga.introSeen')") == "1"
    assert page.evaluate("() => document.documentElement.style.overflow") == ""  # scrolling is back
    page.reload()
    expect(page.locator(".globe-controls")).to_be_visible(timeout=SLOW)
    expect(page.locator("#intro")).to_be_hidden()
    assert real_problems(page) == []


@pytest.mark.parametrize("button", ["Skip intro", "Enter the site"])
def test_skip_and_enter_both_close_the_intro_and_the_globe_then_starts(make_page, base_url, button):
    page = make_page()
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_visible()
    expect(page.locator("#intro-globe canvas")).to_have_count(1, timeout=SLOW)
    page.wait_for_timeout(1500)  # long enough for a page globe to start if it were going to
    assert page.locator("#globe canvas").count() == 0  # one 3D scene at a time: the page globe waits
    assert page.locator("canvas").count() == 1
    page.get_by_role("button", name=button).click()
    expect(page.locator("#intro")).to_be_hidden()
    wait_for_globe(page)
    assert page.locator("canvas").count() == 1  # the intro's own globe was destroyed


def test_intro_can_be_replayed_and_focus_returns_to_the_replay_button(make_page, base_url):
    page = make_page(init=[INTRO_SEEN])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    wait_for_globe(page)
    replay = page.get_by_role("button", name="Replay the intro")
    replay.click()
    expect(page.locator("#intro")).to_be_visible()
    expect(counter(page)).to_have_text(re.compile(r"Photo \d of 3"))
    page.keyboard.press("Escape")
    expect(page.locator("#intro")).to_be_hidden()
    expect(replay).to_be_focused()
    assert page.evaluate("() => window.GA.globe.world !== undefined")  # the page globe resumed, not rebuilt
    assert real_problems(page) == []


def test_keyboard_focus_cannot_leave_the_open_intro(make_page, base_url):
    page = make_page()
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(counter(page)).to_have_text("Photo 1 of 3")
    inside = "() => document.getElementById('intro').contains(document.activeElement)"
    for _ in range(14):
        page.keyboard.press("Tab")
        assert page.evaluate(inside)
    for _ in range(14):
        page.keyboard.press("Shift+Tab")
        assert page.evaluate(inside)


def test_with_no_approved_photos_the_intro_is_still_a_calm_globe_and_the_tagline(make_page, base_url):
    page = make_page()  # real API: nothing has been reviewed and approved in the test database
    open_home(page, base_url)
    expect(page.get_by_role("heading", name=TAGLINE, level=2)).to_be_visible()
    expect(page.locator("#intro-photo")).to_be_hidden()
    expect(page.locator("#intro-prev")).to_be_hidden()
    expect(page.locator("#intro-next")).to_be_hidden()
    expect(page.locator("#intro-toggle")).to_be_visible(timeout=SLOW)  # the spinning globe can still be paused
    expect(page.locator("#intro-globe canvas")).to_have_count(1)
    page.get_by_role("button", name="Enter the site").click()
    expect(page.locator("#intro")).to_be_hidden()
    assert real_problems(page) == []


def test_if_the_photo_service_is_down_the_intro_still_works(make_page, base_url):
    page = make_page()
    mock_photos(page, {"detail": "boom"}, status=500)
    open_home(page, base_url)
    expect(page.locator("#intro-toggle")).to_be_visible(timeout=SLOW)
    expect(page.locator("#intro-photo")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(page.locator("#intro")).to_be_hidden()
    assert [p for p in real_problems(page) if "Failed to load resource" not in p] == []


def test_a_photo_that_cannot_load_is_dropped_not_shown_broken(make_page, base_url):
    page = make_page(init=[INTRO_SEEN.replace("setItem", "removeItem") + "window.GA_CONFIG = {introIntervalMs: 600000};"])
    mock_photos(page, PHOTOS, broken={"test-photo-1.png"})
    open_home(page, base_url)
    expect(counter(page)).to_have_text("Photo 1 of 2")
    expect(page.locator("#intro-caption")).to_have_text("TEST FIXTURE caption 2")


def test_if_every_photo_fails_the_photo_panel_disappears(make_page, base_url):
    page = make_page(init=[INTRO_SEEN.replace("setItem", "removeItem") + "window.GA_CONFIG = {introIntervalMs: 600000};"])
    mock_photos(page, PHOTOS[:2], broken={"test-photo-1.png", "test-photo-2.png"})
    open_home(page, base_url)
    expect(page.locator("#intro-photo")).to_be_hidden()
    expect(page.get_by_role("button", name="Enter the site")).to_be_visible()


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
    mock_photos(page, [hostile] + others)
    open_home(page, base_url)
    expect(page.locator("#intro-img")).to_have_class(re.compile("is-loaded"))
    expect(page.locator("#intro-caption")).to_have_text("<img src=x onerror=window.__pwned=1>")
    expect(page.locator("#intro-meta")).to_contain_text("Photo: <b>bold</b>")
    assert page.locator("#intro-caption img, #intro-meta b").count() == 0
    assert page.evaluate("() => window.__pwned") is None
    assert page.locator("#intro-links a[href^='javascript'], #intro-links a[href^='data']").count() == 0
    expect(page.locator("#intro-links")).to_contain_text("License: CC BY 2.0")  # still named, just not a link
    expect(page.locator("#intro-prev")).to_be_hidden()  # only one photo survived the checks
    expect(counter(page)).to_be_hidden()


def test_reduced_motion_intro_does_not_auto_advance_or_spin(make_page, base_url):
    page = make_page(init=[FAST_INTRO], reduced_motion="reduce")
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(counter(page)).to_have_text("Photo 1 of 3")
    expect(page.get_by_role("button", name="Play animation")).to_be_visible()
    assert page.evaluate("() => window.GAIntro.isPlaying()") is False
    page.wait_for_timeout(1500)
    expect(counter(page)).to_have_text("Photo 1 of 3")
    page.get_by_role("button", name="Next photo").click()  # manual control still works
    expect(counter(page)).to_have_text("Photo 2 of 3")


def test_intro_without_webgl_shows_photos_and_no_empty_globe_box(make_page, base_url):
    page = make_page(init=[NO_WEBGL])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro-img")).to_have_class(re.compile("is-loaded"))
    expect(page.locator("#intro-globe")).to_be_hidden()
    expect(page.get_by_role("button", name="Pause animation")).to_be_visible()  # the slideshow moves, so it can be paused
    page.get_by_role("button", name="Enter the site").click()
    expect(page.locator("#intro")).to_be_hidden()
    assert real_problems(page) == []


def test_intro_fits_a_small_phone_without_sideways_scrolling(make_page, base_url):
    page = make_page(viewport={"width": 320, "height": 640}, has_touch=True, is_mobile=True)
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro-img")).to_have_class(re.compile("is-loaded"))
    assert page.evaluate("() => { const i = document.getElementById('intro'); return i.scrollWidth - i.clientWidth; }") <= 0
    assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0
    skip = page.get_by_role("button", name="Skip intro").bounding_box()
    assert skip["x"] >= 0 and skip["x"] + skip["width"] <= 320 and skip["height"] >= 44
    enter = page.get_by_role("button", name="Enter the site")
    enter.scroll_into_view_if_needed()
    box = enter.bounding_box()
    assert 0 <= box["y"] and box["y"] + box["height"] <= 640 and box["height"] >= 44


def test_following_a_photo_to_its_country_profile_counts_as_having_seen_the_intro(make_page, base_url):
    page = make_page()
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    page.get_by_role("link", name=re.compile("Open the Congo")).click()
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
    blocked = ("Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked'); }});"
               "Object.defineProperty(window, 'sessionStorage', {get() { throw new Error('blocked'); }});")
    page = make_page(init=[blocked])
    mock_photos(page, PHOTOS)
    open_home(page, base_url)
    expect(page.locator("#intro")).to_be_visible()
    page.get_by_role("button", name="Enter the site").click()  # closing must not throw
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
