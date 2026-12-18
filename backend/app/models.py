"""Database tables.

Phase 1-3: countries, source registry, statistics, media. Phase 4: the charity directory (organizations,
programs, verification checks, public reports) and the audit log. Phase 5: optional accounts and the public
community (users, sessions, posts, comments, reactions, reports, moderation actions, appeals, privacy requests).
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from . import clock
from .database import Base


def _utcnow() -> dt.datetime:
    return clock.utcnow()  # looked up at call time, so tests can set the clock


def _enum(name: str, *values: str) -> Enum:
    """VARCHAR + CHECK constraint (portable; avoids MySQL ENUM migration pain)."""
    return Enum(
        *values,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=max(len(v) for v in values),
    )


PROFILE_STATUSES = ("not_started", "in_review", "published")
SOURCE_TYPES = (
    "intergovernmental",
    "government_statistical_agency",
    "research_institution",
    "peer_reviewed_publication",
    "reference_database",
)
APPROVAL_STATUSES = ("approved", "pending_review", "rejected")
INDICATOR_CATEGORIES = (
    "demographics",
    "healthcare_access",
    "disease_burden",
    "neglected_tropical_disease",
    "rare_disease",
    "living_conditions",
    "education",
    "child_labor",
    "humanitarian",
    "development",
)
DATA_TYPES = ("observed", "estimated", "projected", "modeled")
VERIFICATION_STATUSES = ("unreviewed", "verified", "disputed", "outdated")
CONSENT_STATUSES = ("not_applicable", "consent_documented", "consent_pending", "consent_not_obtained")

ORG_STATUSES = ("website_identified", "under_review", "verified", "suspended")
ORG_TYPES = ("international_ngo", "un_agency", "national_ngo", "community_organization", "foundation", "other")
ISSUE_CATEGORIES = (
    "maternal_newborn_health",
    "child_health",
    "essential_medicines_supplies",
    "primary_care_clinics",
    "infectious_disease",
    "neglected_tropical_disease",
    "rare_disease",
    "water_sanitation_hygiene",
    "nutrition_food_security",
    "education",
    "child_protection_labor",
    "emergency_humanitarian",
    "mental_health",
    "other",
)
OPERATING_MODES = ("direct", "through_partners", "both")
DONATION_TYPES = ("general_fund", "restricted_program", "not_disclosed")
# The seven reviews the manual requires before "verified"; independent_audit is optional and is the only
# way the site may say an organization is independently audited.
REQUIRED_CHECKS = (
    "legal_identity",
    "official_website",
    "published_mission",
    "documented_activities",
    "country_relationship",
    "financial_transparency",
    "donation_destination",
)
CHECK_TYPES = REQUIRED_CHECKS + ("independent_audit",)
CHECK_OUTCOMES = ("passed", "failed", "not_applicable", "unclear")
REPORT_TYPES = ("broken_link", "outdated_information", "suspected_fraud", "other")
REPORT_STATUSES = ("new", "in_review", "resolved", "dismissed")

_now = func.now()


class Country(Base):
    """Identity of a country or territory (ISO 3166-1). Statistics live elsewhere."""

    __tablename__ = "countries"
    __table_args__ = (Index("ix_countries_sort_name", "sort_name"),)

    country_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    iso2: Mapped[str] = mapped_column(String(2), unique=True, nullable=False)
    iso3: Mapped[str] = mapped_column(String(3), unique=True, nullable=False)
    iso_numeric: Mapped[str | None] = mapped_column(String(3))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    official_name: Mapped[str | None] = mapped_column(String(200))
    sort_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Region must come from a cited source (World Bank) before it is filled in.
    region: Mapped[str | None] = mapped_column(String(80))
    profile_status: Mapped[str] = mapped_column(
        _enum("profile_status", *PROFILE_STATUSES), nullable=False, server_default="not_started"
    )
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime, server_default=_now, onupdate=_now, nullable=False
    )


class Source(Base):
    """A publisher in the source registry. Only 'approved' sources may back statistics."""

    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(
            "approval_status <> 'approved' OR approved_at IS NOT NULL", name="approved_has_date"
        ),
    )

    source_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    homepage_url: Mapped[str] = mapped_column(String(500), nullable=False)
    source_type: Mapped[str] = mapped_column(_enum("source_type", *SOURCE_TYPES), nullable=False)
    approval_status: Mapped[str] = mapped_column(
        _enum("approval_status", *APPROVAL_STATUSES), nullable=False, server_default="pending_review"
    )
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    license_summary: Mapped[str | None] = mapped_column(Text)
    attribution_text: Mapped[str | None] = mapped_column(Text)
    review_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)


class SourceDataset(Base):
    """One specific dataset or publication, retrieved on a specific date."""

    __tablename__ = "source_datasets"

    dataset_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.source_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    dataset_url: Mapped[str] = mapped_column(String(500), nullable=False)
    methodology_url: Mapped[str | None] = mapped_column(String(500))
    license_url: Mapped[str | None] = mapped_column(String(500))
    version_label: Mapped[str | None] = mapped_column(String(100))
    publication_date: Mapped[dt.date | None] = mapped_column(Date)
    retrieval_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    geographic_coverage: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)


class Indicator(Base):
    """What a statistic measures. The definition is shown to visitors."""

    __tablename__ = "indicators"

    indicator_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(
        _enum("indicator_category", *INDICATOR_CATEGORIES), nullable=False
    )
    unit: Mapped[str | None] = mapped_column(String(60))
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    value_kind: Mapped[str] = mapped_column(
        _enum("value_kind", "numeric", "text"), nullable=False, server_default="numeric"
    )
    comparability_note: Mapped[str | None] = mapped_column(Text)


class CountryStatistic(Base):
    """One published number (or category) for one country, indicator, year and dataset.

    A missing statistic is simply absent: the interface shows "Data unavailable".
    Two datasets may disagree; both rows are kept so the difference can be explained.
    """

    __tablename__ = "country_statistics"
    __table_args__ = (
        UniqueConstraint(
            "country_id",
            "indicator_id",
            "dataset_id",
            "reporting_year",
            "sex",
            "age_group",
            "geographic_scope",
            name="uq_country_statistics_observation",
        ),
        CheckConstraint(
            "(value_numeric IS NOT NULL AND value_text IS NULL) OR "
            "(value_numeric IS NULL AND value_text IS NOT NULL)",
            name="exactly_one_value",
        ),
        CheckConstraint("reporting_year BETWEEN 1900 AND 2100", name="year_range"),
        Index("ix_country_statistics_lookup", "country_id", "indicator_id", "reporting_year"),
    )

    statistic_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.country_id", ondelete="RESTRICT"), nullable=False
    )
    indicator_id: Mapped[int] = mapped_column(
        ForeignKey("indicators.indicator_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_id: Mapped[int] = mapped_column(
        ForeignKey("source_datasets.dataset_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    original_indicator_code: Mapped[str | None] = mapped_column(String(120))
    value_numeric: Mapped[Decimal | None] = mapped_column(Numeric(24, 6))
    value_text: Mapped[str | None] = mapped_column(String(255))
    reporting_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    data_type: Mapped[str] = mapped_column(_enum("data_type", *DATA_TYPES), nullable=False)
    sex: Mapped[str] = mapped_column(String(16), nullable=False, server_default="all")
    age_group: Mapped[str] = mapped_column(String(32), nullable=False, server_default="all")
    geographic_scope: Mapped[str] = mapped_column(String(64), nullable=False, server_default="national")
    methodology_notes: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(
        _enum("verification_status", *VERIFICATION_STATUSES),
        nullable=False,
        server_default="unreviewed",
    )
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime, server_default=_now, onupdate=_now, nullable=False
    )


class MediaAsset(Base):
    """A photo that may appear on the site. See docs/MEDIA_POLICY.md.

    The database itself refuses to mark an image 'approved_for_intro' unless a person has
    reviewed it and recorded who is in it. It checks credit, license, alt text, the review,
    and that anyone shown has documented consent. 'unknown' people status can never be approved.
    """

    __tablename__ = "media_assets"
    __table_args__ = (
        CheckConstraint(
            "approved_for_intro = 0 OR (credit IS NOT NULL AND license_name IS NOT NULL "
            "AND alt_text IS NOT NULL AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL "
            "AND people_depicted <> 'unknown' "
            "AND subject_consent IN ('consent_documented', 'not_applicable'))",
            name="intro_requires_review",
        ),
        CheckConstraint(
            "people_depicted NOT IN ('adults', 'minors') OR subject_consent <> 'not_applicable'",
            name="people_need_consent_decision",
        ),
        CheckConstraint(
            "subject_consent <> 'consent_documented' OR consent_evidence IS NOT NULL",
            name="consent_has_evidence",
        ),
    )

    media_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    country_id: Mapped[int | None] = mapped_column(
        ForeignKey("countries.country_id", ondelete="SET NULL"), index=True
    )
    file_path: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    theme: Mapped[str | None] = mapped_column(String(40))
    caption: Mapped[str | None] = mapped_column(Text)
    alt_text: Mapped[str | None] = mapped_column(String(300))
    taken_year: Mapped[int | None] = mapped_column(SmallInteger)
    credit: Mapped[str | None] = mapped_column(String(200))
    license_name: Mapped[str | None] = mapped_column(String(120))
    license_url: Mapped[str | None] = mapped_column(String(500))
    source_url: Mapped[str | None] = mapped_column(String(500))
    # Who appears in the image, as decided by a person who looked at it.
    people_depicted: Mapped[str] = mapped_column(
        _enum("people_depicted", "none", "adults", "minors", "unknown"),
        nullable=False,
        server_default="unknown",
    )
    subject_consent: Mapped[str] = mapped_column(
        _enum("subject_consent", *CONSENT_STATUSES), nullable=False, server_default="consent_pending"
    )
    consent_evidence: Mapped[str | None] = mapped_column(Text)
    approved_for_intro: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    review_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)


class Organization(Base):
    """A charity or humanitarian organization listed in the directory (Phase 4).

    Nothing here is a donation account: the site only links to the organization's own pages.
    The database refuses 'verified' without a named reviewer and review date, and 'suspended'
    without a reason. The service layer (app/charity.py) additionally requires all seven checks.
    """

    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "verification_status <> 'verified' OR (last_reviewed IS NOT NULL AND reviewed_by IS NOT NULL)",
            name="verified_has_review",
        ),
        CheckConstraint(
            "verification_status <> 'suspended' OR status_note IS NOT NULL", name="suspended_has_reason"
        ),
        CheckConstraint("official_website LIKE 'https://%'", name="website_is_https"),
        CheckConstraint("mission_source_url LIKE 'https://%'", name="mission_source_is_https"),
    )

    organization_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    org_type: Mapped[str] = mapped_column(_enum("org_type", *ORG_TYPES), nullable=False)
    official_website: Mapped[str] = mapped_column(String(500), nullable=False)
    mission: Mapped[str] = mapped_column(Text, nullable=False)
    mission_source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    registration_note: Mapped[str | None] = mapped_column(Text)
    registration_url: Mapped[str | None] = mapped_column(String(500))
    transparency_url: Mapped[str | None] = mapped_column(String(500))
    transparency_note: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(
        _enum("org_status", *ORG_STATUSES), nullable=False, server_default="website_identified"
    )
    status_note: Mapped[str | None] = mapped_column(Text)
    last_reviewed: Mapped[dt.date | None] = mapped_column(Date)
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime, server_default=_now, onupdate=_now, nullable=False
    )


class OrganizationProgram(Base):
    """One documented program of an organization. Recommendations come from these, not from assumptions."""

    __tablename__ = "organization_programs"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_program_name"),
        CheckConstraint("source_url LIKE 'https://%'", name="program_source_is_https"),
        CheckConstraint("donation_url IS NULL OR donation_url LIKE 'https://%'", name="donation_is_https"),
        CheckConstraint(
            "donation_type = 'not_disclosed' OR donation_url IS NOT NULL", name="donation_type_needs_link"
        ),
    )

    program_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.organization_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    issue_category: Mapped[str] = mapped_column(_enum("issue_category", *ISSUE_CATEGORIES), nullable=False)
    operating_mode: Mapped[str] = mapped_column(_enum("operating_mode", *OPERATING_MODES), nullable=False)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    source_checked_on: Mapped[dt.date] = mapped_column(Date, nullable=False)
    donation_url: Mapped[str | None] = mapped_column(String(500))
    donation_type: Mapped[str] = mapped_column(
        _enum("donation_type", *DONATION_TYPES), nullable=False, server_default="not_disclosed"
    )
    donation_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime, server_default=_now, onupdate=_now, nullable=False
    )


class ProgramCountry(Base):
    """Countries a program serves (many to many)."""

    __tablename__ = "program_countries"

    program_id: Mapped[int] = mapped_column(
        ForeignKey("organization_programs.program_id", ondelete="CASCADE"), primary_key=True
    )
    country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.country_id", ondelete="RESTRICT"), primary_key=True, index=True
    )


class OrganizationCheck(Base):
    """Append-only record of one verification check. The latest row per check type counts."""

    __tablename__ = "organization_checks"
    __table_args__ = (
        CheckConstraint("outcome <> 'passed' OR evidence_url IS NOT NULL", name="passed_has_evidence"),
        CheckConstraint("outcome = 'passed' OR note IS NOT NULL", name="other_outcomes_have_note"),
        CheckConstraint("evidence_url IS NULL OR evidence_url LIKE 'https://%'", name="evidence_is_https"),
    )

    check_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.organization_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    check_type: Mapped[str] = mapped_column(_enum("check_type", *CHECK_TYPES), nullable=False)
    outcome: Mapped[str] = mapped_column(_enum("check_outcome", *CHECK_OUTCOMES), nullable=False)
    evidence_url: Mapped[str | None] = mapped_column(String(500))
    note: Mapped[str | None] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(120), nullable=False)
    reviewed_on: Mapped[dt.date] = mapped_column(Date, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)


class ListingReport(Base):
    """A public report of a broken link, outdated listing or suspected fraud. Anonymous by design."""

    __tablename__ = "listing_reports"
    __table_args__ = (
        CheckConstraint(
            "status NOT IN ('resolved', 'dismissed') OR (handled_by IS NOT NULL AND handled_at IS NOT NULL)",
            name="closed_has_handler",
        ),
    )

    report_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.organization_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    program_id: Mapped[int | None] = mapped_column(
        ForeignKey("organization_programs.program_id", ondelete="SET NULL")
    )
    report_type: Mapped[str] = mapped_column(_enum("report_type", *REPORT_TYPES), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(_enum("report_status", *REPORT_STATUSES), nullable=False, server_default="new")
    resolution_note: Mapped[str | None] = mapped_column(Text)
    handled_by: Mapped[str | None] = mapped_column(String(120))
    handled_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)


class AuditLog(Base):
    """Every administrative action on directory content is recorded here (manual Part XIII)."""

    __tablename__ = "audit_log"

    audit_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, server_default=_now, nullable=False)


# ---------------------------------------------------------------------------------------- Phase 5: community
USER_ROLES = ("user", "moderator", "admin")
USER_STATUSES = ("active", "suspended", "banned", "deleted")
POST_CATEGORIES = (
    "global_healthcare",
    "country_discussions",
    "education_child_welfare",
    "humanitarian_initiatives",
    "research_resources",
    "questions",
    "ideas_for_change",
)
MODERATION_STATUSES = ("published", "held", "hidden", "removed", "deleted_by_author")
REACTION_TYPES = ("helpful", "insightful", "supportive")
CONTENT_REPORT_REASONS = (
    "hate_or_harassment",
    "threat_or_violence",
    "misinformation",
    "spam_or_fraud",
    "privacy_or_doxxing",
    "off_topic",
    "other",
)
CONTENT_REPORT_STATUSES = ("open", "upheld", "dismissed")
CONTENT_TYPES = ("post", "comment")
MOD_TARGET_TYPES = ("post", "comment", "user")
MOD_ACTION_TYPES = (
    "approve", "hide", "remove", "restore", "warn", "suspend", "unsuspend", "ban", "unban", "role_change",
)
APPEAL_STATUSES = ("open", "upheld", "overturned")
PRIVACY_REQUEST_KINDS = ("delete_data", "access_data", "correct_data", "other")
PRIVACY_REQUEST_STATUSES = ("new", "in_progress", "done", "declined")
TOKEN_PURPOSES = ("verify_email", "reset_password")


class User(Base):
    """An optional community account. Holds as little as possible: no real name, address or ID.

    After deletion the row stays as an empty tombstone (no email, no password, a neutral display name) so that
    moderation records and any content the person chose to leave keep pointing at "Deleted user".
    """

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(status = 'deleted' AND email IS NULL AND password_hash IS NULL) "
            "OR (status <> 'deleted' AND email IS NOT NULL AND password_hash IS NOT NULL)",
            name="deleted_means_no_personal_data",
        ),
        CheckConstraint("status <> 'deleted' OR deleted_at IS NOT NULL", name="deleted_has_date"),
    )

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)  # never shown to anyone but its owner
    email_verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(30), nullable=False)
    display_name_key: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)  # folded, for uniqueness
    role: Mapped[str] = mapped_column(_enum("user_role", *USER_ROLES), nullable=False, server_default="user")
    status: Mapped[str] = mapped_column(_enum("user_status", *USER_STATUSES), nullable=False, server_default="active")
    restricted_until: Mapped[dt.datetime | None] = mapped_column(DateTime)  # end of a temporary suspension
    failed_logins: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    locked_until: Mapped[dt.datetime | None] = mapped_column(DateTime)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime)


class UserSession(Base):
    """A signed-in browser. Only a SHA-256 of the cookie value is stored, so a database leak cannot be replayed."""

    __tablename__ = "sessions"

    session_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    last_seen_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False)


class EmailToken(Base):
    """One-time link for verifying an address or resetting a password (SHA-256 stored; single use; short life)."""

    __tablename__ = "email_tokens"

    token_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(_enum("token_purpose", *TOKEN_PURPOSES), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime)


class Post(Base):
    __tablename__ = "posts"

    post_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(_enum("post_category", *POST_CATEGORIES), nullable=False, index=True)
    country_id: Mapped[int | None] = mapped_column(ForeignKey("countries.country_id", ondelete="SET NULL"), index=True)
    moderation_status: Mapped[str] = mapped_column(
        _enum("moderation_status", *MODERATION_STATUSES), nullable=False, server_default="published", index=True
    )
    screen_flags: Mapped[str | None] = mapped_column(String(200))  # which automatic rules fired (moderators only)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False, index=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    edited_at: Mapped[dt.datetime | None] = mapped_column(DateTime)


class Comment(Base):
    __tablename__ = "comments"

    comment_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.post_id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), index=True)
    parent_comment_id: Mapped[int | None] = mapped_column(ForeignKey("comments.comment_id", ondelete="CASCADE"), index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    moderation_status: Mapped[str] = mapped_column(
        _enum("moderation_status", *MODERATION_STATUSES), nullable=False, server_default="published", index=True
    )
    screen_flags: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    edited_at: Mapped[dt.datetime | None] = mapped_column(DateTime)


class PostReaction(Base):
    """One reaction per person per post (it can be changed or taken back)."""

    __tablename__ = "post_reactions"
    __table_args__ = (UniqueConstraint("user_id", "post_id", name="uq_post_reactions_user_post"),)

    reaction_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.post_id", ondelete="CASCADE"), nullable=False, index=True)
    reaction_type: Mapped[str] = mapped_column(_enum("reaction_type", *REACTION_TYPES), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class CommentReaction(Base):
    """One reaction per person per comment. A separate table (rather than one table with 'post or comment') because
    MySQL forbids the CHECK that would be needed to keep exactly one target on columns with cascading foreign keys."""

    __tablename__ = "comment_reactions"
    __table_args__ = (UniqueConstraint("user_id", "comment_id", name="uq_comment_reactions_user_comment"),)

    reaction_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    comment_id: Mapped[int] = mapped_column(ForeignKey("comments.comment_id", ondelete="CASCADE"), nullable=False, index=True)
    reaction_type: Mapped[str] = mapped_column(_enum("reaction_type", *REACTION_TYPES), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class ContentReport(Base):
    """A signed-in person's report of a post or comment (the manual's `reports` table)."""

    __tablename__ = "content_reports"
    __table_args__ = (
        UniqueConstraint("reporter_user_id", "content_type", "content_id", name="uq_content_reports_once_per_person"),
        CheckConstraint(
            "status = 'open' OR (handled_by IS NOT NULL AND handled_at IS NOT NULL)", name="closed_has_handler"
        ),
    )

    report_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reporter_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    content_type: Mapped[str] = mapped_column(_enum("content_type", *CONTENT_TYPES), nullable=False)
    content_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    report_reason: Mapped[str] = mapped_column(_enum("content_report_reason", *CONTENT_REPORT_REASONS), nullable=False)
    details: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(
        _enum("content_report_status", *CONTENT_REPORT_STATUSES), nullable=False, server_default="open", index=True
    )
    # RESTRICT, not SET NULL: MySQL and MariaDB refuse a CHECK on a column that has a referential action. Accounts are
    # never hard-deleted (they become empty tombstones), so a decision always keeps pointing at a real row.
    handled_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="RESTRICT"))
    handled_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    resolution_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class ModerationAction(Base):
    """The moderation audit trail: who did what to which post, comment or account, and why."""

    __tablename__ = "moderation_actions"

    action_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    moderator_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), index=True)
    target_type: Mapped[str] = mapped_column(_enum("mod_target_type", *MOD_TARGET_TYPES), nullable=False)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False)
    affected_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), index=True)
    action_type: Mapped[str] = mapped_column(_enum("mod_action_type", *MOD_ACTION_TYPES), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("content_reports.report_id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False, index=True)


class Appeal(Base):
    """A person's request to have a moderation decision about them looked at again."""

    __tablename__ = "appeals"
    __table_args__ = (
        UniqueConstraint("user_id", "action_id", name="uq_appeals_one_per_action"),
        CheckConstraint(
            "status = 'open' OR (decided_by IS NOT NULL AND decided_at IS NOT NULL)", name="decided_has_decider"
        ),
    )

    appeal_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    action_id: Mapped[int] = mapped_column(ForeignKey("moderation_actions.action_id", ondelete="CASCADE"), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(_enum("appeal_status", *APPEAL_STATUSES), nullable=False, server_default="open")
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="RESTRICT"))  # see ContentReport.handled_by
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    decision_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class PrivacyRequest(Base):
    """A request to delete, see or correct personal data, for people who cannot sign in. Deleted once handled."""

    __tablename__ = "privacy_requests"

    request_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(_enum("privacy_request_kind", *PRIVACY_REQUEST_KINDS), nullable=False)
    contact: Mapped[str] = mapped_column(String(254), nullable=False)  # where to answer; erased when handled
    details: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(
        _enum("privacy_request_status", *PRIVACY_REQUEST_STATUSES), nullable=False, server_default="new"
    )
    handled_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    handled_at: Mapped[dt.datetime | None] = mapped_column(DateTime)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
