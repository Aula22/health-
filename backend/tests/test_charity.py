"""Rules of the charity directory (app/charity.py) and the database constraints behind them.
All organizations here are invented test fixtures."""
import copy
import datetime as dt

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError, StatementError

from app import charity
from app.models import (
    AuditLog,
    Country,
    ListingReport,
    Organization,
    OrganizationCheck,
    OrganizationProgram,
    ProgramCountry,
)
from charity_fixtures import TODAY, add, make_verified, org_record, program, record_all_checks


def org(session, slug="fixture-aid-one"):
    return session.scalar(select(Organization).where(Organization.slug == slug))


def imp(session, record, **kw):
    return charity.import_organization(session, record, "Test Admin", today=TODAY, **kw)


# ------------------------------------------------------------------------------------ URLs
@pytest.mark.parametrize("url", ["https://example.org", "https://www.example.org/a/b?c=1#d", "https://sub.example.co.uk:8443/x"])
def test_good_https_urls_are_accepted(url):
    assert charity.clean_https_url(url) == url


@pytest.mark.parametrize("url", [
    "http://example.org", "ftp://example.org", "javascript:alert(1)", "data:text/html,x", "//example.org",
    "https://trusted.org@evil.example", "https://user:pw@example.org", "https://localhost/", "https://printer.local/",
    "https://intranet.internal/", "https://127.0.0.1/", "https://[::1]/", "https://10.0.0.5/", "https://nodot/",
    "https://exa mple.org", "https://example.org/a b", "https://example.org:99999/", "", "   ", "https://",
    "https://example.org/" + "a" * 500,
])
def test_unsafe_or_malformed_urls_are_refused(url):
    with pytest.raises(ValueError):
        charity.clean_https_url(url)


def test_the_scheme_is_normalised_to_lower_case_so_the_database_rule_always_holds():
    assert charity.clean_https_url("HTTPS://Example.org/x").startswith("https://")


def test_control_characters_are_removed_from_text():
    assert charity.clean_text("ab\x1b[31mred\x00\x07 \n ok\t") == "ab[31mred \n ok"


# --------------------------------------------------------------------------------- importing
def test_import_creates_a_listing_with_programs_countries_and_an_audit_entry(seeded):
    result = imp(seeded, org_record(programs=[program(), program(name="TEST FIXTURE second program", countries=["KE", "IN"])]))
    assert result.created and result.programs == 2
    o = org(seeded)
    assert o.verification_status == "website_identified" and o.last_reviewed is None and o.reviewed_by is None
    ke = seeded.scalar(select(Country).where(Country.iso2 == "KE"))
    served = seeded.scalars(select(ProgramCountry.country_id)).all()
    assert len(served) == 3 and ke.country_id in served
    entry = seeded.scalar(select(AuditLog).where(AuditLog.action == "organization.import"))
    assert entry.actor == "Test Admin" and entry.target_id == o.organization_id


def test_an_import_can_start_a_listing_under_review_but_never_verified_or_suspended(seeded):
    imp(seeded, org_record("fixture-a", status="under_review"))
    assert org(seeded, "fixture-a").verification_status == "under_review"
    for status in ("verified", "suspended"):
        with pytest.raises(charity.CharityError):
            imp(seeded, org_record("fixture-b", status=status))
    assert org(seeded, "fixture-b") is None


