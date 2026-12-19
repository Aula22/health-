"""Load country statistics from the World Bank Indicators API (v2) into the database.

Rules this module enforces (project manual, Parts V and VI):

* Nothing is typed in by hand. Every number, name and definition is read from the API response.
* Missing stays missing. The API pads every year with null; those rows are skipped, never filled.
* Only a source with approval_status 'approved' may back statistics (the registry says so).
* Every statistic keeps its original series code, reporting year, retrieval date and a link.
* A series for which the World Bank publishes no definition is not loaded at all.
* Nothing loaded here is called 'observed' or 'verified': a World Bank compilation is an estimate
  unless its own label says 'modeled', and a person has not reviewed it yet.

The HTTP layer is injectable, so the whole thing is tested against a local simulated server and
against fixtures in the documented response shape (backend/tests/test_worldbank.py). The shapes used
here follow the World Bank's published documentation; they must be re-checked against the live API
when network access to api.worldbank.org is allowed (see docs/DATA_SOURCES.md).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .indicator_catalog import CATALOG, INCOME_CODE, REGION_CODE, CatalogEntry, db_code
from .models import Country, CountryStatistic, Indicator, Source, SourceDataset

DEFAULT_BASE_URL = "https://api.worldbank.org/v2"
# The first profiles: chosen to match the photographs already approved and to include more than one
# income group and region; any ISO code can be loaded with --countries.
DEFAULT_COUNTRIES = ("IN", "KE", "CD", "BD", "NG")
SOURCE_NAME = "World Bank Open Data"
TERMS_URL = "https://data.worldbank.org/summary-terms-of-use"
CLASSIFICATION_URL = "https://datahelpdesk.worldbank.org/knowledgebase/articles/906519"
INDICATOR_PAGE = "https://data.worldbank.org/indicator/{code}"
GLOSSARY_PAGE = "https://databank.worldbank.org/metadataglossary/world-development-indicators/series/{code}"
WDI_SOURCE_ID = "2"
# The World Bank's newer Data360 service publishes the same World Development Indicators database (WB_WDI) from a separate server,
# in an earlier release than the v2 API at the time of writing; each statistic says which of the two it was read from and the release date.
DATA360_BASE_URL = "https://data360api.worldbank.org/data360"
DATA360_DATABASE = "WB_WDI"
DATA360_PAGE_SIZE = 1000

_SIX_PLACES = Decimal("0.000001")
_MAX_ABS = Decimal(10) ** 17  # Numeric(24, 6) holds 18 digits before the decimal point
_CODE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")


class WorldBankError(Exception):
    """The API answered, but not with usable data (unknown code, error message, odd shape)."""


class FetchError(Exception):
    """The API could not be reached or refused us (blocked, offline, server trouble)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class LoaderError(Exception):
    """Something is wrong before any request is made (missing seed data, bad arguments)."""


# --------------------------------------------------------------------------------------- HTTP

Fetch = Callable[..., tuple[int, bytes]]   # (url, headers, timeout) for a GET; a fourth argument, the JSON body, for a POST


