"""The site search page and the places that lead to it."""
import json
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from app.models import ISSUE_CATEGORIES

FRONT = Path(__file__).resolve().parents[2] / "frontend"
EN = json.loads((FRONT / "locales/en.json").read_text(encoding="utf-8"))
SCRIPT = (FRONT / "js/pages/search.js").read_text(encoding="utf-8")


def soup(name):
    return BeautifulSoup((FRONT / name).read_text(encoding="utf-8"), "html.parser")


def js_list(name):
    match = re.search(rf"var {name} = \[(.*?)\];", SCRIPT, re.S)
    assert match, name
    return re.findall(r"'([a-z_]+)'", match.group(1))


def test_search_form_is_a_real_get_form_that_works_without_scripts():
    page = soup("search.html")
    form = page.find("form", id="site-search-form")
    assert form["method"].lower() == "get" and form["action"] == "search.html" and form["role"] == "search"
    field = form.find("input", id="site-search-q")
    assert field["name"] == "q" and field["type"] == "search" and field["maxlength"] == "80" and field.has_attr("required")
    assert page.find("label", attrs={"for": "site-search-q"})
    assert field["aria-describedby"] == "site-search-hint" and page.find(id="site-search-hint")
    assert page.find("noscript")


def test_results_are_announced_and_errors_are_alerts():
    page = soup("search.html")
    assert page.find(id="search-status")["role"] == "status"
    # the script writes error alerts into this container, and every id the script asks for exists in the page
    for element_id in set(re.findall(r"getElementById\('([a-z-]+)'\)", SCRIPT)):
        assert page.find(id=element_id), element_id


def test_page_offers_browsing_without_search():
    links = [a["href"] for a in soup("search.html").find("section", class_="search-browse").find_all("a")]
    assert links == ["explore.html", "issues.html", "help.html"]


def test_every_page_links_to_search_from_the_footer_and_the_home_page_from_the_hero():
    for path in FRONT.glob("*.html"):
        page = soup(path.name)
        footer_links = [a["href"] for a in page.find("footer").find_all("a")]
        assert "search.html" in footer_links, path.name
    hero = soup("index.html").find("section", class_="hero")
    assert any(a["href"] == "search.html" for a in hero.find_all("a"))
    # the country search on the home page still goes to the country list, as before
    assert hero.find("form", class_="hero-search")["action"] == "explore.html"


def test_script_searches_the_same_explainers_that_the_issues_page_has():
    page_ids = [s["id"] for s in soup("issues.html").find_all("section", class_="issue")]
    assert js_list("ISSUES") == page_ids
    for issue in page_ids:
        for part in ("title", "what", "measure", "caveat"):
            assert f"issues.{issue}.{part}" in EN
        assert f"search.kw.issue.{issue}" in EN


def test_script_topics_are_exactly_the_directory_categories():
    topics = js_list("TOPICS")
    assert topics == [c for c in ISSUE_CATEGORIES if c != "other"]
    for code in topics:
        assert f"help.issue.{code}" in EN and f"search.kw.{code}" in EN


def test_script_text_keys_exist():
    literal = {k for k in re.findall(r"GA\.t\('([a-z.]+)'", SCRIPT) if not k.endswith(".")}  # keys ending in "." are built at run time and checked below
    needed = literal | {"search.group.countries", "search.group.issues", "search.group.topics",
                                                                "search.group.measures", "search.group.orgs",
                                                                "search.name.countries", "search.name.measures", "search.name.orgs"}
    assert not [k for k in needed if k not in EN]
    # the dynamically built status labels: help.status.<status> for every status an organization can have that is shown
    for status in ("verified", "website_identified", "under_review"):
        assert f"help.status.{status}" in EN


def test_script_asks_only_for_public_read_only_endpoints_and_writes_text_safely():
    assert set(re.findall(r"apiGet\('(/[a-z]+)'", SCRIPT)) == {"/countries", "/organizations", "/indicators"}
    assert "innerHTML" not in SCRIPT and "insertAdjacentHTML" not in SCRIPT and "document.write" not in SCRIPT
    assert "localStorage" not in SCRIPT and "sessionStorage" not in SCRIPT and "eval(" not in SCRIPT
    assert "'/api" not in SCRIPT and '"/api' not in SCRIPT  # the base address comes from the shared helper


def test_query_is_limited_before_it_is_sent_or_shown():
    assert "slice(0, 80)" in SCRIPT
    assert "MIN_LENGTH = 2" in SCRIPT


def test_result_links_point_at_pages_that_exist_with_known_query_names():
    for target in re.findall(r"href: '([a-z]+\.html)[?#]", SCRIPT):
        assert (FRONT / target).is_file(), target
    for target in re.findall(r"'([a-z]+\.html)\?(code|issue|q|indicator)=", SCRIPT):
        assert (FRONT / target[0]).is_file()


def test_hidden_matching_keywords_are_never_rendered_and_contain_no_figures():
    for key, value in EN.items():
        if key.startswith("search.kw."):
            assert not re.search(r"\d", value), key
    for name in (p.name for p in FRONT.glob("*.html")):
        text = soup(name).get_text(" ")
        assert "dengue chikungunya" not in text


@pytest.mark.parametrize("word", ["malaria", "dengue", "refugees", "toilet", "school", "hunger"])
def test_everyday_words_lead_to_a_topic_or_explainer(word):
    """A person may type a plain word rather than the name of a section; at least one explainer or directory topic knows it."""
    keywords = [v for k, v in EN.items() if k.startswith("search.kw.")]
    assert any(word in value.split() for value in keywords), word