@pytest.mark.parametrize("change, expect", [
    (lambda r: r.update(slug="Bad Slug"), "slug"),
    (lambda r: r.update(slug="a"), "slug"),
    (lambda r: r.update(official_website="http://aid-one.example.org/"), "official_website"),
    (lambda r: r.update(mission_source_url="javascript:alert(1)"), "mission_source_url"),
    (lambda r: r.update(mission="too short"), "mission"),
    (lambda r: r.update(org_type="company"), "org_type"),
    (lambda r: r.update(unexpected="x"), "unexpected"),
    (lambda r: r.update(programs=[]), "programs"),
    (lambda r: r["programs"][0].update(countries=[]), "countries"),
    (lambda r: r["programs"][0].update(countries=["KE", "ke"]), "twice"),
    (lambda r: r["programs"][0].update(countries=["KEN"]), "alpha-2"),
    (lambda r: r["programs"][0].update(issue_category="wellness"), "issue_category"),
    (lambda r: r["programs"][0].update(operating_mode="remote"), "operating_mode"),
    (lambda r: r["programs"][0].update(source_url="http://aid-one.example.org/p"), "source_url"),
    (lambda r: r["programs"][0].update(donation_url="https://user:pw@aid-one.example.org/d"), "donation_url"),
    (lambda r: r["programs"][0].update(donation_url=None), "donation_type needs a donation_url"),
    (lambda r: r["programs"][0].update(source_checked_on="2027-01-01"), "future"),
    (lambda r: r["programs"][0].update(description="short"), "description"),
    (lambda r: r.update(programs=[program(), program()]), "same name"),
])
def test_bad_records_are_refused_with_a_message_naming_the_problem(seeded, change, expect):
    record = org_record()
    change(record)
    with pytest.raises(charity.CharityError) as error:
        imp(seeded, record)
    assert expect in str(error.value)
    assert org(seeded) is None  # nothing half-written
    assert seeded.scalars(select(OrganizationProgram)).all() == []


def test_unknown_country_codes_are_refused(seeded):
    with pytest.raises(charity.CharityError, match="Unknown country code"):
        imp(seeded, org_record(programs=[program(countries=["KE", "ZZ"])]))
    with pytest.raises(charity.CharityError, match="JSON object"):
        charity.import_organization(seeded, ["not", "an", "object"], "Test Admin")


def test_a_donation_link_with_no_disclosed_restrictions_is_allowed_and_labelled_so(seeded):
    imp(seeded, org_record(programs=[program(donation_type="not_disclosed", donation_note=None)]))
    p = seeded.scalar(select(OrganizationProgram))
    assert p.donation_url and p.donation_type == "not_disclosed"


def test_every_import_needs_a_named_person(seeded):
    with pytest.raises(charity.CharityError, match="who you are"):
        charity.import_organization(seeded, org_record(), "  ", today=TODAY)


def test_importing_again_updates_in_place_and_removes_programs_missing_from_the_file(seeded):
    imp(seeded, org_record(programs=[program(), program(name="TEST FIXTURE second program")]))
    again = imp(seeded, org_record(mission="TEST FIXTURE: a changed mission used only by automated tests.", programs=[program()]))
    assert not again.created
    assert len(seeded.scalars(select(Organization)).all()) == 1
    assert [p.name for p in seeded.scalars(select(OrganizationProgram))] == ["TEST FIXTURE maternal clinic program"]
    assert "changed mission" in org(seeded).mission


def test_reimporting_the_same_record_changes_nothing_and_keeps_a_verified_label(seeded):
    add(seeded)
    make_verified(seeded)
    result = imp(seeded, org_record())
    assert not result.downgraded and org(seeded).verification_status == "verified"


@pytest.mark.parametrize("change", [
    lambda r: r.update(official_website="https://aid-two.example.org/"),
    lambda r: r.update(mission="TEST FIXTURE: a different mission statement used only by tests."),
    lambda r: r.update(transparency_url="https://aid-one.example.org/other-finances"),
    lambda r: r["programs"][0].update(donation_url="https://aid-one.example.org/donate-now"),
    lambda r: r["programs"][0].update(donation_type="restricted_program"),
    lambda r: r["programs"][0].update(countries=["KE", "IN"]),
    lambda r: r["programs"][0].update(description="TEST FIXTURE: a rewritten description of the program."),
    lambda r: r["programs"].append(program(name="TEST FIXTURE a new program")),
    lambda r: r.update(programs=[program(name="TEST FIXTURE a renamed program")]),
])
def test_changing_what_visitors_see_removes_the_verified_label(seeded, change):
    add(seeded)
    make_verified(seeded)
    record = org_record()
    change(record)
    result = imp(seeded, record)
    o = org(seeded)
    assert result.downgraded and o.verification_status == "under_review"
    assert "no longer describes" in o.status_note
    assert o.last_reviewed == TODAY  # the history of the last review is kept


