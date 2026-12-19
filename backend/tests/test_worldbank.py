"""World Bank loader tests.

Everything runs against the simulated API in worldbank_fake.py (invented numbers, documented shapes).
Nothing here proves the real API behaves identically: that is checked separately, once network access
to api.worldbank.org is allowed (docs/DATA_SOURCES.md).
"""
import datetime as dt
import json
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app import cli, indicator_catalog, models, worldbank as wb
from app.models import Country, CountryStatistic, Indicator, Source, SourceDataset
from worldbank_fake import FakeWorldBank, LocalServer, error_payload

TODAY = dt.date(2026, 12, 18)


# ----------------------------------------------------------------------------------- helpers
def make_client(fake, **kwargs):
    sleeps = []
    client = wb.Client("https://api.worldbank.org/v2", contact="test@example.org", fetch=fake.fetch,
                       sleep=sleeps.append, **kwargs)
    client.sleeps = sleeps
    return client


def entries(*codes):
    return [indicator_catalog.BY_CODE[c] for c in codes]


def run(session, fake=None, countries=("IN", "KE"), codes=("SH.DYN.MORT", "SP.POP.TOTL"), **kwargs):
    fake = fake or FakeWorldBank()
    client = make_client(fake)
    report = wb.load_worldbank(session, client, list(countries) if countries else None, entries=entries(*codes),
                               today=kwargs.pop("today", TODAY), **kwargs)
    return fake, client, report


def stats(session, iso2, code):
    return list(session.scalars(
        select(CountryStatistic).join(Country).join(Indicator)
        .where(Country.iso2 == iso2, Indicator.code == wb.db_code(code)).order_by(CountryStatistic.reporting_year)))


# ----------------------------------------------------------------------------------- catalog
def test_catalog_is_consistent():
    codes = [e.code for e in indicator_catalog.CATALOG]
    assert len(codes) == len(set(codes))
    for e in indicator_catalog.CATALOG:
        assert e.category in models.INDICATOR_CATEGORIES, e.code
        assert e.direction in (indicator_catalog.UP, indicator_catalog.DOWN, indicator_catalog.NEUTRAL)
        assert 0 <= e.decimals <= 3
        assert wb._CODE.match(e.code)
        assert indicator_catalog.section_key_for_category(e.category)
        assert indicator_catalog.entry_for_db_code(wb.db_code(e.code)) is e
    assert indicator_catalog.entry_for_db_code("other.SP.POP.TOTL") is None
    sections = [key for key, _letter, _cats in indicator_catalog.SECTIONS]
    assert [letter for _k, letter, _c in indicator_catalog.SECTIONS] == list("ABCDEFGH")
    assert len(sections) == 8


def test_catalog_has_no_numbers_or_definitions():
    """The catalog is structure only: no statistic or definition may be typed into it."""
    fields = set(indicator_catalog.CatalogEntry.__dataclass_fields__)
    assert fields == {"code", "category", "direction", "decimals", "fallback_unit", "trend", "comparability_note"}


# ----------------------------------------------------------------------------------- parsing
def test_split_payload_reads_header_and_rows():
    header, rows = wb.split_payload([{"page": 1, "pages": "3", "per_page": "50", "total": 120,
                                      "sourceid": "2", "lastupdated": "2026-07-01"}, [{"a": 1}]])
    assert (header.page, header.pages, header.per_page, header.total) == (1, 3, 50, 120)
    assert header.last_updated == dt.date(2026, 7, 1) and header.source_id == "2"
    assert rows == [{"a": 1}]


def test_split_payload_null_rows_means_no_data():
    _, rows = wb.split_payload([{"page": 0, "pages": 0, "per_page": 50, "total": 0}, None])
    assert rows == []


@pytest.mark.parametrize("payload", [
    {"not": "a list"}, [], [{"page": 1}], [{"page": 1}, "rows"], ["x", []], [{"page": 1}, [], "extra"], None, "text",
])
def test_split_payload_rejects_odd_shapes(payload):
    with pytest.raises(wb.WorldBankError):
        wb.split_payload(payload)


def test_split_payload_turns_error_messages_into_errors():
    with pytest.raises(wb.WorldBankError, match="not valid"):
        wb.split_payload(error_payload())


