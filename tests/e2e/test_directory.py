"""Ways to Help (the charity directory) and the "Ways to Help" section of country profiles, in a real browser.

Every organization here is an invented test fixture (backend/tests/charity_fixtures.py): names say TEST FIXTURE and
every address is on example.org. Nothing in these tests says anything about a real organization.
"""
import json
import re

import pytest
from playwright.sync_api import expect
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import real_problems

# the list request, with or without a query string (the plain page load has none)
LISTING = re.compile(r"/api/organizations(\?.*)?$")

AID = "TEST FIXTURE Aid One"
BRAVO = "TEST FIXTURE Bravo Café Relief"
CHARLIE = "TEST FIXTURE Charlie Clinics"
DELTA = "TEST FIXTURE Delta Suspended"


def open_directory(page, url, query=""):
    page.goto(f"{url}/help.html{query}")
    expect(page.locator("#directory-status")).not_to_have_text("")


def card(page, name):
    return page.locator("article.org").filter(has=page.get_by_role("heading", name=name, exact=True))


def card_names(page):
    return page.locator("article.org h3").all_inner_texts()


# ---------------------------------------------------------------------------------------- empty
def test_with_no_listings_the_page_explains_and_shows_nothing_invented(page, base_url):
    open_directory(page, base_url)
    expect(page.locator("#directory-status")).to_contain_text("No organizations are listed yet")
    assert page.locator("article.org").count() == 0
    assert page.locator("main a[href^='http']").count() == 0  # no outside links at all
    for select_id in ("f-country", "f-issue", "f-status"):
        assert page.locator(f"#{select_id} option").count() == 1  # only "All ...": nothing to filter by
    expect(page.get_by_role("heading", level=1)).to_have_text("Ways to Help")
    assert real_problems(page) == []


def test_the_page_explains_how_donating_works_and_what_each_label_means(page, base_url):
    open_directory(page, base_url)
    how = page.locator("section[aria-labelledby='how-title']")
    expect(how).to_contain_text("We never collect donations or payment details")
    expect(how).to_contain_text("never say an organization is independently audited or financially verified unless we found the evidence")
    legend = page.locator("section[aria-labelledby='legend-title']")
    for label in ("Verified organization", "Official website identified", "Listing under review"):
        expect(legend.locator("dt", has_text=label)).to_be_visible()
    expect(legend).to_contain_text("not a verification")
    expect(legend).to_contain_text("removed from this directory")


# ------------------------------------------------------------------------------------ listings
def test_listings_are_shown_verified_first_and_a_suspended_one_never(page, directory_url):
    open_directory(page, directory_url)
    assert card_names(page) == [AID, BRAVO, CHARLIE]
    expect(page.locator("#directory-status")).to_have_text("3 organizations")
    assert DELTA not in page.locator("main").inner_text() and "hidden program" not in page.locator("main").inner_text()
    badges = [card(page, n).locator(".badge-org").inner_text() for n in (AID, BRAVO, CHARLIE)]
    assert badges == ["Verified organization", "Official website identified", "Listing under review"]
    assert real_problems(page) == []


def test_a_verified_card_shows_mission_review_date_checks_and_evidence(page, directory_url):
    open_directory(page, directory_url)
    c = card(page, AID)
    expect(c).to_contain_text("TEST FIXTURE: an invented mission statement used only by automated tests.")
    expect(c.get_by_role("link", name="aid-one.example.org").first).to_have_attribute("href", "https://aid-one.example.org/")
    expect(c).to_contain_text("Last reviewed")
    expect(c.locator(".badge-old")).to_have_count(0)  # reviewed today, so not overdue
    details = c.locator("details", has_text="What we checked")
    details.locator("summary").click()
    items = details.locator("li").all_inner_texts()
    assert len(items) == 7 and all(": Checked, " in i for i in items)
    assert items[0].startswith("Legal identity and registration") and "Where donations go" in items[-1]
    evidence = details.get_by_role("link", name="evidence")
    assert evidence.count() == 7
    assert evidence.first.get_attribute("href") == "https://evidence.example.org/fixture-aid-one/legal_identity"
    expect(c.get_by_text("independent audit", exact=False)).to_have_count(0)  # never claimed without evidence


