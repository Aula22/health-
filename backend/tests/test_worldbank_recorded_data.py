"""The committed World Bank recordings in data/worldbank/ (the real API answers the public website is built from).

These tests never touch the network. They check that the recording is intact, that it is not simulated data, and that the numbers
the website would show are the numbers in the recording.
"""
import gzip
import hashlib
import json
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import indicator_catalog, worldbank as wb, worldbank_replay as replay
from app.database import Base, make_engine
from app.models import Country, CountryStatistic, Indicator
from app.seed import seed_reference_data

FOLDER = Path(__file__).resolve().parents[2] / "data" / "worldbank"
pytestmark = pytest.mark.skipif(not (FOLDER / replay.MANIFEST_NAME).is_file(), reason="no World Bank recording is committed")


def manifest():
    return json.loads((FOLDER / replay.MANIFEST_NAME).read_text(encoding="utf-8"))


def test_every_recorded_file_is_listed_and_matches_its_checksum():
    listed = manifest()["files"]
    assert sorted(listed) == sorted(p.name for p in FOLDER.glob("*.json.gz"))
    for name, entry in listed.items():
        data = (FOLDER / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"] and len(data) == entry["bytes"]


def test_the_recording_comes_from_the_real_api_and_holds_no_test_fixture():
    assert manifest()["source"] == "https://api.worldbank.org/v2"
    for name in manifest()["files"]:
        text = gzip.decompress((FOLDER / name).read_bytes()).decode("utf-8")
        assert "TEST FIXTURE" not in text and "example.org" not in text.lower()


def description_of(client, code):
    """The series description the loader would use: the v2 one if it was recorded, else the one Data360 gave."""
    try:
        return wb.parse_indicator_meta(client.get(f"indicators/{code}"), code)
    except wb.FetchError:
        return wb.parse_data360_meta(client.fetch(code, 2000, 2026)[0], code).as_indicator_meta(code)


def test_every_recorded_series_is_in_the_catalog_with_the_world_banks_own_definition():
    codes = [e["code"] for n, e in manifest()["files"].items() if e["code"] != "countries"]
    assert codes and set(codes) <= {e.code for e in indicator_catalog.CATALOG}
    client = replay.ReplayClient(FOLDER)
    for code in codes:
        meta = description_of(client, code)
        assert meta.definition and len(meta.definition) > 20 and meta.name


def test_every_series_says_which_route_it_came_from_and_data360_series_carry_their_release():
    client = replay.ReplayClient(FOLDER)
    assert set(client.apis.values()) <= {"v2", "data360"} and client.apis
    for code, api in client.apis.items():
        if api == "data360":
            meta, pages = client.fetch(code, 2000, 2026)
            assert wb.parse_data360_meta(meta, code).version_date is not None and pages


def test_the_loaded_numbers_are_exactly_the_recorded_numbers(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path}/r.db")
    Base.metadata.create_all(engine)
    client = replay.ReplayClient(FOLDER)
    first = manifest()["from_year"]
    with Session(engine) as session:
        seed_reference_data(session)
        report = replay.load_recorded(session, FOLDER)
        assert report.requests_made == 0 and not report.indicators_skipped and not report.stopped_early
        everyone = {c.iso3 for c in session.scalars(select(Country))}
        checked = 0
        for code in client.codes:
            if client.apis[code] == "data360":
                observed = wb.parse_data360_rows(client.fetch(code, first, 2026)[1], None, first, 2026)
            else:
                _, found = client.get_all("country/" + ";".join(sorted(everyone)) + f"/indicator/{code}", date=f"{first}:2026")
                observed = wb.parse_observations(found)
            observed = [o for o in observed if o.iso3 in everyone]
            assert observed, code
            stored = {(r.iso3, r.year): r.value for r in (
                type("Row", (), {"iso3": i3, "year": y, "value": v}) for i3, y, v in session.execute(
                    select(Country.iso3, CountryStatistic.reporting_year, CountryStatistic.value_numeric)
                    .join(CountryStatistic, CountryStatistic.country_id == Country.country_id)
                    .join(Indicator, Indicator.indicator_id == CountryStatistic.indicator_id)
                    .where(Indicator.code == wb.db_code(code))))}
            # every recorded figure is stored as recorded (the loader keeps six decimals and drops floating-point noise only)
            assert {(o.iso3, o.year): o.value for o in observed} == {k: Decimal(v) for k, v in stored.items()}, code
            checked += len(observed)
        assert checked > 50000
        assert session.scalar(select(func.count()).select_from(CountryStatistic)) > 50000