def urllib_fetch(url: str, headers: dict, timeout: float, body: bytes | None = None) -> tuple[int, bytes]:
    """One GET (or, when `body` is given, one POST of JSON). Only http and https addresses are ever opened (checked by Client)."""
    request = urllib.request.Request(url, headers=headers, data=body, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (http/https only, checked)
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise FetchError(f"could not reach {urllib.parse.urlsplit(url).netloc}: {error}") from error


class Client:
    """Small, polite client: identifies itself, pauses between calls, retries 429 and 5xx."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, contact: str | None = None, *, fetch: Fetch = urllib_fetch,
                 sleep: Callable[[float], None] | None = None, pause: float = 0.25, retries: int = 4,
                 timeout: float = 60, default_params: dict | None = None):
        if urllib.parse.urlsplit(base_url).scheme not in ("http", "https"):
            raise LoaderError("The World Bank base URL must start with http:// or https://")
        self.base_url = base_url.rstrip("/")
        agent = "GlobalAwarenessLoader/0.3 (educational project"
        self.headers = {"User-Agent": agent + (f"; contact: {contact})" if contact else ")"),
                        "Accept": "application/json"}
        self._fetch, self._sleep = fetch, sleep or time.sleep
        self.pause, self.retries, self.timeout = max(0.0, pause), retries, timeout
        self.requests_made = 0
        self.default_params = {"format": "json"} if default_params is None else dict(default_params)

    def url(self, path: str, **params) -> str:
        query = urllib.parse.urlencode({**self.default_params, **params}, safe=":;,")
        return f"{self.base_url}/{path.strip('/')}" + (f"?{query}" if query else "")

    def post(self, path: str, body: dict, **params):
        """Like get, but sends `body` as JSON (the Data360 metadata search is a POST)."""
        return self.get(path, _body=json.dumps(body).encode("utf-8"), **params)

    def get(self, path: str, _body: bytes | None = None, **params):
        """Parsed JSON for one call. Raises WorldBankError (API said no) or FetchError (could not ask)."""
        url = self.url(path, **params)
        headers = {**self.headers, "Content-Type": "application/json"} if _body is not None else self.headers
        last = "no attempt made"
        for attempt in range(self.retries + 1):
            if attempt:
                self._sleep(min(2.0 ** attempt, 30.0))
            elif self.requests_made:
                self._sleep(self.pause)
            self.requests_made += 1
            try:
                status, body = (self._fetch(url, headers, self.timeout) if _body is None
                                else self._fetch(url, headers, self.timeout, _body))
            except FetchError as error:
                last = str(error)
                continue
            if status == 200:
                try:
                    return json.loads(body)
                except ValueError as error:
                    raise WorldBankError(f"the response was not JSON ({error})") from error
            if status in (400, 404):
                raise WorldBankError(_error_text(body) or f"HTTP {status}")
            if status == 429 or status >= 500:
                last = f"HTTP {status}"
                continue
            raise FetchError(f"HTTP {status} from {urllib.parse.urlsplit(url).netloc}", status)
        raise FetchError(f"gave up after {self.retries + 1} attempts ({last})")

    def get_all(self, path: str, per_page: int = 1000, max_pages: int = 200, **params) -> tuple[list, list]:
        """Follow the API's pages. Returns the raw payloads and the combined rows."""
        payloads, rows, page = [], [], 1
        while True:
            payload = self.get(path, per_page=per_page, page=page, **params)
            header, page_rows = split_payload(payload)
            payloads.append(payload)
            rows.extend(page_rows)
            if page >= header.pages or page >= max_pages:
                return payloads, rows
            page += 1


def _error_text(body: bytes) -> str:
    try:
        return _message_text(json.loads(body)) or ""
    except ValueError:
        return ""


# ------------------------------------------------------------------------------------- parsing


@dataclass(frozen=True)
class Header:
    page: int
    pages: int
    per_page: int
    total: int
    last_updated: dt.date | None
    source_id: str | None


def _int(value, default: int = 0) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _message_text(payload) -> str | None:
    """The API reports errors as [{"message": [{"id": .., "key": .., "value": ..}]}]."""
    if isinstance(payload, list) and payload and isinstance(payload[0], dict) and "message" in payload[0]:
        parts = []
        for item in payload[0]["message"] or []:
            if isinstance(item, dict):
                parts.append(" - ".join(str(item[k]) for k in ("key", "value") if item.get(k)))
        return "; ".join(p for p in parts if p) or "the API returned an error message"
    return None


def split_payload(payload) -> tuple[Header, list]:
    """Validate the [header, rows] envelope. Raises WorldBankError on an error message or odd shape."""
    error = _message_text(payload)
    if error:
        raise WorldBankError(error)
    if not (isinstance(payload, list) and len(payload) == 2 and isinstance(payload[0], dict)):
        raise WorldBankError("unexpected response shape (expected a header object followed by a list of rows)")
    head, rows = payload
    if rows is None:  # the API sends null when a query matches nothing
        rows = []
    if not isinstance(rows, list):
        raise WorldBankError("unexpected response shape (rows are not a list)")
    try:
        updated = dt.date.fromisoformat(str(head.get("lastupdated")))
    except ValueError:
        updated = None
    header = Header(_int(head.get("page"), 1), _int(head.get("pages"), 1), _int(head.get("per_page")),
                    _int(head.get("total")), updated, str(head["sourceid"]) if head.get("sourceid") else None)
    return header, rows


@dataclass
class Tally:
    null_values: int = 0
    malformed: int = 0


@dataclass(frozen=True)
class Observation:
    iso3: str | None
    iso2: str | None
    year: int
    value: Decimal


def parse_observations(rows: Sequence, tally: Tally | None = None) -> list[Observation]:
    """Keep only rows with a real annual number. Nulls and oddities are counted, never filled in."""
    tally = tally if tally is not None else Tally()
    kept = []
    for row in rows:
        if not isinstance(row, dict):
            tally.malformed += 1
            continue
        value = row.get("value")
        if value is None:
            tally.null_values += 1
            continue
        year_text = str(row.get("date", ""))
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not re.fullmatch(r"\d{4}", year_text):
            tally.malformed += 1
            continue
        if isinstance(value, float) and not math.isfinite(value):
            tally.malformed += 1
            continue
        try:
            number = Decimal(str(value)).quantize(_SIX_PLACES, rounding=ROUND_HALF_EVEN)
        except InvalidOperation:
            tally.malformed += 1
            continue
        year = int(year_text)
        if abs(number) >= _MAX_ABS or not 1900 <= year <= 2100:
            tally.malformed += 1
            continue
        country = row.get("country") if isinstance(row.get("country"), dict) else {}
        iso3 = str(row.get("countryiso3code") or "").upper()
        iso2 = str(country.get("id") or "").upper()
        kept.append(Observation(iso3 if len(iso3) == 3 else None, iso2 if len(iso2) == 2 else None, year, number))
    return kept


# ------------------------------------------------------------------------------ Data360 (second route to the same database)


def data360_id(code: str) -> str:
    """'SP.POP.TOTL' -> 'WB_WDI_SP_POP_TOTL', the way Data360 names a World Development Indicators series."""
    return f"{DATA360_DATABASE}_{code.replace('.', '_')}"


@dataclass(frozen=True)
class Data360Meta:
    indicator_id: str
    name: str
    version_date: dt.date | None  # the release of the database that the figures belong to, as Data360 states it
    license_name: str | None
    definition: str = ""
    organization: str | None = None

    def as_indicator_meta(self, code: str) -> "IndicatorMeta":
        """The series description, for when the v2 API will not give it. The same rules as for the v2 description apply."""
        if not self.name:
            raise WorldBankError("Data360 gives the series no name")
        if not self.definition:
            raise WorldBankError("the World Bank publishes no definition for this indicator, so it is not loaded")
        return IndicatorMeta(code, self.name, WDI_SOURCE_ID, "World Development Indicators", self.definition, self.organization)


def parse_data360_meta(payload, expected_code: str) -> Data360Meta:
    """The metadata search answers {"value": [{"series_description": {...}}]}; the series we asked for must be in it."""
    wanted = data360_id(expected_code)
    rows = payload.get("value") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise WorldBankError("unexpected Data360 metadata response (no list of results)")
    for row in rows:
        description = row.get("series_description") if isinstance(row, dict) else None
        if isinstance(description, dict) and str(description.get("idno", "")).upper() == wanted.upper():
            version = description.get("version_statement") if isinstance(description.get("version_statement"), dict) else {}
            try:
                released = dt.date.fromisoformat(str(version.get("version_date"))[:10]) if version.get("version_date") else None
            except ValueError:
                released = None
            licenses = description.get("license") if isinstance(description.get("license"), list) else []
            name = _clean(licenses[0].get("name")) if licenses and isinstance(licenses[0], dict) else None
            authors = description.get("authoring_entity") if isinstance(description.get("authoring_entity"), list) else []
            organization = "; ".join(dict.fromkeys(_clean(a.get("affiliation") or a.get("name")) for a in authors if isinstance(a, dict)
                                                   and _clean(a.get("affiliation") or a.get("name"))))
            return Data360Meta(wanted, _clean(description.get("name")), released, name or None,
                               _clean(description.get("definition_long") or description.get("definition_short")), organization or None)
    raise WorldBankError(f"Data360 does not describe series {wanted}")


def parse_data360_rows(pages: Sequence, tally: Tally | None = None, first: int = 1900, last: int = 2100) -> list[Observation]:
    """Keep only national totals with a real annual number. A row for a breakdown (by sex, age or urban/rural), a scaled value or
    anything odd is counted as malformed, never converted. Places that are not countries are dropped later, by the caller."""
    tally = tally if tally is not None else Tally()
    kept = []
    for page in pages:
        rows = page.get("value") if isinstance(page, dict) else None
        if not isinstance(rows, list):
            raise WorldBankError("unexpected Data360 response (no list of rows)")
        for row in rows:
            if not isinstance(row, dict):
                tally.malformed += 1
                continue
            raw = row.get("OBS_VALUE")
            if raw is None or str(raw).strip() == "":
                tally.null_values += 1
                continue
            year_text = str(row.get("TIME_PERIOD", ""))
            total = (row.get("SEX") in (None, "_T") and row.get("AGE") in (None, "_T") and row.get("URBANISATION") in (None, "_T")
                     and row.get("UNIT_MULT") in (None, 0, "0") and row.get("FREQ") in (None, "A"))
            if not total or not re.fullmatch(r"\d{4}", year_text) or isinstance(raw, bool):
                tally.malformed += 1
                continue
            try:
                number = Decimal(str(raw).strip())
                if not number.is_finite():
                    raise InvalidOperation
                number = number.quantize(_SIX_PLACES, rounding=ROUND_HALF_EVEN)
            except InvalidOperation:
                tally.malformed += 1
                continue
            year = int(year_text)
            if abs(number) >= _MAX_ABS or not first <= year <= last:
                tally.malformed += 1
                continue
            iso3 = str(row.get("REF_AREA") or "").upper()
            kept.append(Observation(iso3 if len(iso3) == 3 else None, None, year, number))
    return kept


class Data360:
    """The two Data360 calls the loader needs, on top of a Client pointed at DATA360_BASE_URL (with default_params={})."""

    def __init__(self, client: "Client"):
        self.client = client

    @property
    def requests_made(self) -> int:
        return self.client.requests_made

    def fetch(self, code: str, from_year: int, to_year: int, max_pages: int = 200) -> tuple[dict, list]:
        """(the metadata answer, every page of the data answer) for one series, all places, from_year to to_year."""
        indicator = data360_id(code)
        wanted = indicator.replace("'", "")
        meta = self.client.post("metadata", {"query": f"&$filter=series_description/idno eq '{wanted}'&$select=series_description"})
        pages, skip = [], 0
        while len(pages) < max_pages:
            page = self.client.get("data", DATABASE_ID=DATA360_DATABASE, INDICATOR=indicator, timePeriodFrom=from_year,
                                   timePeriodTo=to_year, skip=skip)
            if not isinstance(page, dict) or not isinstance(page.get("value"), list):
                raise WorldBankError("unexpected Data360 response (no list of rows)")
            pages.append(page)
            skip += len(page["value"])
            if not page["value"] or skip >= _int(page.get("count")):
                break
        return meta, pages


@dataclass(frozen=True)
class IndicatorMeta:
    code: str
    name: str  # the API's full name, e.g. "Mortality rate, under-5 (per 1,000 live births)"
    source_id: str | None
    source_name: str | None
    definition: str
    organization: str | None


def _clean(text) -> str:
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(text or "")).strip()