def test_a_listing_that_was_never_reviewed_says_so_and_has_no_checks(page, directory_url):
    open_directory(page, directory_url)
    c = card(page, BRAVO)
    expect(c).to_contain_text("Not yet reviewed by a person")
    c.locator("details", has_text="What we checked").locator("summary").click()
    expect(c).to_contain_text("No verification checks have been recorded yet.")
    expect(c.locator(".badge-org")).to_have_text("Official website identified")


def test_donation_links_go_straight_to_the_organizations_own_site_and_say_where(page, directory_url):
    open_directory(page, directory_url)
    c = card(page, AID)
    button = c.get_by_role("link", name="Go to the official donation page")
    expect(button).to_have_count(1)  # the second program has no link, so no button
    assert button.get_attribute("href") == "https://aid-one.example.org/donate"
    assert "noopener" in button.get_attribute("rel") and "noreferrer" in button.get_attribute("rel")
    expect(c).to_contain_text("Opens aid-one.example.org, the organization’s own site.")
    expect(c).to_contain_text("gifts go to its general fund")
    expect(c).to_contain_text("TEST FIXTURE: gifts go to the general fund.")
    expect(c).to_contain_text("No official donation link is listed for this program.")
    expect(card(page, BRAVO)).to_contain_text("gifts are restricted to this program")
    expect(card(page, BRAVO)).to_contain_text("TEST FIXTURE: restricted to wells.")
    # following the link leaves this site for exactly that address; nothing is sent to our API on the way
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.route("https://aid-one.example.org/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<p>official page</p>"))
    button.click()
    page.wait_for_url("https://aid-one.example.org/donate")
    assert not any("/api/" in u and "donat" in u for u in requests)


def test_every_outside_link_opens_safely_and_is_https(page, directory_url):
    open_directory(page, directory_url)
    page.locator("details.org-details > summary").evaluate_all("els => els.forEach(e => e.parentElement.open = true)")
    hrefs = page.locator("article.org a[href^='http']").evaluate_all("els => els.map(e => [e.href, e.rel])")
    assert len(hrefs) >= 20
    assert all(h.startswith("https://") and "noopener" in rel and "noreferrer" in rel for h, rel in hrefs), hrefs
    assert not any("example.org@" in h for h, _ in hrefs)


# ------------------------------------------------------------------------------------- filters
def test_filter_options_exist_only_where_a_listing_does(page, directory_url):
    open_directory(page, directory_url)
    countries = page.locator("#f-country option").all_inner_texts()
    assert countries[0] == "All countries"
    assert countries[1:] == ["Congo, The Democratic Republic of the (1)", "India (2)", "Kenya (1)"]
    assert not any("Bangladesh" in c for c in countries)  # only the suspended listing serves it
    issues = page.locator("#f-issue option").all_inner_texts()
    assert "Maternal and newborn health (1)" in issues and "Rare diseases (1)" not in issues and len(issues) == 5
    assert page.locator("#f-status option").all_inner_texts() == [
        "Any label", "Verified organization (1)", "Official website identified (1)", "Listing under review (1)"]


def test_choosing_filters_narrows_the_list_updates_the_count_and_the_address(page, directory_url):
    open_directory(page, directory_url)
    page.get_by_label("Country").select_option("IN")
    expect(page.locator("#directory-status")).to_have_text("2 organizations")
    assert card_names(page) == [AID, BRAVO]
    expect(page).to_have_url(re.compile(r"help\.html\?country=IN$"))
    page.get_by_label("Topic").select_option("water_sanitation_hygiene")
    expect(page.locator("#directory-status")).to_have_text("1 organization")
    assert card_names(page) == [BRAVO]
    expect(page).to_have_url(re.compile(r"country=IN&issue=water_sanitation_hygiene$"))
    page.get_by_label("How it was checked").select_option("verified")
    expect(page.locator("#directory-status")).to_have_text("No organizations match these filters.")
    assert card_names(page) == []


def test_search_ignores_accents_and_case_and_can_be_cleared(page, directory_url):
    open_directory(page, directory_url)
    page.get_by_label("Search").fill("CAFE")
    page.get_by_role("button", name="Show organizations").click()
    expect(page.locator("#directory-status")).to_have_text("1 organization")
    assert card_names(page) == [BRAVO]
    page.get_by_label("Search").fill("zzzz")
    page.keyboard.press("Enter")
    expect(page.locator("#directory-status")).to_have_text("No organizations match these filters.")
    page.get_by_role("button", name="Clear filters").click()
    expect(page.locator("#directory-status")).to_have_text("3 organizations")
    assert page.get_by_label("Search").input_value() == "" and page.get_by_label("Country").input_value() == ""
    expect(page.get_by_label("Country")).to_be_focused()
    expect(page).to_have_url(re.compile(r"help\.html$"))


