"""The Global Issues page and the site search, in a real browser.

Organizations in these tests are invented fixtures (names say TEST FIXTURE, addresses are on example.org). The measures come from
a simulated World Bank response. Nothing here says anything about a real organization or a real statistic.
"""
import re

from playwright.sync_api import expect

from conftest import real_problems

ISSUE_TITLES = [
    "Healthcare access and universal health coverage", "Neglected tropical diseases", "Rare diseases",
    "Clean water, sanitation and hygiene", "Child nutrition", "Education and school enrolment", "Child labor",
]


def search(page, url, query):
    page.goto(f"{url}/search.html")
    page.get_by_label("Search the site").fill(query)
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#search-status")).not_to_have_text(re.compile(r"^(Searching…)?$"))


def group_names(page):
    return page.locator("#search-results h2").all_inner_texts()


# ------------------------------------------------------------------------------------------- Global Issues
def test_issues_page_has_seven_sourced_explainers_and_no_longer_says_in_development(page, base_url):
    page.goto(f"{base_url}/issues.html")
    expect(page.get_by_role("heading", level=1)).to_have_text("Global Issues")
    expect(page.get_by_text("In development")).to_have_count(0)
    headings = page.locator("section.issue h2").all_inner_texts()
    assert headings == ISSUE_TITLES
    assert page.locator("section.issue").count() == 7
    # neglected tropical diseases and rare diseases are different sections with their own sources
    ntd, rare = page.locator("#ntd"), page.locator("#rare")
    expect(ntd.get_by_role("link", name=re.compile("World Health Organization"))).to_have_count(1)
    expect(rare.get_by_role("link", name=re.compile("Orphanet Journal of Rare Diseases"))).to_have_count(1)
    assert page.locator("form").count() == 0
    assert real_problems(page) == []


def test_every_source_link_leaves_the_site_safely(page, base_url):
    page.goto(f"{base_url}/issues.html")
    links = page.locator("section.issue .issue-links a[href^='https://']")
    assert links.count() >= 14
    for i in range(links.count()):
        link = links.nth(i)
        rel = link.get_attribute("rel") or ""
        assert "noopener" in rel and "noreferrer" in rel
        assert link.get_attribute("target") is None   # nothing opens a new window without being asked


def test_contents_links_jump_to_the_section(page, base_url):
    page.goto(f"{base_url}/issues.html")
    page.get_by_role("navigation", name="Issues on this page").get_by_role("link", name="Child nutrition").click()
    expect(page).to_have_url(re.compile(r"issues\.html#nutrition$"))
    expect(page.locator("#nutrition-title")).to_be_in_viewport()


def test_directory_link_from_an_explainer_opens_the_directory_on_that_topic(page, directory_url):
    page.goto(f"{directory_url}/issues.html")
    page.locator("#uhc").get_by_role("link", name="See organizations working on this issue").click()
    expect(page).to_have_url(re.compile(r"help\.html\?issue=primary_care_clinics"))
    expect(page.locator("#f-issue")).to_have_value("primary_care_clinics")
    expect(page.locator("#directory-status")).to_have_text("1 organization")


def test_a_topic_nobody_is_listed_for_says_so_instead_of_quietly_showing_everything(page, directory_url):
    page.goto(f"{directory_url}/issues.html")
    page.locator("#ntd").get_by_role("link", name="See organizations working on this issue").click()
    expect(page.locator("#directory-status")).to_contain_text("No organization is listed yet for “Neglected tropical diseases”, so every listing is shown.")
    expect(page.locator("#f-issue")).to_have_value("")
    assert page.locator("article.org").count() > 1


def test_with_no_listings_at_all_the_topic_link_explains_both(page, base_url):
    page.goto(f"{base_url}/issues.html")
    page.locator("#rare").get_by_role("link", name="See organizations working on this issue").click()
    expect(page.locator("#directory-status")).to_contain_text("No organization is listed yet for “Rare diseases”")
    expect(page.locator("#directory-status")).to_contain_text("No organizations are listed yet.")


def test_issues_page_works_on_a_phone_without_sideways_scrolling(mobile, base_url):
    mobile.goto(f"{base_url}/issues.html")
    assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


# ----------------------------------------------------------------------------------------------- search
def test_empty_and_one_letter_searches_ask_for_more_instead_of_guessing(page, base_url):
    page.goto(f"{base_url}/search.html")
    expect(page.locator("#search-status")).to_have_text("Type a word or two above to search.")
    page.get_by_label("Search the site").fill("a")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#search-status")).to_have_text("Please type at least two characters.")
    assert page.locator("#search-results").inner_text() == ""


def test_country_search_ignores_accents_and_links_to_the_profile(page, directory_url):
    search(page, directory_url, "turkiye")
    expect(page.locator("#search-results h2").first).to_contain_text("Countries and territories")
    link = page.locator("#search-results").get_by_role("link", name=re.compile("rkiye"))
    expect(link).to_have_count(1)
    assert "country.html?code=" in link.get_attribute("href")
    link.click()
    expect(page).to_have_url(re.compile(r"country\.html\?code=TR"))