def parse_indicator_meta(payload, expected_code: str) -> IndicatorMeta:
    _, rows = split_payload(payload)
    match = [r for r in rows if isinstance(r, dict) and str(r.get("id", "")).upper() == expected_code.upper()]
    if not match:
        raise WorldBankError(f"the API did not return indicator {expected_code}")
    row = match[0]
    name, definition = _clean(row.get("name")), _clean(row.get("sourceNote"))
    if not name:
        raise WorldBankError("the indicator has no name")
    if not definition:
        raise WorldBankError("the World Bank publishes no definition for this indicator, so it is not loaded")
    source = row.get("source") if isinstance(row.get("source"), dict) else {}
    return IndicatorMeta(expected_code, name, str(source["id"]) if source.get("id") else None,
                         _clean(source.get("value")) or None, definition, _clean(row.get("sourceOrganization")) or None)


_QUALIFIER = re.compile(r"^(?:modell?ed|national|survey-based)\s+estimates?\s*,\s*", re.I)
_MODELED = re.compile(r"\bmodell?ed\b", re.I)


def split_name_unit(name: str) -> tuple[str, str | None, bool]:
    """'Maternal mortality ratio (modeled estimate, per 100,000 live births)' -> (name, unit, modeled).

    Only the LAST bracket is the unit; an earlier one stays in the name ("... a day (2021 PPP) (% of population)").
    """
    name = name.strip()
    if not name.endswith(")"):
        return name, None, bool(_MODELED.search(name))
    depth = 0
    for index in range(len(name) - 1, -1, -1):
        depth += {")": 1, "(": -1}.get(name[index], 0)
        if depth == 0:
            base, inner = name[:index].rstrip(), name[index + 1:-1].strip()
            if not base or not inner:
                return name, None, bool(_MODELED.search(name))
            modeled = bool(_MODELED.search(inner)) or bool(_MODELED.search(base))
            return base, (_QUALIFIER.sub("", inner).strip() or None), modeled
    return name, None, bool(_MODELED.search(name))


