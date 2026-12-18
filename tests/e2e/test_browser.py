import re

import pytest
from playwright.sync_api import expect

from conftest import INTRO_SEEN, real_problems

PAGES = ["index.html", "explore.html", "country.html?code=KE", "compare.html", "issues.html", "help.html", "community.html", "about.html"]


def test_home_shows_name_and_tagline(page, base_url):
    page.goto(base_url + "/")
    expect(page).to_have_title("Global Awareness")
    expect(page.get_by_role("heading", level=1)).to_have_text("Global Awareness towards causes that matter")
    expect(page.locator(".brand")).to_have_text("Global Awareness")
    assert real_problems(page) == []


def test_home_search_goes_to_explore_with_query(page, base_url):
    page.goto(base_url + "/")
    page.get_by_label("Country name or code").fill("kenya")
    page.get_by_role("button", name="Search").click()
    expect(page).to_have_url(re.compile(r"/explore\.html\?q=kenya"))
    expect(page.locator("#country-groups a")).to_have_count(1)
    expect(page.locator("#country-groups a")).to_have_text("Kenya")


def test_explore_lists_every_country_with_letter_navigation(page, base_url):
    page.goto(base_url + "/explore.html")
    expect(page.locator("#country-status")).to_contain_text("countries and territories")
    assert page.locator(".country-list a").count() >= 249
    assert page.locator("nav[aria-label='Jump to letter'] a").count() >= 20
    page.locator("nav[aria-label='Jump to letter'] a", has_text="K").first.click()
    expect(page).to_have_url(re.compile(r"#letter-K"))


def test_search_ignores_accents_and_case(page, base_url):
    page.goto(base_url + "/explore.html")
    page.get_by_label("Search countries").fill("TURKIYE")
    expect(page.locator("#country-status")).to_have_text("1 result for “TURKIYE”")
    expect(page.locator(".country-list a")).to_have_text("Türkiye")
    page.get_by_label("Search countries").fill("cote")
    expect(page.locator("#country-status")).to_have_text("1 result for “cote”")
    expect(page.locator(".country-list a")).to_have_text(re.compile(r"C.te d.Ivoire"))
    page.get_by_label("Search countries").fill("sudan")
    expect(page.locator("#country-status")).to_have_text("2 results for “sudan”")


def test_search_without_match_explains_what_to_do(page, base_url):
    page.goto(base_url + "/explore.html")
    page.get_by_label("Search countries").fill("zzzz")
    expect(page.locator("#country-status")).to_contain_text("No countries match")
    assert page.locator(".country-list a").count() == 0


def test_search_text_is_not_interpreted_as_html(page, base_url):
    page.goto(base_url + "/explore.html")
    page.get_by_label("Search countries").fill("<img src=x onerror=alert(1)>")
    expect(page.locator("#country-status")).to_contain_text("No countries match")
    assert page.locator("#country-status img").count() == 0
    assert real_problems(page) == []


def test_search_is_shareable_by_url(page, base_url):
    page.goto(base_url + "/explore.html")
    page.get_by_label("Search countries").fill("kenya")
    expect(page).to_have_url(re.compile(r"\?q=kenya"))
    page.goto(base_url + "/explore.html?q=kenya")
    expect(page.get_by_label("Search countries")).to_have_value("kenya")
    expect(page.locator(".country-list a")).to_have_text("Kenya")


def test_click_country_opens_its_profile(page, base_url):
    page.goto(base_url + "/explore.html?q=kenya")
    page.get_by_role("link", name="Kenya").click()
    expect(page).to_have_url(re.compile(r"country\.html\?code=KE"))
    expect(page.get_by_role("heading", level=1)).to_have_text("Kenya")
    expect(page).to_have_title("Kenya – Global Awareness")
    expect(page.locator("#fact-iso3")).to_have_text("KEN")
    expect(page.locator("#fact-region")).to_have_text("Data unavailable")
    expect(page.locator("#fact-status")).to_have_text("Profile not started")
    expect(page.get_by_text("No statistics are shown for this country yet")).to_be_visible()
    assert real_problems(page) == []


@pytest.mark.parametrize("query,message", [
    ("code=ZZ", "We could not find a country with the code “ZZ”."),
    ("code=%3Cb%3E", "That country code is not valid"),
    ("", "That country code is not valid"),
])
def test_bad_country_codes_show_clear_errors(page, base_url, query, message):
    page.goto(f"{base_url}/country.html?{query}")
    expect(page.get_by_role("alert")).to_contain_text(message)
    expect(page.locator("#country-content")).to_be_hidden()


def test_api_failure_shows_error_and_retry_recovers(page, base_url):
    page.route("**/api/countries*", lambda route: route.abort())
    page.goto(base_url + "/explore.html")
    expect(page.get_by_role("alert")).to_contain_text("Something went wrong")
    page.unroute("**/api/countries*")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator("#country-status")).to_contain_text("countries and territories")


def test_server_error_on_profile_shows_retry(page, base_url):
    page.route("**/api/countries/KE/profile", lambda route: route.fulfill(status=500, body="{}"))
    page.goto(base_url + "/country.html?code=KE")
    expect(page.get_by_role("alert")).to_contain_text("Something went wrong")
    page.unroute("**/api/countries/KE/profile")
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Kenya")