def test_a_suspended_listing_stays_suspended_after_an_import(seeded):
    add(seeded)
    charity.set_status(seeded, "fixture-aid-one", "suspended", "Test Admin", note="TEST FIXTURE reason", today=TODAY)
    imp(seeded, org_record(status="website_identified", mission="TEST FIXTURE: edited while suspended, for tests."))
    assert org(seeded).verification_status == "suspended"


def test_an_import_can_move_a_listing_between_website_identified_and_under_review(seeded):
    add(seeded)
    imp(seeded, org_record(status="under_review"))
    assert org(seeded).verification_status == "under_review"
    imp(seeded, org_record(status="website_identified"))
    assert org(seeded).verification_status == "website_identified"


# ----------------------------------------------------------------------------------- checks
def test_a_passed_check_needs_the_page_that_was_looked_at(seeded):
    add(seeded)
    with pytest.raises(charity.CharityError, match="evidence"):
        charity.record_check(seeded, "fixture-aid-one", "official_website", "passed", "R", today=TODAY)
    with pytest.raises(charity.CharityError, match="https"):
        charity.record_check(seeded, "fixture-aid-one", "official_website", "passed", "R",
                             evidence_url="http://x.example.org/a", today=TODAY)


@pytest.mark.parametrize("outcome", ["failed", "unclear", "not_applicable"])
def test_other_results_need_a_note(seeded, outcome):
    add(seeded)
    with pytest.raises(charity.CharityError, match="note"):
        charity.record_check(seeded, "fixture-aid-one", "legal_identity", outcome, "R", today=TODAY)


@pytest.mark.parametrize("name", ["official_website", "published_mission", "documented_activities",
                                  "country_relationship", "financial_transparency", "donation_destination", "independent_audit"])
def test_only_legal_identity_may_be_not_applicable(seeded, name):
    add(seeded)
    with pytest.raises(charity.CharityError, match="not_applicable"):
        charity.record_check(seeded, "fixture-aid-one", name, "not_applicable", "R", note="why not", today=TODAY)


def test_check_input_is_validated(seeded):
    add(seeded)
    good = dict(evidence_url="https://e.example.org/p", today=TODAY)
    with pytest.raises(charity.CharityError, match="check must"):
        charity.record_check(seeded, "fixture-aid-one", "vibes", "passed", "R", **good)
    with pytest.raises(charity.CharityError, match="outcome must"):
        charity.record_check(seeded, "fixture-aid-one", "official_website", "great", "R", **good)
    with pytest.raises(charity.CharityError, match="future"):
        charity.record_check(seeded, "fixture-aid-one", "official_website", "passed", "R", reviewed_on=TODAY + dt.timedelta(days=1), **good)
    with pytest.raises(charity.CharityError, match="No organization"):
        charity.record_check(seeded, "nope", "official_website", "passed", "R", **good)
    with pytest.raises(charity.CharityError, match="who you are"):
        charity.record_check(seeded, "fixture-aid-one", "official_website", "passed", "", **good)
    assert seeded.scalars(select(OrganizationCheck)).all() == []


def test_checks_are_appended_never_overwritten_and_the_latest_counts(seeded):
    add(seeded)
    charity.record_check(seeded, "fixture-aid-one", "official_website", "passed", "R", evidence_url="https://e.example.org/1",
                         reviewed_on=dt.date(2026, 6, 1), today=TODAY)
    charity.record_check(seeded, "fixture-aid-one", "official_website", "failed", "R", note="site now redirects elsewhere",
                         reviewed_on=dt.date(2026, 9, 1), today=TODAY)
    assert len(seeded.scalars(select(OrganizationCheck)).all()) == 2
    latest = charity.latest_checks(seeded, org(seeded).organization_id)
    assert latest["official_website"].outcome == "failed"


