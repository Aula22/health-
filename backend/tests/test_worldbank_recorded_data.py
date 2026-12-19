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


def test_every_recorded_series_is_in_the_catalog_with_the_worlds_banks_own_definition():
    codes = [e["code"] for n, e in manifest()["files"].items() if e["code"] != "countries"]
    assert codes and set(codes) <= {e.code for e in indicator_catalog.CATALOG}
    client = replay.ReplayClient(FOLDER)
    for code in codes:
        meta = wb.parse_indicator_meta(client.get(f"indicators/{code}"), code)
        assert meta.definition and len(meta.definition) > 20


def test_the_loaded_numbers_are_exactly_the_recorded_numbers(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path}/r.db")
    Base.metadata.create_all(engine)
    client = replay.ReplayClient(FOLDER)
    with Session(engine) as session:
        seed_reference_data(session)
        report = replay.load_recorded(session, FOLDER)
        assert report.requests_made == 0 and not report.indicators_skipped and not report.stopped_early
        checked = 0
        for code in client.codes:
            first = manifest()["from_year"]
            _, found = client.get_all("country/" + ";".join(sorted({c.iso3 for c in session.scalars(select(Country))})) + f"/indicator/{code}", date=f"{first}:2026")
            for row in found[::97]:                                   # a spread of rows from every series
                if row.get("value") is None:
                    continue
                stored = session.scalars(select(CountryStatistic).join(Country, Country.country_id == CountryStatistic.country_id)
                                         .join(Indicator, Indicator.indicator_id == CountryStatistic.indicator_id)
                                         .where(Country.iso3 == row["countryiso3code"], Indicator.code == wb.db_code(code),
                                                CountryStatistic.reporting_year == int(row["date"]))).one()
                # the loader keeps six decimal places (it only removes floating-point noise, see parse_observations)
                assert Decimal(stored.value_numeric) == Decimal(str(row["value"])).quantize(Decimal("0.000001"), rounding=ROUND_HALF_EVEN)
                checked += 1
        assert checked > 20
        assert session.scalar(select(func.count()).select_from(CountryStatistic)) > 1000
