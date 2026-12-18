"""Profile, indicator list and comparison endpoints.

The database is filled by running the real loader against the simulated World Bank API (invented numbers),
so these tests cover the whole path from API response to what a visitor's browser receives.
"""
import datetime as dt
import math

import pytest
from sqlalchemy import select

from app import clock, indicator_catalog, profile, schemas
from app.models import Country, CountryStatistic, Indicator, Source, SourceDataset
from worldbank_fake import FakeWorldBank, load_into

TODAY = dt.date(2026, 12, 18)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(clock, "today", lambda: TODAY)


@pytest.fixture()
def loaded(client, seeded):
    load_into(seeded)
    return client


def section(body, key):
    return next(s for s in body["sections"] if s["key"] == key)


def indicator(body, code):
    return next(i for s in body["sections"] for i in s["indicators"] if i["code"] == code)


def profile_of(client, code="IN"):
    response = client.get(f"/api/countries/{code}/profile")
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------------------------------ profile
def test_profile_has_all_eight_sections_in_order(loaded):
    body = profile_of(loaded)
    assert [(s["letter"], s["key"]) for s in body["sections"]] == [
        ("A", "overview"), ("B", "healthcare"), ("C", "diseases"), ("D", "living"),
        ("E", "education"), ("F", "child_labor"), ("G", "humanitarian"), ("H", "progress")]
    assert body["country"]["iso2"] == "IN" and body["country"]["profile_status"] == "in_review"
    assert body["flag"] == "\U0001F1EE\U0001F1F3" and body["server_year"] == 2026 and body["outdated_after_years"] == 5


def test_overview_facts_name_their_source_and_say_what_they_are(loaded):
    body = profile_of(loaded)
    assert body["region"]["value"] == "South Asia" and body["income_group"]["value"] == "Lower middle income"
    fact = body["income_group"]
    assert fact["as_of"] == "2026-12-18"
    assert fact["provenance"]["source_name"] == "World Bank Open Data"
    assert fact["provenance"]["dataset_url"].startswith("https://datahelpdesk.worldbank.org/")
    assert "retrieval, not a year" in fact["provenance"]["methodology_notes"]


def test_numeric_indicator_carries_value_year_type_and_every_citation_field(loaded):
    item = indicator(profile_of(loaded), "wdi.SH.DYN.MORT")
    assert item["name"] == "Mortality rate, under-5" and item["unit"] == "per 1,000 live births"
    assert item["section"] == "healthcare" and item["decimals"] == 1 and item["direction"] == "down_is_better"
    assert item["definition"] == "TEST FIXTURE definition of under-five mortality."
    latest = item["latest"]
    assert (latest["year"], latest["value"], latest["data_type"]) == (2022, 33.3, "estimated")
    assert latest["age_years"] == 4 and latest["outdated"] is False and latest["verification_status"] == "unreviewed"
    source = latest["provenance"]
    assert source["source_name"] == "World Bank Open Data" and source["publisher"] == "World Bank Group"
    assert source["dataset_url"] == "https://data.worldbank.org/indicator/SH.DYN.MORT"
    assert source["license_url"] == "https://data.worldbank.org/summary-terms-of-use"
    assert source["methodology_url"].endswith("/series/SH.DYN.MORT")
    assert source["original_indicator_code"] == "SH.DYN.MORT"
    assert source["retrieval_date"] == "2026-12-18" and source["publication_date"] == "2026-07-01"
    assert "TEST FIXTURE organisation A" in source["original_providers"]
    assert source["limitations"] is None  # not invented: the page links to the World Bank's own notes instead


def test_series_lists_only_stored_years_in_order(loaded):
    item = indicator(profile_of(loaded), "wdi.SH.DYN.MORT")
    assert [(p["year"], p["value"]) for p in item["series"]] == [(2000, 111.1), (2010, 77.7), (2022, 33.3)]


