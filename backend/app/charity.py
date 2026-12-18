"""Charity directory rules (Phase 4).

This module is the only place that changes directory content, so the rules live in one spot:

* Every URL must be https, have a real host name and carry no user name or password
  ("https://trusted.org@evil.example" is refused), because donors follow these links.
* An organization enters as "website_identified" or "under_review". It becomes "verified" only through
  `set_status`, which requires a recorded, passed check for each of the seven reviews in the manual,
  each with an evidence link and no older than a year, and at least one documented program.
* Changing what a verified listing says (website, mission, programs, donation links, countries) takes the
  label away again: the review no longer describes what visitors see.
* "Independently audited" is never said unless an `independent_audit` check has passed with evidence.
* Every change is written to the audit log.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import re
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import clock
from .models import (
    CHECK_OUTCOMES,
    CHECK_TYPES,
    DONATION_TYPES,
    ISSUE_CATEGORIES,
    OPERATING_MODES,
    ORG_TYPES,
    REPORT_STATUSES,
    REQUIRED_CHECKS,
    AuditLog,
    Country,
    ListingReport,
    Organization,
    OrganizationCheck,
    OrganizationProgram,
    ProgramCountry,
)
from .text import fold

REVIEW_VALID_DAYS = 365  # evidence and reviews older than this no longer support "verified"
NOT_APPLICABLE_ALLOWED = ("legal_identity",)  # an inter-governmental body or informal group may have no registration
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class CharityError(Exception):
    """A rule was broken. The message says which one and how to fix it."""


def clean_text(value: str) -> str:
    """Remove control characters (they can hide text in a terminal) and trim."""
    return _CONTROL.sub("", value).strip()


def clean_https_url(value: str, field_name: str = "url") -> str:
    value = clean_text(value)
    if len(value) > 500:
        raise ValueError(f"{field_name}: longer than 500 characters")
    if re.search(r"\s", value):
        raise ValueError(f"{field_name}: contains spaces")
    parts = urlsplit(value)
    if parts.scheme.lower() != "https":
        raise ValueError(f"{field_name}: must start with https://")
    host = parts.hostname or ""
    if parts.username or parts.password:
        raise ValueError(f"{field_name}: must not contain a user name or password")
    if "." not in host or host.endswith(".") or host in ("localhost",) or host.endswith((".local", ".internal")):
        raise ValueError(f"{field_name}: needs a real public host name")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError(f"{field_name}: must use a host name, not an IP address")
    try:
        parts.port
    except ValueError:
        raise ValueError(f"{field_name}: invalid port") from None
    return "https://" + value[len("https://"):]


# ----------------------------------------------------------------------------------- input models
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProgramIn(_Strict):
    name: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=20, max_length=1500)
    issue_category: Literal[ISSUE_CATEGORIES]  # type: ignore[valid-type]
    operating_mode: Literal[OPERATING_MODES]  # type: ignore[valid-type]
    countries: list[str] = Field(min_length=1, max_length=250)
    source_url: str
    source_checked_on: dt.date
    donation_url: str | None = None
    donation_type: Literal[DONATION_TYPES] = "not_disclosed"  # type: ignore[valid-type]
    donation_note: str | None = Field(None, max_length=1000)

    @field_validator("countries")
    @classmethod
    def _countries(cls, value):
        codes = [c.strip().upper() for c in value]
        if any(not re.fullmatch(r"[A-Z]{2}", c) for c in codes):
            raise ValueError("countries must be ISO 3166-1 alpha-2 codes such as KE")
        if len(set(codes)) != len(codes):
            raise ValueError("countries lists the same country twice")
        return codes

    @field_validator("source_url", "donation_url")
    @classmethod
    def _urls(cls, value, info):
        return None if value is None else clean_https_url(value, info.field_name)

    @field_validator("name", "description", "donation_note")
    @classmethod
    def _text(cls, value):
        return None if value is None else clean_text(value)

    @model_validator(mode="after")
    def _donation_rules(self):
        if self.donation_type != "not_disclosed" and not self.donation_url:
            raise ValueError("donation_type needs a donation_url (use not_disclosed when there is no link)")
        return self


class OrganizationIn(_Strict):
    slug: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=200)
    org_type: Literal[ORG_TYPES]  # type: ignore[valid-type]
    official_website: str
    mission: str = Field(min_length=20, max_length=2000)
    mission_source_url: str
    registration_note: str | None = Field(None, max_length=1000)
    registration_url: str | None = None
    transparency_url: str | None = None
    transparency_note: str | None = Field(None, max_length=1000)
    status: Literal["website_identified", "under_review"] = "website_identified"
    programs: list[ProgramIn] = Field(min_length=1, max_length=50)

    @field_validator("slug")
    @classmethod
    def _slug(cls, value):
        if not SLUG_RE.fullmatch(value):
            raise ValueError("slug must be lower-case letters, digits and single hyphens")
        return value

    @field_validator("official_website", "mission_source_url", "registration_url", "transparency_url")
    @classmethod
    def _urls(cls, value, info):
        return None if value is None else clean_https_url(value, info.field_name)

    @field_validator("name", "mission", "registration_note", "transparency_note")
    @classmethod
    def _text(cls, value):
        return None if value is None else clean_text(value)

    @model_validator(mode="after")
    def _unique_programs(self):
        names = [p.name.casefold() for p in self.programs]
        if len(set(names)) != len(names):
            raise ValueError("two programs have the same name")
        return self


@dataclass
class ImportResult:
    slug: str
    created: bool
    programs: int
    downgraded: bool = False
    notes: list[str] = field(default_factory=list)

    def line(self) -> str:
        text = f"{'Created' if self.created else 'Updated'} {self.slug} with {self.programs} program(s)."
        if self.downgraded:
            text += " It was verified, so its label was reset to 'under review' because its content changed."
        return text


# ---------------------------------------------------------------------------------------- helpers
def audit(session: Session, actor: str, action: str, target_type: str, target_id: int | None, detail: str | None = None) -> None:
    session.add(AuditLog(actor=clean_text(actor)[:120] or "unknown", action=action, target_type=target_type,
                         target_id=target_id, detail=detail))


def _get_org(session: Session, slug: str) -> Organization:
    org = session.scalar(select(Organization).where(Organization.slug == slug))
    if org is None:
        raise CharityError(f"No organization with slug '{slug}'.")
    return org


def _actor(name: str | None) -> str:
    name = clean_text(name or "")
    if not name:
        raise CharityError("Say who you are (--reviewer): every change is recorded with a name.")
    return name[:120]


def _fingerprint(session: Session, org: Organization) -> str:
    """What visitors can see and follow. If it changes, an earlier review no longer describes the listing."""
    programs = session.scalars(select(OrganizationProgram).where(OrganizationProgram.organization_id == org.organization_id)
                               .order_by(OrganizationProgram.name)).all()
    payload = {
        "org": [org.name, org.org_type, org.official_website, org.mission, org.mission_source_url,
                org.registration_note, org.registration_url, org.transparency_url, org.transparency_note],
        "programs": [],
    }
    for p in programs:
        codes = sorted(session.scalars(select(Country.iso2).join(ProgramCountry, ProgramCountry.country_id == Country.country_id)
                                       .where(ProgramCountry.program_id == p.program_id)).all())
        payload["programs"].append([p.name, p.description, p.issue_category, p.operating_mode, p.source_url,
                                    p.donation_url, p.donation_type, p.donation_note, codes])
    return json.dumps(payload, sort_keys=True, default=str)


# ------------------------------------------------------------------------------------------ import
def import_organization(session: Session, data: dict, actor: str, today: dt.date | None = None) -> ImportResult:
    """Create or update one organization and its programs from a validated record.

    The record is authoritative for the programs: programs missing from it are removed. An import can
    never mark an organization verified or suspended (use `set_status`).
    """
    actor = _actor(actor)
    today = today or clock.today()
    try:
        record = OrganizationIn(**data)
    except ValidationError as error:
        raise CharityError("; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors())) from None
    except TypeError:
        raise CharityError("The record must be a JSON object.") from None
    for program in record.programs:
        if program.source_checked_on > today:
            raise CharityError(f"{program.name}: source_checked_on is in the future")

    wanted = {c for p in record.programs for c in p.countries}
    countries = {c.iso2: c for c in session.scalars(select(Country).where(Country.iso2.in_(wanted)))}
    unknown = sorted(wanted - set(countries))
    if unknown:
        raise CharityError(f"Unknown country code(s): {', '.join(unknown)}. Run 'seed' first, or fix the code.")

    org = session.scalar(select(Organization).where(Organization.slug == record.slug))
    created = org is None
    before = None if created else _fingerprint(session, org)
    fields = dict(name=record.name, org_type=record.org_type, official_website=record.official_website,
                  mission=record.mission, mission_source_url=record.mission_source_url,
                  registration_note=record.registration_note, registration_url=record.registration_url,
                  transparency_url=record.transparency_url, transparency_note=record.transparency_note)
    if created:
        org = Organization(slug=record.slug, verification_status=record.status, **fields)
        session.add(org)
    else:
        for key, value in fields.items():
            setattr(org, key, value)
        if org.verification_status in ("website_identified", "under_review"):
            org.verification_status = record.status
    session.flush()

    existing = {p.name.casefold(): p for p in session.scalars(
        select(OrganizationProgram).where(OrganizationProgram.organization_id == org.organization_id))}
    keep = set()
    for item in record.programs:
        key = item.name.casefold()
        keep.add(key)
        program = existing.get(key)
        values = dict(name=item.name, description=item.description, issue_category=item.issue_category,
                      operating_mode=item.operating_mode, source_url=item.source_url,
                      source_checked_on=item.source_checked_on, donation_url=item.donation_url,
                      donation_type=item.donation_type, donation_note=item.donation_note)
        if program is None:
            program = OrganizationProgram(organization_id=org.organization_id, **values)
            session.add(program)
        else:
            for k, v in values.items():
                setattr(program, k, v)
        session.flush()
        session.execute(delete(ProgramCountry).where(ProgramCountry.program_id == program.program_id))
        session.flush()
        for code in item.countries:
            session.add(ProgramCountry(program_id=program.program_id, country_id=countries[code].country_id))
    for key, program in existing.items():
        if key not in keep:
            session.execute(delete(ProgramCountry).where(ProgramCountry.program_id == program.program_id))
            session.execute(delete(OrganizationProgram).where(OrganizationProgram.program_id == program.program_id))
    session.flush()

    downgraded = False
    if not created and org.verification_status == "verified" and _fingerprint(session, org) != before:
        org.verification_status = "under_review"
        org.status_note = f"Content changed on {today.isoformat()}; the earlier verification no longer describes this listing."
        downgraded = True
    audit(session, actor, "organization.import", "organization", org.organization_id,
          f"{'created' if created else 'updated'}; programs={len(record.programs)}; downgraded={downgraded}")
    session.commit()
    return ImportResult(record.slug, created, len(record.programs), downgraded)


# ---------------------------------------------------------------------------------------- reviews
def record_check(session: Session, slug: str, check_type: str, outcome: str, reviewer: str,
                 evidence_url: str | None = None, note: str | None = None,
                 reviewed_on: dt.date | None = None, today: dt.date | None = None) -> OrganizationCheck:
    reviewer = _actor(reviewer)
    today = today or clock.today()
    reviewed_on = reviewed_on or today
    if check_type not in CHECK_TYPES:
        raise CharityError(f"check must be one of: {', '.join(CHECK_TYPES)}")
    if outcome not in CHECK_OUTCOMES:
        raise CharityError(f"outcome must be one of: {', '.join(CHECK_OUTCOMES)}")
    if reviewed_on > today:
        raise CharityError("reviewed_on is in the future")
    note = clean_text(note) if note else None
    try:
        evidence_url = clean_https_url(evidence_url, "evidence_url") if evidence_url else None
    except ValueError as error:
        raise CharityError(str(error)) from None
    if outcome == "passed" and not evidence_url:
        raise CharityError("A passed check needs an evidence link (--evidence-url): the page you looked at.")
    if outcome != "passed" and not note:
        raise CharityError(f"A '{outcome}' result needs a note saying why (--note).")
    if outcome == "not_applicable" and check_type not in NOT_APPLICABLE_ALLOWED:
        raise CharityError(f"'{check_type}' can not be marked not_applicable; only: {', '.join(NOT_APPLICABLE_ALLOWED)}.")
    org = _get_org(session, slug)
    row = OrganizationCheck(organization_id=org.organization_id, check_type=check_type, outcome=outcome,
                            evidence_url=evidence_url, note=note, reviewer=reviewer, reviewed_on=reviewed_on)
    session.add(row)
    audit(session, reviewer, "check.record", "organization", org.organization_id, f"{check_type}={outcome}")
    session.commit()
    return row


def latest_checks(session: Session, organization_id: int) -> dict[str, OrganizationCheck]:
    rows = session.scalars(select(OrganizationCheck).where(OrganizationCheck.organization_id == organization_id)
                           .order_by(OrganizationCheck.reviewed_on, OrganizationCheck.check_id)).all()
    return {r.check_type: r for r in rows}  # later rows replace earlier ones


def missing_for_verification(session: Session, org: Organization, today: dt.date) -> list[str]:
    problems = []
    checks = latest_checks(session, org.organization_id)
    for name in REQUIRED_CHECKS:
        row = checks.get(name)
        if row is None:
            problems.append(f"{name}: not reviewed yet")
        elif row.outcome == "passed" or (row.outcome == "not_applicable" and name in NOT_APPLICABLE_ALLOWED):
            if (today - row.reviewed_on).days > REVIEW_VALID_DAYS:
                problems.append(f"{name}: reviewed on {row.reviewed_on.isoformat()}, more than {REVIEW_VALID_DAYS} days ago")
        else:
            problems.append(f"{name}: latest result is '{row.outcome}'")
    has_program = session.scalar(select(OrganizationProgram.program_id)
                                 .where(OrganizationProgram.organization_id == org.organization_id).limit(1))
    if has_program is None:
        problems.append("programs: none documented")
    return problems


def set_status(session: Session, slug: str, status: str, reviewer: str, note: str | None = None,
               today: dt.date | None = None) -> Organization:
    reviewer = _actor(reviewer)
    today = today or clock.today()
    org = _get_org(session, slug)
    if status not in ("website_identified", "under_review", "verified", "suspended"):
        raise CharityError("status must be website_identified, under_review, verified or suspended")
    note = clean_text(note) if note else None
    if status == "verified":
        problems = missing_for_verification(session, org, today)
        if problems:
            raise CharityError("Not verified. Still needed:\n  - " + "\n  - ".join(problems))
        org.last_reviewed, org.reviewed_by = today, reviewer
    elif status == "suspended":
        if not note:
            raise CharityError("Suspending a listing needs a reason (--note).")
    elif org.verification_status in ("verified", "suspended") and not note:
        raise CharityError(f"Moving a {org.verification_status} listing to '{status}' needs a note saying why (--note).")
    previous = org.verification_status
    org.verification_status = status
    org.status_note = note
    audit(session, reviewer, "organization.status", "organization", org.organization_id, f"{previous} -> {status}; {note or ''}".strip())
    session.commit()
    return org


def review_is_overdue(org: Organization, today: dt.date) -> bool:
    return org.last_reviewed is None or (today - org.last_reviewed).days > REVIEW_VALID_DAYS


# -------------------------------------------------------------------------------------- reports
def list_reports(session: Session, status: str | None = None) -> list[ListingReport]:
    stmt = select(ListingReport).order_by(ListingReport.created_at, ListingReport.report_id)
    if status:
        if status not in REPORT_STATUSES:
            raise CharityError(f"status must be one of: {', '.join(REPORT_STATUSES)}")
        stmt = stmt.where(ListingReport.status == status)
    return list(session.scalars(stmt))


def handle_report(session: Session, report_id: int, status: str, handler: str, note: str | None = None,
                  now: dt.datetime | None = None) -> ListingReport:
    handler = _actor(handler)
    if status not in ("in_review", "resolved", "dismissed"):
        raise CharityError("status must be in_review, resolved or dismissed")
    report = session.get(ListingReport, report_id)
    if report is None:
        raise CharityError(f"No report with id {report_id}.")
    if status in ("resolved", "dismissed") and not note:
        raise CharityError("Closing a report needs a note saying what was done (--note).")
    report.status = status
    report.resolution_note = clean_text(note) if note else report.resolution_note
    report.handled_by = handler
    report.handled_at = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    audit(session, handler, "report.handle", "report", report.report_id, f"-> {status}")
    session.commit()
    return report