# ------------------------------------------------------------------------------ verification
def test_verified_needs_all_seven_checks_and_says_which_are_missing(seeded):
    add(seeded)
    with pytest.raises(charity.CharityError) as error:
        charity.set_status(seeded, "fixture-aid-one", "verified", "Test Reviewer", today=TODAY)
    for name in ("legal_identity", "official_website", "published_mission", "documented_activities",
                 "country_relationship", "financial_transparency", "donation_destination"):
        assert name in str(error.value)
    assert org(seeded).verification_status == "website_identified"
    record_all_checks(seeded, "fixture-aid-one", skip=("financial_transparency", "donation_destination"))
    with pytest.raises(charity.CharityError) as error:
        charity.set_status(seeded, "fixture-aid-one", "verified", "Test Reviewer", today=TODAY)
    assert "financial_transparency" in str(error.value) and "legal_identity" not in str(error.value)


def test_verification_with_every_check_records_who_and_when(seeded):
    add(seeded)
    result = make_verified(seeded)
    assert result.verification_status == "verified" and result.last_reviewed == TODAY and result.reviewed_by == "Test Reviewer"
    entry = seeded.scalars(select(AuditLog).where(AuditLog.action == "organization.status")).all()[-1]
    assert "website_identified -> verified" in entry.detail


def test_legal_identity_may_be_not_applicable_for_a_body_without_a_registration(seeded):
    add(seeded)
    assert make_verified(seeded, legal_not_applicable=True).verification_status == "verified"


@pytest.mark.parametrize("outcome", ["failed", "unclear"])
def test_a_later_failed_or_unclear_check_blocks_verification(seeded, outcome):
    add(seeded)
    record_all_checks(seeded, "fixture-aid-one")
    charity.record_check(seeded, "fixture-aid-one", "donation_destination", outcome, "R", note="the donate page now goes elsewhere", today=TODAY)
    with pytest.raises(charity.CharityError, match=f"donation_destination: latest result is '{outcome}'"):
        charity.set_status(seeded, "fixture-aid-one", "verified", "R", today=TODAY)


def test_old_reviews_do_not_support_verification(seeded):
    add(seeded)
    old = TODAY - dt.timedelta(days=charity.REVIEW_VALID_DAYS + 1)
    record_all_checks(seeded, "fixture-aid-one", on=old)
    with pytest.raises(charity.CharityError, match="days ago"):
        charity.set_status(seeded, "fixture-aid-one", "verified", "R", today=TODAY)
    record_all_checks(seeded, "fixture-aid-one", on=TODAY - dt.timedelta(days=charity.REVIEW_VALID_DAYS))
    assert charity.set_status(seeded, "fixture-aid-one", "verified", "R", today=TODAY).verification_status == "verified"


def test_a_listing_with_no_documented_program_cannot_be_verified(seeded):
    add(seeded)
    record_all_checks(seeded, "fixture-aid-one")
    seeded.execute(text("DELETE FROM program_countries"))
    seeded.execute(text("DELETE FROM organization_programs"))
    seeded.commit()
    with pytest.raises(charity.CharityError, match="programs: none documented"):
        charity.set_status(seeded, "fixture-aid-one", "verified", "R", today=TODAY)


def test_suspending_needs_a_reason_and_moving_a_verified_listing_back_needs_a_note(seeded):
    add(seeded)
    make_verified(seeded)
    with pytest.raises(charity.CharityError, match="reason"):
        charity.set_status(seeded, "fixture-aid-one", "suspended", "R", today=TODAY)
    with pytest.raises(charity.CharityError, match="needs a note"):
        charity.set_status(seeded, "fixture-aid-one", "under_review", "R", today=TODAY)
    charity.set_status(seeded, "fixture-aid-one", "under_review", "R", note="TEST FIXTURE: new report received", today=TODAY)
    charity.set_status(seeded, "fixture-aid-one", "suspended", "R", note="TEST FIXTURE: fraud suspected", today=TODAY)
    assert org(seeded).verification_status == "suspended"
    with pytest.raises(charity.CharityError, match="needs a note"):
        charity.set_status(seeded, "fixture-aid-one", "website_identified", "R", today=TODAY)
    with pytest.raises(charity.CharityError, match="status must be"):
        charity.set_status(seeded, "fixture-aid-one", "great", "R", today=TODAY)