def test_change_over_time_uses_first_and_last_stored_values(loaded):
    change = indicator(profile_of(loaded), "wdi.SH.DYN.MORT")["change"]
    assert (change["from_year"], change["to_year"], change["trend"]) == (2000, 2022, "improved")
    assert change["difference"] == pytest.approx(-77.8) and change["percent"] == pytest.approx(-70.027, abs=0.001)


def test_change_is_absent_when_history_is_too_short(loaded):
    assert indicator(profile_of(loaded), "wdi.SP.POP.TOTL")["change"] is None  # 2022 and 2023 only
    assert indicator(profile_of(loaded, "CD"), "wdi.SH.DYN.MORT")["change"] is None  # one value


def test_old_data_is_flagged_not_hidden(loaded):
    latest = indicator(profile_of(loaded, "CD"), "wdi.SH.DYN.MORT")["latest"]
    assert latest["year"] == 2001 and latest["age_years"] == 25 and latest["outdated"] is True


def test_missing_data_is_reported_as_unavailable_with_its_definition(loaded):
    item = indicator(profile_of(loaded, "BR"), "wdi.SH.DYN.MORT")
    assert item["available"] is False and item["latest"] is None and item["series"] == [] and item["change"] is None
    assert item["definition"] and item["name"]


def test_a_country_with_nothing_loaded_still_gets_an_honest_profile(loaded):
    body = profile_of(loaded, "FR")
    assert body["country"]["profile_status"] == "not_started" and body["income_group"] is None
    assert body["region"] is None and body["indicators_with_data"] == 0 and body["indicators_total"] == 4
    assert all(not i["available"] for s in body["sections"] for i in s["indicators"])


def test_topics_with_no_loaded_data_are_named(loaded):
    body = profile_of(loaded)
    assert section(body, "diseases")["categories_without_data"] == [
        "disease_burden", "neglected_tropical_disease", "rare_disease"]
    assert section(body, "healthcare")["categories_without_data"] == []
    assert section(body, "child_labor")["categories_without_data"] == ["child_labor"]
    assert section(body, "humanitarian")["indicators"] == []


def test_indicators_land_in_the_section_of_their_category(loaded):
    body = profile_of(loaded)
    assert [i["code"] for i in section(body, "healthcare")["indicators"]] == ["wdi.SH.DYN.MORT", "wdi.SH.STA.MMRT"]
    assert [i["code"] for i in section(body, "living")["indicators"]] == ["wdi.SI.POV.DDAY"]
    assert [i["code"] for i in section(body, "overview")["indicators"]] == ["wdi.SP.POP.TOTL"]
    assert not any(i["code"].startswith("wb.") for s in body["sections"] for i in s["indicators"])


def test_modeled_values_are_labelled_modeled(loaded):
    assert indicator(profile_of(loaded), "wdi.SH.STA.MMRT")["latest"]["data_type"] == "modeled"


def test_profile_accepts_alpha3_and_any_case_and_rejects_bad_codes(loaded):
    assert loaded.get("/api/countries/ind/profile").json()["country"]["iso2"] == "IN"
    assert loaded.get("/api/countries/ZZ/profile").status_code == 404
    assert loaded.get("/api/countries/ZZZ/profile").status_code == 404
    for bad in ("I", "INDI", "1N", "I%20", "IN;DROP"):
        assert loaded.get(f"/api/countries/{bad}/profile").status_code in (404, 422), bad


def test_api_responses_keep_the_strict_api_policy(loaded):
    response = loaded.get("/api/countries/IN/profile")
    assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_openapi_schema_builds(client):
    assert client.get("/api/openapi.json").status_code == 200


# ------------------------------------------------------------------------- what must stay hidden
def test_data_from_an_unapproved_source_is_invisible(loaded, seeded):
    source = seeded.scalar(select(Source).where(Source.name == "World Bank Open Data"))
    source.approval_status, source.approved_at = "pending_review", None
    seeded.commit()
    body = profile_of(loaded)
    assert body["indicators_with_data"] == 0 and body["income_group"] is None
    assert loaded.get("/api/indicators").json() == []