def test_bad_last_updated_is_ignored_not_guessed():
    header, _ = wb.split_payload([{"page": 1, "pages": 1, "lastupdated": "yesterday"}, []])
    assert header.last_updated is None


def row(value, date="2020", iso3="IND", iso2="IN"):
    return {"indicator": {"id": "X", "value": "x"}, "country": {"id": iso2, "value": "c"},
            "countryiso3code": iso3, "date": date, "value": value, "unit": "", "obs_status": "", "decimal": 1}


def test_observations_skip_null_and_count_it():
    tally = wb.Tally()
    kept = wb.parse_observations([row(None), row(12.5, "2019"), row(None, "2018")], tally)
    assert [(o.year, o.value) for o in kept] == [(2019, Decimal("12.500000"))]
    assert tally.null_values == 2 and tally.malformed == 0


@pytest.mark.parametrize("bad", [
    row("12"), row(True), row(float("nan")), row(float("inf")), row(1, date="2020Q1"), row(1, date="20"),
    row(1, date="1800"), row(1e20), "not a row", None, row([1]),
])
def test_observations_refuse_anything_that_is_not_a_real_annual_number(bad):
    tally = wb.Tally()
    assert wb.parse_observations([bad], tally) == []
    assert tally.malformed == 1 and tally.null_values == 0


def test_observations_zero_is_a_real_value_not_missing():
    kept = wb.parse_observations([row(0), row(0.0, "2019")])
    assert [o.value for o in kept] == [Decimal("0.000000"), Decimal("0.000000")]


def test_observations_quantise_float_noise_and_keep_codes():
    (obs,) = wb.parse_observations([row(28.399999618530273)])
    assert obs.value == Decimal("28.400000") and (obs.iso3, obs.iso2, obs.year) == ("IND", "IN", 2020)
    (obs,) = wb.parse_observations([row(5, iso3="", iso2="")])
    assert obs.iso3 is None and obs.iso2 is None


@pytest.mark.parametrize("name,expected", [
    ("Mortality rate, under-5 (per 1,000 live births)", ("Mortality rate, under-5", "per 1,000 live births", False)),
    ("Maternal mortality ratio (modeled estimate, per 100,000 live births)",
     ("Maternal mortality ratio", "per 100,000 live births", True)),
    ("Prevalence of stunting, height for age (modeled estimate, % of children under 5)",
     ("Prevalence of stunting, height for age", "% of children under 5", True)),
    ("Poverty headcount ratio at $3.00 a day (2021 PPP) (% of population)",
     ("Poverty headcount ratio at $3.00 a day (2021 PPP)", "% of population", False)),
    ("Population, total", ("Population, total", None, False)),
    ("Mortality (national estimate, per 1,000)", ("Mortality", "per 1,000", False)),
    ("Modelled thing", ("Modelled thing", None, True)),
    ("(only a bracket)", ("(only a bracket)", None, False)),
    ("Odd (unbalanced", ("Odd (unbalanced", None, False)),
    ("Empty ()", ("Empty ()", None, False)),
])
def test_split_name_unit(name, expected):
    assert wb.split_name_unit(name) == expected


def test_parse_countries_skips_aggregates_but_keeps_namibia():
    fake = FakeWorldBank()
    _, payload = fake._countries("WLD;NAM;IND", 300, 1)
    found = wb.parse_countries(wb.split_payload(payload)[1])
    assert {c.iso3 for c in found} == {"NAM", "IND"}
    namibia = next(c for c in found if c.iso3 == "NAM")
    assert (namibia.iso2, namibia.region, namibia.income_group) == ("NA", "Sub-Saharan Africa", "Upper middle income")


def test_parse_countries_ignores_rows_without_codes_or_names():
    assert wb.parse_countries([{"id": "XYZ"}, "junk", {"id": "AB", "iso2Code": "A", "name": "x"}]) == []


def test_parse_indicator_meta_reads_the_published_definition():
    fake = FakeWorldBank()
    _, payload = fake._indicator("SH.DYN.MORT")
    meta = wb.parse_indicator_meta(payload, "SH.DYN.MORT")
    assert meta.name.startswith("Mortality rate, under-5") and meta.source_id == "2"
    assert meta.definition == "TEST FIXTURE definition of under-five mortality."
    assert meta.organization == "TEST FIXTURE organisation A"