@dataclass(frozen=True)
class CountryMeta:
    iso3: str
    iso2: str
    name: str
    region: str | None
    income_group: str | None


def parse_countries(rows: Sequence) -> list[CountryMeta]:
    """Countries only. The API also lists aggregates such as 'World'; those are marked region 'NA'/'Aggregates'.

    The check is on the REGION, never on the two-letter code: Namibia's ISO code is the string "NA".
    """
    found = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        region = row.get("region") if isinstance(row.get("region"), dict) else {}
        income = row.get("incomeLevel") if isinstance(row.get("incomeLevel"), dict) else {}
        if region.get("id") == "NA" or _clean(region.get("value")).lower() == "aggregates":
            continue
        iso3, iso2 = str(row.get("id") or "").upper(), str(row.get("iso2Code") or "").upper()
        if len(iso3) != 3 or len(iso2) != 2 or not _clean(row.get("name")):
            continue
        found.append(CountryMeta(iso3, iso2, _clean(row["name"]), _clean(region.get("value")) or None,
                                 _clean(income.get("value")) or None))
    return found


# -------------------------------------------------------------------------------------- loader


@dataclass
class LoadReport:
    retrieval_date: dt.date
    countries_requested: int = 0
    countries_matched: int = 0
    countries_not_returned: list[str] = field(default_factory=list)
    indicators_loaded: list[str] = field(default_factory=list)
    indicators_skipped: dict[str, str] = field(default_factory=dict)
    statistics_added: int = 0
    statistics_updated: int = 0
    statistics_unchanged: int = 0
    null_values_skipped: int = 0
    malformed_rows_skipped: int = 0
    rows_for_unknown_countries: int = 0
    requests_made: int = 0
    stopped_early: str | None = None

    def lines(self) -> list[str]:
        out = [
            f"World Bank load, retrieval date {self.retrieval_date}",
            f"  countries: {self.countries_matched} of {self.countries_requested} found at the World Bank"
            + (f" (not returned: {', '.join(self.countries_not_returned)})" if self.countries_not_returned else ""),
            f"  indicators loaded: {len(self.indicators_loaded)}; skipped: {len(self.indicators_skipped)}",
            f"  statistics: {self.statistics_added} added, {self.statistics_updated} changed, "
            f"{self.statistics_unchanged} unchanged",
            f"  rows skipped: {self.null_values_skipped} with no value (kept as missing), "
            f"{self.malformed_rows_skipped} malformed, {self.rows_for_unknown_countries} for unknown countries",
            f"  requests made: {self.requests_made}",
        ]
        out += [f"  skipped {code}: {why}" for code, why in self.indicators_skipped.items()]
        if self.stopped_early:
            out.append(f"  STOPPED EARLY: {self.stopped_early}")
        return out