def test_programs_that_match_the_filter_come_first_and_the_rest_are_folded_away(page, directory_url):
    open_directory(page, directory_url, "?country=IN&issue=child_health")
    assert card_names(page) == [AID]
    c = card(page, AID)
    expect(c.locator(".program").first.locator("h4")).to_have_text("TEST FIXTURE vaccination drive")
    folded = c.locator("details", has_text="Other programs of this organization (1)")
    assert not folded.evaluate("d => d.open")
    expect(folded.locator("h4")).to_have_text("TEST FIXTURE maternal clinic program")
    assert c.locator(".program h4").all_text_contents().count("TEST FIXTURE maternal clinic program") == 1  # shown once, not twice
    assert c.locator(".program h4").all_text_contents().count("TEST FIXTURE vaccination drive") == 1


def test_the_address_pre_fills_the_form_and_unknown_values_are_ignored_not_sent(page, directory_url):
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    open_directory(page, directory_url, "?country=ZZ&issue=%3Cscript%3E&status=suspended&q=" + "x" * 200)
    assert page.get_by_label("Country").input_value() == "" and page.get_by_label("Topic").input_value() == ""
    assert page.get_by_label("How it was checked").input_value() == ""
    assert len(page.get_by_label("Search").input_value()) == 80
    listing = [u for u in requests if "/api/organizations?" in u]
    assert listing and all("country=ZZ" not in u and "script" not in u and "suspended" not in u for u in listing), listing
    open_directory(page, directory_url, "?country=KE&status=verified")
    assert page.get_by_label("Country").input_value() == "KE"
    assert card_names(page) == [AID]


def test_a_link_to_one_listing_scrolls_to_it(page, directory_url):
    open_directory(page, directory_url, "?country=CD#org-fixture-charlie")
    c = card(page, CHARLIE)
    expect(c).to_be_in_viewport()
    open_directory(page, directory_url, "#org-%3Cimg%3E")  # a hostile fragment is simply not matched
    assert real_problems(page) == []


def test_the_form_is_labelled_and_works_from_the_keyboard(page, directory_url):
    open_directory(page, directory_url)
    for label in ("Country", "Topic", "How it was checked", "Search"):
        expect(page.get_by_label(label)).to_have_count(1)
    page.get_by_label("Country").focus()
    page.keyboard.press("ArrowDown")  # moves to the first country (Congo, DR) and fires change
    expect(page.locator("#directory-status")).to_have_text("1 organization")  # wait for the list to be rebuilt
    assert card_names(page) == [CHARLIE]
    first = page.locator("details.org-details > summary").first
    first.focus()
    page.keyboard.press("Enter")
    assert first.evaluate("e => e.parentElement.open")
    page.keyboard.press("Enter")
    assert not first.evaluate("e => e.parentElement.open")


# -------------------------------------------------------------------------------------- reports
def reports_in(directory_db):
    from app.database import make_engine
    from app.models import ListingReport

    engine = make_engine(directory_db)
    with Session(engine) as session:
        rows = [(r.report_type, r.message, r.program_id, r.status) for r in session.scalars(select(ListingReport).order_by(ListingReport.report_id))]
    engine.dispose()
    return rows


def open_report(page, name):
    c = card(page, name)
    c.get_by_text("Report a problem with this listing").click()
    return c.locator("form.report-form")


def test_a_report_is_sent_to_the_real_server_and_stored_anonymously(page, directory_url, directory_db):
    before = len(reports_in(directory_db))
    open_directory(page, directory_url)
    form = open_report(page, BRAVO)
    expect(form).to_contain_text("Reports are anonymous. We do not ask for your name or e-mail")
    form.get_by_label("What is wrong?").select_option("broken_link")
    form.get_by_label("Which part?").select_option(label="TEST FIXTURE wells")
    form.get_by_label("Describe the problem (10 to 1000 characters)").fill("TEST FIXTURE: the donate page shows an error today.")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/organizations/fixture-bravo/reports")) as sent:
        form.get_by_role("button", name="Send report").click()
    body = json.loads(sent.value.post_data)
    assert set(body) == {"report_type", "message", "program_id"} and body["report_type"] == "broken_link"  # the trap field is not sent
    expect(form.locator("[role=status]")).to_have_text("Thank you. Your report was sent for review.")
    assert form.get_by_label("Describe the problem (10 to 1000 characters)").input_value() == ""
    rows = reports_in(directory_db)
    assert len(rows) == before + 1
    report_type, message, program_id, status = rows[-1]
    assert (report_type, status) == ("broken_link", "new") and "donate page shows an error" in message and program_id