def test_parse_indicator_meta_refuses_missing_definition_and_wrong_indicator():
    fake = FakeWorldBank()
    with pytest.raises(wb.WorldBankError, match="no definition"):
        wb.parse_indicator_meta(fake._indicator("SE.PRM.CMPT.ZS")[1], "SE.PRM.CMPT.ZS")
    with pytest.raises(wb.WorldBankError, match="did not return"):
        wb.parse_indicator_meta(fake._indicator("SH.DYN.MORT")[1], "SP.POP.TOTL")
    with pytest.raises(wb.WorldBankError, match="not found"):
        wb.parse_indicator_meta(fake._indicator("NOPE")[1], "NOPE")


# ----------------------------------------------------------------------------------- client
def test_url_keeps_semicolons_and_ranges_readable():
    client = make_client(FakeWorldBank())
    assert client.url("country/IND;KEN/indicator/SH.DYN.MORT", date="1990:2026", per_page=1000) == (
        "https://api.worldbank.org/v2/country/IND;KEN/indicator/SH.DYN.MORT?format=json&date=1990:2026&per_page=1000")


def test_client_identifies_itself_and_refuses_odd_schemes():
    fake = FakeWorldBank()
    make_client(fake).get("indicators/SH.DYN.MORT")
    assert "test@example.org" in fake.user_agents[0] and "GlobalAwareness" in fake.user_agents[0]
    with pytest.raises(wb.LoaderError):
        wb.Client("file:///etc/passwd")
    with pytest.raises(wb.LoaderError):
        wb.Client("ftp://example.org")


def test_client_retries_rate_limits_then_succeeds():
    fake = FakeWorldBank()
    fake.rate_limit_first = 2
    client = make_client(fake)
    payload = client.get("indicators/SH.DYN.MORT")
    assert payload[1][0]["id"] == "SH.DYN.MORT"
    assert len(fake.requests) == 3 and client.sleeps == [2.0, 4.0]


def test_client_gives_up_after_the_retries_with_a_fetch_error():
    fake = FakeWorldBank()
    fake.rate_limit_first = 99
    client = make_client(fake, retries=2)
    with pytest.raises(wb.FetchError, match="gave up after 3 attempts"):
        client.get("indicators/SH.DYN.MORT")
    assert len(fake.requests) == 3


def test_client_does_not_retry_a_refusal():
    calls = []

    def blocked(url, headers, timeout):
        calls.append(url)
        return 403, b"blocked"

    client = wb.Client(fetch=blocked, sleep=lambda s: None)
    with pytest.raises(wb.FetchError) as caught:
        client.get("indicators/SH.DYN.MORT")
    assert caught.value.status == 403 and len(calls) == 1


def test_client_retries_transport_failures():
    attempts = []

    def flaky(url, headers, timeout):
        attempts.append(1)
        if len(attempts) < 3:
            raise wb.FetchError("connection reset")
        return 200, json.dumps([{"page": 1, "pages": 1}, []]).encode()

    client = wb.Client(fetch=flaky, sleep=lambda s: None)
    assert client.get("x")[0]["page"] == 1 and len(attempts) == 3


@pytest.mark.parametrize("status,body", [(404, b"{}"), (400, b"[]"), (200, b"<html>captive portal</html>")])
def test_client_turns_bad_answers_into_api_errors(status, body):
    client = wb.Client(fetch=lambda u, h, t: (status, body), sleep=lambda s: None)
    with pytest.raises(wb.WorldBankError):
        client.get("x")


def test_get_all_follows_pages():
    fake = FakeWorldBank()
    client = make_client(fake)
    payloads, rows = client.get_all("country/IND;KEN/indicator/SH.DYN.MORT", per_page=10, date="2000:2022")
    assert len(rows) == 46 and len(payloads) == 5  # 2 countries x 23 years, 10 per page
    assert [r["date"] for r in rows[:2]] == ["2022", "2021"]


def test_get_all_stops_at_the_page_cap():
    fake = FakeWorldBank()
    _, rows = make_client(fake).get_all("country/IND/indicator/SH.DYN.MORT", per_page=5, max_pages=2, date="2000:2022")
    assert len(rows) == 10


