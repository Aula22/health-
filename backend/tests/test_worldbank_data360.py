"""Loading the World Development Indicators from the World Bank's Data360 service (a second route to the same database).

The simulated service (data360_fake.py) uses the same invented numbers as the v2 simulation; nothing here is a real statistic.
"""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import indicator_catalog, worldbank as wb, worldbank_replay as replay
from app.database import Base, make_engine
from app.models import CountryStatistic, Indicator, Source, SourceDataset
from app.seed import seed_reference_data
from data360_fake import NOT_CARRIED, VERSION_DATE, Data360Fake
from test_worldbank_replay import COUNTRIES, TODAY, rows as db_rows
from worldbank_fake import FakeWorldBank

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import worldbank_pack  # noqa: E402

CODES = ("SH.DYN.MORT", "SH.STA.MMRT", "SP.POP.TOTL")


def clients(d360=None, v2=None):
    v2 = v2 or FakeWorldBank()
    d360 = d360 or Data360Fake()
    v2_client = wb.Client(fetch=v2.fetch, sleep=lambda s: None, pause=0)
    d360_client = wb.Client(wb.DATA360_BASE_URL, fetch=d360.fetch, sleep=lambda s: None, pause=0, default_params={})
    return v2_client, wb.Data360(d360_client), d360


def new_db(tmp_path, name):
    engine = make_engine(f"sqlite:///{tmp_path}/{name}.db")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_reference_data(session)
    return engine


def load(engine, api, codes=CODES, snapshot_dir=None, d360=None, countries=COUNTRIES):
    v2_client, data360, d360 = clients(d360)
    with Session(engine) as session:
        report = wb.load_worldbank(session, v2_client, countries, entries=[indicator_catalog.BY_CODE[c] for c in codes], from_year=2000,
                                   today=TODAY, snapshot_dir=snapshot_dir, api=api, data360=data360 if api == "data360" else None)
    return report, d360


# ------------------------------------------------------------------------------------------------ the requests
def test_every_request_names_the_database_and_the_series_and_pages_are_followed(tmp_path):
    _, d360 = load(new_db(tmp_path, "a"), "data360", codes=("SH.DYN.MORT",))
    data_calls = [c for c in d360.calls if c["route"] == "data"]
    assert [c["query"]["skip"] for c in data_calls] == ["0", "3", "6", "9", "12"] or len(data_calls) > 2
    assert all(c["query"]["DATABASE_ID"] == "WB_WDI" and c["query"]["INDICATOR"] == "WB_WDI_SH_DYN_MORT" for c in data_calls)
    assert all(c["query"]["timePeriodFrom"] == "2000" and c["query"]["timePeriodTo"] == str(TODAY.year) for c in data_calls)
    assert all("format" not in c["query"] for c in d360.calls)                    # this service takes no `format` parameter
    assert [int(c["query"]["skip"]) for c in data_calls] == sorted(int(c["query"]["skip"]) for c in data_calls)


def test_the_series_description_is_asked_for_by_exact_id_and_the_request_says_who_is_asking(tmp_path):
    v2_client, data360, d360 = clients()
    data360.client.headers["User-Agent"] = "GlobalAwarenessLoader/0.4 (educational project; contact: someone@example.org)"
    data360.fetch("SP.POP.TOTL", 2000, 2026)
    post = next(c for c in d360.calls if c["method"] == "POST")
    assert post["route"] == "metadata" and post["headers"]["Content-Type"] == "application/json"
    assert post["body"] == {"query": "&$filter=series_description/idno eq 'WB_WDI_SP_POP_TOTL'&$select=series_description"}
    assert "contact:" in post["headers"]["User-Agent"]


def test_a_failing_service_stops_the_load_with_a_reason_and_stores_nothing(tmp_path):
    engine = new_db(tmp_path, "b")
    d360 = Data360Fake()
    d360.fail_data_with_status = 502
    v2_client, data360, d360 = clients(d360)
    data360.client.retries = 1
    with Session(engine) as session:
        report = wb.load_worldbank(session, v2_client, COUNTRIES, entries=[indicator_catalog.BY_CODE["SH.DYN.MORT"]], from_year=2000,
                                   today=TODAY, api="data360", data360=data360)
    assert "502" in report.stopped_early and [r for r in db_rows(engine) if r[1].startswith("wdi.")] == []   # (region and income group are not figures)