def test_plain_words_lead_to_topics_and_explainers(page, directory_url):
    search(page, directory_url, "malaria")
    assert group_names(page) == ["Ways to Help topics (1)"]
    topic = page.locator("#search-results").get_by_role("link", name="Infectious diseases")
    assert topic.get_attribute("href") == "help.html?issue=infectious_disease"
    expect(page.locator("#search-status")).to_have_text("1 result for “malaria”")

    search(page, directory_url, "water")
    names = group_names(page)
    assert any(n.startswith("Global Issues explainers") for n in names)
    assert any(n.startswith("Ways to Help topics") for n in names)
    page.locator("#search-results").get_by_role("link", name="Clean water, sanitation and hygiene").click()
    expect(page).to_have_url(re.compile(r"issues\.html#wash$"))


def test_dengue_is_found_under_neglected_tropical_diseases_and_not_under_rare_diseases(page, base_url):
    search(page, base_url, "dengue")
    links = page.locator("#search-results a").all_inner_texts()
    assert "Neglected tropical diseases" in links
    assert "Rare diseases" not in links


def test_organizations_are_found_by_name_and_open_in_the_directory(page, directory_url):
    search(page, directory_url, "Charlie")
    expect(page.locator("#sr-orgs")).to_contain_text("Organizations (1)")
    link = page.locator("#search-results").get_by_role("link", name="TEST FIXTURE Charlie Clinics")
    expect(link).to_have_count(1)
    expect(page.locator("#search-results .result-snippet").first).to_contain_text("Listing status:")
    link.click()
    expect(page).to_have_url(re.compile(r"help\.html\?q="))
    expect(page.locator("article.org h3").filter(has_text="TEST FIXTURE Charlie Clinics")).to_have_count(1)


def test_suspended_listings_never_appear_in_search(page, directory_url):
    search(page, directory_url, "Delta")
    assert "TEST FIXTURE Delta Suspended" not in page.locator("#search-results").inner_text()


def test_measures_that_can_be_compared_are_searchable(page, loaded_url):
    search(page, loaded_url, "mortality")
    expect(page.locator("#sr-measures")).to_be_visible()
    hrefs = [a.get_attribute("href") for a in page.locator("#search-results section:has(#sr-measures) a").all()]
    assert hrefs and all(h.startswith("compare.html?indicator=") for h in hrefs)
    page.locator("#search-results section:has(#sr-measures) a").first.click()
    expect(page).to_have_url(re.compile(r"compare\.html\?indicator="))


def test_nothing_found_says_so_and_offers_browsing(page, base_url):
    search(page, base_url, "zzqqxx")
    expect(page.locator("#search-status")).to_have_text("Nothing on this site matches “zzqqxx”. Try a shorter or different word, or browse instead.")
    expect(page.get_by_role("link", name="Explore Countries").last).to_be_visible()
    assert real_problems(page) == []


def test_what_you_type_is_shown_as_text_and_never_runs(page, base_url):
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    search(page, base_url, "<img src=x onerror=alert(1)>")
    expect(page.locator("#search-status")).to_contain_text("<img src=x onerror=alert(1)>")
    assert page.locator("#search-status img, #search-results img").count() == 0
    assert dialogs == []


def test_address_updates_and_a_search_can_be_shared_reloaded_and_stepped_back(page, directory_url):
    search(page, directory_url, "Charlie")
    expect(page).to_have_url(re.compile(r"search\.html\?q=Charlie"))
    page.reload()
    expect(page.get_by_label("Search the site")).to_have_value("Charlie")
    expect(page.locator("#sr-orgs")).to_be_visible()
    page.get_by_label("Search the site").fill("water")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#search-status")).to_contain_text("“water”")
    page.go_back()
    expect(page.get_by_label("Search the site")).to_have_value("Charlie")
    expect(page.locator("#search-status")).to_contain_text("“Charlie”")


def test_a_failing_part_of_the_site_does_not_hide_the_rest(page, directory_url):
    page.route(re.compile(r"/api/organizations(\?.*)?$"), lambda route: route.fulfill(status=500, body="{}"))
    search(page, directory_url, "water")
    alert = page.get_by_role("alert")
    expect(alert).to_contain_text("Some results could not be loaded just now (organizations)")
    assert any(n.startswith("Global Issues explainers") for n in group_names(page))   # the part that needs no server still answers


def test_search_works_with_the_keyboard_only(page, directory_url):
    page.goto(f"{directory_url}/search.html")
    page.get_by_label("Search the site").focus()
    page.keyboard.type("hygiene")
    page.keyboard.press("Enter")
    expect(page.locator("#search-status")).to_contain_text("“hygiene”")
    expect(page.locator("#sr-issues")).to_be_visible()


def test_home_page_and_footer_lead_to_search(page, base_url):
    page.goto(f"{base_url}/")
    page.get_by_role("link", name="Search the whole site instead").click()
    expect(page).to_have_url(re.compile(r"search\.html$"))
    page.get_by_role("contentinfo").get_by_role("link", name="Search the site").click()
    expect(page).to_have_url(re.compile(r"search\.html$"))
    assert real_problems(page) == []


def test_search_page_without_scripts_still_explains_itself(browser, base_url):
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(f"{base_url}/search.html?q=water")
    expect(page.get_by_role("heading", level=1)).to_have_text("Search")
    expect(page.locator("noscript")).to_be_attached()
    expect(page.get_by_role("link", name="Global Issues").last).to_be_visible()   # browsing still works
    context.close()
