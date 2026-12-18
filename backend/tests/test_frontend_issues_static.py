"""The Global Issues page: sourced explainers with no statistics, official links only, and links into the rest of the site that work."""
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from bs4 import BeautifulSoup

from app.indicator_catalog import BY_CODE, db_code
from app.models import ISSUE_CATEGORIES

FRONT = Path(__file__).resolve().parents[2] / "frontend"
EN = json.loads((FRONT / "locales/en.json").read_text(encoding="utf-8"))
PAGE = BeautifulSoup((FRONT / "issues.html").read_text(encoding="utf-8"), "html.parser")

IDS = ["uhc", "ntd", "rare", "wash", "nutrition", "education", "labour"]
# Intergovernmental bodies, their data portals, and peer-reviewed literature indexes. Nothing commercial or advocacy-based.
ALLOWED_HOSTS = {
    "www.who.int", "data.unicef.org", "www.ilo.org", "ilostat.ilo.org", "uis.unesco.org", "databank.worldbank.org",
    "pmc.ncbi.nlm.nih.gov", "link.springer.com", "www.pubmed.gov",
}


def sections():
    return {s["id"]: s for s in PAGE.find_all("section", class_="issue")}


def test_the_seven_explainers_exist_in_order():
    assert [s["id"] for s in PAGE.find_all("section", class_="issue")] == IDS


def test_neglected_tropical_and_rare_diseases_are_separate_sections():
    """Manual: NTDs and rare diseases are different categories and must not be merged."""
    found = sections()
    assert found["ntd"] is not found["rare"]
    assert "tropical" in found["ntd"].find("h2").get_text().lower()
    assert "rare" in found["rare"].find("h2").get_text().lower()
    assert "tropical" not in found["rare"].find("h2").get_text().lower()


@pytest.mark.parametrize("issue", IDS)
def test_each_explainer_has_the_four_parts(issue):
    section = sections()[issue]
    assert section.get("aria-labelledby") == f"{issue}-title"
    assert section.find("h2", id=f"{issue}-title")
    headings = [h.get_text(strip=True) for h in section.find_all("h3")]
    assert headings == [EN["issues.h.what"], EN["issues.h.measure"], EN["issues.h.caveat"], EN["issues.h.sources"], EN["issues.h.here"]]
    for part in ("what", "measure", "caveat"):
        text = EN[f"issues.{issue}.{part}"]
        assert len(text) > 120, f"{issue}.{part} is too thin to be an explainer"


@pytest.mark.parametrize("issue", IDS)
def test_each_explainer_names_what_to_keep_in_mind(issue):
    """Every explainer states a limit of the measure (comparability, averages, definitions): no number is offered without its caveat."""
    text = EN[f"issues.{issue}.caveat"].lower()
    assert any(word in text for word in ("differ", "hide", "not the same", "not always comparable", "uncertain", "separate", "wider group", "only as accurate"))


@pytest.mark.parametrize("issue", IDS)
def test_sources_are_official_https_links_that_open_safely(issue):
    links = sections()[issue].find("div", class_="issue-links").find("ul").find_all("a")
    assert links, f"{issue} has no source"
    seen = set()
    for a in links:
        url = urlparse(a["href"])
        assert url.scheme == "https", a["href"]
        assert url.hostname in ALLOWED_HOSTS, f"{issue}: {url.hostname} is not an approved kind of source"
        rel = a.get("rel") or []
        assert "noopener" in rel and "noreferrer" in rel
        assert a["href"] not in seen
        seen.add(a["href"])
        assert a.get("data-i18n") and EN[a["data-i18n"]].strip()
    # Every source text names who published it.
    for a in links:
        assert re.match(r"(World Health Organization|UNICEF Data|International Labour Organization|ILOSTAT|UNESCO Institute for Statistics|World Bank|The Lancet|Orphanet|PubMed)", EN[a["data-i18n"]]), EN[a["data-i18n"]]