def _chunks(items: Sequence, size: int):
    for start in range(0, len(items), size):
        yield list(items[start:start + size])


def _bisect(fn: Callable[[list[str]], list], codes: list[str], bad: list[str]) -> list:
    """Run fn(codes); if the API rejects the list, split it so one unknown code cannot hide the rest."""
    try:
        return fn(codes)
    except WorldBankError:
        if len(codes) == 1:
            bad.extend(codes)
            return []
        middle = len(codes) // 2
        return _bisect(fn, codes[:middle], bad) + _bisect(fn, codes[middle:], bad)


def _save_snapshot(directory: Path | None, name: str, payloads: list) -> None:
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.json").write_text(json.dumps(payloads, ensure_ascii=False, indent=1), encoding="utf-8")


def _get_or_create_dataset(session: Session, source: Source, url: str, retrieved: dt.date, **fields) -> SourceDataset:
    dataset = session.scalar(select(SourceDataset).where(
        SourceDataset.source_id == source.source_id, SourceDataset.dataset_url == url,
        SourceDataset.retrieval_date == retrieved))
    if dataset is None:
        dataset = SourceDataset(source_id=source.source_id, dataset_url=url, retrieval_date=retrieved, **fields)
        session.add(dataset)
    else:
        for key, value in fields.items():
            setattr(dataset, key, value)
    session.flush()
    return dataset