def test_real_http_round_trip_through_urllib():
    fake = FakeWorldBank()
    with LocalServer(fake) as server:
        client = wb.Client(server.base_url, contact="test@example.org", pause=0)
        header, rows = wb.split_payload(client.get("country/IND;KEN/indicator/SH.DYN.MORT", date="2022:2022"))
        assert header.last_updated == dt.date(2026, 7, 1)
        values = {r["countryiso3code"]: r["value"] for r in rows}
        assert values == {"IND": 33.3, "KEN": 44.4}
        with pytest.raises(wb.WorldBankError):
            wb.parse_indicator_meta(client.get("indicators/NOPE"), "NOPE")
    assert "test@example.org" in fake.user_agents[0]
    assert fake.requests[0][0] == "/v2/country/IND;KEN/indicator/SH.DYN.MORT"
    assert fake.requests[0][1]["date"] == "2022:2022"


def test_unreachable_host_is_a_fetch_error_not_a_crash():
    fake = FakeWorldBank()
    with LocalServer(fake) as server:
        url = server.base_url
    client = wb.Client(url, retries=0, pause=0)
    with pytest.raises(wb.FetchError, match="could not reach"):
        client.get("indicators/SH.DYN.MORT")


# ----------------------------------------------------------------------------------- loader
def test_loads_statistics_with_full_provenance(seeded):
    fake, client, report = run(seeded)
    assert report.indicators_loaded == ["SH.DYN.MORT", "SP.POP.TOTL"] and not report.indicators_skipped
    assert (report.countries_requested, report.countries_matched) == (2, 2)

    india = stats(seeded, "IN", "SH.DYN.MORT")
    assert [(s.reporting_year, s.value_numeric) for s in india] == [
        (2000, Decimal("111.1")), (2010, Decimal("77.7")), (2022, Decimal("33.3"))]
    first = india[0]
    assert first.original_indicator_code == "SH.DYN.MORT"
    assert first.data_type == "estimated" and first.verification_status == "unreviewed"
    assert (first.sex, first.age_group, first.geographic_scope) == ("all", "all", "national")
    assert first.methodology_notes.startswith("Compiled by the World Bank (World Development Indicators) as series SH.DYN.MORT.")

    indicator = seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SH.DYN.MORT"))
    assert indicator.name == "Mortality rate, under-5" and indicator.unit == "per 1,000 live births"
    assert indicator.definition == "TEST FIXTURE definition of under-five mortality."
    assert indicator.category == "healthcare_access" and indicator.value_kind == "numeric"

    dataset = seeded.get(SourceDataset, first.dataset_id)
    assert dataset.dataset_url == "https://data.worldbank.org/indicator/SH.DYN.MORT"
    assert dataset.license_url == wb.TERMS_URL and dataset.retrieval_date == TODAY
    assert dataset.publication_date == dt.date(2026, 7, 1)
    assert dataset.methodology_url.endswith("/series/SH.DYN.MORT")
    assert "last updated 2026-07-01" in dataset.version_label
    assert "TEST FIXTURE organisation A" in dataset.notes
    assert seeded.get(Source, dataset.source_id).name == wb.SOURCE_NAME


def test_unit_falls_back_to_the_catalog_only_when_the_api_has_none(seeded):
    run(seeded)
    population = seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SP.POP.TOTL"))
    assert population.name == "Population, total" and population.unit == "people"


def test_null_years_stay_missing(seeded):
    fake, _, report = run(seeded)
    assert len(stats(seeded, "KE", "SH.DYN.MORT")) == 2  # 2000 and 2022 only
    assert stats(seeded, "KE", "SP.POP.TOTL")[0].reporting_year == 2023
    assert report.null_values_skipped > 0
    assert [s.reporting_year for s in stats(seeded, "KE", "SH.DYN.MORT")] == [2000, 2022]  # nothing for 2001..2021


def test_a_country_with_no_data_gets_no_rows(seeded):
    run(seeded, countries=("IN", "BR"))
    assert stats(seeded, "BR", "SH.DYN.MORT") == []


def test_modeled_label_comes_from_the_world_banks_own_name(seeded):
    run(seeded, codes=("SH.STA.MMRT",))
    assert {s.data_type for s in stats(seeded, "IN", "SH.STA.MMRT")} == {"modeled"}
    indicator = seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SH.STA.MMRT"))
    assert indicator.name == "Maternal mortality ratio" and indicator.unit == "per 100,000 live births"


