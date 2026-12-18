"""Turns stored statistics into profile and comparison responses.

Read-only. Nothing is estimated, interpolated or filled in here: a year with no stored value is not in
the series, an indicator with no stored value is reported as unavailable, and a source that is not
approved in the registry is invisible.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import indicator_catalog as cat
from .models import Country, CountryStatistic, Indicator, Source, SourceDataset
from .schemas import (
    CaveatOut,
    ChangeOut,
    CompareCountryOut,
    ComparisonOut,
    ConflictOut,
    ConflictValueOut,
    FactOut,
    IndicatorOut,
    IndicatorSummaryOut,
    LatestOut,
    PointOut,
    ProfileOut,
    ProvenanceOut,
    SectionOut,
)

OUTDATED_AFTER_YEARS = 5  # a latest value this many years old (or older) is flagged
MIN_CHANGE_SPAN = 5  # a "change over time" needs at least this many years between first and last value
COMPARABLE_YEAR_GAP = 2  # latest values up to this many years apart are noted; further apart is a warning


@dataclass(frozen=True)
class Row:
    stat: CountryStatistic
    dataset: SourceDataset
    source: Source

    @property
    def order(self) -> tuple:
        return (self.dataset.retrieval_date, self.dataset.dataset_id, self.stat.statistic_id)


def flag_emoji(iso2: str) -> str:
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in iso2.upper()) if len(iso2) == 2 and iso2.isalpha() else ""


def _stat_filter():
    return (CountryStatistic.sex == "all", CountryStatistic.age_group == "all",
            CountryStatistic.geographic_scope == "national", Source.approval_status == "approved")


def _rows(db: Session, country_ids: list[int], indicator_id: int | None = None) -> list[tuple[int, int, Row]]:
    stmt = (select(CountryStatistic, SourceDataset, Source)
            .join(SourceDataset, SourceDataset.dataset_id == CountryStatistic.dataset_id)
            .join(Source, Source.source_id == SourceDataset.source_id)
            .where(CountryStatistic.country_id.in_(country_ids), *_stat_filter()))
    if indicator_id is not None:
        stmt = stmt.where(CountryStatistic.indicator_id == indicator_id)
    return [(stat.country_id, stat.indicator_id, Row(stat, dataset, source)) for stat, dataset, source in db.execute(stmt)]


def _provenance(row: Row) -> ProvenanceOut:
    s, d, src = row.stat, row.dataset, row.source
    return ProvenanceOut(
        source_name=src.name, publisher=src.publisher, source_url=src.homepage_url, dataset_title=d.title,
        dataset_url=d.dataset_url, methodology_url=d.methodology_url, license_url=d.license_url,
        version_label=d.version_label, publication_date=d.publication_date, retrieval_date=d.retrieval_date,
        original_indicator_code=s.original_indicator_code, original_providers=d.notes,
        methodology_notes=s.methodology_notes, limitations=s.limitations)


def _num(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _point(row: Row) -> PointOut:
    s = row.stat
    return PointOut(year=s.reporting_year, value=_num(s.value_numeric), text=s.value_text, data_type=s.data_type)


def best_per_year(rows: list[Row]) -> dict[int, Row]:
    """If one year was loaded more than once, the most recent retrieval is the one shown."""
    best: dict[int, Row] = {}
    for row in rows:
        year = row.stat.reporting_year
        if year not in best or row.order > best[year].order:
            best[year] = row
    return best


def find_conflicts(rows: list[Row]) -> list[ConflictOut]:
    """Years in which two different approved SOURCES report different values (re-retrievals are not conflicts)."""
    by_year: dict[int, dict[int, Row]] = defaultdict(dict)
    for row in rows:
        per_source = by_year[row.stat.reporting_year]
        key = row.source.source_id
        if key not in per_source or row.order > per_source[key].order:
            per_source[key] = row
    found = []
    for year, per_source in sorted(by_year.items()):
        values = {(_num(r.stat.value_numeric), r.stat.value_text) for r in per_source.values()}
        if len(per_source) > 1 and len(values) > 1:
            found.append(ConflictOut(year=year, values=[
                ConflictValueOut(source_name=r.source.name, value=_num(r.stat.value_numeric),
                                 text=r.stat.value_text, retrieval_date=r.dataset.retrieval_date)
                for r in sorted(per_source.values(), key=lambda r: r.source.name)]))
    return found


def compute_change(points: list[PointOut], direction: str) -> ChangeOut | None:
    """First to last stored value, only when they are far enough apart to mean something."""
    numeric = sorted((p for p in points if p.value is not None), key=lambda p: p.year)
    if len(numeric) < 2 or numeric[-1].year - numeric[0].year < MIN_CHANGE_SPAN:
        return None
    first, last = numeric[0], numeric[-1]
    a, b = Decimal(str(first.value)), Decimal(str(last.value))
    diff = b - a
    if diff == 0:
        trend = "unchanged"
    elif direction == cat.NEUTRAL:
        trend = "increased" if diff > 0 else "decreased"
    else:
        better = diff > 0 if direction == cat.UP else diff < 0
        trend = "improved" if better else "worsened"
    return ChangeOut(from_year=first.year, to_year=last.year, from_value=first.value, to_value=last.value,
                     difference=float(diff), percent=None if a == 0 else float(diff / abs(a) * 100), trend=trend)


def assemble_indicator(indicator: Indicator, rows: list[Row], today: dt.date) -> IndicatorOut:
    entry = cat.entry_for_db_code(indicator.code)
    direction = entry.direction if entry else cat.NEUTRAL
    decimals = entry.decimals if entry else (0 if indicator.value_kind == "text" else 1)
    best = best_per_year(rows)
    series = [_point(best[y]) for y in sorted(best)]
    latest = None
    if series:
        row = best[series[-1].year]
        age = max(0, today.year - series[-1].year)
        latest = LatestOut(**series[-1].model_dump(), verification_status=row.stat.verification_status,
                           age_years=age, provenance=_provenance(row),
                           outdated=age >= OUTDATED_AFTER_YEARS or row.stat.verification_status == "outdated")
    return IndicatorOut(
        code=indicator.code, name=indicator.name, section=cat.section_key_for_category(indicator.category),
        category=indicator.category, unit=indicator.unit, decimals=decimals, direction=direction,
        value_kind=indicator.value_kind, definition=indicator.definition,
        comparability_note=indicator.comparability_note, available=latest is not None, latest=latest,
        series=series, change=compute_change(series, direction) if indicator.value_kind == "numeric" else None,
        in_progress=bool(entry and entry.trend), conflicts=find_conflicts(rows))


def _catalog_position(indicator: Indicator) -> tuple:
    entry = cat.entry_for_db_code(indicator.code)
    return (0, cat.CATALOG.index(entry)) if entry else (1, 0)


def _fact(rows: list[Row]) -> FactOut | None:
    best = best_per_year(rows)
    if not best:
        return None
    row = best[max(best)]
    return FactOut(value=row.stat.value_text or "", as_of=row.dataset.retrieval_date, provenance=_provenance(row))


def build_profile(db: Session, country: Country, today: dt.date) -> ProfileOut:
    by_indicator: dict[int, list[Row]] = defaultdict(list)
    for _country_id, indicator_id, row in _rows(db, [country.country_id]):
        by_indicator[indicator_id].append(row)

    indicators = sorted(db.scalars(select(Indicator)), key=lambda i: (_catalog_position(i), i.name))
    facts = {i.code: _fact(by_indicator.get(i.indicator_id, [])) for i in indicators if i.code in cat.FACT_CODES}
    listed = [i for i in indicators if i.code not in cat.FACT_CODES]
    assembled = {i.indicator_id: assemble_indicator(i, by_indicator.get(i.indicator_id, []), today) for i in listed}

    present_categories = {i.category for i in listed}
    sections = []
    for key, letter, categories in cat.SECTIONS:
        sections.append(SectionOut(
            key=key, letter=letter, categories=list(categories),
            categories_without_data=[c for c in categories if c not in present_categories],
            indicators=[assembled[i.indicator_id] for i in listed if cat.section_key_for_category(i.category) == key]))
    return ProfileOut(
        country=country, flag=flag_emoji(country.iso2), income_group=facts.get(cat.INCOME_CODE),
        region=facts.get(cat.REGION_CODE), sections=sections,
        indicators_with_data=sum(1 for v in assembled.values() if v.available), indicators_total=len(assembled),
        outdated_after_years=OUTDATED_AFTER_YEARS, server_year=today.year)


def _summary(indicator: Indicator, countries_with_data: int) -> IndicatorSummaryOut:
    entry = cat.entry_for_db_code(indicator.code)
    return IndicatorSummaryOut(
        code=indicator.code, name=indicator.name, unit=indicator.unit, decimals=entry.decimals if entry else 1,
        section=cat.section_key_for_category(indicator.category), category=indicator.category,
        direction=entry.direction if entry else cat.NEUTRAL, definition=indicator.definition,
        countries_with_data=countries_with_data)


def list_indicators(db: Session) -> list[IndicatorSummaryOut]:
    """Numeric indicators that have at least one value from an approved source."""
    stmt = (select(Indicator, func.count(func.distinct(CountryStatistic.country_id)))
            .join(CountryStatistic, CountryStatistic.indicator_id == Indicator.indicator_id)
            .join(SourceDataset, SourceDataset.dataset_id == CountryStatistic.dataset_id)
            .join(Source, Source.source_id == SourceDataset.source_id)
            .where(Indicator.value_kind == "numeric", *_stat_filter())
            .group_by(Indicator.indicator_id))
    found = sorted(db.execute(stmt).all(), key=lambda pair: (_catalog_position(pair[0]), pair[0].name))
    return [_summary(indicator, count) for indicator, count in found]


def build_comparison(db: Session, countries: list[Country], indicator: Indicator, today: dt.date) -> ComparisonOut:
    by_country: dict[int, list[Row]] = defaultdict(list)
    for country_id, _indicator_id, row in _rows(db, [c.country_id for c in countries], indicator.indicator_id):
        by_country[country_id].append(row)
    items = [(c, assemble_indicator(indicator, by_country.get(c.country_id, []), today)) for c in countries]
    out = [CompareCountryOut(iso2=c.iso2, iso3=c.iso3, name=c.name, available=i.available, latest=i.latest,
                             series=i.series) for c, i in items]

    caveats: list[CaveatOut] = []
    missing = [c.iso2 for c, i in items if not i.available]
    if missing:
        caveats.append(CaveatOut(kind="missing_data", severity="warning", countries=missing))
    have = [(c, i) for c, i in items if i.available]
    common_year, common_values = None, {}
    if len(have) >= 2:
        iso = [c.iso2 for c, _ in have]
        years = sorted({i.latest.year for _, i in have})
        if len(years) > 1:
            span = years[-1] - years[0]
            caveats.append(CaveatOut(kind="different_years", severity="note" if span <= COMPARABLE_YEAR_GAP else "warning",
                                     countries=iso, years=years, span=span))
        old = [c.iso2 for c, i in have if i.latest.outdated]
        if old:
            caveats.append(CaveatOut(kind="outdated", severity="warning", countries=old))
        if len({i.latest.data_type for _, i in have}) > 1:
            caveats.append(CaveatOut(kind="different_data_types", severity="note", countries=iso))
        if len({i.latest.provenance.source_name for _, i in have}) > 1:
            caveats.append(CaveatOut(kind="different_sources", severity="warning", countries=iso))
        disputed = [c.iso2 for c, i in have if any(x.year == i.latest.year for x in i.conflicts)]
        if disputed:
            caveats.append(CaveatOut(kind="sources_disagree", severity="warning", countries=disputed))
        shared = set.intersection(*({p.year for p in i.series} for _, i in have))
        if shared:
            common_year = max(shared)
            common_values = {c.iso2: next(p.value for p in i.series if p.year == common_year) for c, i in have}
    return ComparisonOut(indicator=_summary(indicator, len(have)), comparability_note=indicator.comparability_note,
                         countries=out, caveats=caveats, common_year=common_year, common_values=common_values,
                         outdated_after_years=OUTDATED_AFTER_YEARS)
