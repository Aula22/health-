"""The public website, in a real browser, served from a sub-path the way GitHub Pages serves a project (Phase 7).

The site is built by tools/export_static.py into a temporary folder and served by a plain file server under /health-/ (no API, no
database), so anything that still needs a server, or that assumes the site sits at the root of its host, fails here. Unknown addresses
get the site's own 404 page with status 404, as GitHub Pages does.
"""
import functools
import http.server
import json
import re
import sys
import threading
from pathlib import Path

import pytest
from playwright.sync_api import expect

from conftest import INTRO_SEEN, real_problems
from test_accessibility import violations

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import export_static  # noqa: E402

PREFIX = "/health-"
REPO_URL = "https://github.com/example-owner/example-repo"


class SubPathHandler(http.server.SimpleHTTPRequestHandler):
    """Serves the folder under /health-/ and nothing else. A missing file is a 404 that shows the site's own 404.html."""

    def translate_path(self, path):
        if not (path == PREFIX or path.startswith(PREFIX + "/")):
            return str(Path(self.directory) / "__no_such_path__")
        return super().translate_path(path[len(PREFIX):] or "/")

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
def static_site(tmp_path_factory):
    out = tmp_path_factory.mktemp("pages") / "_site"
    export_static.export(out, site_url=f"https://pages.example.test{PREFIX}", repo_url=REPO_URL)
    handler = functools.partial(SubPathHandler, directory=str(out))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}{PREFIX}", out
    server.shutdown()


@pytest.fixture()
def url(static_site):
    return static_site[0]