def test_only_national_all_population_figures_are_shown(loaded, seeded):
    row = seeded.scalar(select(CountryStatistic).join(Indicator).join(Country).where(
        Indicator.code == "wdi.SH.DYN.MORT", Country.iso2 == "IN", CountryStatistic.reporting_year == 2022))
    seeded.add_all([
        CountryStatistic(country_id=row.country_id, indicator_id=row.indicator_id, dataset_id=row.dataset_id,
                         value_numeric=99, reporting_year=2022, data_type="estimated", sex="female"),
        CountryStatistic(country_id=row.country_id, indicator_id=row.indicator_id, dataset_id=row.dataset_id,
                         value_numeric=98, reporting_year=2022, data_type="estimated", geographic_scope="rural"),
        CountryStatistic(country_id=row.country_id, indicator_id=row.indicator_id, dataset_id=row.dataset_id,
                         value_numeric=97, reporting_year=2022, data_type="estimated", age_group="0-4")])
    seeded.commit()
    item = indicator(profile_of(loaded), "wdi.SH.DYN.MORT")
    assert item["latest"]["value"] == 33.3 and len(item["series"]) == 3


def test_a_later_retrieval_replaces_the_value_shown_without_being_called_a_conflict(loaded, seeded):
    row = seeded.scalar(select(CountryStatistic).join(Indicator).join(Country).where(
        Indicator.code == "wdi.SH.DYN.MORT", Country.iso2 == "IN", CountryStatistic.reporting_year == 2022))
    old = seeded.get(SourceDataset, row.dataset_id)
    newer = SourceDataset(source_id=old.source_id, title=old.title, dataset_url=old.dataset_url,
                          retrieval_date=dt.date(2026, 12, 19))
    seeded.add(newer)
    seeded.flush()
    seeded.add(CountryStatistic(country_id=row.country_id, indicator_id=row.indicator_id, dataset_id=newer.dataset_id,
                                value_numeric=31.0, reporting_year=2022, data_type="estimated"))
    seeded.commit()
    item = indicator(profile_of(loaded), "wdi.SH.DYN.MORT")
    assert item["latest"]["value"] == 31.0 and item["latest"]["provenance"]["retrieval_date"] == "2026-12-19"
    assert item["conflicts"] == [] and len(item["series"]) == 3


def add_second_source(seeded, iso2="IN", code="wdi.SH.DYN.MORT", year=2022, value=40.0, data_type="estimated"):
    other = Source(name="Other approved source", publisher="Other", homepage_url="https://example.org/",
                   source_type="intergovernmental", approval_status="approved", approved_at=dt.datetime(2026, 1, 1))
    seeded.add(other)
    seeded.flush()
    dataset = SourceDataset(source_id=other.source_id, title="Other data", dataset_url="https://example.org/d",
                            retrieval_date=dt.date(2026, 12, 1))
    seeded.add(dataset)
    seeded.flush()
    seeded.add(CountryStatistic(
        country_id=seeded.scalar(select(Country.country_id).where(Country.iso2 == iso2)),
        indicator_id=seeded.scalar(select(Indicator.indicator_id).where(Indicator.code == code)),
        dataset_id=dataset.dataset_id, value_numeric=value, reporting_year=year, data_type=data_type))
    seeded.commit()


def test_two_sources_that_disagree_are_both_reported(loaded, seeded):
    add_second_source(seeded)
    item = indicator(profile_of(loaded), "wdi.SH.DYN.MORT")
    (conflict,) = item["conflicts"]
    assert conflict["year"] == 2022
    assert [(v["source_name"], v["value"]) for v in conflict["values"]] == [
        ("Other approved source", 40.0), ("World Bank Open Data", 33.3)]


def test_two_sources_that_agree_are_not_a_conflict(loaded, seeded):
    add_second_source(seeded, value=33.3)
    assert indicator(profile_of(loaded), "wdi.SH.DYN.MORT")["conflicts"] == []