def _upsert_indicator(session: Session, code: str, **fields) -> Indicator:
    indicator = session.scalar(select(Indicator).where(Indicator.code == code))
    if indicator is None:
        indicator = Indicator(code=code, **fields)
        session.add(indicator)
    else:
        for key, value in fields.items():
            setattr(indicator, key, value)
    session.flush()
    return indicator


def _store_text_statistic(session: Session, country: Country, indicator: Indicator, dataset: SourceDataset,
                          original_code: str, text: str, year: int, notes: str) -> bool:
    existing = session.scalar(select(CountryStatistic).where(
        CountryStatistic.country_id == country.country_id, CountryStatistic.indicator_id == indicator.indicator_id,
        CountryStatistic.dataset_id == dataset.dataset_id, CountryStatistic.reporting_year == year,
        CountryStatistic.sex == "all", CountryStatistic.age_group == "all",
        CountryStatistic.geographic_scope == "national"))
    if existing is None:
        session.add(CountryStatistic(
            country_id=country.country_id, indicator_id=indicator.indicator_id, dataset_id=dataset.dataset_id,
            original_indicator_code=original_code, value_text=text[:255], reporting_year=year,
            data_type="estimated", methodology_notes=notes))
        return True
    if existing.value_text != text[:255]:
        existing.value_text = text[:255]
        return True
    return False


def load_worldbank(session: Session, client: Client, countries: Sequence[str] | None = None, *,
                   entries: Sequence[CatalogEntry] = CATALOG, from_year: int = 1990, today: dt.date | None = None,
                   snapshot_dir: Path | None = None, chunk_size: int = 50, country_facts: bool = True,
                   api: str = "v2", data360=None) -> LoadReport:
    """Load the catalog for the given ISO 3166-1 alpha-2 codes (None = every country in the database).

    `country_facts=False` skips the region and income-group step (used when loading recorded answers series by series).
    `api="data360"` reads each series' figures from the Data360 service (`data360` must offer `fetch`, see Data360); the series
    description still comes from `client`, the v2 API. A series that Data360 does not carry is skipped with a reason."""
    if api not in ("v2", "data360"):
        raise LoaderError("api must be 'v2' or 'data360'")
    if api == "data360" and data360 is None:
        raise LoaderError("Loading from Data360 needs a Data360 client")
    today = today or dt.datetime.now(dt.timezone.utc).date()
    report = LoadReport(retrieval_date=today)
    if not 1900 <= from_year <= today.year:
        raise LoaderError(f"--from-year must be between 1900 and {today.year}")

    source = session.scalar(select(Source).where(Source.name == SOURCE_NAME))
    if source is None:
        raise LoaderError("The source registry is empty. Run: python -m app.cli seed")
    if source.approval_status != "approved":
        raise LoaderError(f"{SOURCE_NAME} is '{source.approval_status}' in the source registry; "
                          "only approved sources may back statistics")

    everyone = list(session.scalars(select(Country)))
    by_iso2 = {c.iso2: c for c in everyone}
    if countries is None:
        wanted = everyone
    else:
        codes = [c.strip().upper() for c in countries if c.strip()]
        unknown = sorted({c for c in codes if c not in by_iso2})
        if unknown:
            raise LoaderError(f"Not ISO 3166-1 alpha-2 codes in the database: {', '.join(unknown)}")
        wanted = [by_iso2[c] for c in dict.fromkeys(codes)]
    if not wanted:
        raise LoaderError("No countries to load")
    report.countries_requested = len(wanted)
    by_iso3 = {c.iso3: c for c in wanted}

    try:
        if country_facts:
            _load_country_facts(session, client, source, wanted, by_iso3, report, today, chunk_size, snapshot_dir)
        else:
            report.countries_matched = len(wanted)
        for entry in entries:
            _load_indicator(session, client, source, entry, by_iso3, report, today, from_year, chunk_size, snapshot_dir,
                            data360 if api == "data360" else None)
    except FetchError as error:
        session.rollback()
        report.stopped_early = str(error)

    loaded_ids = set(session.scalars(select(CountryStatistic.country_id).distinct().where(
        CountryStatistic.country_id.in_([c.country_id for c in wanted]))))
    for country in wanted:
        if country.country_id in loaded_ids and country.profile_status == "not_started":
            country.profile_status = "in_review"  # a person publishes it later; this never auto-publishes
    session.commit()
    report.requests_made = client.requests_made + (data360.requests_made if api == "data360" else 0)
    return report