def test_two_brackets_keep_the_first_in_the_name(seeded):
    run(seeded, codes=("SI.POV.DDAY",))
    indicator = seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SI.POV.DDAY"))
    assert indicator.name == "Poverty headcount ratio at $3.00 a day (2021 PPP)" and indicator.unit == "% of population"
    assert "household surveys" in indicator.comparability_note


def test_nothing_is_ever_marked_observed_or_verified(seeded):
    run(seeded, codes=tuple(["SH.DYN.MORT", "SH.STA.MMRT", "SP.POP.TOTL", "SI.POV.DDAY"]))
    assert set(seeded.scalars(select(CountryStatistic.data_type))) <= {"estimated", "modeled"}
    assert set(seeded.scalars(select(CountryStatistic.verification_status))) == {"unreviewed"}
    assert seeded.scalar(select(func.count()).select_from(CountryStatistic).where(CountryStatistic.reviewed_at.isnot(None))) == 0


def test_region_and_income_group_come_from_the_api_with_a_citation(seeded):
    run(seeded)
    assert seeded.scalar(select(Country.region).where(Country.iso2 == "IN")) == "South Asia"
    assert seeded.scalar(select(Country.region).where(Country.iso2 == "KE")) == "Sub-Saharan Africa"
    assert seeded.scalar(select(Country.region).where(Country.iso2 == "FR")) is None  # not loaded, so not filled in
    rows = list(seeded.scalars(select(CountryStatistic).join(Indicator).join(Country)
                               .where(Indicator.code == wb.INCOME_CODE, Country.iso2 == "IN")))
    assert [(r.value_text, r.value_numeric, r.reporting_year) for r in rows] == [("Lower middle income", None, 2026)]
    assert rows[0].original_indicator_code == "incomeLevel" and "retrieval, not a year" in rows[0].methodology_notes
    dataset = seeded.get(SourceDataset, rows[0].dataset_id)
    assert dataset.dataset_url == wb.CLASSIFICATION_URL and "fiscal year" in dataset.notes


def test_namibia_is_a_country_even_though_its_code_is_na(seeded):
    run(seeded, countries=("NA",), codes=("SH.DYN.MORT",))
    assert seeded.scalar(select(Country.region).where(Country.iso2 == "NA")) == "Sub-Saharan Africa"
    assert [s.value_numeric for s in stats(seeded, "NA", "SH.DYN.MORT")] == [Decimal("55.5")]


def test_profiles_move_to_in_review_but_are_never_published_or_downgraded(seeded):
    published = seeded.scalar(select(Country).where(Country.iso2 == "KE"))
    published.profile_status = "published"
    seeded.commit()
    run(seeded, countries=("IN", "KE", "BR"))
    status = {c.iso2: c.profile_status for c in seeded.scalars(select(Country).where(Country.iso2.in_(["IN", "KE", "BR", "FR"])))}
    assert status == {"IN": "in_review", "KE": "published", "BR": "in_review", "FR": "not_started"}
    # BR has region and income group from the API, so it counts as having data loaded
    assert seeded.scalar(select(Country.profile_status).where(Country.iso2 == "FR")) == "not_started"


def test_running_twice_on_the_same_day_changes_nothing(seeded):
    run(seeded)
    first = seeded.scalar(select(func.count()).select_from(CountryStatistic))
    _, _, again = run(seeded)
    assert again.statistics_added == 0 and again.statistics_updated == 0 and again.statistics_unchanged > 0
    assert seeded.scalar(select(func.count()).select_from(CountryStatistic)) == first
    assert seeded.scalar(select(func.count()).select_from(SourceDataset)
                         .where(SourceDataset.dataset_url == "https://data.worldbank.org/indicator/SH.DYN.MORT")) == 1


def test_a_revision_on_the_same_day_updates_the_value(seeded):
    fake = FakeWorldBank()
    run(seeded, fake=fake)
    fake.series[("IND", "SH.DYN.MORT")][2022] = 34.4
    _, _, report = run(seeded, fake=fake)
    assert report.statistics_updated == 1
    assert stats(seeded, "IN", "SH.DYN.MORT")[-1].value_numeric == Decimal("34.4")