def test_every_status_change_is_in_the_audit_log_with_the_person_who_made_it(seeded):
    add(seeded)
    charity.set_status(seeded, "fixture-aid-one", "under_review", "Reviewer One", today=TODAY)
    charity.set_status(seeded, "fixture-aid-one", "suspended", "Reviewer Two", note="TEST FIXTURE reason", today=TODAY)
    rows = seeded.scalars(select(AuditLog).where(AuditLog.action == "organization.status").order_by(AuditLog.audit_id)).all()
    assert [(r.actor, r.detail.split(";")[0]) for r in rows] == [
        ("Reviewer One", "website_identified -> under_review"), ("Reviewer Two", "under_review -> suspended")]


def test_review_overdue_after_a_year_or_when_never_reviewed(seeded):
    add(seeded)
    o = org(seeded)
    assert charity.review_is_overdue(o, TODAY)
    o.last_reviewed = TODAY - dt.timedelta(days=charity.REVIEW_VALID_DAYS)
    assert not charity.review_is_overdue(o, TODAY)
    o.last_reviewed = TODAY - dt.timedelta(days=charity.REVIEW_VALID_DAYS + 1)
    assert charity.review_is_overdue(o, TODAY)


# --------------------------------------------------------------------------------- reports
def new_report(session, slug="fixture-aid-one", **kw):
    o = org(session, slug)
    r = ListingReport(organization_id=o.organization_id, report_type="broken_link", message="TEST FIXTURE: the link is broken", **kw)
    session.add(r)
    session.commit()
    return r


def test_closing_a_report_needs_a_handler_and_a_note(seeded):
    add(seeded)
    r = new_report(seeded)
    assert r.status == "new"
    with pytest.raises(charity.CharityError, match="needs a note"):
        charity.handle_report(seeded, r.report_id, "resolved", "Handler")
    with pytest.raises(charity.CharityError, match="who you are"):
        charity.handle_report(seeded, r.report_id, "resolved", "", note="fixed")
    with pytest.raises(charity.CharityError, match="status must"):
        charity.handle_report(seeded, r.report_id, "new", "Handler")
    with pytest.raises(charity.CharityError, match="No report"):
        charity.handle_report(seeded, 9999, "resolved", "Handler", note="x")
    done = charity.handle_report(seeded, r.report_id, "resolved", "Handler", note="TEST FIXTURE: link updated")
    assert (done.status, done.handled_by, done.resolution_note) == ("resolved", "Handler", "TEST FIXTURE: link updated")
    assert done.handled_at is not None
    assert [x.report_id for x in charity.list_reports(seeded, "resolved")] == [r.report_id]
    assert charity.list_reports(seeded, "new") == []
    with pytest.raises(charity.CharityError):
        charity.list_reports(seeded, "bogus")
    assert seeded.scalar(select(AuditLog).where(AuditLog.action == "report.handle")).actor == "Handler"


# --------------------------------------------------------------------- database constraints
def raw_org(**kw):
    base = dict(slug="raw", name="TEST FIXTURE raw", org_type="other", official_website="https://raw.example.org/",
                mission="TEST FIXTURE mission", mission_source_url="https://raw.example.org/about")
    base.update(kw)
    return Organization(**base)


@pytest.mark.parametrize("kw", [
    dict(verification_status="verified"),
    dict(verification_status="verified", last_reviewed=TODAY),
    dict(verification_status="verified", reviewed_by="R"),
    dict(verification_status="suspended"),
    dict(official_website="http://raw.example.org/"),
    dict(mission_source_url="ftp://raw.example.org/about"),
    dict(verification_status="trusted"),
    dict(org_type="company"),
])
def test_the_database_itself_refuses_bad_organizations(session, kw):
    session.add(raw_org(**kw))
    with pytest.raises(StatementError):
        session.commit()
    session.rollback()


