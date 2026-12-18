"""Read side of the charity directory: what the public API shows."""
from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import charity
from .models import (
    REQUIRED_CHECKS,
    Country,
    Organization,
    OrganizationProgram,
    ProgramCountry,
)
from .schemas import (
    CheckOut,
    CountryRefOut,
    FilterCodeOut,
    FilterCountryOut,
    OrganizationFilters,
    OrganizationOut,
    ProgramOut,
)
from .text import fold

PUBLIC_STATUSES = ("verified", "website_identified", "under_review")  # suspended listings are never listed


def _programs_by_org(session: Session, org_ids: list[int]) -> dict[int, list[tuple[OrganizationProgram, list[Country]]]]:
    if not org_ids:
        return {}
    programs = session.scalars(select(OrganizationProgram).where(OrganizationProgram.organization_id.in_(org_ids))
                               .order_by(OrganizationProgram.name)).all()
    ids = [p.program_id for p in programs]
    countries: dict[int, list[Country]] = defaultdict(list)
    if ids:
        rows = session.execute(select(ProgramCountry.program_id, Country).join(Country, Country.country_id == ProgramCountry.country_id)
                               .where(ProgramCountry.program_id.in_(ids)).order_by(Country.sort_name)).all()
        for program_id, country in rows:
            countries[program_id].append(country)
    result: dict[int, list] = defaultdict(list)
    for program in programs:
        result[program.organization_id].append((program, countries[program.program_id]))
    return result


def _serialize(session: Session, org: Organization, programs, today: dt.date, country: str | None, issue: str | None) -> OrganizationOut:
    if org.verification_status == "suspended":
        # Nothing to follow and nothing to recommend while a listing is suspended.
        return OrganizationOut(slug=org.slug, name=org.name, org_type=org.org_type, official_website=org.official_website,
                               mission="", mission_source_url=org.mission_source_url, registration_note=None,
                               registration_url=None, transparency_url=None, transparency_note=None, status="suspended",
                               last_reviewed=org.last_reviewed, review_overdue=True, independent_audit_documented=False,
                               checks=[], programs=[])
    checks = charity.latest_checks(session, org.organization_id)
    shown_checks = [CheckOut(check_type=name, outcome=checks[name].outcome, evidence_url=checks[name].evidence_url,
                             reviewed_on=checks[name].reviewed_on)
                    for name in (*REQUIRED_CHECKS, "independent_audit") if name in checks]
    audit = checks.get("independent_audit")
    out_programs = []
    for program, countries in programs:
        matches = (country is None or any(c.iso2 == country for c in countries)) and \
                  (issue is None or program.issue_category == issue)
        out_programs.append(ProgramOut(
            id=program.program_id, name=program.name, description=program.description,
            issue_category=program.issue_category, operating_mode=program.operating_mode,
            source_url=program.source_url, source_checked_on=program.source_checked_on,
            donation_url=program.donation_url, donation_type=program.donation_type, donation_note=program.donation_note,
            countries=[CountryRefOut(iso2=c.iso2, name=c.name) for c in countries], matches_filter=matches))
    out_programs.sort(key=lambda p: (not p.matches_filter, p.name.casefold()))
    return OrganizationOut(
        slug=org.slug, name=org.name, org_type=org.org_type, official_website=org.official_website,
        mission=org.mission, mission_source_url=org.mission_source_url, registration_note=org.registration_note,
        registration_url=org.registration_url, transparency_url=org.transparency_url,
        transparency_note=org.transparency_note, status=org.verification_status, last_reviewed=org.last_reviewed,
        review_overdue=charity.review_is_overdue(org, today),
        independent_audit_documented=bool(audit and audit.outcome == "passed" and audit.evidence_url),
        checks=shown_checks, programs=out_programs)


def list_public(session: Session, today: dt.date, country: str | None = None, issue: str | None = None,
                status: str | None = None, q: str | None = None) -> list[OrganizationOut]:
    stmt = select(Organization).where(Organization.verification_status.in_(PUBLIC_STATUSES))
    if status:
        stmt = stmt.where(Organization.verification_status == status)
    if country or issue:
        match = (select(OrganizationProgram.organization_id)
                 .join(ProgramCountry, ProgramCountry.program_id == OrganizationProgram.program_id)
                 .join(Country, Country.country_id == ProgramCountry.country_id))
        if country:
            match = match.where(Country.iso2 == country)
        if issue:
            match = match.where(OrganizationProgram.issue_category == issue)
        stmt = stmt.where(Organization.organization_id.in_(match))
    orgs = list(session.scalars(stmt))
    programs = _programs_by_org(session, [o.organization_id for o in orgs])
    items = [(o, _serialize(session, o, programs.get(o.organization_id, []), today, country, issue)) for o in orgs]
    needle = fold(q) if q else ""
    if needle:
        def haystack(out: OrganizationOut) -> str:
            parts = [out.name, out.mission]
            for p in out.programs:
                parts += [p.name, *(c.name for c in p.countries)]
            return fold(" ".join(parts))
        items = [(o, out) for o, out in items if needle in haystack(out)]
    items.sort(key=lambda pair: (pair[0].verification_status != "verified", fold(pair[0].name), pair[0].slug))
    return [out for _, out in items]


def get_public(session: Session, slug: str, today: dt.date) -> OrganizationOut | None:
    org = session.scalar(select(Organization).where(Organization.slug == slug))
    if org is None:
        return None
    programs = _programs_by_org(session, [org.organization_id])
    return _serialize(session, org, programs.get(org.organization_id, []), today, None, None)


def filters(session: Session) -> OrganizationFilters:
    """Only options that lead somewhere: a country or topic with no listing is not offered."""
    orgs = list(session.scalars(select(Organization).where(Organization.verification_status.in_(PUBLIC_STATUSES))))
    programs = _programs_by_org(session, [o.organization_id for o in orgs])
    by_country: dict[str, tuple[Country, set[int]]] = {}
    issues: dict[str, set[int]] = defaultdict(set)
    for org in orgs:
        for program, countries in programs.get(org.organization_id, []):
            issues[program.issue_category].add(org.organization_id)
            for c in countries:
                by_country.setdefault(c.iso2, (c, set()))[1].add(org.organization_id)
    statuses = Counter(o.verification_status for o in orgs)
    return OrganizationFilters(
        total=len(orgs),
        countries=[FilterCountryOut(iso2=c.iso2, name=c.name, count=len(ids))
                   for c, ids in sorted(by_country.values(), key=lambda pair: pair[0].sort_name)],
        issues=[FilterCodeOut(code=code, count=len(ids)) for code, ids in sorted(issues.items())],
        statuses=[FilterCodeOut(code=s, count=statuses[s]) for s in PUBLIC_STATUSES if statuses[s]])