# ------------------------------------------------------------------------------------------------ what is kept
def test_only_national_totals_with_real_numbers_are_kept_and_the_rest_is_counted():
    tally = wb.Tally()
    rows = [wb_row for wb_row in Data360Fake().rows_for("SH.DYN.MORT")]
    kept = wb.parse_data360_rows([{"count": len(rows), "value": rows}], tally, 2000, 2026)
    assert len(kept) == 7 + 1                                                       # seven invented figures plus the aggregate row (dropped later)
    assert {o.iso3 for o in kept} == {"IND", "KEN", "COD", "NAM", "WLD"}
    assert tally.null_values == 1 and tally.malformed == 4                          # no value; a breakdown, a scaled value, text, a bad year
    assert all(o.value == o.value.quantize(wb._SIX_PLACES) for o in kept)


def test_years_outside_the_asked_range_are_not_kept():
    rows = [{"count": 2, "value": [wb_r for wb_r in Data360Fake(with_oddities=False).rows_for("SH.DYN.MORT") if wb_r["REF_AREA"] == "IND"]}]
    assert [o.year for o in wb.parse_data360_rows(rows, None, 2005, 2015)] == [2010]


def test_an_answer_that_is_not_a_list_of_rows_is_refused():
    with pytest.raises(wb.WorldBankError):
        wb.parse_data360_rows([{"count": 1, "value": "nope"}])
    with pytest.raises(wb.WorldBankError):
        wb.parse_data360_rows(["nope"])


def test_the_metadata_must_describe_the_series_that_was_asked_for():
    body = {"value": [{"series_description": {"idno": "WB_WDI_SP_POP_TOTL", "name": "Population, total",
                                              "version_statement": {"version_date": "2026-07-01"}, "license": [{"name": "CC BY-4.0"}]}}]}
    meta = wb.parse_data360_meta(body, "SP.POP.TOTL")
    assert meta.version_date == dt.date(2026, 7, 1) and meta.license_name == "CC BY-4.0"
    with pytest.raises(wb.WorldBankError, match="does not describe"):
        wb.parse_data360_meta(body, "SH.DYN.MORT")                                  # another series' description is not accepted
    with pytest.raises(wb.WorldBankError, match="does not describe"):
        wb.parse_data360_meta({"value": []}, "SP.POP.TOTL")
    with pytest.raises(wb.WorldBankError):
        wb.parse_data360_meta({"oops": 1}, "SP.POP.TOTL")
    body["value"][0]["series_description"]["version_statement"]["version_date"] = "not a date"
    assert wb.parse_data360_meta(body, "SP.POP.TOTL").version_date is None


# ------------------------------------------------------------------------------------------------ what is stored
def test_loading_from_data360_stores_the_figures_with_the_route_and_the_release_in_the_provenance(tmp_path):
    engine = new_db(tmp_path, "c")
    report, _ = load(engine, "data360")
    assert sorted(report.indicators_loaded) == sorted(CODES) and not report.indicators_skipped and not report.stopped_early
    assert report.rows_for_unknown_countries == len(CODES) and report.malformed_rows_skipped == 4 * len(CODES) and report.null_values_skipped == len(CODES)
    with Session(engine) as session:
        statistic = session.scalars(select(CountryStatistic).join(Indicator, Indicator.indicator_id == CountryStatistic.indicator_id)
                                    .where(Indicator.code == wb.db_code("SH.DYN.MORT"))).first()
        dataset = session.get(SourceDataset, statistic.dataset_id)
        assert dataset.retrieval_date == TODAY and dataset.publication_date == dt.date.fromisoformat(VERSION_DATE)
        assert "Data360" in dataset.notes and "WB_WDI_SH_DYN_MORT" in dataset.notes and VERSION_DATE in dataset.notes
        assert dataset.version_label.endswith(f"release {VERSION_DATE}")
        assert dataset.license_url == wb.TERMS_URL and statistic.verification_status != "verified"
        assert session.get(Source, dataset.source_id).name == wb.SOURCE_NAME


def test_both_routes_store_exactly_the_same_figures_when_the_service_agrees(tmp_path):
    via_v2, via_d360 = new_db(tmp_path, "v2"), new_db(tmp_path, "d360")
    load(via_v2, "v2")
    load(via_d360, "data360")
    assert db_rows(via_d360) == db_rows(via_v2) and len(db_rows(via_v2)) >= 10


