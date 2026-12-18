import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict


class CountryListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    iso2: str
    iso3: str
    name: str


class CountryList(BaseModel):
    total: int
    items: list[CountryListItem]


class CountryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    iso2: str
    iso3: str
    iso_numeric: str | None
    name: str
    official_name: str | None
    region: str | None
    profile_status: Literal["not_started", "in_review", "published"]
    updated_at: dt.datetime


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    publisher: str
    homepage_url: str
    source_type: str


class IntroPhoto(BaseModel):
    slug: str
    url: str
    caption: str
    alt_text: str
    credit: str
    license_name: str
    license_url: str | None
    source_url: str | None
    taken_year: int | None
    theme: str | None
    country_iso2: str | None
    country_name: str | None


# ------------------------------------------------------------------ country profiles (Phase 3)
DataType = Literal["observed", "estimated", "projected", "modeled"]
VerificationStatus = Literal["unreviewed", "verified", "disputed", "outdated"]


class ProvenanceOut(BaseModel):
    """Everything a visitor needs to check a number: who published it, where, when, and under what terms."""

    source_name: str
    publisher: str
    source_url: str
    dataset_title: str
    dataset_url: str
    methodology_url: str | None
    license_url: str | None
    version_label: str | None
    publication_date: dt.date | None
    retrieval_date: dt.date
    original_indicator_code: str | None
    original_providers: str | None
    methodology_notes: str | None
    limitations: str | None


class PointOut(BaseModel):
    year: int
    value: float | None
    text: str | None
    data_type: DataType


class LatestOut(PointOut):
    verification_status: VerificationStatus
    age_years: int
    outdated: bool
    provenance: ProvenanceOut


class ChangeOut(BaseModel):
    from_year: int
    to_year: int
    from_value: float
    to_value: float
    difference: float
    percent: float | None
    trend: Literal["improved", "worsened", "increased", "decreased", "unchanged"]


class ConflictValueOut(BaseModel):
    source_name: str
    value: float | None
    text: str | None
    retrieval_date: dt.date


class ConflictOut(BaseModel):
    year: int
    values: list[ConflictValueOut]


class IndicatorOut(BaseModel):
    code: str
    name: str
    section: str
    category: str
    unit: str | None
    decimals: int
    direction: Literal["up_is_better", "down_is_better", "neutral"]
    value_kind: Literal["numeric", "text"]
    definition: str
    comparability_note: str | None
    available: bool
    latest: LatestOut | None
    series: list[PointOut]
    change: ChangeOut | None
    in_progress: bool
    conflicts: list[ConflictOut]


class SectionOut(BaseModel):
    key: str
    letter: str
    categories: list[str]
    categories_without_data: list[str]
    indicators: list[IndicatorOut]


class FactOut(BaseModel):
    value: str
    as_of: dt.date
    provenance: ProvenanceOut


class ProfileOut(BaseModel):
    country: CountryOut
    flag: str
    income_group: FactOut | None
    region: FactOut | None
    sections: list[SectionOut]
    indicators_with_data: int
    indicators_total: int
    outdated_after_years: int
    server_year: int


class IndicatorSummaryOut(BaseModel):
    code: str
    name: str
    unit: str | None
    decimals: int
    section: str
    category: str
    direction: Literal["up_is_better", "down_is_better", "neutral"]
    definition: str
    countries_with_data: int


class CompareCountryOut(BaseModel):
    iso2: str
    iso3: str
    name: str
    available: bool
    latest: LatestOut | None
    series: list[PointOut]


class CaveatOut(BaseModel):
    kind: Literal["missing_data", "different_years", "outdated", "different_data_types", "different_sources",
                  "sources_disagree"]
    severity: Literal["note", "warning"]
    countries: list[str]
    years: list[int] | None = None
    span: int | None = None


class ComparisonOut(BaseModel):
    indicator: IndicatorSummaryOut
    comparability_note: str | None
    countries: list[CompareCountryOut]
    caveats: list[CaveatOut]
    common_year: int | None
    common_values: dict[str, float | None]
    outdated_after_years: int