def test_the_home_page_works_with_no_sign_in_and_no_errors(page, url):
    page.goto(url + "/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    expect(page.get_by_role("link", name="Skip to main content")).to_be_attached()
    expect(page.get_by_role("link", name=re.compile("sign in|log in|register|create an account|community", re.I))).to_have_count(0)
    expect(page.locator("footer")).to_contain_text("This site was last published on")
    page.wait_for_load_state("networkidle")
    assert real_problems(page) == []


def test_the_menu_has_the_five_reading_pages_and_the_footer_the_two_legal_pages(page, url):
    page.goto(url + "/")
    if page.get_by_role("button", name="Menu").is_visible():
        page.get_by_role("button", name="Menu").click()
    assert page.locator("#primary-nav a").all_inner_texts() == ["Home", "Explore Countries", "Global Issues", "Ways to Help", "About"]
    assert page.locator(".footer-legal a").all_inner_texts() == ["Privacy policy", "Terms of use"]


def test_the_country_list_and_its_search_work_from_saved_files(page, url):
    page.goto(url + "/explore.html")
    expect(page.locator(".country-list a").first).to_be_visible()
    assert page.locator(".country-list a").count() > 190
    page.goto(url + "/explore.html?q=turkiye")
    expect(page.get_by_role("link", name="Türkiye")).to_be_visible()
    page.goto(url + "/explore.html?q=zzzz-nothing")
    expect(page.locator("#country-groups, .country-list").first).not_to_contain_text("India")
    assert real_problems(page) == [] or all("404" not in p for p in real_problems(page))


def population(static_site, code):
    """The latest recorded population of a country, read from the saved profile (World Bank series SP.POP.TOTL)."""
    profile = json.loads((static_site[1] / "api" / "profiles" / f"{code}.json").read_text(encoding="utf-8"))
    item = next(i for s in profile["sections"] for i in s["indicators"] if i["code"] == "wdi.SP.POP.TOTL")
    return item["latest"]


def test_a_country_profile_shows_the_recorded_statistics_with_their_source_and_says_so_where_there_are_none(page, url, static_site):
    latest = population(static_site, "IN")
    page.goto(url + "/country.html?code=IN")
    expect(page.get_by_role("heading", level=1)).to_contain_text("India")
    page.wait_for_load_state("networkidle")
    content = page.locator("#country-content")
    expect(content).to_contain_text(f"{latest['value']:,.0f}")                       # the recorded number, written with thousands separators
    expect(content).to_contain_text(f"Reporting year {latest['year']}")
    expect(content).to_contain_text("These figures were loaded automatically from World Bank data. A person has not reviewed them yet")
    expect(content).to_contain_text("No country statistics are loaded yet for this topic")  # topics with no series (rare diseases and so on) say so
    assert latest["provenance"]["retrieval_date"] and latest["provenance"]["license_url"].startswith("https://data.worldbank.org/")
    assert real_problems(page) == []
    page.goto(url + "/country.html?code=IND")                     # the three-letter code works too
    expect(page.get_by_role("heading", level=1)).to_contain_text("India")


def facts_box(page, topic):
    return page.locator(f"#profile-sections .sourced-facts[data-topic='{topic}']")


def test_topics_with_no_statistics_show_sourced_statements_for_the_country_and_for_the_world(page, url):
    """Kenya has two statements of its own about neglected tropical diseases; every country gets the worldwide ones."""
    page.goto(url + "/country.html?code=KE")
    page.wait_for_load_state("networkidle")
    ntd = facts_box(page, "neglected_tropical_disease")
    expect(ntd.get_by_role("heading", name="From official sources: Kenya")).to_be_visible()
    expect(ntd).to_contain_text("WHO validated Kenya as having eliminated human African trypanosomiasis")
    expect(ntd).to_contain_text("WHO certified Kenya free of Guinea-worm disease in 2018")
    expect(ntd.get_by_role("heading", name="From official sources: worldwide")).to_be_visible()
    expect(ntd).to_contain_text("about 1.4 billion people needed interventions against neglected tropical diseases in 2024")
    # every statement names its source, links to it, and says what period it covers and the day it was read
    items = ntd.locator("li.fact")
    assert items.count() >= 9
    for i in range(items.count()):
        item = items.nth(i)
        expect(item.locator("a").first).to_have_attribute("href", re.compile(r"^https://"))
        expect(item).to_contain_text("Source:")
        expect(item).to_contain_text("Covers:")
        expect(item).to_contain_text("Read on 2026-12-19.")
    expect(ntd.locator("a").first).to_have_attribute("rel", "noopener noreferrer")
    # a peer-reviewed article is labelled as one, and links to its DOI
    rare = facts_box(page, "rare_disease")
    expect(rare).to_contain_text("peer-reviewed article")
    expect(rare.get_by_role("link", name=re.compile("Estimating cumulative point prevalence")).first).to_have_attribute("href", "https://doi.org/10.1038/s41431-019-0508-0")
    expect(rare).to_contain_text("between 3.5% and 5.9%")
    expect(rare).to_contain_text("covers only the 67.6% of diseases")
    assert real_problems(page) == []


def test_a_country_with_no_statements_of_its_own_gets_the_worldwide_ones_and_says_so(page, url):
    page.goto(url + "/country.html?code=CL")
    page.wait_for_load_state("networkidle")
    box = facts_box(page, "humanitarian")
    expect(box.get_by_role("heading", name="From official sources: worldwide")).to_be_visible()
    expect(box.get_by_role("heading", name=re.compile("^From official sources: Chile"))).to_have_count(0)
    expect(box).to_contain_text("117.8 million people worldwide were forcibly displaced")
    expect(box).not_to_contain_text("hosted 2.8 million")                    # Colombia's own figure is not shown on Chile's page


def test_figures_for_one_country_are_shown_on_that_country_only(page, url):
    page.goto(url + "/country.html?code=SD")
    page.wait_for_load_state("networkidle")
    box = facts_box(page, "humanitarian")
    expect(box.get_by_role("heading", name="From official sources: Sudan")).to_be_visible()
    expect(box).to_contain_text("9.1 million")
    expect(box).to_contain_text("refugees from Sudan grew to 2.8 million")
    page.goto(url + "/country.html?code=CO")
    page.wait_for_load_state("networkidle")
    box = facts_box(page, "humanitarian")
    expect(box).to_contain_text("Colombia hosted 2.8 million refugees")
    expect(box).to_contain_text("7.2 million people living in internal displacement")
    expect(box).not_to_contain_text("refugees from Sudan grew")


def test_the_page_with_sourced_statements_passes_axe(make_page, url):
    page = make_page(init=[INTRO_SEEN], bypass_csp=True)
    page.goto(url + "/country.html?code=KE")
    expect(page.locator("#sec-humanitarian .sourced-facts li.fact").first).to_be_visible()
    assert violations(page) == []


def test_the_comparison_page_works_from_the_saved_profiles(page, url, static_site):
    india, kenya = population(static_site, "IN"), population(static_site, "KE")
    page.goto(url + "/compare.html?countries=IN,KE&indicator=wdi.SP.POP.TOTL")
    result = page.locator("#compare-result")
    expect(result).to_be_visible()
    rows = result.locator("table tbody tr")
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text("India")
    expect(rows.nth(0)).to_contain_text(f"{india['value']:,.0f}")
    expect(rows.nth(1)).to_contain_text(f"{kenya['value']:,.0f}")
    expect(page.locator("#compare-heading")).to_have_text("Population, total")
    assert real_problems(page) == []


def test_choosing_countries_in_the_comparison_form_runs_the_comparison_without_a_server(page, url, static_site):
    page.goto(url + "/compare.html")
    expect(page.locator("#compare-indicator optgroup").first).to_be_attached()
    assert page.locator("#compare-indicator option").count() > 2
    page.get_by_label("Measure").select_option(value="wdi.SP.POP.TOTL")
    page.locator("#compare-country-1").select_option(value="BR")
    page.locator("#compare-country-2").select_option(value="NG")
    page.locator("#compare-country-3").select_option(value="CD")
    page.get_by_role("button", name="Compare").click()
    expect(page.locator("#compare-result table tbody tr")).to_have_count(3)
    expect(page.locator("#compare-heading")).to_be_focused()
    expect(page).to_have_url(re.compile(r"compare\.html\?countries=BR%2CNG%2CCD&indicator=wdi\.SP\.POP\.TOTL"))
    assert real_problems(page) == []


def test_the_comparison_result_passes_axe_too(make_page, url):
    page = make_page(init=[INTRO_SEEN], bypass_csp=True)
    page.goto(url + "/compare.html?countries=IN,KE,CD&indicator=wdi.SP.POP.TOTL")
    expect(page.locator("#compare-result table tbody tr")).to_have_count(3)
    assert violations(page) == []


def test_the_ways_to_help_directory_lists_the_real_listings_and_filters_them(page, url, static_site):
    listings = json.loads((static_site[1] / "api" / "organizations.json").read_text(encoding="utf-8"))
    page.goto(url + "/help.html")
    for org in listings:
        expect(page.get_by_role("heading", name=org["name"]).first).to_be_visible()
    page.goto(url + "/help.html?q=zzzz-nothing-like-this")
    expect(page.get_by_role("heading", name=listings[0]["name"])).to_have_count(0)
    page.goto(url + "/help.html?country=ZZ")
    page.wait_for_load_state("networkidle")
    assert real_problems(page) == []


def test_a_country_page_lists_the_organizations_with_a_documented_program_there(page, url):
    page.goto(url + "/country.html?code=KE")
    expect(page.get_by_role("heading", level=1)).to_contain_text("Kenya")
    ways = page.locator("#ways-list")
    expect(ways.get_by_role("link", name=re.compile("Direct Relief"))).to_be_visible()
    assert ways.locator("ul.ways > li").count() >= 3
    expect(ways.locator("a[href*='help.html?country=KE']").first).to_be_visible()   # the full list for this country
    page.goto(url + "/country.html?code=US")                                         # no listing names the United States
    expect(page.locator("#ways-list")).to_contain_text("No organization with a documented program in")


def test_a_listing_offers_a_link_to_the_public_issue_page_and_no_form(page, url):
    page.goto(url + "/help.html")
    expect(page.locator("article").first).to_be_visible()
    link = page.get_by_role("link", name=re.compile("Suggest a correction")).first
    expect(link).to_have_attribute("href", REPO_URL + "/issues")
    assert page.locator("textarea, form.report-form, details.report").count() == 0


def test_the_search_page_finds_explainers_and_countries(page, url):
    page.goto(url + "/search.html?q=water")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.locator("main")).to_contain_text("Water")
    page.goto(url + "/search.html?q=kenya")
    expect(page.get_by_role("link", name="Kenya").first).to_be_visible()
    assert real_problems(page) == []