def _load_country_facts(session, client, source, wanted, by_iso3, report, today, chunk_size, snapshot_dir):
    """Region and income group, as the World Bank classifies each country today."""
    payloads: list = []
    missing: list[str] = []

    def fetch(codes: list[str]) -> list[CountryMeta]:
        pages, rows = client.get_all("country/" + ";".join(codes), per_page=300)
        payloads.extend(pages)
        return parse_countries(rows)

    found: list[CountryMeta] = []
    for chunk in _chunks([c.iso3 for c in wanted], chunk_size):
        found += _bisect(fetch, chunk, missing)
    _save_snapshot(snapshot_dir, f"countries-{today.isoformat()}", payloads)

    meta = {m.iso3: m for m in found if m.iso3 in by_iso3}
    report.countries_matched = len(meta)
    report.countries_not_returned = sorted(by_iso3[i].iso2 for i in by_iso3 if i not in meta)
    if not meta:
        session.commit()
        return

    dataset = _get_or_create_dataset(
        session, source, CLASSIFICATION_URL, today,
        title="World Bank country classifications: region and income group",
        methodology_url=CLASSIFICATION_URL, license_url=TERMS_URL, version_label="Country API",
        publication_date=None, geographic_coverage="Selected countries",
        notes="Read from the World Bank country API on the retrieval date. The API does not state the fiscal year "
              "of the classification; the World Bank revises income groups every year on 1 July.")
    income = _upsert_indicator(
        session, INCOME_CODE, name="World Bank income group", category="demographics", unit=None,
        value_kind="text", definition=(
            "The World Bank places each economy in one of four income groups (low, lower-middle, upper-middle "
            "and high income) using gross national income per capita, and revises the groups every year. "
            "It is a lending and analysis category, not a judgement about people or quality of life."),
        comparability_note="Groups are assigned by the World Bank from the previous year's income per person.")
    region = _upsert_indicator(
        session, REGION_CODE, name="World Bank region", category="demographics", unit=None, value_kind="text",
        definition="The geographic region in which the World Bank places the country for its own reporting.",
        comparability_note=None)
    note = (f"As returned by the World Bank country API on {today.isoformat()}. reporting_year is the year of "
            "retrieval, not a year of measurement.")
    for iso3, item in meta.items():
        country = by_iso3[iso3]
        if item.region:
            country.region = item.region
            _store_text_statistic(session, country, region, dataset, "region", item.region, today.year, note)
        if item.income_group:
            _store_text_statistic(session, country, income, dataset, "incomeLevel", item.income_group,
                                  today.year, note)
    session.commit()