def test_no_source_link_carries_personal_data_or_tracking():
    for a in PAGE.select("a[href^=https]"):
        url = urlparse(a["href"])
        assert not url.query, a["href"]


def test_links_into_the_directory_use_a_real_issue_category():
    codes = []
    for a in PAGE.find_all("a", href=True):
        if a["href"].startswith("help.html?"):
            code = parse_qs(urlparse(a["href"]).query)["issue"][0]
            assert code in ISSUE_CATEGORIES, code
            assert f"help.issue.{code}" in EN
            codes.append(code)
    assert len(codes) == len(IDS)
    assert len(set(codes)) == len(codes), "each explainer should lead to its own category"
    assert {"neglected_tropical_disease", "rare_disease"} <= set(codes)


def test_links_to_the_compare_page_use_measures_that_exist():
    count = 0
    for a in PAGE.find_all("a", href=True):
        if a["href"].startswith("compare.html?"):
            code = parse_qs(urlparse(a["href"]).query)["indicator"][0]
            assert code.startswith("wdi."), "the compare page knows measures by their stored code, which starts with wdi."
            assert code == db_code(code[len("wdi."):]) and code[len("wdi."):] in BY_CODE, code
            assert a.get("data-i18n") and EN[a["data-i18n"]].startswith("Compare countries on")
            count += 1
    assert count >= 5


def test_children_in_employment_link_is_not_presented_as_child_labor():
    """Working children are a wider group than child labor; the explainer says so, and the link text must not claim otherwise."""
    texts = [EN[a["data-i18n"]] for a in PAGE.find_all("a", href=True) if a["href"].startswith("compare.html?indicator=wdi.SL.TLF")]
    assert texts and all("employment" in t and "labor" not in t.lower() for t in texts)
    assert "wider group than child labor" in EN["issues.labour.caveat"]


def test_page_carries_no_statistics():
    """Estimates are revised, so no figure is copied onto the page. Only definitions, indicator numbers, years and legal instrument numbers appear."""
    text = PAGE.find("main").get_text(" ").replace("COVID-19", "COVID")  # the name of a disease, not a number
    assert not re.search(r"\b(million|billion|trillion|thousand|per ?cent|percent)\b", text, re.I)
    assert not re.search(r"%", text)
    allowed_numbers = {
        "3.8", "3.8.1", "3.8.2", "4.1.4", "2.2",  # Sustainable Development Goal targets and indicators
        "138", "182",  # ILO convention numbers
        "30",  # minutes of a round trip: the definition of a basic water service
        "1990", "2008", "2010", "2021", "2024", "2026", "2019", "7", "14", "32",  # years, an age range, a count of jurisdictions in a source title
    }
    for number in re.findall(r"\d+(?:\.\d+)*", text):
        assert number in allowed_numbers, f"unexpected number {number!r} on the issues page"


def test_page_does_not_name_or_picture_individuals_and_has_no_images():
    assert not PAGE.find_all("img")
    text = PAGE.get_text(" ")
    assert "third world" not in text.lower()


def test_every_issues_key_in_the_locale_file_is_used_by_the_page():
    used = {t["data-i18n"] for t in PAGE.find_all(attrs={"data-i18n": True})}
    used |= {t["data-i18n-aria-label"] for t in PAGE.find_all(attrs={"data-i18n-aria-label": True})}
    orphan = [k for k in EN if k.startswith("issues.") and k not in used]
    assert not orphan, orphan


def test_contents_list_links_to_every_section():
    nav = PAGE.find("nav", attrs={"data-i18n-aria-label": "issues.toc.label"})
    assert [a["href"] for a in nav.find_all("a")] == [f"#{i}" for i in IDS]


def test_page_says_it_was_written_from_the_linked_pages_and_links_leave_the_site():
    assert "open other websites" in EN["issues.how.3"]
    assert "December 2026" in EN["issues.how.4"]
