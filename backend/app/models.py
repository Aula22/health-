"""Phase 1 database tables.

Community, charity and admin tables are designed in docs/ARCHITECTURE.md and are
created in the phases that use them (4 and 5), so nothing untested ships early.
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

from .database import Base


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