# ---------------------------------------------------------------------------------- indicators
def test_indicator_list_only_has_numeric_indicators_with_data(loaded):
    items = loaded.get("/api/indicators").json()
    assert [i["code"] for i in items] == ["wdi.SP.POP.TOTL", "wdi.SH.DYN.MORT", "wdi.SH.STA.MMRT", "wdi.SI.POV.DDAY"]
    mortality = next(i for i in items if i["code"] == "wdi.SH.DYN.MORT")
    assert mortality["countries_with_data"] == 4 and mortality["unit"] == "per 1,000 live births"
    assert mortality["definition"] and mortality["section"] == "healthcare"
    assert not any(i["code"].startswith("wb.") for i in items)


def test_indicator_list_is_empty_before_anything_is_loaded(client):
    assert client.get("/api/indicators").json() == []


# ------------------------------------------------------------------------------------ compare
def compare(client, countries, code="wdi.SH.DYN.MORT"):
    return client.get("/api/compare", params={"countries": countries, "indicator": code})


def kinds(body):
    return {c["kind"]: c for c in body["caveats"]}


def test_comparing_countries_with_the_same_year_has_no_caveat_and_a_common_year(loaded):
    response = compare(loaded, "IN,KE")
    assert response.status_code == 200
    body = response.json()
    assert body["caveats"] == [] and body["common_year"] == 2022 and body["common_values"] == {"IN": 33.3, "KE": 44.4}
    assert [c["iso2"] for c in body["countries"]] == ["IN", "KE"]
    assert body["indicator"]["name"] == "Mortality rate, under-5" and body["indicator"]["countries_with_data"] == 2


def test_the_order_asked_for_is_kept(loaded):
    assert [c["iso2"] for c in compare(loaded, "KE,in,CD").json()["countries"]] == ["KE", "IN", "CD"]


def test_different_years_are_explained_and_graded(loaded):
    body = compare(loaded, "IN,KE,CD").json()
    found = kinds(body)
    assert found["different_years"]["severity"] == "warning" and found["different_years"]["span"] == 21
    assert found["different_years"]["years"] == [2001, 2022]
    assert found["outdated"]["countries"] == ["CD"]
    assert body["common_year"] is None and body["common_values"] == {}  # no year all three share


def test_a_small_year_gap_is_only_a_note(loaded):
    found = kinds(compare(loaded, "IN,KE", "wdi.SP.POP.TOTL").json())
    assert "different_years" not in found  # both 2023
    found = kinds(compare(loaded, "IN,KE", "wdi.SI.POV.DDAY").json())
    assert found["different_years"]["severity"] == "warning" and found["different_years"]["span"] == 6
    assert compare(loaded, "IN,KE", "wdi.SI.POV.DDAY").json()["comparability_note"].startswith("Poverty figures")


def test_missing_data_is_listed_not_filled(loaded):
    body = compare(loaded, "IN,BR").json()
    assert kinds(body)["missing_data"]["countries"] == ["BR"]
    br = next(c for c in body["countries"] if c["iso2"] == "BR")
    assert br["available"] is False and br["latest"] is None and br["series"] == []
    assert body["common_year"] is None


def test_comparing_two_countries_with_no_data_at_all_still_answers(loaded):
    body = compare(loaded, "BR,FR").json()
    assert kinds(body)["missing_data"]["countries"] == ["BR", "FR"] and body["indicator"]["countries_with_data"] == 0


def test_mixed_data_types_and_sources_are_called_out(loaded, seeded):
    add_second_source(seeded, iso2="KE", value=50.0, year=2023, data_type="modeled")
    body = compare(loaded, "IN,KE").json()
    found = kinds(body)
    assert found["different_data_types"]["severity"] == "note" and found["different_sources"]["severity"] == "warning"
    assert found["different_years"]["span"] == 1 and found["different_years"]["severity"] == "note"