def test_a_later_retrieval_keeps_the_earlier_dataset_for_the_audit_trail(seeded):
    fake = FakeWorldBank()
    run(seeded, fake=fake, today=dt.date(2026, 12, 18))
    fake.series[("IND", "SH.DYN.MORT")][2022] = 30.0
    run(seeded, fake=fake, today=dt.date(2027, 1, 20))
    rows = [s for s in stats(seeded, "IN", "SH.DYN.MORT") if s.reporting_year == 2022]
    assert sorted(r.value_numeric for r in rows) == [Decimal("30.0"), Decimal("33.3")]
    dates = sorted(seeded.get(SourceDataset, r.dataset_id).retrieval_date for r in rows)
    assert dates == [dt.date(2026, 12, 18), dt.date(2027, 1, 20)]


def test_unknown_or_undefined_series_are_skipped_with_a_reason(seeded):
    fake = FakeWorldBank()
    _, _, report = run(seeded, fake=fake, codes=("SH.DYN.MORT", "SE.PRM.CMPT.ZS", "SM.POP.REFG", "SP.POP.TOTL"))
    assert report.indicators_loaded == ["SH.DYN.MORT", "SP.POP.TOTL"]
    assert "no definition" in report.indicators_skipped["SE.PRM.CMPT.ZS"]
    assert "not found" in report.indicators_skipped["SM.POP.REFG"]
    assert seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SE.PRM.CMPT.ZS")) is None
    assert seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SM.POP.REFG")) is None
    assert any("skipped SM.POP.REFG" in line for line in report.lines())


def test_a_bad_country_code_stops_before_any_request(seeded):
    fake = FakeWorldBank()
    client = make_client(fake)
    with pytest.raises(wb.LoaderError, match="ZZ"):
        wb.load_worldbank(seeded, client, ["IN", "ZZ"], entries=entries("SH.DYN.MORT"), today=TODAY)
    assert fake.requests == [] and seeded.scalar(select(func.count()).select_from(CountryStatistic)) == 0


def test_codes_are_case_insensitive_and_deduplicated(seeded):
    _, _, report = run(seeded, countries=("in", " IN ", "ke"))
    assert report.countries_requested == 2


def test_the_source_must_be_approved(seeded):
    source = seeded.scalar(select(Source).where(Source.name == wb.SOURCE_NAME))
    source.approval_status, source.approved_at = "pending_review", None
    seeded.commit()
    fake = FakeWorldBank()
    with pytest.raises(wb.LoaderError, match="only approved sources"):
        run(seeded, fake=fake)
    assert fake.requests == []


def test_an_empty_registry_says_what_to_run(session):
    with pytest.raises(wb.LoaderError, match="cli seed"):
        run(session)


def test_from_year_is_validated(seeded):
    with pytest.raises(wb.LoaderError, match="from-year"):
        run(seeded, from_year=1800)
    with pytest.raises(wb.LoaderError, match="from-year"):
        run(seeded, from_year=2999)


def test_requested_range_is_passed_to_the_api(seeded):
    fake, _, _ = run(seeded, codes=("SH.DYN.MORT",), from_year=2005)
    dates = {q["date"] for path, q in fake.requests if "/indicator/" in path}
    assert dates == {"2005:2026"}


def test_a_country_the_world_bank_does_not_return_is_reported(seeded):
    fake = FakeWorldBank()
    fake.silent_missing = {"KEN"}
    _, _, report = run(seeded, fake=fake)
    assert report.countries_matched == 1 and report.countries_not_returned == ["KE"]
    assert stats(seeded, "KE", "SH.DYN.MORT") == []
    assert seeded.scalar(select(Country.profile_status).where(Country.iso2 == "KE")) == "not_started"


def test_one_rejected_code_does_not_hide_the_others(seeded):
    fake = FakeWorldBank()
    fake.reject_codes = {"ATA"}  # Antarctica: no World Bank country record
    _, _, report = run(seeded, fake=fake, countries=("IN", "AQ", "KE", "CD"))
    assert report.countries_matched == 3 and report.countries_not_returned == ["AQ"]
    assert [s.reporting_year for s in stats(seeded, "CD", "SH.DYN.MORT")] == [2001]
    assert [s.reporting_year for s in stats(seeded, "IN", "SH.DYN.MORT")] == [2000, 2010, 2022]