def test_a_series_that_data360_does_not_carry_is_skipped_with_a_reason(tmp_path):
    engine = new_db(tmp_path, "d")
    assert "SI.POV.DDAY" in NOT_CARRIED
    report, _ = load(engine, "data360", codes=("SH.DYN.MORT", "SI.POV.DDAY"))
    assert report.indicators_loaded == ["SH.DYN.MORT"] and "Data360" in report.indicators_skipped["SI.POV.DDAY"]
    assert all(r[1] != wb.db_code("SI.POV.DDAY") for r in db_rows(engine))


def test_a_series_without_a_definition_is_still_not_loaded_whatever_the_route(tmp_path):
    report, _ = load(new_db(tmp_path, "e"), "data360", codes=("SE.PRM.CMPT.ZS",))
    assert "SE.PRM.CMPT.ZS" in report.indicators_skipped and not report.indicators_loaded


def test_loading_from_data360_needs_a_data360_client(tmp_path):
    v2_client, _, _ = clients()
    with Session(new_db(tmp_path, "f")) as session, pytest.raises(wb.LoaderError, match="needs a Data360 client"):
        wb.load_worldbank(session, v2_client, COUNTRIES, entries=[indicator_catalog.BY_CODE["SH.DYN.MORT"]], api="data360")
    with Session(new_db(tmp_path, "g")) as session, pytest.raises(wb.LoaderError, match="api must be"):
        wb.load_worldbank(session, v2_client, COUNTRIES, api="v3")


# ------------------------------------------------------------------------------------------------ recording and replay
def record_both_routes(tmp_path):
    """SH.DYN.MORT from the v2 route and the other two from Data360, as a real refresh might have to do."""
    snap = tmp_path / "snap"
    live = new_db(tmp_path, "live")
    v2_client, data360, _ = clients()
    with Session(live) as session:
        wb.load_worldbank(session, v2_client, COUNTRIES, entries=[indicator_catalog.BY_CODE["SH.DYN.MORT"]], from_year=2000, today=TODAY,
                          snapshot_dir=snap, api="v2")
        wb.load_worldbank(session, v2_client, COUNTRIES, entries=[indicator_catalog.BY_CODE[c] for c in ("SH.STA.MMRT", "SP.POP.TOTL")],
                          from_year=2000, today=TODAY, snapshot_dir=snap, country_facts=False, api="data360", data360=data360)
    manifest = worldbank_pack.pack(snap, tmp_path / "packed")
    return live, manifest, tmp_path / "packed"


def test_a_recording_with_both_routes_replays_to_the_same_database(tmp_path):
    live, manifest, packed = record_both_routes(tmp_path)
    assert {e["code"]: e["api"] for e in manifest["files"].values() if e["code"] != "countries"} == {
        "SH.DYN.MORT": "v2", "SH.STA.MMRT": "data360", "SP.POP.TOTL": "data360"}
    engine = new_db(tmp_path, "replayed")
    with Session(engine) as session:
        report = replay.load_recorded(session, packed, COUNTRIES)
    assert db_rows(engine) == db_rows(live) and report.requests_made == 0 and sorted(report.indicators_loaded) == sorted(CODES)
    with Session(engine) as session:                                                  # the provenance of each route survives the replay
        notes = {r.original_indicator_code: session.get(SourceDataset, r.dataset_id).notes for r in session.scalars(
            select(CountryStatistic).where(CountryStatistic.original_indicator_code.in_(CODES)))}
    assert "Data360" not in (notes["SH.DYN.MORT"] or "") and "Data360" in notes["SP.POP.TOTL"] and "Data360" in notes["SH.STA.MMRT"]


def test_the_replay_will_not_answer_a_route_a_series_was_not_recorded_from(tmp_path):
    _, _, packed = record_both_routes(tmp_path)
    client = replay.ReplayClient(packed)
    with pytest.raises(wb.WorldBankError, match="not recorded from Data360"):
        client.fetch("SH.DYN.MORT", 2000, 2026)
    with pytest.raises(wb.WorldBankError, match="recorded from Data360"):
        client.get_all("country/KEN/indicator/SP.POP.TOTL", date="2000:2026")
    assert client.get("indicators/SP.POP.TOTL")[1][0]["id"] == "SP.POP.TOTL"


def test_packing_refuses_a_data360_recording_that_describes_another_series(tmp_path):
    record_both_routes(tmp_path)
    target = tmp_path / "snap" / f"SP.POP.TOTL-{TODAY}.json"
    recording = json.loads(target.read_text(encoding="utf-8"))
    recording["data360_metadata"]["value"][0]["series_description"]["idno"] = "WB_WDI_SH_DYN_MORT"
    target.write_text(json.dumps(recording), encoding="utf-8")
    with pytest.raises(wb.WorldBankError, match="does not describe"):
        worldbank_pack.pack(tmp_path / "snap", tmp_path / "packed2")