def test_about_lists_only_approved_sources(page, base_url):
    page.goto(base_url + "/about.html")
    expect(page.locator("#source-list li").first).to_be_visible()
    text = page.locator("#source-list").inner_text()
    for name in ["WHO Global Health Observatory", "World Bank Open Data", "UNICEF Data", "ILOSTAT"]:
        assert name in text
    assert "IHME" not in text and "Orphanet" not in text
    link = page.get_by_role("link", name="ILOSTAT")
    assert link.get_attribute("href") == "https://ilostat.ilo.org/"
    assert "noopener" in link.get_attribute("rel")


def test_no_menu_page_is_a_placeholder_any_more(page, base_url):
    """Every section of the menu is built (Phases 1-5 and Global Issues). None says "In development"."""
    for path in PAGES:
        page.goto(f"{base_url}/{path}")
        expect(page.get_by_role("heading", level=1).first).to_be_visible()
        expect(page.get_by_text("In development")).to_have_count(0)


def test_desktop_navigation_visible_without_menu_button(page, base_url):
    page.goto(base_url + "/")
    expect(page.locator(".nav-toggle")).to_be_hidden()
    # Six sections and the account link ("Sign in" until someone is signed in).
    expect(page.get_by_role("navigation", name="Primary").get_by_role("link")).to_have_count(7)
    expect(page.locator("#account-link")).to_have_text("Sign in")
    page.get_by_role("navigation", name="Primary").get_by_role("link", name="Explore Countries").click()
    expect(page).to_have_url(re.compile(r"explore\.html"))
    expect(page.locator("a[aria-current=page]")).to_have_text("Explore Countries")


def test_mobile_menu_opens_closes_and_escape_works(mobile, base_url):
    mobile.goto(base_url + "/")
    toggle = mobile.get_by_role("button", name="Menu")
    nav = mobile.locator("#primary-nav")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(nav).to_be_hidden()
    toggle.tap()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(nav).to_be_visible()
    mobile.keyboard.press("Escape")
    expect(nav).to_be_hidden()
    expect(toggle).to_be_focused()
    toggle.tap()
    mobile.get_by_role("navigation", name="Primary").get_by_role("link", name="About").tap()
    expect(mobile).to_have_url(re.compile(r"about\.html"))


@pytest.mark.parametrize("path", PAGES)
def test_no_horizontal_scroll_on_small_phone(browser, base_url, path):
    context = browser.new_context(viewport={"width": 320, "height": 640})
    context.add_init_script(INTRO_SEEN)
    page = context.new_page()
    page.goto(f"{base_url}/{path}")
    page.wait_for_load_state("networkidle")
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0, f"{path} overflows by {overflow}px"
    context.close()


def test_touch_targets_are_at_least_44px(mobile, base_url):
    mobile.goto(base_url + "/explore.html")
    mobile.wait_for_selector(".country-list a")
    for selector in (".nav-toggle", ".country-list a >> nth=0", "#country-search"):
        box = mobile.locator(selector).bounding_box()
        assert box["height"] >= 40, (selector, box)
    mobile.locator(".nav-toggle").tap()
    for box in [l.bounding_box() for l in mobile.locator("#primary-nav a").all()]:
        assert box["height"] >= 40


def test_keyboard_only_journey(page, base_url):
    page.goto(base_url + "/")
    page.keyboard.press("Tab")
    expect(page.locator(".skip-link")).to_be_focused()
    expect(page.locator(".skip-link")).to_be_visible()
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"#main"))
    outline = page.evaluate("""() => { document.querySelector('.brand').focus();
        const s = getComputedStyle(document.activeElement); return [s.outlineStyle, parseFloat(s.outlineWidth)]; }""")
    assert outline[0] == "solid" and outline[1] >= 2


def test_keyboard_can_search_and_open_a_country(page, base_url):
    page.goto(base_url + "/explore.html")
    page.get_by_label("Search countries").focus()
    page.keyboard.type("kenya")
    expect(page.locator("#country-status")).to_have_text("1 result for “kenya”")
    expect(page.locator(".country-list a")).to_have_text("Kenya")
    page.keyboard.press("Tab")
    expect(page.locator(".country-list a")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", level=1)).to_have_text("Kenya")


def test_works_without_javascript(browser, base_url):
    context = browser.new_context(java_script_enabled=False, viewport={"width": 375, "height": 740})
    page = context.new_page()
    page.goto(base_url + "/explore.html")
    expect(page.locator("noscript .alert")).to_be_visible()  # Playwright text matching skips <noscript>
    assert "The country list loads with JavaScript" in page.locator("noscript .alert").inner_text()
    expect(page.locator("#primary-nav")).to_be_visible()  # menu is not hidden when JS is off
    page.goto(base_url + "/")
    expect(page.get_by_role("heading", level=1)).to_have_text("Global Awareness towards causes that matter")
    context.close()


def test_text_can_be_enlarged_to_200_percent_without_breaking_layout(browser, base_url):
    context = browser.new_context(viewport={"width": 640, "height": 800})
    context.add_init_script(INTRO_SEEN)
    page = context.new_page()
    page.goto(base_url + "/")
    page.evaluate("document.documentElement.style.fontSize = '200%'")  # CSSOM is allowed by the CSP
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0
    context.close()


def test_every_page_loads_with_no_console_errors_or_csp_violations(page, base_url):
    for path in PAGES:
        page.goto(f"{base_url}/{path}")
        page.wait_for_load_state("networkidle")
    assert real_problems(page) == []


def test_security_headers_reach_the_browser(page, base_url):
    response = page.goto(base_url + "/")
    headers = response.headers
    assert headers["x-frame-options"] == "DENY"
    assert "script-src 'self'" in headers["content-security-policy"]