def test_sources_that_disagree_in_the_latest_year_are_flagged(loaded, seeded):
    add_second_source(seeded, iso2="IN", value=40.0)
    assert kinds(compare(loaded, "IN,KE").json())["sources_disagree"]["countries"] == ["IN"]


@pytest.mark.parametrize("countries", ["IN", "", "IN,IN", "IN,in,IND", "IN,KE,CD,NA,BR,FR", "IN,K", "IN,KEN1", "IN;KE", "IN,,KE"])
def test_compare_needs_two_to_five_different_valid_codes(loaded, countries):
    assert compare(loaded, countries).status_code == 422


def test_compare_unknown_inputs(loaded):
    assert compare(loaded, "IN,ZZ").status_code == 404
    assert compare(loaded, "IN,KE", "wdi.NOPE").status_code == 404
    assert compare(loaded, "IN,KE", "wb.income_group").status_code == 422  # text, not comparable
    assert compare(loaded, "IN,KE", "bad code!").status_code == 422
    assert compare(loaded, "IN,KE", "x" * 81).status_code == 422
    assert loaded.get("/api/compare", params={"countries": "IN,KE"}).status_code == 422
    assert loaded.get("/api/compare", params={"indicator": "wdi.SH.DYN.MORT"}).status_code == 422
    assert compare(loaded, "x" * 61).status_code == 422


def test_compare_errors_are_json_with_the_api_policy_headers(loaded):
    response = compare(loaded, "IN,<s>")
    assert response.status_code == 422 and response.headers["content-type"].startswith("application/json")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"].startswith("default-src 'none'")


# ------------------------------------------------------------------------------- unit helpers
def point(year, value, data_type="estimated"):
    return schemas.PointOut(year=year, value=value, text=None, data_type=data_type)


@pytest.mark.parametrize("direction,a,b,trend", [
    ("down_is_better", 10, 5, "improved"), ("down_is_better", 5, 10, "worsened"),
    ("up_is_better", 5, 10, "improved"), ("up_is_better", 10, 5, "worsened"),
    ("neutral", 5, 10, "increased"), ("neutral", 10, 5, "decreased"),
    ("up_is_better", 7, 7, "unchanged"), ("neutral", 7, 7, "unchanged"),
])
def test_trend_wording(direction, a, b, trend):
    change = profile.compute_change([point(2000, a), point(2010, b)], direction)
    assert change.trend == trend and change.difference == b - a


def test_change_needs_a_long_enough_span_and_real_numbers():
    assert profile.compute_change([point(2000, 1), point(2004, 2)], "neutral") is None
    assert profile.compute_change([point(2000, 1), point(2005, 2)], "neutral") is not None
    assert profile.compute_change([point(2000, 1)], "neutral") is None
    assert profile.compute_change([], "neutral") is None
    text_only = [schemas.PointOut(year=2000, value=None, text="a", data_type="estimated"),
                 schemas.PointOut(year=2020, value=None, text="b", data_type="estimated")]
    assert profile.compute_change(text_only, "neutral") is None


def test_change_from_zero_has_no_percentage():
    change = profile.compute_change([point(2000, 0), point(2020, 3)], "neutral")
    assert change.percent is None and change.difference == 3


def test_change_uses_first_and_last_even_if_given_unsorted():
    change = profile.compute_change([point(2020, 5), point(1990, 20), point(2005, 12)], "down_is_better")
    assert (change.from_year, change.to_year, change.trend) == (1990, 2020, "improved")
    assert math.isclose(change.percent, -75.0)


def test_flag_emoji():
    assert profile.flag_emoji("ke") == "\U0001F1F0\U0001F1EA"
    assert profile.flag_emoji("") == "" and profile.flag_emoji("K1") == "" and profile.flag_emoji("KEN") == ""


def test_every_catalog_category_maps_to_a_section():
    for entry in indicator_catalog.CATALOG:
        assert indicator_catalog.section_key_for_category(entry.category)