def test_the_database_itself_refuses_bad_programs_checks_and_reports(seeded):
    add(seeded)
    oid = org(seeded).organization_id
    good = dict(organization_id=oid, name="p", description="d", issue_category="education", operating_mode="direct",
                source_url="https://p.example.org/", source_checked_on=TODAY)
    bad_programs = [dict(source_url="http://p.example.org/"), dict(donation_url="http://p.example.org/d", donation_type="general_fund"),
                    dict(donation_type="general_fund"), dict(issue_category="magic"), dict(name="TEST FIXTURE maternal clinic program")]
    for extra in bad_programs:
        seeded.add(OrganizationProgram(**{**good, **extra}))
        with pytest.raises(StatementError):
            seeded.commit()
        seeded.rollback()
    bad_checks = [dict(evidence_url=None), dict(outcome="failed"), dict(outcome="passed", evidence_url="http://e.example.org/"),
                  dict(check_type="vibes", outcome="failed", note="n")]
    for extra in bad_checks:
        row = dict(organization_id=oid, check_type="official_website", outcome="passed", evidence_url="https://e.example.org/",
                   reviewer="R", reviewed_on=TODAY)
        seeded.add(OrganizationCheck(**{**row, **extra}))
        with pytest.raises(StatementError):
            seeded.commit()
        seeded.rollback()
    seeded.add(ListingReport(organization_id=oid, report_type="other", message="TEST FIXTURE closed without a handler", status="resolved"))
    with pytest.raises((IntegrityError, OperationalError)):  # MariaDB reports a failed CHECK as OperationalError 4025
        seeded.commit()
    seeded.rollback()


def test_organizations_cannot_be_deleted_while_programs_checks_or_reports_refer_to_them(seeded):
    add(seeded)
    new_report(seeded)
    with pytest.raises((IntegrityError, OperationalError)):  # MariaDB reports a failed CHECK as OperationalError 4025
        seeded.execute(text("DELETE FROM organizations"))
        seeded.commit()
    seeded.rollback()


def test_the_enum_rules_are_real_database_constraints_not_only_application_checks(seeded):
    add(seeded)
    oid = org(seeded).organization_id
    for sql in (
        "UPDATE organizations SET verification_status = 'trusted' WHERE organization_id = :id",
        "UPDATE organizations SET org_type = 'company' WHERE organization_id = :id",
        "UPDATE organization_programs SET issue_category = 'magic' WHERE organization_id = :id",
        "UPDATE organization_programs SET donation_type = 'secret' WHERE organization_id = :id",
        "UPDATE organizations SET verification_status = 'verified' WHERE organization_id = :id",  # no reviewer or date
        "UPDATE organizations SET official_website = 'http://x.example.org/' WHERE organization_id = :id",
    ):
        with pytest.raises((IntegrityError, OperationalError)):  # MariaDB reports a failed CHECK as OperationalError 4025
            seeded.execute(text(sql), {"id": oid})
            seeded.commit()
        seeded.rollback()


def test_a_not_applicable_row_for_any_check_but_legal_identity_never_counts_even_if_it_got_into_the_table(seeded):
    # record_check refuses this, but the rule must also hold if such a row is ever written some other way.
    from app.models import Organization, OrganizationCheck

    add(seeded)
    record_all_checks(seeded, "fixture-aid-one", skip=("official_website",))
    org = seeded.scalar(select(Organization).where(Organization.slug == "fixture-aid-one"))
    seeded.add(OrganizationCheck(organization_id=org.organization_id, check_type="official_website", outcome="not_applicable",
                                 note="TEST FIXTURE: written directly", reviewer="R", reviewed_on=TODAY))
    seeded.commit()
    problems = charity.missing_for_verification(seeded, org, TODAY)
    assert problems == ["official_website: latest result is 'not_applicable'"]
    with pytest.raises(charity.CharityError, match="official_website"):
        charity.set_status(seeded, "fixture-aid-one", "verified", "R", today=TODAY)
