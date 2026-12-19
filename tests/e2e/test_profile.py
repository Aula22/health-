"""Country profile and comparison pages, in a real browser, against a real server and database.

The database behind `loaded_url` was filled by the real loader from a SIMULATED World Bank API: the
numbers are invented test fixtures (see backend/tests/worldbank_fake.py), and no test here claims
anything about real countries.
"""
import json
import re

import pytest
from playwright.sync_api import expect

from conftest import real_problems


def stat(page, name):
    return page.locator("article.stat").filter(has=page.get_by_role("heading", name=name, exact=True))


def open_profile(page, url, code):
    page.goto(f"{url}/country.html?code={code}")
    expect(page.locator("#country-content")).to_be_visible()


MORTALITY = "Mortality rate, under-5"


# ------------------------------------------------------------------------------------ profile
def test_profile_shows_identity_sections_and_a_review_notice(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    expect(page.get_by_role("heading", level=1)).to_have_text("India")
    expect(page).to_have_title("India – Global Awareness")
    expect(page.locator("#country-flag")).to_have_attribute("aria-hidden", "true")
    expect(page.locator("#fact-region")).to_have_text("South Asia")
    expect(page.locator("#fact-income")).to_have_text("Lower middle income")
    expect(page.locator("#fact-income-note")).to_contain_text("not a judgement about the people")
    expect(page.locator("#fact-status")).to_have_text("Profile in review")
    expect(page.locator("#profile-banner")).to_contain_text("A person has not reviewed them yet")
    titles = page.locator("section.profile-section > h2").all_inner_texts()
    assert titles == ["Overview", "Healthcare access", "Diseases and health challenges", "Living conditions",
                      "Education", "Child labor and working conditions", "Humanitarian challenges",
                      "Progress and development"]
    expect(page.locator("#profile-toc a")).to_have_count(9)  # eight sections plus Ways to Help
    page.locator("#profile-toc a", has_text="Education").click()
    expect(page).to_have_url(re.compile(r"#sec-education$"))
    assert real_problems(page) == []


def test_an_indicator_card_gives_value_year_type_and_every_citation(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    card = stat(page, MORTALITY)
    expect(card.locator(".stat-value")).to_have_text("33.3 per 1,000 live births")
    expect(card.locator(".stat-badges")).to_contain_text("Reporting year 2022")
    expect(card.locator(".badge-type")).to_have_text("Estimate")
    expect(card.locator(".stat-change")).to_contain_text("Change from 2000 to 2022: 111.1 to 33.3 (improvement, -70.0%)")
    assert not card.locator("details.stat-details").evaluate("d => d.open")
    card.get_by_text("Definition, source and limits").click()
    details = card.locator("details.stat-details")
    expect(details).to_contain_text("TEST FIXTURE definition of under-five mortality.")
    expect(details).to_contain_text("TEST FIXTURE organisation A")
    expect(details).to_contain_text("Not yet reviewed by a person")
    expect(details).to_contain_text("SH.DYN.MORT")
    expect(details.get_by_role("link", name="World Bank Open Data (World Bank Group)")).to_have_attribute("href", "https://data.worldbank.org/")
    expect(details.get_by_role("link", name=re.compile("World Development Indicators: Mortality"))).to_have_attribute("href", "https://data.worldbank.org/indicator/SH.DYN.MORT")
    expect(details.get_by_role("link", name="https://data.worldbank.org/summary-terms-of-use")).to_be_visible()
    for link in details.locator("a").all():
        assert "noopener" in link.get_attribute("rel")
    expect(details).to_contain_text("The publisher issues its own notes on coverage and limitations")
    assert real_problems(page) == []


def test_the_chart_draws_only_stored_values_and_has_a_table_alternative(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    card = stat(page, MORTALITY)
    svg = card.locator("svg.chart")
    expect(svg).to_have_attribute("role", "img")
    labelled = svg.get_attribute("aria-labelledby").split()
    assert len(labelled) == 2
    for ident in labelled:
        assert page.locator(f"[id='{ident}']").count() == 1
    expect(svg.locator("title").first).to_have_text("Mortality rate, under-5, India, 2000 to 2022")
    expect(svg.locator("desc")).to_contain_text("2000: 111.1 per 1,000 live births; 2010: 77.7 per 1,000 live births; 2022: 33.3 per 1,000 live births")
    expect(svg.locator("circle.chart-dot")).to_have_count(3)  # one dot per stored year, none invented
    expect(svg.locator("line.chart-seg")).to_have_count(2)
    expect(svg.locator("line.chart-seg-gap")).to_have_count(2)  # both joins cross years without data
    expect(card.locator("figcaption")).to_contain_text("Dashed lines cross years with no reported value; they are not data")
    card.get_by_text("Show this chart as a table").click()
    rows = card.locator(".chart-table tbody tr")
    expect(rows).to_have_count(3)
    assert rows.first.locator("th, td").all_inner_texts() == ["2000", "111.1 per 1,000 live births", "Estimate"]


def test_one_year_of_data_gets_no_chart(page, loaded_url):
    open_profile(page, loaded_url, "KE")
    card = stat(page, "Maternal mortality ratio")
    expect(card.locator(".stat-value")).to_have_text("300 per 100,000 live births")
    expect(card.locator(".badge-type")).to_have_text("Modeled estimate")
    expect(card.locator("svg")).to_have_count(0)
    expect(card).to_contain_text("Only one year is available, so no trend can be drawn.")
    expect(card.locator(".stat-change")).to_have_count(0)


def test_numbers_are_formatted_with_thousands_separators_and_units(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    expect(stat(page, "Population, total").locator(".stat-value")).to_have_text("1,000,000,008 people")
    expect(stat(page, "Poverty headcount ratio at $3.00 a day (2021 PPP)").locator(".stat-value")).to_have_text("12.5% of population")


def test_missing_data_says_so_and_never_draws_anything(page, loaded_url):
    open_profile(page, loaded_url, "BR")
    card = stat(page, MORTALITY)
    expect(card.locator(".stat-value")).to_have_text("Data unavailable")
    expect(card).to_contain_text("The source has no figure for this country in the years we loaded.")
    expect(card.locator("svg")).to_have_count(0)
    expect(card.locator(".badge")).to_have_count(0)
    card.get_by_text("Definition, source and limits").click()
    expect(card.locator("details.stat-details")).to_contain_text("TEST FIXTURE definition of under-five mortality.")
    expect(page.locator("#fact-income")).to_have_text("Upper middle income")


def test_topics_without_any_approved_data_are_named_not_hidden(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    diseases = page.locator("#sec-diseases")
    expect(diseases).to_contain_text("No country statistics are loaded yet for this topic: Diseases with a major burden.")
    expect(diseases).to_contain_text("No country statistics are loaded yet for this topic: Neglected tropical diseases.")
    expect(diseases).to_contain_text("No country statistics are loaded yet for this topic: Rare diseases.")
    expect(diseases).to_contain_text("not medical advice")
    expect(page.locator("#sec-child_labor")).to_contain_text("No country statistics are loaded yet for this topic: Child labor.")
    expect(page.locator("#sec-education")).to_contain_text("Enrollment counts children registered at school")
    expect(page.locator("#sec-humanitarian")).to_contain_text("Interpretation is kept separate")
    # Where the site has a sourced explainer for an empty topic, the notice points to it; where it has none, it does not invent one.
    ntd = diseases.get_by_role("link", name="Read about Neglected tropical diseases and where the official figures are published.")
    expect(ntd).to_have_attribute("href", "issues.html#ntd")
    rare = diseases.get_by_role("link", name="Read about Rare diseases and where the official figures are published.")
    expect(rare).to_have_attribute("href", "issues.html#rare")
    expect(page.locator("#sec-humanitarian .notice a")).to_have_count(0)


def test_a_country_with_nothing_loaded_is_honest_about_it(page, loaded_url):
    open_profile(page, loaded_url, "FR")
    expect(page.locator("#profile-banner")).to_contain_text("No statistics are shown for this country yet")
    expect(page.locator("#fact-region")).to_have_text("Data unavailable")
    expect(page.locator("#fact-income")).to_have_text("Data unavailable")
    expect(page.locator("#fact-status")).to_have_text("Profile not started")
    assert page.locator("article.stat:not(.stat-missing)").count() == 0
    expect(page.locator("svg.chart")).to_have_count(0)


def test_old_data_is_flagged_and_can_be_filtered(page, loaded_url):
    open_profile(page, loaded_url, "CD")
    card = stat(page, MORTALITY)
    expect(card.locator(".stat-value")).to_have_text("133.3 per 1,000 live births")
    expect(card.locator(".badge-old")).to_contain_text("Older data:")
    expect(card).to_contain_text("The latest value this source reports for this country is from 2001.")
    total = page.locator("article.stat").count()
    page.get_by_label("Hide data that is 5 or more years old").check()
    expect(card).to_be_hidden()
    expect(page.locator("#filter-status")).to_contain_text(f"of {total} indicators")
    page.get_by_label("Hide data that is 5 or more years old").uncheck()
    expect(card).to_be_visible()
    expect(page.locator("#filter-status")).to_have_text("")


def test_indicators_without_data_can_be_hidden(page, loaded_url):
    open_profile(page, loaded_url, "BR")
    assert page.locator("article.stat:visible").count() == 4
    page.get_by_label("Hide indicators without data").check()
    expect(page.locator("article.stat:visible")).to_have_count(0)
    expect(page.locator("#filter-status")).to_have_text("Showing 0 of 4 indicators.")
    page.get_by_label("Hide indicators without data").uncheck()
    assert page.locator("article.stat:visible").count() == 4


def test_progress_section_lists_change_over_time_with_links_to_the_cards(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    table = page.locator("#sec-progress table.data-table")
    expect(table.locator("caption")).to_have_text("First and last reported value of each measure with a long enough history")
    row = table.locator("tbody tr", has_text="Mortality rate, under-5")
    expect(row).to_contain_text("2000 – 2022")
    expect(row).to_contain_text("improvement, -70.0%")
    # the unit is given once, under the measure name, and the From/To cells hold bare numbers
    expect(row.locator("th .unit-under")).to_have_text("per 1,000 live births")
    expect(row.locator("td").nth(1)).to_have_text("111.1")
    expect(row.locator("td").nth(2)).to_have_text("33.3")
    poverty = table.locator("tbody tr", has_text="Poverty headcount ratio")
    expect(poverty.locator("th .unit-under")).to_have_text("% of population")
    expect(poverty.locator("td").nth(1)).to_have_text("25.5%")
    expect(poverty.locator("td").nth(2)).to_have_text("12.5%")
    row.get_by_role("link").click()
    expect(page).to_have_url(re.compile(r"#stat-wdi-sh-dyn-mort$"))
    expect(table.locator("tbody tr")).to_have_count(3)  # mortality, maternal mortality, poverty: the three with 5+ years


def test_progress_summary_is_empty_when_no_history_is_long_enough(page, loaded_url):
    open_profile(page, loaded_url, "CD")
    expect(page.locator("#sec-progress")).to_contain_text("No loaded measure has at least 5 years of history for this country.")


def test_profile_links_to_the_comparison_tool(page, loaded_url):
    open_profile(page, loaded_url, "KE")
    link = page.get_by_role("link", name="Compare Kenya with other countries")
    expect(link).to_have_attribute("href", "compare.html?countries=KE")


def test_hostile_text_in_data_is_shown_as_text_and_bad_links_are_dropped(page, loaded_url):
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

    def tamper(route):
        body = route.fetch().json()
        for section in body["sections"]:
            for ind in section["indicators"]:
                if ind["code"] == "wdi.SH.DYN.MORT":
                    ind["name"] = "<img src=x onerror=alert(1)>Mortality"
                    ind["definition"] = "<script>window.hacked=1</script>"
                    ind["latest"]["provenance"]["dataset_url"] = "javascript:alert(1)"
                    ind["latest"]["provenance"]["source_url"] = "data:text/html,<script>alert(2)</script>"
        body["country"]["name"] = "<b onmouseover=alert(3)>India</b>"
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route("**/api/countries/IN/profile", tamper)
    open_profile(page, loaded_url, "IN")
    card = stat(page, "<img src=x onerror=alert(1)>Mortality")
    expect(card).to_be_visible()
    card.get_by_text("Definition, source and limits").click()
    expect(card.locator("details.stat-details")).to_contain_text("<script>window.hacked=1</script>")
    assert page.locator("article img, h1 b, main img").count() == 0
    assert page.locator("a[href^='javascript'], a[href^='data']").count() == 0
    assert page.evaluate("() => window.hacked") is None
    assert dialogs == []
    assert real_problems(page) == []


# ------------------------------------------------------------------------------------ photographs
# TEST FIXTURES: invented photo records and a one-pixel image, served through route mocks. Nothing here is a real photograph.
PIXEL = __import__("base64").b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


def fixture_photo(n, iso, name, **overrides):
    photo = {
        "slug": f"test-{n}", "url": f"media/test-photo-{n}.png", "caption": f"TEST FIXTURE caption {n}",
        "alt_text": f"TEST FIXTURE image {n}", "credit": f"Test Fixture Credit {n}",
        "license_name": "CC BY 2.0", "license_url": "https://creativecommons.org/licenses/by/2.0/",
        "source_url": "https://commons.wikimedia.org/wiki/File:Example.jpg", "taken_year": 2012,
        "theme": "water", "country_iso2": iso, "country_name": name,
    }
    photo.update(overrides)
    return photo


def mock_photos(page, photos, status=200):
    page.route("**/api/media/intro", lambda r: r.fulfill(status=status, content_type="application/json", body=json.dumps(photos)))
    page.route("**/media/test-photo-*", lambda r: r.fulfill(status=200, content_type="image/png", body=PIXEL))


def test_a_country_page_shows_the_approved_photographs_taken_there_with_credit_and_license(page, loaded_url):
    mock_photos(page, [fixture_photo(1, "IN", "India"), fixture_photo(2, "KE", "Kenya"), fixture_photo(3, "IN", "India")])
    open_profile(page, loaded_url, "IN")
    section = page.locator("#country-photos")
    expect(section).to_be_visible()
    expect(section.get_by_role("heading", level=2, name="Photographs")).to_be_visible()
    expect(section.locator("#photos-intro")).to_contain_text("taken in India")
    figures = section.locator("figure.country-photo")
    expect(figures).to_have_count(2)  # the two taken in India, not the one taken in Kenya
    first = figures.nth(0)
    expect(first.locator("img")).to_have_attribute("alt", "TEST FIXTURE image 1")
    expect(first.locator(".photo-caption")).to_have_text("TEST FIXTURE caption 1")
    expect(first.locator(".photo-meta")).to_have_text("taken 2012 · Photo: Test Fixture Credit 1")
    license_link = first.get_by_role("link", name=re.compile("License: CC BY 2.0"))
    expect(license_link).to_have_attribute("href", "https://creativecommons.org/licenses/by/2.0/")
    expect(license_link).to_have_attribute("target", "_blank")
    assert "noopener" in license_link.get_attribute("rel")
    expect(first.get_by_role("link", name=re.compile("View original"))).to_have_attribute("href", re.compile("^https://commons"))
    expect(page.locator("#profile-toc a")).to_have_count(10)  # eight sections, Photographs, Ways to Help
    expect(page.locator("#profile-toc li").nth(8).locator("a")).to_have_text("Photographs")
    page.locator("#profile-toc a", has_text="Photographs").click()
    expect(page).to_have_url(re.compile(r"#country-photos$"))
    assert real_problems(page) == []


def test_a_country_with_no_approved_photograph_has_no_photographs_section(page, loaded_url):
    mock_photos(page, [fixture_photo(2, "KE", "Kenya")])
    open_profile(page, loaded_url, "IN")
    expect(page.locator("#country-photos")).to_be_hidden()
    expect(page.locator("#profile-toc a")).to_have_count(9)
    assert real_problems(page) == []


def test_photographs_never_get_in_the_way_of_the_profile(page, loaded_url):
    mock_photos(page, {"detail": "boom"}, status=500)
    open_profile(page, loaded_url, "IN")
    expect(page.locator("#country-photos")).to_be_hidden()
    expect(page.get_by_role("heading", level=1)).to_have_text("India")
    expect(page.locator("#ways-to-help")).to_be_visible()


def test_hostile_photograph_data_is_shown_as_text_and_unsafe_entries_are_ignored(page, loaded_url):
    hostile = fixture_photo(1, "IN", "India", caption="<img src=x onerror=window.__pwned=1>", credit="<b>bold</b>",
                            license_url="javascript:window.__pwned=2", source_url="data:text/html,<script>1</script>")
    others = [
        fixture_photo(2, "IN", "India", url="https://evil.example/a.png"),     # not a local media file
        fixture_photo(3, "IN", "India", url="media/../../etc/passwd"),         # path tricks
        fixture_photo(4, "IN", "India", alt_text=""),                          # no alt text: never shown
    ]
    mock_photos(page, [hostile] + others)
    open_profile(page, loaded_url, "IN")
    figures = page.locator("#country-photos figure.country-photo")
    expect(figures).to_have_count(1)
    expect(figures.locator(".photo-caption")).to_have_text("<img src=x onerror=window.__pwned=1>")
    expect(figures.locator(".photo-meta")).to_contain_text("Photo: <b>bold</b>")
    assert page.locator("#country-photos .photo-caption img, #country-photos .photo-meta b").count() == 0
    assert page.evaluate("() => window.__pwned") is None
    assert page.locator("#country-photos a[href^='javascript'], #country-photos a[href^='data']").count() == 0
    expect(figures.locator(".photo-links")).to_contain_text("License: CC BY 2.0")  # still named, just not a link


def test_structure_headings_ids_and_requests(page, loaded_url):
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    open_profile(page, loaded_url, "IN")
    levels = page.evaluate("() => [...document.querySelectorAll('main h1, main h2, main h3, main h4')].map(h => +h.tagName[1])")
    assert levels[0] == 1 and all(b <= a + 1 for a, b in zip(levels, levels[1:])), levels
    duplicates = page.evaluate("() => { const ids = [...document.querySelectorAll('[id]')].map(e => e.id); return ids.filter((x, i) => ids.indexOf(x) !== i); }")
    assert duplicates == []
    assert all(u.startswith(loaded_url) or u.startswith("data:") for u in requests), [u for u in requests if not u.startswith(loaded_url)]
    assert any(u.endswith("/api/countries/IN/profile") for u in requests)


def test_profile_fits_a_phone_screen(mobile, loaded_url):
    open_profile(mobile, loaded_url, "IN")
    width = mobile.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert width[0] <= width[1], width
    box = stat(mobile, MORTALITY).locator("svg.chart").bounding_box()
    assert 0 < box["width"] <= 375
    stat(mobile, MORTALITY).get_by_text("Definition, source and limits").click()
    width = mobile.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert width[0] <= width[1], width


def test_summary_rows_are_keyboard_operable(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    summary = stat(page, MORTALITY).get_by_text("Definition, source and limits")
    summary.focus()
    page.keyboard.press("Enter")
    assert stat(page, MORTALITY).locator("details.stat-details").evaluate("d => d.open")
    page.keyboard.press("Enter")
    assert not stat(page, MORTALITY).locator("details.stat-details").evaluate("d => d.open")


def test_unknown_country_and_server_errors_still_behave(page, loaded_url):
    page.goto(f"{loaded_url}/country.html?code=ZZ")
    expect(page.get_by_role("alert")).to_contain_text("We could not find a country with the code “ZZ”.")
    page.route("**/api/countries/IN/profile", lambda route: route.fulfill(status=500, body="{}"))
    page.goto(f"{loaded_url}/country.html?code=IN")
    expect(page.get_by_role("alert")).to_contain_text("Something went wrong")
    page.unroute("**/api/countries/IN/profile")
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("India")


# ------------------------------------------------------------------------------------ compare
def compare_page(page, url, query=""):
    page.goto(f"{url}/compare.html{query}")
    expect(page.get_by_label("Measure")).to_be_visible()


def choose(page, indicator, *countries):
    page.get_by_label("Measure").select_option(value=indicator)
    for number, code in enumerate(countries, start=1):
        page.locator(f"#compare-country-{number}").select_option(value=code)
    page.get_by_role("button", name="Compare").click()


def test_compare_form_is_populated_from_the_data(page, loaded_url):
    compare_page(page, loaded_url)
    expect(page.locator("#compare-indicator optgroup").first).to_be_attached()      # the list is filled from the API a moment after the page shows
    groups = page.locator("#compare-indicator optgroup").evaluate_all("els => els.map(e => e.label)")
    assert groups == ["Overview", "Healthcare access", "Living conditions"]
    options = page.locator("#compare-indicator option").all_inner_texts()
    assert "Mortality rate, under-5 (per 1,000 live births)" in options
    assert not any("income group" in o.lower() for o in options)
    assert page.locator("#compare-country-1 option").count() >= 250
    expect(page.get_by_label("Country 3 (optional)", exact=True)).to_be_visible()


def test_comparing_two_countries_in_the_same_year(page, loaded_url):
    compare_page(page, loaded_url)
    choose(page, "wdi.SH.DYN.MORT", "IN", "KE")
    expect(page.locator("#compare-heading")).to_have_text("Mortality rate, under-5")
    expect(page.locator("#compare-heading")).to_be_focused()
    rows = page.locator("#compare-result table tbody tr")
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text("India")
    expect(rows.nth(0)).to_contain_text("33.3 per 1,000 live births")
    expect(rows.nth(0)).to_contain_text("2022")
    expect(rows.nth(0)).to_contain_text("Estimate")
    expect(rows.nth(1)).to_contain_text("44.4 per 1,000 live births")
    expect(rows.nth(0).get_by_role("link", name="India")).to_have_attribute("href", "country.html?code=IN")
    expect(page.locator("#compare-result")).to_contain_text("The latest figures are from the same year and the same source.")
    expect(page.locator("#compare-result")).to_contain_text("Same-year comparison: 2022")
    assert page.locator(".bar-row").count() == 2
    expect(page).to_have_url(re.compile(r"compare\.html\?countries=IN%2CKE&indicator=wdi\.SH\.DYN\.MORT"))
    assert real_problems(page) == []


def test_bars_are_proportional_and_the_text_carries_the_numbers(page, loaded_url):
    compare_page(page, loaded_url, "?countries=IN,KE&indicator=wdi.SH.DYN.MORT")
    expect(page.locator(".bar-row")).to_have_count(2)
    widths = page.locator(".bar").evaluate_all("els => els.map(e => e.getBoundingClientRect().width / e.parentElement.getBoundingClientRect().width)")
    assert widths[1] == pytest.approx(1.0, abs=0.01) and widths[0] == pytest.approx(33.3 / 44.4, abs=0.02)
    expect(page.locator(".bar-track").first).to_have_attribute("aria-hidden", "true")
    expect(page.locator(".bar-label").first).to_have_text("India (2022)")
    expect(page.locator(".bar-value").first).to_have_text("33.3 per 1,000 live births")


def test_url_prefills_and_runs_the_comparison_with_all_its_caveats(page, loaded_url):
    compare_page(page, loaded_url, "?countries=IN,KE,CD,BR&indicator=wdi.SH.DYN.MORT")
    result = page.locator("#compare-result")
    expect(result).to_be_visible()
    expect(page.locator("#compare-country-3")).to_have_value("CD")
    caveats = page.locator("ul.caveats li").all_inner_texts()
    assert any("No data is available for: Brazil." in c for c in caveats)
    assert any("far apart (2001, 2022)" in c and "not directly comparable" in c for c in caveats)
    assert any("5 or more years old: Congo" in c for c in caveats)
    expect(result).to_contain_text("no reporting year in common")
    expect(result.locator("tr.row-missing")).to_contain_text("Data unavailable")
    expect(result.locator("tr", has_text="Congo")).to_contain_text("Older data: 25 years old")
    expect(result.locator(".bar-row", has_text="Brazil")).to_contain_text("Data unavailable")
    assert result.locator(".bar").count() == 3


def test_small_year_gap_is_a_note_not_a_warning(page, loaded_url):
    compare_page(page, loaded_url, "?countries=IN,KE&indicator=wdi.SI.POV.DDAY")
    item = page.locator("ul.caveats li", has_text="far apart")
    expect(item).to_have_count(1)  # 2021 vs 2015 is 6 years: a warning
    expect(page.locator("#compare-result")).to_contain_text("Comparison note: Poverty figures come from household surveys")


def test_choosing_too_few_countries_explains_and_sends_nothing(page, loaded_url):
    seen = []
    page.on("request", lambda r: seen.append(r.url) if "/api/compare" in r.url else None)
    compare_page(page, loaded_url)
    page.get_by_label("Measure").select_option(value="wdi.SH.DYN.MORT")
    page.locator("#compare-country-1").select_option(value="IN")
    page.get_by_role("button", name="Compare").click()
    expect(page.get_by_role("alert")).to_contain_text("Choose at least two different countries.")
    page.locator("#compare-country-2").select_option(value="IN")  # the same country twice
    page.get_by_role("button", name="Compare").click()
    expect(page.get_by_role("alert")).to_contain_text("Choose at least two different countries.")
    page.locator("#compare-country-2").select_option(value="KE")
    page.get_by_label("Measure").select_option(value="")
    page.get_by_role("button", name="Compare").click()
    expect(page.get_by_role("alert")).to_contain_text("Choose a measure.")
    assert seen == []


def test_compare_ignores_bad_url_values(page, loaded_url):
    compare_page(page, loaded_url, "?countries=ZZ,<b>,IN&indicator=%3Cscript%3E")
    expect(page.locator("#compare-result")).to_be_hidden()
    expect(page.locator("#compare-country-1")).to_have_value("IN")
    expect(page.get_by_label("Measure")).to_have_value("")
    assert real_problems(page) == []


def test_compare_server_error_offers_retry(page, loaded_url):
    page.route("**/api/compare*", lambda route: route.fulfill(status=500, body="{}"))
    compare_page(page, loaded_url, "?countries=IN,KE&indicator=wdi.SH.DYN.MORT")
    expect(page.get_by_role("alert")).to_contain_text("Something went wrong")
    page.unroute("**/api/compare*")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator("#compare-heading")).to_have_text("Mortality rate, under-5")


def test_compare_with_nothing_loaded_says_so(page, base_url):
    compare_page_no_wait = page.goto(base_url + "/compare.html")
    assert compare_page_no_wait.ok
    expect(page.locator("#compare-status")).to_have_text("No measures have data loaded yet, so there is nothing to compare.")


def test_compare_hostile_data_is_text(page, loaded_url):
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

    def tamper(route):
        body = route.fetch().json()
        body["indicator"]["name"] = "<img src=x onerror=alert(1)>"
        body["countries"][0]["name"] = "<svg onload=alert(2)>"
        body["countries"][0]["latest"]["provenance"]["dataset_url"] = "javascript:alert(3)"
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route("**/api/compare*", tamper)
    compare_page(page, loaded_url, "?countries=IN,KE&indicator=wdi.SH.DYN.MORT")
    expect(page.locator("#compare-heading")).to_have_text("<img src=x onerror=alert(1)>")
    assert page.locator("#compare-result img, #compare-result svg").count() == 0
    assert page.locator("#compare-result a[href^='javascript'], #compare-result a[href^='data']").count() == 0
    expect(page.locator("#compare-result tbody tr").first).to_contain_text("World Bank Open Data")  # still named, as text
    assert dialogs == []


def test_compare_fits_a_phone(mobile, loaded_url):
    compare_page(mobile, loaded_url, "?countries=IN,KE,CD&indicator=wdi.SH.DYN.MORT")
    expect(mobile.locator("#compare-result")).to_be_visible()
    width = mobile.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert width[0] <= width[1], width


# ----------------------------------------------------------------------------------- chart axes
def axis_ticks(card):
    """The y-axis labels (left of the plot area) and the year labels (below it) of one chart."""
    texts = card.locator("svg.chart text.chart-tick")
    items = texts.evaluate_all("els => els.map(e => ({text: e.textContent, anchor: e.getAttribute('text-anchor')}))")
    return ([i["text"] for i in items if i["anchor"] == "end"], [i["text"] for i in items if i["anchor"] == "middle"])


def test_chart_axes_use_round_numbers_starting_at_zero(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    values, years = axis_ticks(stat(page, MORTALITY))
    assert values == ["0", "50", "100", "150"]  # 111.1 is the highest stored value
    # a 22-year span is labelled every 5 years; 2020 is left out because it would collide with the end label
    assert years == ["2000", "2005", "2010", "2015", "2022"]
    expect(stat(page, MORTALITY).locator("svg.chart text.chart-axis").first).to_have_text("per 1,000 live births")


def test_large_axis_numbers_are_abbreviated_but_the_card_value_is_written_in_full(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    card = stat(page, "Population, total")
    expect(card.locator(".stat-value")).to_contain_text("1,000,000,008")
    values, _ = axis_ticks(card)
    # 1,000,000,008 / 4 is just above 250M, so the next round step (500M) is used and the axis ends at 1.5B
    assert values == ["0", "500M", "1B", "1.5B"]
    table_cells = card.locator("details table td").all_text_contents()  # the details element is closed
    assert "1,000,000,007 people" in table_cells and "1,000,000,008 people" in table_cells  # never abbreviated


# ------------------------------------------------------------------------------ wide tables on phones
def test_wide_tables_scroll_inside_a_labelled_focusable_region_and_keep_their_title_in_view(mobile, loaded_url):
    open_profile(mobile, loaded_url, "IN")
    title = "First and last reported value of each measure with a long enough history"
    region = mobile.get_by_role("region", name=title)
    expect(region).to_have_count(1)
    expect(region).to_have_attribute("tabindex", "0")
    sizes = region.evaluate("e => [e.scrollWidth, e.clientWidth]")
    assert sizes[0] > sizes[1], sizes  # this table really is wider than a phone, so the scroll region is needed
    # the visible title is above the region, so it does not scroll sideways with the table
    visible_title = mobile.locator("#sec-progress .table-title")
    expect(visible_title).to_have_text(title)
    assert visible_title.bounding_box()["x"] >= 0 and visible_title.bounding_box()["width"] <= 375
    region.focus()
    for _ in range(5):
        mobile.keyboard.press("ArrowRight")  # keyboard users can scroll it
    scrolled = 0
    for _ in range(30):  # the browser may animate the scroll, so give it a moment instead of reading it once
        scrolled = region.evaluate("e => e.scrollLeft")
        if scrolled > 0:
            break
        mobile.wait_for_timeout(100)
    assert scrolled > 0
    # the page itself still does not scroll sideways
    width = mobile.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert width[0] <= width[1], width
    # no duplicate reading: the caption stays for assistive technology, the visible copy is hidden from it
    expect(mobile.locator("#sec-progress .table-title")).to_have_attribute("aria-hidden", "true")
    assert region.locator("caption").evaluate("e => e.className") == "visually-hidden"


# ----------------------------------------------------- the chart script on awkward data (called directly)
def probe_chart(page, points):
    return page.evaluate("""(points) => {
        const svg = GAChart.line(points, {id: 'probe', title: 'T', description: 'D', unit: 'u', decimals: 0,
                                          format: (v, d) => v.toFixed(d), yearLabel: 'Year'});
        const num = (n, a) => Number(n.getAttribute(a));
        return {
            yTicks: [...svg.querySelectorAll('text.chart-tick')].filter(t => t.getAttribute('text-anchor') === 'end').map(t => t.textContent),
            dots: [...svg.querySelectorAll('circle')].map(c => ({cls: c.getAttribute('class'), cx: num(c, 'cx'), cy: num(c, 'cy')})),
            segments: [...svg.querySelectorAll('line.chart-seg')].map(l => ({gap: l.classList.contains('chart-seg-gap'), x1: num(l, 'x1'), x2: num(l, 'x2')})),
            baseline: num(svg.querySelector('line.chart-baseline'), 'y1'),
            labels: [...svg.querySelectorAll('text.chart-label')].map(t => t.textContent),
        };
    }""", points)


def test_chart_handles_negative_values_without_clipping_or_moving_the_zero_line(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    result = probe_chart(page, [{"year": 2000, "value": -30}, {"year": 2010, "value": -10}, {"year": 2020, "value": 10}])
    assert result["yTicks"] == ["-30", "-20", "-10", "0", "10"]
    cy = [d["cy"] for d in result["dots"]]
    assert cy == sorted(cy, reverse=True) and cy[-1] == pytest.approx(28) and cy[0] == pytest.approx(210)  # whole plot area used
    assert result["baseline"] == pytest.approx(28 + 10 / 40 * 182)  # the zero line sits at value 0, not at the bottom


def test_chart_marks_projections_with_hollow_dots_and_draws_nothing_for_other_years(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    result = probe_chart(page, [{"year": 2020, "value": 5}, {"year": 2021, "value": 6}, {"year": 2030, "value": 9, "projected": True}])
    assert [d["cls"] for d in result["dots"]] == ["chart-dot", "chart-dot", "chart-dot chart-dot-projection"]
    assert [s["gap"] for s in result["segments"]] == [False, True]  # 2021 to 2030 crosses years with no value
    # even one missing year in between makes the join dashed; consecutive years stay solid
    short = probe_chart(page, [{"year": 2000, "value": 1}, {"year": 2001, "value": 2}, {"year": 2003, "value": 3}, {"year": 2004, "value": 4}])
    assert [s["gap"] for s in short["segments"]] == [False, True, False]
    assert len(result["dots"]) == 3  # one dot per stored year, nothing in between


def test_chart_sorts_unsorted_points_and_copes_with_flat_or_zero_series(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    shuffled = probe_chart(page, [{"year": 2010, "value": 4}, {"year": 2000, "value": 2}, {"year": 2005, "value": 3}])
    assert [d["cx"] for d in shuffled["dots"]] == sorted(d["cx"] for d in shuffled["dots"])
    assert shuffled["labels"] == ["4"]  # the end label is the latest year's value
    flat = probe_chart(page, [{"year": 2000, "value": 5}, {"year": 2001, "value": 5}])
    assert flat["yTicks"] == ["0", "2", "4", "6"] and len({d["cy"] for d in flat["dots"]}) == 1
    zeros = probe_chart(page, [{"year": 2000, "value": 0}, {"year": 2001, "value": 0}])
    assert zeros["yTicks"] == ["0", "1"] and all(d["cy"] == pytest.approx(210) for d in zeros["dots"])
    single = probe_chart(page, [{"year": 2000, "value": 7}])
    assert len(single["dots"]) == 1 and single["segments"] == [] and single["dots"][0]["cx"] == pytest.approx(50 + 286 / 2)


# ------------------------------------------------------------- disagreeing sources, link hygiene
def test_sources_that_disagree_are_listed_side_by_side_with_an_explanation(page, loaded_url):
    def tamper(route):
        body = route.fetch().json()
        for section in body["sections"]:
            for ind in section["indicators"]:
                if ind["code"] == "wdi.SH.DYN.MORT":
                    ind["conflicts"] = [{"year": 2022, "values": [
                        {"source_name": "World Bank Open Data", "value": 33.3, "text": None, "retrieval_date": "2026-12-01"},
                        {"source_name": "<i>Another approved source</i>", "value": 35.5, "text": None, "retrieval_date": "2026-12-02"}]}]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route("**/api/countries/IN/profile", tamper)
    open_profile(page, loaded_url, "IN")
    block = stat(page, MORTALITY).locator(".stat-conflict")
    expect(block).to_contain_text("Sources disagree for 2022:")
    items = block.locator("li").all_inner_texts()
    assert items == ["World Bank Open Data: 33.3 per 1,000 live births", "<i>Another approved source</i>: 35.5 per 1,000 live births"]
    assert block.locator("i").count() == 0  # source names are text, not markup
    # a card without a disagreement has no such block
    expect(stat(page, "Maternal mortality ratio").locator(".stat-conflict")).to_have_count(0)


def test_every_external_link_opens_safely(page, loaded_url):
    open_profile(page, loaded_url, "IN")
    page.locator("details.stat-details > summary").evaluate_all("els => els.forEach(e => e.parentElement.open = true)")
    links = page.locator("#country-content a[href^='http']")
    expect(links.first).to_be_attached()  # the sections fill in as the data arrives
    assert links.count() >= 4
    rels = links.evaluate_all("els => els.map(e => e.getAttribute('rel') || '')")
    assert all("noopener" in r and "noreferrer" in r for r in rels), rels
    compare_page(page, loaded_url, "?countries=IN,KE&indicator=wdi.SH.DYN.MORT")
    expect(page.locator("#compare-result a[href^='http']").first).to_be_attached()
    rels = page.locator("#compare-result a[href^='http']").evaluate_all("els => els.map(e => e.getAttribute('rel') || '')")
    assert rels and all("noopener" in r and "noreferrer" in r for r in rels), rels
