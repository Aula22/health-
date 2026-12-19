"""The statements from official sources (frontend/data/sourced-facts.json), shown under the profile topics that have no loaded statistics.

Nothing here is a loaded statistic, so the file is held to its own rules: only named, official or peer-reviewed publishers, an
https link to the page the statement comes from, the period it covers, the day it was read, and wording that makes no claim
the site cannot back (no "verified", no endorsements).
"""
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import pycountry
import pytest

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "frontend" / "data" / "sourced-facts.json"
sys.path.insert(0, str(ROOT / "tools"))
import build_sourced_facts  # noqa: E402

DOC = json.loads(FILE.read_text(encoding="utf-8"))
FACTS = DOC["facts"]
TOPICS = {"neglected_tropical_disease", "rare_disease", "humanitarian"}
KINDS = {"peer_reviewed", "official_report", "official_page"}
# Publishers whose pages may be cited: UN agencies and their regional offices, the WHO-hosted World Health Assembly record,
# the monitoring centre and refugee council that produce the internal-displacement report, and the DOI resolver for the one journal article.
ALLOWED_HOSTS = {
    "www.who.int", "apps.who.int", "afro.who.int", "www.paho.org",
    "www.unhcr.org", "unhcr.org",
    "www.internal-displacement.org", "api.internal-displacement.org", "www.nrc.no",
    "doi.org",
}
FORBIDDEN = ("verified", "audited", "endorse", "highly rated", "best charity", "top-rated", "guarantee", "proven", "miracle")


def test_the_committed_file_is_exactly_what_the_script_writes():
    assert FILE.read_text(encoding="utf-8") == build_sourced_facts.render()


def test_every_entry_has_the_same_complete_shape():
    assert DOC["read_on"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", DOC["read_on"])
    ids = [f["id"] for f in FACTS]
    assert len(ids) == len(set(ids)) and len(ids) >= 50
    for f in FACTS:
        assert set(f) - {"note"} == {"id", "topic", "scope", "statement", "period", "source", "read_on"}, f["id"]
        assert re.fullmatch(r"[a-z0-9-]+", f["id"])
        assert f["topic"] in TOPICS
        assert f["statement"].endswith(".") and 30 <= len(f["statement"]) <= 400, f["id"]
        assert f["period"].strip() and len(f["period"]) <= 60
        assert set(f["source"]) == {"title", "publisher", "url", "kind", "year"}, f["id"]
        assert f["source"]["kind"] in KINDS
        assert f["source"]["title"].strip() and f["source"]["publisher"].strip()
        assert 2015 <= f["source"]["year"] <= 2026
        read = date.fromisoformat(f["read_on"])
        assert date(2026, 1, 1) <= read <= date.today(), f["id"]


def test_every_link_is_a_plain_https_page_of_a_publisher_on_the_list():
    for f in FACTS:
        url = urlparse(f["source"]["url"])
        assert url.scheme == "https" and url.hostname in ALLOWED_HOSTS, (f["id"], f["source"]["url"])
        assert not url.username and not url.password and not url.query, f["id"]      # no tracking or tokens in a link
    articles = [f for f in FACTS if f["source"]["kind"] == "peer_reviewed"]
    assert articles and all(urlparse(f["source"]["url"]).hostname == "doi.org" for f in articles)


def test_a_scope_is_worldwide_or_a_real_country_and_every_topic_has_worldwide_statements():
    for f in FACTS:
        if f["scope"] != "global":
            assert pycountry.countries.get(alpha_3=f["scope"]) is not None, (f["id"], f["scope"])
    for topic in TOPICS:
        assert [f for f in FACTS if f["topic"] == topic and f["scope"] == "global"], topic


def test_a_statement_about_one_country_names_that_country():
    for f in FACTS:
        if f["scope"] == "global":
            continue
        country = pycountry.countries.get(alpha_3=f["scope"])
        names = {country.name, getattr(country, "common_name", country.name), getattr(country, "official_name", country.name)}
        names |= {"Türkiye", "Iran"} if f["scope"] in ("TUR", "IRN") else set()
        assert any(n.split(",")[0] in f["statement"] for n in names), (f["id"], names)


def test_no_statement_claims_more_than_the_site_can_back():
    for f in FACTS:
        text = (f["statement"] + " " + f.get("note", "")).lower()
        assert not [w for w in FORBIDDEN if w in text], f["id"]
    assert "no person at this project has reviewed" in DOC["about"]


def test_a_statement_never_quotes_its_source_at_length():
    for f in FACTS:
        for quoted in re.findall(r'"([^"]+)"', f["statement"]):
            assert len(quoted.split()) <= 15, f["id"]


@pytest.mark.parametrize("fact_id, number", [
    ("hum-forcibly-displaced", "117.8 million"),
    ("hum-idps", "82.2 million"),
    ("rare-prevalence", "3.5% and 5.9%"),
    ("ntd-people-requiring-2024", "1.4 billion"),
    ("ntd-countries-eliminated", "67 countries"),
    ("hum-col-hosts", "2.8 million"),
    ("hum-sdn-idps", "9.1 million"),
])
def test_headline_figures_are_the_ones_read_from_the_sources(fact_id, number):
    fact = next(f for f in FACTS if f["id"] == fact_id)
    assert number in fact["statement"]


def test_the_figures_that_are_dated_say_so():
    for fid in ("ntd-countries-eliminated",):
        fact = next(f for f in FACTS if f["id"] == fid)
        assert "as of 1 December 2026" in fact["statement"] and fact.get("note")