def test_packing_refuses_a_data360_recording_without_figures_or_in_the_wrong_shape(tmp_path):
    record_both_routes(tmp_path)
    target = tmp_path / "snap" / f"SP.POP.TOTL-{TODAY}.json"
    recording = json.loads(target.read_text(encoding="utf-8"))
    target.write_text(json.dumps({**recording, "data360_pages": [{"count": 0, "value": []}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="no figures"):
        worldbank_pack.pack(tmp_path / "snap", tmp_path / "packed3")
    target.write_text(json.dumps({"format": "data360"}), encoding="utf-8")
    with pytest.raises(ValueError, match="not a Data360 recording"):
        worldbank_pack.pack(tmp_path / "snap", tmp_path / "packed4")


# ------------------------------------------------------------------------------------------------ when the v2 description is unavailable
class V2DescriptionDown(FakeWorldBank):
    """The v2 API answers everything except a series' own description (as it did for some series in December 2026)."""

    def fetch(self, url, headers, timeout):
        path = url.split("?")[0]
        if "/indicators/" in path and "/country/" not in path:           # .../v2/indicators/CODE, the series' own description
            return 502, b"bad gateway"
        return super().fetch(url, headers, timeout)


def test_a_series_the_v2_api_cannot_describe_is_described_by_data360_and_says_so(tmp_path):
    engine = new_db(tmp_path, "h")
    v2 = V2DescriptionDown()
    v2_client = wb.Client(fetch=v2.fetch, sleep=lambda s: None, pause=0, retries=1)
    _, data360, _ = clients()
    with Session(engine) as session:
        report = wb.load_worldbank(session, v2_client, COUNTRIES, entries=[indicator_catalog.BY_CODE["SH.DYN.MORT"]], from_year=2000,
                                   today=TODAY, api="data360", data360=data360)
        assert report.indicators_loaded == ["SH.DYN.MORT"] and not report.stopped_early
        indicator = session.scalar(select(Indicator).where(Indicator.code == wb.db_code("SH.DYN.MORT")))
        dataset = session.scalar(select(SourceDataset).where(SourceDataset.dataset_url == wb.INDICATOR_PAGE.format(code="SH.DYN.MORT")))
        assert "Data360 definition" in indicator.definition and "(via Data360)" in dataset.notes
        assert "description was read from Data360 too" in dataset.notes


def test_the_v2_description_failing_still_stops_a_load_that_does_not_use_data360(tmp_path):
    engine = new_db(tmp_path, "i")
    v2_client = wb.Client(fetch=V2DescriptionDown().fetch, sleep=lambda s: None, pause=0, retries=1)
    with Session(engine) as session:
        report = wb.load_worldbank(session, v2_client, COUNTRIES, entries=[indicator_catalog.BY_CODE["SH.DYN.MORT"]], from_year=2000, today=TODAY)
    assert "502" in report.stopped_early and not report.indicators_loaded


def test_such_a_series_can_be_recorded_packed_and_replayed(tmp_path):
    snap, engine = tmp_path / "snap", new_db(tmp_path, "j")
    v2_client = wb.Client(fetch=V2DescriptionDown().fetch, sleep=lambda s: None, pause=0, retries=1)
    _, data360, _ = clients()
    with Session(engine) as session:
        wb.load_worldbank(session, v2_client, COUNTRIES, entries=[indicator_catalog.BY_CODE["SH.DYN.MORT"]], from_year=2000, today=TODAY,
                          snapshot_dir=snap, api="data360", data360=data360)
    assert json.loads((snap / f"SH.DYN.MORT-{TODAY}.json").read_text(encoding="utf-8"))["indicator_meta"] is None
    with Session(engine) as session:                                    # the region and income group need the countries recording
        wb.load_worldbank(session, wb.Client(fetch=FakeWorldBank().fetch, sleep=lambda s: None, pause=0), COUNTRIES, entries=[],
                          from_year=2000, today=TODAY, snapshot_dir=snap)
    packed = tmp_path / "packed"
    worldbank_pack.pack(snap, packed)
    replayed = new_db(tmp_path, "k")
    with Session(replayed) as session:
        replay.load_recorded(session, packed, COUNTRIES)
    assert db_rows(replayed) == db_rows(engine)