@pytest.mark.parametrize("path", ["login.html", "register.html", "forgot.html", "community.html", "account.html", "moderation.html", "admin.html", "discussion-new.html", "guidelines.html"])
def test_the_pages_for_accounts_and_the_community_do_not_exist_and_the_visitor_gets_the_not_found_page(page, url, path):
    response = page.goto(f"{url}/{path}")
    assert response.status == 404
    expect(page.get_by_role("heading", level=1)).to_have_text("Page not found")
    expect(page.get_by_role("link", name="Ways to Help").last).to_be_visible()
    assert page.locator("main form, main input, main textarea").count() == 0
    page.wait_for_load_state("networkidle")


def test_a_missing_page_deep_in_the_site_still_shows_its_styles_and_leads_back(page, url):
    response = page.goto(f"{url}/no/such/place/at-all.html")
    assert response.status == 404
    expect(page.get_by_role("heading", level=1)).to_have_text("Page not found")
    assert page.evaluate("getComputedStyle(document.querySelector('.site-header')).display") != "inline", "the stylesheet did not load"
    assert page.evaluate("getComputedStyle(document.querySelector('.skip-link')).position") in ("absolute", "fixed")
    page.get_by_role("navigation", name="Primary").get_by_role("link", name="Explore Countries").click()
    expect(page).to_have_url(re.compile(re.escape(url) + "/explore.html$"))
    expect(page.locator(".country-list a").first).to_be_visible()


