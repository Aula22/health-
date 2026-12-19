"""Recorded World Bank answers (data/worldbank/) load through the normal loader and give the same database as a live load.

The recordings used here come from the simulated API in worldbank_fake.py, so every number is invented and lives in a temporary
folder. The real recordings are checked in test_worldbank_recorded_data.py.
"""
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import indicator_catalog, worldbank as wb, worldbank_replay as replay
from app.database import Base, make_engine
from app.models import Country, CountryStatistic, Indicator, Source, SourceDataset
from app.seed import seed_reference_data
from worldbank_fake import FakeWorldBank

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import worldbank_pack  # noqa: E402

CODES = ("SH.DYN.MORT", "SP.POP.TOTL")
COUNTRIES = ["IN", "KE", "CD", "NA", "BR"]
TODAY = dt.date(2026, 12, 18)


def record(tmp_path, codes=CODES, countries=COUNTRIES, moved=None):
    """Run the loader against the simulated API with snapshots on (as `load-worldbank --snapshot-dir` does), then pack them."""
    engine = make_engine(f"sqlite:///{tmp_path}/live.db")
    Base.metadata.create_all(engine)
    fake = FakeWorldBank()
    client = wb.Client(fetch=fake.fetch, sleep=lambda s: None, pause=0)
    with Session(engine) as live:
        seed_reference_data(live)
        wb.load_worldbank(live, client, countries, entries=[indicator_catalog.BY_CODE[c] for c in codes],
                          from_year=2000, today=TODAY, snapshot_dir=tmp_path / "snap")
    for code, date in (moved or {}).items():                  # a series that was recorded on another day than the rest
        (tmp_path / "snap" / f"{code}-{TODAY}.json").rename(tmp_path / "snap" / f"{code}-{date}.json")
    manifest = worldbank_pack.pack(tmp_path / "snap", tmp_path / "packed")
    return engine, manifest, tmp_path / "packed"


def rows(engine):
    with Session(engine) as session:
        query = (select(Country.iso2, Indicator.code, CountryStatistic.reporting_year, CountryStatistic.value_numeric,
                        CountryStatistic.value_text, CountryStatistic.data_type, CountryStatistic.original_indicator_code,
                        CountryStatistic.verification_status)
                 .join(CountryStatistic, CountryStatistic.country_id == Country.country_id)
                 .join(Indicator, Indicator.indicator_id == CountryStatistic.indicator_id)
                 .order_by(Country.iso2, Indicator.code, CountryStatistic.reporting_year))
        return [tuple(r) for r in session.execute(query)]


def replayed(tmp_path, packed, countries=None):
    engine = make_engine(f"sqlite:///{tmp_path}/replayed.db")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_reference_data(session)
        report = replay.load_recorded(session, packed, countries)
    return engine, report


def test_replaying_the_recording_gives_exactly_the_database_of_the_live_load(tmp_path):
    live, manifest, packed = record(tmp_path)
    engine, report = replayed(tmp_path, packed, COUNTRIES)
    assert rows(engine) == rows(live)
    assert {r[1] for r in rows(live)} >= {wb.db_code("SH.DYN.MORT"), wb.db_code("SP.POP.TOTL"), "wb.region", "wb.income_group"}
    assert report.requests_made == 0 and sorted(report.indicators_loaded) == sorted(CODES)


def test_every_statistic_keeps_its_source_series_year_and_retrieval_date(tmp_path):
    _, _, packed = record(tmp_path)
    engine, _ = replayed(tmp_path, packed, COUNTRIES)
    with Session(engine) as session:
        statistic = session.scalars(select(CountryStatistic).join(Indicator, Indicator.indicator_id == CountryStatistic.indicator_id)
                                    .where(Indicator.code == wb.db_code("SP.POP.TOTL"))).first()
        dataset = session.get(SourceDataset, statistic.dataset_id)
        source = session.get(Source, dataset.source_id)
        assert statistic.reporting_year and statistic.original_indicator_code == "SP.POP.TOTL"
        assert dataset.retrieval_date == TODAY and source.name.lower().startswith("world bank")
        assert dataset.dataset_url and statistic.verification_status != "verified"


def test_countries_not_asked_for_are_not_loaded(tmp_path):
    _, _, packed = record(tmp_path)
    engine, _ = replayed(tmp_path, packed, ["KE"])
    assert {r[0] for r in rows(engine)} == {"KE"}


def test_the_replay_never_invents_a_series_or_a_country(tmp_path):
    _, _, packed = record(tmp_path)
    client = replay.ReplayClient(packed)
    with pytest.raises(wb.WorldBankError):
        client.get("indicators/NY.GNP.PCAP.CD")
    with pytest.raises(wb.WorldBankError):
        client.get_all("country/KEN/indicator/NY.GNP.PCAP.CD", date="2000:2026")
    assert client.get_all("country/XXX/indicator/SP.POP.TOTL", date="2000:2026")[1] == []
    assert client.get_all("country/KEN;IND/indicator/SP.POP.TOTL", date="2999:3000")[1] == []


