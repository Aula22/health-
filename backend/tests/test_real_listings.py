"""Checks on data/organizations/listings.json: the REAL organizations that were read from their own official pages.

These tests never say whether a listing is true (only a person reading the organization's pages can do that, and
docs/CHARITY_DIRECTORY.md says how). They keep the file honest in form: valid, https, no claim of verification,
donation links on the organization's own site, countries that exist, and a stated retrieval date.
"""
import datetime as dt
import json
from pathlib import Path
from urllib.parse import urlparse

import pycountry
import pytest
from sqlalchemy import select

from app import charity
from app.charity import OrganizationIn
from app.models import Organization, OrganizationCheck, OrganizationProgram

FILE = Path(__file__).resolve().parents[2] / "data" / "organizations" / "listings.json"
RECORDS = json.loads(FILE.read_text(encoding="utf-8"))
TODAY = dt.date.today()


def host(url):
    return (urlparse(url).hostname or "").removeprefix("www.")


def same_site(url, official):
    """True when url is on the organization's official domain or one of its sub-domains."""
    h, base = host(url), host(official)
    return h == base or h.endswith("." + base)


def test_the_file_is_a_non_empty_list_with_unique_slugs():
    assert isinstance(RECORDS, list) and RECORDS
    slugs = [r["slug"] for r in RECORDS]
    assert len(set(slugs)) == len(slugs)


@pytest.mark.parametrize("record", RECORDS, ids=lambda r: r["slug"])
def test_every_record_passes_the_same_validation_as_the_import_command(record):
    parsed = OrganizationIn.model_validate(record)
    assert parsed.status in ("website_identified", "under_review")  # an import can never say "verified"


@pytest.mark.parametrize("record", RECORDS, ids=lambda r: r["slug"])
def test_nothing_in_the_file_claims_verification_or_an_audit(record):
    text = json.dumps(record, ensure_ascii=False).lower()
    for claim in ("verified", "independently audited", "audited by", "endorse", "highly rated", "best charity", "top-rated"):
        assert claim not in text, claim


@pytest.mark.parametrize("record", RECORDS, ids=lambda r: r["slug"])
def test_donation_links_stay_on_the_organizations_own_site(record):
    official = record["official_website"]
    for url in (record["mission_source_url"], record.get("transparency_url")):
        if url:
            assert same_site(url, official), url
    for program in record["programs"]:
        assert same_site(program["source_url"], official), program["source_url"]
        if program.get("donation_url"):
            assert same_site(program["donation_url"], official), program["donation_url"]
            assert program["donation_type"] in ("general_fund", "restricted_program", "not_disclosed")


@pytest.mark.parametrize("record", RECORDS, ids=lambda r: r["slug"])
def test_countries_are_real_and_each_program_states_when_its_page_was_read(record):
    for program in record["programs"]:
        for code in program["countries"]:
            assert pycountry.countries.get(alpha_2=code) is not None, code
        read_on = dt.date.fromisoformat(program["source_checked_on"])
        assert dt.date(2026, 12, 1) <= read_on <= TODAY, read_on  # not in the future, and not an invented old date


@pytest.mark.parametrize("record", RECORDS, ids=lambda r: r["slug"])
def test_text_is_marked_as_a_paraphrase_and_states_what_we_did_not_check(record):
    assert "paraphrase" in record["mission"].lower()
    assert "have not" in (record.get("registration_note") or "").lower()
    if record.get("transparency_url"):
        assert "have not reviewed" in (record.get("transparency_note") or "").lower()
    for program in record["programs"]:
        assert "paraphrase" in program["description"].lower()


def test_the_file_imports_cleanly_shows_in_the_public_listing_and_is_never_verified(seeded):
    for record in RECORDS:
        charity.import_organization(seeded, record, "test reviewer", TODAY)
    seeded.commit()
    orgs = seeded.scalars(select(Organization)).all()
    assert len(orgs) == len(RECORDS)
    assert {o.verification_status for o in orgs} == {"website_identified"}
    assert all(o.last_reviewed is None for o in orgs)  # nobody has reviewed these yet, and the page says so
    assert seeded.scalars(select(OrganizationCheck)).all() == []
    assert len(seeded.scalars(select(OrganizationProgram)).all()) == sum(len(r["programs"]) for r in RECORDS)
    # a second import changes nothing and creates no duplicates
    for record in RECORDS:
        charity.import_organization(seeded, record, "test reviewer", TODAY)
    seeded.commit()
    assert len(seeded.scalars(select(Organization)).all()) == len(RECORDS)


def test_the_public_api_serves_them_with_the_official_donation_link(client):
    from app.database import Base  # noqa: F401  (client fixture already built the schema)
    from sqlalchemy.orm import Session

    with Session(client.app.state.engine) as session:
        for record in RECORDS:
            charity.import_organization(session, record, "test reviewer", TODAY)
        session.commit()
    listing = client.get("/api/organizations").json()
    assert listing["total"] == len(RECORDS)
    by_slug = {o["slug"]: o for o in listing["items"]}
    for record in RECORDS:
        shown = by_slug[record["slug"]]
        assert shown["status"] == "website_identified" and shown["independent_audit_documented"] is False
        served_by_name = {s["name"]: s for s in shown["programs"]}  # the API orders programs itself, so match by name
        assert set(served_by_name) == {g["name"] for g in record["programs"]}
        for given in record["programs"]:
            served = served_by_name[given["name"]]
            assert served["donation_url"] == given["donation_url"]
            assert sorted(c["iso2"] for c in served["countries"]) == sorted(given["countries"])