def test_a_report_that_is_too_short_is_not_sent(page, directory_url):
    requests = []
    page.on("request", lambda r: requests.append(r) if r.method == "POST" else None)
    open_directory(page, directory_url)
    form = open_report(page, AID)
    form.get_by_label("Describe the problem (10 to 1000 characters)").fill("broken")
    form.get_by_role("button", name="Send report").click()
    expect(form.locator("[role=status]")).to_have_text("Please write at least 10 characters.")
    expect(form.get_by_label("Describe the problem (10 to 1000 characters)")).to_be_focused()
    assert requests == []


@pytest.mark.parametrize("status, message", [
    (429, "You have sent several reports recently. Please try again later."),
    (422, "The report was not accepted. Check that you wrote between 10 and 1000 characters."),
    (500, "The report could not be sent. Please try again."),
])
def test_report_errors_are_explained_and_the_form_can_be_used_again(page, directory_url, status, message):
    page.route("**/api/organizations/*/reports", lambda route: route.fulfill(status=status, content_type="application/json", body='{"detail":"x"}'))
    open_directory(page, directory_url)
    form = open_report(page, AID)
    text = form.get_by_label("Describe the problem (10 to 1000 characters)")
    text.fill("TEST FIXTURE: this is long enough to send.")
    form.get_by_role("button", name="Send report").click()
    expect(form.locator("[role=status]")).to_have_text(message)
    expect(form.get_by_role("button", name="Send report")).to_be_enabled()
    assert text.input_value() == "TEST FIXTURE: this is long enough to send."  # nothing the person wrote is lost


def test_the_bot_trap_field_is_invisible_unreachable_and_hidden_from_assistive_technology(page, directory_url):
    open_directory(page, directory_url)
    form = open_report(page, AID)
    trap = form.locator("input[name=website]")
    assert trap.evaluate("e => e.closest('.trap').getAttribute('aria-hidden')") == "true"
    assert trap.get_attribute("tabindex") == "-1"
    box = trap.bounding_box()
    assert box is None or box["x"] < 0 or box["width"] <= 1
    page.get_by_label("Describe the problem (10 to 1000 characters)").first.focus()
    for _ in range(8):
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.name") != "website"


# ------------------------------------------------------------------------------ hostile data
def test_hostile_text_and_links_from_the_api_are_inert(page, directory_url):
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

    def tamper(route):
        body = route.fetch().json()
        first = body["items"][0]
        first["name"] = "<img src=x onerror=alert(1)>Evil Aid"
        first["mission"] = "<script>window.hacked=1</script> mission"
        first["official_website"] = "javascript:alert(2)"
        first["mission_source_url"] = "data:text/html,<script>alert(3)</script>"
        first["transparency_url"] = "http://not-https.example.org/"
        first["registration_url"] = "javascript:alert(4)"
        first["registration_note"] = "<b>bold</b>"
        for check in first["checks"]:
            check["evidence_url"] = "javascript:alert(5)"
        for program in first["programs"]:
            program["donation_url"] = "javascript:alert(6)"
            program["source_url"] = "ftp://x.example.org/"
            program["name"] = "<i>program</i>"
            program["donation_note"] = "<img src=y onerror=alert(7)>"
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route(LISTING, tamper)
    open_directory(page, directory_url)
    c = card(page, "<img src=x onerror=alert(1)>Evil Aid")
    expect(c).to_be_visible()
    c.locator("details.org-details > summary").evaluate_all("els => els.forEach(e => e.parentElement.open = true)")
    assert page.locator("article.org img, article.org script, article.org b, article.org i").count() == 0
    bad = page.locator("a[href^='javascript'], a[href^='data'], a[href^='http:'], a[href^='ftp']").evaluate_all("els => els.map(e => e.outerHTML)")
    assert bad == []
    expect(c.get_by_role("link", name="Go to the official donation page")).to_have_count(0)
    expect(c).to_contain_text("No official donation link is listed for this program.")
    expect(c).to_contain_text("<script>window.hacked=1</script> mission")  # shown as text
    assert page.evaluate("() => window.hacked") is None and dialogs == []
    assert real_problems(page) == []