def _load_indicator(session, client, source, entry, by_iso3, report, today, from_year, chunk_size, snapshot_dir, data360=None):
    code = entry.code
    if not _CODE.match(code):
        report.indicators_skipped[code] = "not a valid series code"
        return
    meta_payload, meta = None, None
    try:
        meta_payload = client.get(f"indicators/{code}")
        meta = parse_indicator_meta(meta_payload, code)
    except FetchError:
        if data360 is None:
            raise
        meta_payload = None          # the v2 API would not answer: the series is described by Data360 instead (below)
    except WorldBankError as error:
        report.indicators_skipped[code] = str(error)
        return

    payloads: list | dict = [meta_payload]
    bad_codes: list[str] = []
    tally = Tally()
    last_updated: list[dt.date] = []
    route_note = None

    if data360 is not None:
        try:
            d360_meta, d360_pages = data360.fetch(code, from_year, today.year)
            version = parse_data360_meta(d360_meta, code)
            if meta is None:
                meta = version.as_indicator_meta(code)
            observations = parse_data360_rows(d360_pages, tally, from_year, today.year)
        except WorldBankError as error:
            report.indicators_skipped[code] = f"Data360: {error}"
            return
        payloads = {"format": "data360", "indicator_meta": meta_payload, "data360_metadata": d360_meta, "data360_pages": d360_pages}
        if version.version_date:
            last_updated.append(version.version_date)
        route_note = (f"Figures read from the World Bank Data360 service (database {DATA360_DATABASE}, series {version.indicator_id}"
                      + (f", release of {version.version_date}" if version.version_date else "") + ")."
                      + (" The series description was read from Data360 too, because the v2 API did not answer for it."
                         if meta_payload is None else ""))
    else:
        def fetch(codes: list[str]) -> list[Observation]:
            pages, rows = client.get_all(f"country/{';'.join(codes)}/indicator/{code}", date=f"{from_year}:{today.year}")
            payloads.extend(pages)
            last_updated.extend(h.last_updated for h in (split_payload(p)[0] for p in pages) if h.last_updated)
            return parse_observations(rows, tally)

        observations = []
        for chunk in _chunks(sorted(by_iso3), chunk_size):
            observations += _bisect(fetch, chunk, bad_codes)
    base_name, api_unit, modeled = split_name_unit(meta.name)
    _save_snapshot(snapshot_dir, f"{code}-{today.isoformat()}", payloads)
    report.null_values_skipped += tally.null_values
    report.malformed_rows_skipped += tally.malformed

    published = max(last_updated) if last_updated else None
    unit = api_unit or entry.fallback_unit
    unit = unit[:60] if unit else None
    org = " ".join(part for part in (f"Original data providers named by the World Bank: {meta.organization}." if meta.organization else None,
                                     route_note) if part) or None
    source_label = meta.source_name or "World Bank"
    indicator = _upsert_indicator(
        session, db_code(code), name=base_name[:200], category=entry.category,
        unit=unit,
        definition=meta.definition, value_kind="numeric", comparability_note=entry.comparability_note)
    dataset = _get_or_create_dataset(
        session, source, INDICATOR_PAGE.format(code=code), today,
        title=f"{source_label}: {base_name}"[:300],
        methodology_url=GLOSSARY_PAGE.format(code=code) if meta.source_id == WDI_SOURCE_ID else None,
        license_url=TERMS_URL, version_label=(f"{source_label}, {'release' if data360 is not None else 'last updated'} {published}" if published else source_label)[:100],
        publication_date=published, geographic_coverage="Selected countries", notes=org)

    existing = {(s.country_id, s.reporting_year): s for s in session.scalars(select(CountryStatistic).where(
        CountryStatistic.dataset_id == dataset.dataset_id, CountryStatistic.indicator_id == indicator.indicator_id,
        CountryStatistic.sex == "all", CountryStatistic.age_group == "all",
        CountryStatistic.geographic_scope == "national"))}
    seen: set[tuple[int, int]] = set()
    for item in observations:
        country = by_iso3.get(item.iso3 or "")
        if country is None:
            report.rows_for_unknown_countries += 1
            continue
        key = (country.country_id, item.year)
        if key in seen:  # the API repeated a row; the first one wins
            continue
        seen.add(key)
        data_type = "modeled" if modeled else ("projected" if item.year > today.year else "estimated")
        notes = (f"Compiled by the World Bank ({source_label}) as series {code}. "
                 + ("The World Bank labels this series a modeled estimate." if modeled else
                    "A compiled estimate, not a direct count, unless the definition says otherwise."))
        row = existing.get(key)
        if row is None:
            session.add(CountryStatistic(
                country_id=country.country_id, indicator_id=indicator.indicator_id, dataset_id=dataset.dataset_id,
                original_indicator_code=code, value_numeric=item.value, reporting_year=item.year,
                data_type=data_type, methodology_notes=notes))
            report.statistics_added += 1
        elif row.value_numeric is None or Decimal(row.value_numeric).quantize(_SIX_PLACES) != item.value:
            row.value_numeric, row.data_type, row.methodology_notes = item.value, data_type, notes
            report.statistics_updated += 1
        else:
            report.statistics_unchanged += 1
    session.commit()
    report.indicators_loaded.append(code)