def test_the_requested_years_and_countries_filter_the_recording(tmp_path):
    _, _, packed = record(tmp_path)
    client = replay.ReplayClient(packed)
    _, found = client.get_all("country/KEN/indicator/SP.POP.TOTL", date="2005:2010")
    assert found and {r["countryiso3code"] for r in found} == {"KEN"} and {int(r["date"]) for r in found} <= set(range(2005, 2011))


def test_a_changed_recording_is_refused(tmp_path):
    _, _, packed = record(tmp_path)
    target = next(packed.glob("SP.POP.TOTL-*.json.gz"))
    payloads = json.loads(gzip.decompress(target.read_bytes()))
    payloads[1][1][0]["value"] = 1
    target.write_bytes(gzip.compress(json.dumps(payloads).encode()))
    with pytest.raises(wb.LoaderError, match="checksum"):
        replay.ReplayClient(packed)


def test_a_missing_file_or_folder_is_refused(tmp_path):
    _, _, packed = record(tmp_path)
    next(packed.glob("SP.POP.TOTL-*.json.gz")).unlink()
    with pytest.raises(wb.LoaderError, match="missing"):
        replay.ReplayClient(packed)
    with pytest.raises(wb.LoaderError, match="No recorded"):
        replay.ReplayClient(tmp_path / "nothing-here")


def test_a_recorded_series_must_be_in_the_catalog(tmp_path):
    _, manifest, packed = record(tmp_path)
    manifest["files"]["ZZ.FAKE.CODE-2026-12-18.json.gz"] = {**next(iter(manifest["files"].values())), "code": "ZZ.FAKE.CODE", "retrieved": "2026-12-18"}
    (packed / "ZZ.FAKE.CODE-2026-12-18.json.gz").write_bytes(next(packed.glob("SP.POP.TOTL-*.json.gz")).read_bytes())
    manifest["files"]["ZZ.FAKE.CODE-2026-12-18.json.gz"]["sha256"] = __import__("hashlib").sha256((packed / "ZZ.FAKE.CODE-2026-12-18.json.gz").read_bytes()).hexdigest()
    (packed / replay.MANIFEST_NAME).write_text(json.dumps(manifest))
    engine = make_engine(f"sqlite:///{tmp_path}/x.db")
    Base.metadata.create_all(engine)
    with Session(engine) as session, pytest.raises(wb.LoaderError, match="not in the indicator catalog"):
        seed_reference_data(session)
        replay.load_recorded(session, packed)


def test_packing_is_repeatable_and_keeps_the_newest_recording_of_each_series(tmp_path):
    _, manifest, packed = record(tmp_path)
    first = {p.name: p.read_bytes() for p in packed.iterdir()}
    older = tmp_path / "snap" / "SP.POP.TOTL-2026-01-01.json"
    older.write_text("[]")                                   # an older, unusable recording must be ignored
    again = worldbank_pack.pack(tmp_path / "snap", tmp_path / "packed")
    assert {p.name: p.read_bytes() for p in packed.iterdir()} == first and again == manifest | {"packed_on": again["packed_on"]}


def test_packing_refuses_recordings_that_are_not_what_the_loader_expects(tmp_path):
    record(tmp_path)
    (tmp_path / "snap" / "SH.DYN.MORT-2026-12-19.json").write_text(json.dumps([[{"page": 1}, None]]))
    with pytest.raises(Exception):
        worldbank_pack.pack(tmp_path / "snap", tmp_path / "packed2")


def test_packing_needs_the_country_list(tmp_path):
    record(tmp_path)
    for p in (tmp_path / "snap").glob("countries-*"):
        p.unlink()
    with pytest.raises(SystemExit):
        worldbank_pack.pack(tmp_path / "snap", tmp_path / "packed3")


def test_each_series_keeps_the_day_it_was_recorded_on(tmp_path):
    _, manifest, packed = record(tmp_path, moved={"SP.POP.TOTL": "2026-12-20"})
    assert {e["code"]: e["retrieved"] for e in manifest["files"].values()} == {
        "countries": "2026-12-18", "SH.DYN.MORT": "2026-12-18", "SP.POP.TOTL": "2026-12-20"}
    engine, _ = replayed(tmp_path, packed, COUNTRIES)
    with Session(engine) as session:
        dates = {}
        for code in CODES:
            statistic = session.scalars(select(CountryStatistic).join(Indicator, Indicator.indicator_id == CountryStatistic.indicator_id)
                                        .where(Indicator.code == wb.db_code(code))).first()
            dates[code] = session.get(SourceDataset, statistic.dataset_id).retrieval_date
        assert dates == {"SH.DYN.MORT": dt.date(2026, 12, 18), "SP.POP.TOTL": dt.date(2026, 12, 20)}
        region = session.scalars(select(CountryStatistic).join(Indicator, Indicator.indicator_id == CountryStatistic.indicator_id)
                                 .where(Indicator.code == "wb.region")).first()
        assert session.get(SourceDataset, region.dataset_id).retrieval_date == dt.date(2026, 12, 18)