def test_an_api_failure_shows_an_error_with_a_retry_that_works(page, directory_url):
    calls = {"n": 0}

    def flaky(route):
        calls["n"] += 1
        if calls["n"] == 1:
            route.fulfill(status=500, content_type="application/json", body='{"detail":"boom"}')
        else:
            route.continue_()

    page.route(LISTING, flaky)
    page.goto(f"{directory_url}/help.html")
    alert = page.locator("#directory-error [role=alert]")
    expect(alert).to_contain_text("The directory could not be loaded.")
    alert.get_by_role("button", name="Try again").click()
    expect(page.locator("#directory-status")).to_have_text("3 organizations")
    expect(alert).to_have_count(0)


def test_if_the_filter_list_cannot_load_the_page_says_so(page, directory_url):
    page.route("**/api/organizations/filters", lambda route: route.fulfill(status=503, content_type="application/json", body='{"detail":"x"}'))
    page.goto(f"{directory_url}/help.html")
    expect(page.locator("#directory-error [role=alert]")).to_contain_text("The directory could not be loaded.")
    assert page.locator("article.org").count() == 0


# ------------------------------------------------------------------------------------ phones
def test_the_directory_fits_a_phone_and_touch_targets_are_large_enough(mobile, directory_url):
    def long_names(route):
        body = route.fetch().json()
        body["items"][0]["name"] = "TEST FIXTURE " + "Extraordinarilylongorganizationname" * 3
        body["items"][0]["official_website"] = "https://" + "a" * 60 + ".example.org/" + "b" * 200
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    mobile.route(LISTING, long_names)
    open_directory(mobile, directory_url)
    mobile.locator("details.org-details > summary").evaluate_all("els => els.forEach(e => e.parentElement.open = true)")
    width = mobile.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert width[0] <= width[1], width
    for locator in (mobile.get_by_role("button", name="Show organizations"), mobile.get_by_role("button", name="Clear filters"),
                    mobile.get_by_role("link", name="Go to the official donation page").first,
                    mobile.get_by_role("button", name="Send report").first):
        box = locator.bounding_box()
        assert box["height"] >= 44 - 0.5, (locator, box)
    for summary in mobile.locator("details.org-details > summary").all()[:3]:
        assert summary.bounding_box()["height"] >= 44 - 0.5


# ---------------------------------------------------------------- Ways to Help on country pages
def open_country(page, url, code):
    page.goto(f"{url}/country.html?code={code}")
    expect(page.locator("#country-content")).to_be_visible()
    expect(page.locator("#ways-list")).not_to_be_empty()


def test_a_country_page_lists_organizations_with_a_documented_program_there(page, directory_url):
    open_country(page, directory_url, "KE")
    section = page.locator("#ways-to-help")
    expect(section.get_by_role("heading", level=2)).to_have_text("Ways to Help")
    expect(section).to_contain_text("Organizations with a documented program in Kenya. This is not a list of what Kenya needs")
    items = section.locator("ul.ways > li")
    assert items.count() == 1  # the suspended listing also serves Kenya but is never shown
    expect(items.first).to_contain_text(AID)
    expect(items.first.locator(".badge-org")).to_have_text("Verified organization")
    programs = items.first.locator("ul.plain-list li").all_inner_texts()
    assert sorted(programs) == ["TEST FIXTURE maternal clinic program – Maternal and newborn health",
                                "TEST FIXTURE vaccination drive – Child health"]
    link = items.first.get_by_role("link", name=AID)
    assert link.get_attribute("href") == "help.html?country=KE#org-fixture-aid-one"
    assert DELTA not in section.inner_text()
    section.get_by_role("link", name="See all organizations and how each was checked").click()
    expect(page).to_have_url(re.compile(r"help\.html\?country=KE$"))
    expect(page.locator("#directory-status")).to_have_text("1 organization")
    assert card_names(page) == [AID]