def test_large_requests_are_split_into_short_urls(seeded):
    fake = FakeWorldBank()
    fake.silent_missing = set()
    client = make_client(fake)
    wb.load_worldbank(seeded, client, None, entries=entries("SH.DYN.MORT"), today=TODAY, chunk_size=40)
    paths = [p for p, _ in fake.requests if p.startswith("/v2/country/") and "/indicator/" in p]
    assert len(paths) >= 6  # 249 countries / 40 per call
    assert max(len(p) for p in paths) < 400  # far below the API's 1,500 characters between slashes


def test_a_refusal_midway_keeps_what_was_loaded_and_says_so(seeded):
    fake = FakeWorldBank()
    fake.fail_with_status["SP.POP.TOTL"] = 403
    _, _, report = run(seeded, fake=fake, codes=("SH.DYN.MORT", "SP.POP.TOTL", "SI.POV.DDAY"))
    assert report.indicators_loaded == ["SH.DYN.MORT"]
    assert "HTTP 403" in report.stopped_early and any("STOPPED EARLY" in l for l in report.lines())
    assert stats(seeded, "IN", "SH.DYN.MORT")  # kept
    assert seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SP.POP.TOTL")) is None
    assert seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SI.POV.DDAY")) is None  # never reached
    assert seeded.scalar(select(Country.profile_status).where(Country.iso2 == "IN")) == "in_review"


def test_a_blocked_host_stops_at_the_first_request(seeded):
    client = wb.Client(fetch=lambda u, h, t: (403, b"blocked"), sleep=lambda s: None)
    report = wb.load_worldbank(seeded, client, ["IN"], entries=entries("SH.DYN.MORT"), today=TODAY)
    assert "HTTP 403" in report.stopped_early and client.requests_made == 1
    assert seeded.scalar(select(func.count()).select_from(CountryStatistic)) == 0
    assert seeded.scalar(select(Country.profile_status).where(Country.iso2 == "IN")) == "not_started"
    assert seeded.scalar(select(Country.region).where(Country.iso2 == "IN")) is None


def test_pages_larger_than_one_call_are_combined(seeded, monkeypatch):
    fake = FakeWorldBank()
    original = wb.Client.get_all

    def small_pages(self, path, per_page=1000, **kw):
        return original(self, path, per_page=7, **kw)

    monkeypatch.setattr(wb.Client, "get_all", small_pages)
    run(seeded, fake=fake, codes=("SH.DYN.MORT",))
    assert [s.reporting_year for s in stats(seeded, "IN", "SH.DYN.MORT")] == [2000, 2010, 2022]
    assert sum(1 for p, _ in fake.requests if "/indicator/" in p) > 2


def test_repeated_rows_in_a_response_are_stored_once(seeded):
    fake = FakeWorldBank()
    original = fake._observations

    def doubled(*args):
        status, payload = original(*args)
        header, rows = payload
        return status, [header, rows + rows]

    fake._observations = doubled
    _, _, report = run(seeded, fake=fake, codes=("SH.DYN.MORT",))
    assert len(stats(seeded, "IN", "SH.DYN.MORT")) == 3 and report.statistics_unchanged == 0


def test_rows_for_other_countries_are_dropped_not_stored(seeded):
    fake = FakeWorldBank()
    original = fake._observations

    def stray(*args):
        status, payload = original(*args)
        header, rows = payload
        extra = dict(rows[0], countryiso3code="FRA", country={"id": "FR", "value": "France"}, value=1.0)
        return status, [header, rows + [extra]]

    fake._observations = stray
    _, _, report = run(seeded, fake=fake, codes=("SH.DYN.MORT",), countries=("IN",))
    assert report.rows_for_unknown_countries == 1 and stats(seeded, "FR", "SH.DYN.MORT") == []


def test_snapshots_keep_the_raw_responses(seeded, tmp_path):
    run(seeded, codes=("SH.DYN.MORT",), snapshot_dir=tmp_path / "snap")
    names = sorted(p.name for p in (tmp_path / "snap").iterdir())
    assert names == ["SH.DYN.MORT-2026-12-18.json", "countries-2026-12-18.json"]
    saved = json.loads((tmp_path / "snap" / "SH.DYN.MORT-2026-12-18.json").read_text())
    assert saved[0][1][0]["id"] == "SH.DYN.MORT" and saved[1][0]["lastupdated"] == "2026-07-01"