def test_the_privacy_and_terms_pages_describe_a_site_with_no_accounts(page, url):
    page.goto(url + "/privacy.html")
    expect(page.get_by_role("heading", level=1)).to_have_text("Privacy policy")
    expect(page.locator("main")).to_contain_text("There are no accounts, no comments, no forms that send information")
    expect(page.get_by_role("link", name="Read GitHub's privacy statement")).to_have_attribute("href", export_static.GITHUB_PRIVACY_URL)
    expect(page.get_by_role("link", name="Open the project's issue page")).to_have_attribute("href", REPO_URL + "/issues")
    assert page.locator("main form, main input, main textarea").count() == 0
    page.goto(url + "/terms.html")
    expect(page.get_by_role("heading", level=1)).to_have_text("Terms of use")
    expect(page.locator("main")).to_contain_text("You do not need to agree to anything to read the site")
    assert page.locator("main form, main input, main textarea").count() == 0


def test_visiting_the_whole_site_sets_no_cookies_and_keeps_one_note_at_most(page, url):
    for path in ("/", "/explore.html", "/country.html?code=KE", "/help.html", "/search.html?q=water", "/about.html", "/privacy.html", "/terms.html"):
        page.goto(url + path)
        page.wait_for_load_state("networkidle")
    assert page.context.cookies() == []
    assert page.evaluate("document.cookie") == ""
    assert page.evaluate("Object.keys(localStorage)") == []                       # nothing is kept beyond the tab
    assert page.evaluate("Object.keys(sessionStorage)") in ([], ["ga.introSeen"])  # at most the note that the intro has played in this tab


def test_every_request_stays_inside_the_site_and_none_fails(page, url):
    seen, failed = [], []
    page.on("request", lambda r: seen.append(r.url))
    page.on("response", lambda r: failed.append((r.status, r.url)) if r.status >= 400 else None)
    for path in ("/", "/explore.html", "/country.html?code=KE", "/help.html", "/issues.html", "/search.html?q=ke", "/about.html", "/privacy.html", "/terms.html", "/compare.html",
                 "/compare.html?countries=IN,KE&indicator=wdi.SP.POP.TOTL"):
        page.goto(url + path)
        page.wait_for_load_state("networkidle")
    assert failed == [], failed
    origin = url.split(PREFIX)[0]
    assert all(u.startswith(url + "/") or u.startswith("data:") for u in seen), [u for u in seen if not u.startswith(url)]
    assert not [u for u in seen if u.startswith(origin + "/api/")], "a request went to the root-level API, which does not exist on a static site"
    assert not [u for u in seen if re.search(r"/auth/|login|register|csrf", u)], "a page still asks about a signed-in person"
    assert any(u.endswith("api/countries.json") for u in seen) and any(u.endswith("api/organizations.json") for u in seen)