def test_the_listing_link_on_a_country_page_lands_on_that_organization(page, directory_url):
    open_country(page, directory_url, "IN")
    page.locator("#ways-to-help ul.ways").get_by_role("link", name=BRAVO).click()
    expect(page).to_have_url(re.compile(r"help\.html\?country=IN#org-fixture-bravo$"))
    expect(card(page, BRAVO)).to_be_in_viewport()


def test_a_country_without_a_listing_says_so_instead_of_inventing_one(page, directory_url):
    open_country(page, directory_url, "BR")
    section = page.locator("#ways-to-help")
    expect(section).to_contain_text("No organization with a documented program in Brazil is listed yet.")
    assert section.locator("ul.ways").count() == 0
    # Bangladesh has one listing, suspended, which must not appear
    open_country(page, directory_url, "BD")
    expect(page.locator("#ways-to-help")).to_contain_text("No organization with a documented program in Bangladesh is listed yet.")


def test_the_country_page_has_a_table_of_contents_entry_and_survives_an_api_failure(page, directory_url):
    page.route(LISTING, lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail":"x"}'))
    page.goto(f"{directory_url}/country.html?code=KE")
    expect(page.locator("#ways-list")).to_contain_text("Organizations could not be loaded right now.")
    expect(page.locator("#profile-toc").get_by_role("link", name="Ways to Help")).to_have_attribute("href", "#ways-to-help")
    expect(page.locator("#ways-list").get_by_role("link", name="See all organizations and how each was checked")).to_be_visible()
    expect(page.locator("#country-content")).to_be_visible()  # the rest of the profile is unaffected


def test_a_country_page_with_more_than_five_listings_links_to_all_of_them(page, directory_url):
    def many(route):
        body = route.fetch().json()
        item = body["items"][0]
        body["items"] = [dict(item, slug=f"fixture-extra-{i}", name=f"TEST FIXTURE Extra {i}") for i in range(5)]
        body["total"] = 8
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route(LISTING, many)
    open_country(page, directory_url, "KE")
    assert page.locator("#ways-to-help ul.ways > li").count() == 5
    expect(page.locator("#ways-list")).to_contain_text("See all 8 organizations for Kenya")


# --------------------------------------------------------------------- more behaviour that must not regress
def test_the_overdue_badge_appears_only_for_a_listing_that_was_reviewed_and_is_now_old(page, directory_url):
    def age(route):
        body = route.fetch().json()
        body["items"][0].update(review_overdue=True, last_reviewed="2025-01-02")       # reviewed, but long ago
        body["items"][1].update(review_overdue=True, last_reviewed=None)               # never reviewed: its own message instead
        body["items"][2].update(review_overdue=False, last_reviewed="2026-12-01")      # recent
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route(LISTING, age)
    open_directory(page, directory_url)
    assert card_names(page) == [AID, BRAVO, CHARLIE]
    expect(card(page, AID).locator(".badge-old")).to_have_text("Review is more than a year old")
    expect(card(page, AID)).to_contain_text("Last reviewed 2025-01-02")
    expect(card(page, BRAVO).locator(".badge-old")).to_have_count(0)
    expect(card(page, BRAVO)).to_contain_text("Not yet reviewed by a person")
    expect(card(page, CHARLIE).locator(".badge-old")).to_have_count(0)


def test_a_slow_answer_to_an_old_search_cannot_overwrite_the_newer_one(page, directory_url):
    held = []

    def hold_the_first_list_request(route):
        if not held:
            held.append(route)  # the page's first request waits here
        else:
            route.continue_()

    page.route(LISTING, hold_the_first_list_request)
    page.goto(f"{directory_url}/help.html")
    page.get_by_label("Country").select_option("IN")  # a newer request, answered at once
    expect(page.locator("#directory-status")).to_have_text("2 organizations")
    assert card_names(page) == [AID, BRAVO]
    held[0].continue_()  # now the older answer (all three organizations) finally arrives
    page.wait_for_timeout(800)
    expect(page.locator("#directory-status")).to_have_text("2 organizations")
    assert card_names(page) == [AID, BRAVO]


def test_a_country_page_lists_only_the_programs_that_serve_that_country(page, directory_url):
    # Aid One's maternal program is listed for Kenya only, so India's page must not mention it.
    open_country(page, directory_url, "IN")
    item = page.locator("#ways-to-help ul.ways > li").filter(has_text=AID)
    assert item.locator("ul.plain-list li").all_inner_texts() == ["TEST FIXTURE vaccination drive – Child health"]
