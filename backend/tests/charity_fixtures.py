"""Invented organizations for tests. Every name says TEST FIXTURE and every address is on example.org, a
domain reserved for documentation. These records must never be loaded into a real database."""
import copy
import datetime as dt

from app import charity
from app.models import REQUIRED_CHECKS

TODAY = dt.date(2026, 12, 18)


def program(**overrides):
    base = {
        "name": "TEST FIXTURE maternal clinic program",
        "description": "TEST FIXTURE: an invented program that supports clinics for mothers and newborns.",
        "issue_category": "maternal_newborn_health",
        "operating_mode": "direct",
        "countries": ["KE"],
        "source_url": "https://aid-one.example.org/programs/maternal",
        "source_checked_on": "2026-12-01",
        "donation_url": "https://aid-one.example.org/donate",
        "donation_type": "general_fund",
        "donation_note": "TEST FIXTURE: gifts go to the general fund.",
    }
    base.update(overrides)
    return base


def org_record(slug="fixture-aid-one", **overrides):
    base = {
        "slug": slug,
        "name": "TEST FIXTURE Aid One",
        "org_type": "international_ngo",
        "official_website": "https://aid-one.example.org/",
        "mission": "TEST FIXTURE: an invented mission statement used only by automated tests.",
        "mission_source_url": "https://aid-one.example.org/about",
        "registration_note": "TEST FIXTURE: no real registration exists.",
        "registration_url": "https://registry.example.org/aid-one",
        "transparency_url": "https://aid-one.example.org/finances",
        "transparency_note": None,
        "programs": [program()],
    }
    base.update(overrides)
    return copy.deepcopy(base)


def add(session, slug="fixture-aid-one", **overrides):
    charity.import_organization(session, org_record(slug, **overrides), "Test Admin", today=TODAY)
    return slug


def record_all_checks(session, slug, on=TODAY, skip=(), legal_not_applicable=False, today=None):
    today = today or max(on, TODAY)  # a review date can never be after the day it is recorded
    for name in REQUIRED_CHECKS:
        if name in skip:
            continue
        if name == "legal_identity" and legal_not_applicable:
            charity.record_check(session, slug, name, "not_applicable", "Test Reviewer",
                                 note="TEST FIXTURE: intergovernmental body, no separate registration", reviewed_on=on, today=today)
        else:
            charity.record_check(session, slug, name, "passed", "Test Reviewer",
                                 evidence_url=f"https://evidence.example.org/{slug}/{name}", reviewed_on=on, today=today)


def make_verified(session, slug="fixture-aid-one", **kwargs):
    record_all_checks(session, slug, **kwargs)
    return charity.set_status(session, slug, "verified", "Test Reviewer", today=TODAY)


def build_directory(session, today=TODAY):
    """Four invented listings: Aid One (verified), Bravo (website identified), Charlie (under review) and
    Delta (suspended). Dates are relative to `today` so the data stays valid whenever the tests run."""
    checked = (today - dt.timedelta(days=10)).isoformat()

    def p(**kw):
        return program(source_checked_on=checked, **kw)

    def put(slug, **kw):
        charity.import_organization(session, org_record(slug, **kw), "Test Admin", today=today)

    put("fixture-aid-one", programs=[
        p(),
        p(name="TEST FIXTURE vaccination drive", issue_category="child_health", countries=["IN", "KE"],
          source_url="https://aid-one.example.org/programs/vaccines", donation_url=None, donation_type="not_disclosed", donation_note=None)])
    put("fixture-bravo", name="TEST FIXTURE Bravo Café Relief", official_website="https://bravo.example.org/",
        mission="TEST FIXTURE: Bravo's invented mission, used by tests only, about clean water.",
        mission_source_url="https://bravo.example.org/about", registration_url=None, transparency_url=None,
        programs=[p(name="TEST FIXTURE wells", issue_category="water_sanitation_hygiene", countries=["IN"], operating_mode="through_partners",
                    source_url="https://bravo.example.org/wells", donation_url="https://bravo.example.org/give",
                    donation_type="restricted_program", donation_note="TEST FIXTURE: restricted to wells.")])
    put("fixture-charlie", name="TEST FIXTURE Charlie Clinics", official_website="https://charlie.example.org/",
        mission="TEST FIXTURE: Charlie's invented mission, used by tests only, about rural clinics.",
        mission_source_url="https://charlie.example.org/about", registration_url=None, transparency_url=None, status="under_review",
        programs=[p(name="TEST FIXTURE rural clinics", issue_category="primary_care_clinics", countries=["CD"], operating_mode="both",
                    source_url="https://charlie.example.org/clinics", donation_url="https://charlie.example.org/give")])
    put("fixture-delta", name="TEST FIXTURE Delta Suspended", official_website="https://delta.example.org/",
        mission="TEST FIXTURE: Delta's invented mission, used by tests only.", mission_source_url="https://delta.example.org/about",
        registration_url=None, transparency_url=None,
        programs=[p(name="TEST FIXTURE hidden program", countries=["KE", "BD"], source_url="https://delta.example.org/p",
                    donation_url="https://delta.example.org/give")])
    record_all_checks(session, "fixture-aid-one", on=today)
    charity.set_status(session, "fixture-aid-one", "verified", "Test Reviewer", today=today)
    charity.set_status(session, "fixture-delta", "suspended", "Test Admin", note="TEST FIXTURE: reason not shown publicly", today=today)