def test_a_first_visit_runs_the_opening_tour_with_the_reviewed_photos_and_can_skip_it(make_page, url, static_site):
    photos = json.loads((static_site[1] / "api" / "media" / "intro.json").read_text(encoding="utf-8"))
    assert photos, "the public site publishes the reviewed photographs"
    page = make_page(init=[])
    page.goto(url + "/")
    expect(page.get_by_role("dialog")).to_be_visible()
    first = page.get_by_role("dialog").locator("img").first
    expect(first).to_be_attached()
    page.wait_for_function("() => [...document.querySelectorAll('[role=dialog] img')].some(i => i.complete && i.naturalWidth > 0)")
    # the reel shows a different handful of the published photographs on every visit, so check that the creator of the picture on screen is named
    page.wait_for_function("(credits) => credits.some(c => document.querySelector('[role=dialog]').textContent.includes(c))", arg=[p["credit"] for p in photos])
    page.get_by_role("button", name="Skip intro").click()
    expect(page.get_by_role("dialog")).to_be_hidden()
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    assert real_problems(page) == []


def test_a_country_page_shows_the_published_photographs_taken_there(make_page, url, static_site):
    photos = json.loads((static_site[1] / "api" / "media" / "intro.json").read_text(encoding="utf-8"))
    by_country = {}
    for photo in photos:
        by_country.setdefault(photo["country_iso2"], []).append(photo)
    page = make_page(init=[INTRO_SEEN])
    for iso, mine in by_country.items():
        page.goto(f"{url}/country.html?code={iso}")
        figures = page.locator("#country-photos figure.country-photo")
        expect(figures).to_have_count(len(mine))
        for photo, figure in zip(mine, [figures.nth(i) for i in range(len(mine))]):
            expect(figure.locator("img")).to_have_attribute("alt", photo["alt_text"])
            expect(figure.locator(".photo-meta")).to_contain_text(photo["credit"])
            figure.scroll_into_view_if_needed()   # the pictures load lazily, only once they are near the screen
            page.wait_for_function("(el) => el.complete && el.naturalWidth > 0", arg=figure.locator("img").element_handle())
    absent = next(code for code in ("FR", "DE", "JP", "CA", "AU") if code not in by_country)   # a country with no published photograph
    page.goto(f"{url}/country.html?code={absent}")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    expect(page.locator("#country-photos")).to_be_hidden()
    assert real_problems(page) == []


def test_the_opening_photo_reel_plays_first_names_every_creator_and_passes_axe(make_page, url, static_site):
    photos = json.loads((static_site[1] / "api" / "media" / "intro.json").read_text(encoding="utf-8"))
    page = make_page(init=[], bypass_csp=True)  # bypass_csp only so the accessibility checker can be injected
    page.goto(url + "/")
    page.wait_for_function("() => window.GAIntro && window.GAIntro.status().mode === 'reel'", timeout=30000)
    page.get_by_role("button", name="Pause animation").click()
    reel = page.evaluate("() => window.GAIntro.status().reel")
    assert reel["photos"] == min(4, len(photos)) and reel["duration"] <= 16
    page.evaluate("(t) => window.GAIntro._seekReel(t)", reel["duration"] * 0.5 / reel["photos"])
    slide = page.locator(".reel-slide.is-current")
    expect(slide.locator("img")).to_be_visible()
    credits = {p["credit"] for p in photos}
    assert any(c in slide.locator(".intro-meta").text_content() for c in credits)  # the photographer is named on screen
    assert slide.get_by_role("link", name=re.compile("License:")).get_attribute("href").startswith("https://")
    assert violations(page) == []
    assert real_problems(page) == []


@pytest.mark.parametrize("path", ["index.html", "explore.html", "country.html?code=IN", "help.html", "issues.html", "privacy.html", "terms.html", "nothing-here.html"])
def test_the_site_passes_axe_too(make_page, url, path):
    page = make_page(init=[INTRO_SEEN], bypass_csp=True)
    page.goto(f"{url}/{path}")
    expect(page.get_by_role("heading", level=1).first).to_be_visible()
    assert violations(page) == []


def test_the_policy_in_the_page_blocks_what_a_header_would_have_blocked(make_page, url):
    page = make_page(init=[INTRO_SEEN])
    page.goto(url + "/explore.html")
    blocked = page.evaluate("""() => new Promise(resolve => {
        document.addEventListener('securitypolicyviolation', e => resolve(e.violatedDirective));
        const s = document.createElement('script'); s.textContent = 'window.x = 1'; document.head.appendChild(s);
        setTimeout(() => resolve('none'), 1500);
    })""")
    assert blocked.startswith("script-src"), blocked
