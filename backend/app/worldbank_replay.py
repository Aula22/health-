"""Load World Bank statistics from recorded API answers instead of the live API.

`python -m app.cli load-worldbank --snapshot-dir DIR` saves every raw answer it gets. `tools/worldbank_pack.py` packs those answers
(compressed, with a checksum for each file) into `data/worldbank/`, which is committed. The public website is built from that folder:
the build needs no network, the numbers are exactly the ones the World Bank returned on the recorded date, and each one still
goes through the same loader code (`load_worldbank`) with the same checks, units, definitions, source and retrieval date.

`ReplayClient` has the methods the loader calls on the live clients (`get` and `get_all` for the v2 API, `fetch` for Data360) and answers them from the recording.
It never invents a value: a country or series that was not recorded simply returns nothing.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
from pathlib import Path

from . import worldbank
from .worldbank import LoaderError, WorldBankError, split_payload

MANIFEST_NAME = "MANIFEST.json"
_SERIES_PATH = re.compile(r"^country/([A-Za-z;]+)/indicator/([A-Za-z0-9._]+)$")
_COUNTRY_PATH = re.compile(r"^country/([A-Za-z;]+)$")


def read_recording(path: Path) -> list:
    return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))


class ReplayClient:
    requests_made = 0  # nothing is ever requested

    def __init__(self, directory: Path):
        manifest_path = directory / MANIFEST_NAME
        if not manifest_path.is_file():
            raise LoaderError(f"No recorded World Bank answers in {directory} (there is no {MANIFEST_NAME})")
        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self._series: dict[str, list | dict] = {}
        self.apis: dict[str, str] = {}                     # where each series' figures were read from: "v2" or "data360"
        self._countries: list = []
        self.dates: dict[str, dt.date] = {}
        for name, entry in self.manifest["files"].items():
            path = directory / name
            if not path.is_file():
                raise LoaderError(f"{name} is listed in {MANIFEST_NAME} but is missing")
            if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                raise LoaderError(f"{name} does not match its recorded checksum: the recording was changed after it was made")
            payloads = read_recording(path)
            if name.startswith("countries-"):
                self._countries = payloads
            else:
                self._series[entry["code"]] = payloads
                self.apis[entry["code"]] = entry.get("api", "v2")
                self.dates[entry["code"]] = dt.date.fromisoformat(entry["retrieved"])
        self.countries_date = dt.date.fromisoformat(self.manifest["countries_retrieved"])
        self.from_year = int(self.manifest["from_year"])

    @property
    def codes(self) -> list[str]:
        return sorted(self._series)

    def get(self, path: str, **params):
        match = re.fullmatch(r"indicators/([A-Za-z0-9._]+)", path.strip("/"))
        if match and match.group(1) in self._series:
            recorded = self._series[match.group(1)]
            if isinstance(recorded, dict) and recorded.get("indicator_meta") is None:
                raise worldbank.FetchError("the v2 description was not available when this series was recorded")   # Data360 describes it then
            return recorded["indicator_meta"] if isinstance(recorded, dict) else recorded[0]   # the series description
        raise WorldBankError("this series was not recorded")

    def fetch(self, code: str, from_year: int, to_year: int) -> tuple[dict, list]:
        """The Data360 side (what worldbank.Data360.fetch gives for a live call): the recorded metadata answer and data pages."""
        recorded = self._series.get(code)
        if self.apis.get(code) != "data360" or not isinstance(recorded, dict):
            raise WorldBankError("this series was not recorded from Data360")
        return recorded["data360_metadata"], recorded["data360_pages"]   # the loader keeps the years asked for

    def get_all(self, path: str, per_page: int = 1000, max_pages: int = 200, **params) -> tuple[list, list]:
        path = path.strip("/")
        series = _SERIES_PATH.match(path)
        if series:
            wanted = {c.upper() for c in series.group(1).split(";")}
            code = series.group(2)
            if code not in self._series:
                raise WorldBankError("this series was not recorded")
            if self.apis[code] != "v2":
                raise WorldBankError("this series was recorded from Data360, not from the v2 API")
            first, last = _year_range(params.get("date"))
            pages = self._series[code][1:]
            rows = []
            for page in pages:
                for row in split_payload(page)[1]:
                    year = str(row.get("date", "")) if isinstance(row, dict) else ""
                    if (isinstance(row, dict) and str(row.get("countryiso3code", "")).upper() in wanted
                            and year.isdigit() and first <= int(year) <= last):
                        rows.append(row)
            return pages, rows
        countries = _COUNTRY_PATH.match(path)
        if countries:
            wanted = {c.upper() for c in countries.group(1).split(";")}
            rows = [row for page in self._countries for row in split_payload(page)[1]
                    if isinstance(row, dict) and str(row.get("id", "")).upper() in wanted]
            return self._countries, rows
        raise WorldBankError("this request was not recorded")


def _year_range(date_param) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{4}):(\d{4})", str(date_param or ""))
    return (int(match.group(1)), int(match.group(2))) if match else (0, 9999)


def load_recorded(session, directory: Path, countries=None) -> "worldbank.LoadReport":
    """Load everything in the recording into `session`. Each series keeps the retrieval date it was recorded on."""
    client = ReplayClient(directory)
    # the region and income group were recorded once; every series then keeps the date it was recorded on
    combined = worldbank.load_worldbank(session, client, countries, entries=[], from_year=client.from_year, today=client.countries_date)
    for code, date in sorted(client.dates.items(), key=lambda item: (item[1], item[0])):
        entry = next((e for e in worldbank.CATALOG if e.code == code), None)
        if entry is None:
            raise LoaderError(f"{code} is recorded but is not in the indicator catalog")
        api = client.apis[code]
        report = worldbank.load_worldbank(session, client, countries, entries=[entry], from_year=client.from_year, today=date,
                                          country_facts=False, api=api, data360=client if api == "data360" else None)
        combined.indicators_loaded += report.indicators_loaded
        combined.indicators_skipped.update(report.indicators_skipped)
        for name in ("statistics_added", "statistics_updated", "statistics_unchanged", "null_values_skipped",
                     "malformed_rows_skipped", "rows_for_unknown_countries"):
            setattr(combined, name, getattr(combined, name) + getattr(report, name))
        combined.stopped_early = combined.stopped_early or report.stopped_early
    return combined