def test_values_survive_the_database_exactly(seeded):
    fake = FakeWorldBank()
    fake.series[("IND", "SP.POP.TOTL")][2023] = 1_428_627_663
    fake.series[("IND", "SH.DYN.MORT")][2022] = 28.399999618530273
    run(seeded, fake=fake)
    assert stats(seeded, "IN", "SP.POP.TOTL")[-1].value_numeric == Decimal("1428627663")
    assert stats(seeded, "IN", "SH.DYN.MORT")[-1].value_numeric == Decimal("28.4")


def test_hostile_text_from_the_api_is_stored_as_plain_text(seeded):
    fake = FakeWorldBank()
    fake.indicators["SH.DYN.MORT"] = ("Mortality <script>alert(1)</script> (per 1,000)", "Def \x00with\x07 control chars",
                                      "<img src=x onerror=alert(1)>")
    run(seeded, fake=fake, codes=("SH.DYN.MORT",))
    indicator = seeded.scalar(select(Indicator).where(Indicator.code == "wdi.SH.DYN.MORT"))
    assert indicator.definition == "Def with control chars"
    assert "\x00" not in indicator.definition and "<script>" in indicator.name  # kept as text; the page uses textContent


# ----------------------------------------------------------------------------------- command line
@pytest.fixture()
def cli_env(tmp_path, monkeypatch):
    monkeypatch.setenv("GA_DATABASE_URL", f"sqlite:///{tmp_path / 'cli.db'}")
    cli.main(["init-db"])
    cli.main(["seed"])


def test_cli_loads_from_a_server_and_prints_a_report(cli_env, capsys):
    fake = FakeWorldBank()
    with LocalServer(fake) as server:
        cli.main(["load-worldbank", "--countries", "IN,KE", "--base-url", server.base_url, "--contact", "me@example.org",
                  "--pause", "0"])
    out = capsys.readouterr().out
    assert "countries: 2 of 2 found" in out and "indicators loaded:" in out and "STOPPED EARLY" not in out
    assert "skipped SH.TBS.INCD" in out  # catalog series the fake does not know are reported, not hidden
    assert all("me@example.org" in ua for ua in fake.user_agents)


def test_cli_reports_an_unreachable_host_and_exits_nonzero(cli_env, capsys, monkeypatch):
    monkeypatch.setattr(wb.time, "sleep", lambda seconds: None)  # skip the retry back-off
    with LocalServer(FakeWorldBank()) as server:
        base = server.base_url  # the server is closed again when the block ends
    with pytest.raises(SystemExit) as caught:
        cli.main(["load-worldbank", "--countries", "IN", "--base-url", base, "--pause", "0"])
    assert caught.value.code == 1
    assert "STOPPED EARLY" in capsys.readouterr().out


def test_cli_passes_the_timeout_and_retry_options_to_the_client(cli_env, monkeypatch):
    """Some connections hang instead of failing: a person must be able to shorten the wait and allow more retries."""
    seen = []
    real = wb.Client

    def recording(*args, **kwargs):
        seen.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(wb, "Client", recording)
    with LocalServer(FakeWorldBank()) as server:
        cli.main(["load-worldbank", "--countries", "IN", "--base-url", server.base_url, "--pause", "0"])
        cli.main(["load-worldbank", "--countries", "IN", "--base-url", server.base_url, "--pause", "0",
                  "--timeout", "7.5", "--retries", "2"])
    assert (seen[0]["timeout"], seen[0]["retries"]) == (60.0, 4)  # the documented defaults are unchanged
    assert (seen[1]["timeout"], seen[1]["retries"]) == (7.5, 2)


def test_cli_rejects_unknown_codes_and_bad_urls(cli_env):
    with pytest.raises(SystemExit, match="ZZ"):
        cli.main(["load-worldbank", "--countries", "IN,ZZ"])
    with pytest.raises(SystemExit, match="http"):
        cli.main(["load-worldbank", "--base-url", "file:///tmp"])


def test_cli_defaults_are_the_documented_first_five():
    assert wb.DEFAULT_COUNTRIES == ("IN", "KE", "CD", "BD", "NG")
    assert all(len(c) == 2 for c in wb.DEFAULT_COUNTRIES)
