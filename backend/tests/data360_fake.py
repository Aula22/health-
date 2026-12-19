"""A simulated World Bank Data360 service for tests, built on the invented series in worldbank_fake.py.

EVERY NUMBER HERE IS A TEST FIXTURE (the same invented ones). Only the SHAPE follows what the real service returned when it was tried
in December 2026: `GET /data?DATABASE_ID=WB_WDI&INDICATOR=WB_WDI_X&timePeriodFrom=..&timePeriodTo=..&skip=..` answers {"count", "value": [rows]}
with at most a page of rows (the real page is 1000), each row holding REF_AREA (ISO 3), TIME_PERIOD (a year as text), OBS_VALUE (a number as
text) and the breakdown fields SEX, AGE, URBANISATION (all "_T" for a national total); and `POST /metadata` with a search query answers
{"value": [{"series_description": {...}}]} (an empty list for a series it does not hold).
"""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlsplit

from worldbank_fake import COUNTRIES, INDICATORS, SERIES

VERSION_DATE = "2026-07-01"
NOT_CARRIED = {"SI.POV.DDAY"}      # Data360 does not hold this one in the simulation


def row(iso3, code, year, value, **overrides):
    base = {"AGG_METHOD": "_Z", "UNIT_TYPE": None, "DECIMALS": "2", "DATABASE_ID": "WB_WDI", "TIME_FORMAT": "P1Y", "COMMENT_TS": None,
            "COMMENT_OBS": None, "UNIT_MULT": 0, "OBS_STATUS": "A", "DATA_SOURCE": None, "OBS_CONF": "PU", "FREQ": "A",
            "REF_AREA": iso3, "INDICATOR": "WB_WDI_" + code.replace(".", "_"), "SEX": "_T", "AGE": "_T", "URBANISATION": "_T",
            "UNIT_MEASURE": "PS", "COMP_BREAKDOWN_1": "_Z", "COMP_BREAKDOWN_2": "_Z", "COMP_BREAKDOWN_3": "_Z",
            "TIME_PERIOD": str(year), "OBS_VALUE": str(value)}
    return base | overrides


class Data360Fake:
    def __init__(self, page_size: int = 3, with_oddities: bool = True):
        self.page_size = page_size
        self.with_oddities = with_oddities
        self.calls: list[dict] = []
        self.fail_data_with_status: int | None = None

    def rows_for(self, code: str) -> list[dict]:
        rows = [row(iso3, c, year, value) for (iso3, c), by_year in SERIES.items() if c == code for year, value in by_year.items()]
        if self.with_oddities and rows:
            rows += [
                row("WLD", code, 2010, 1.5),                                       # an aggregate, not a country
                row("IND", code, 2010, 9.9, SEX="F"),                              # a breakdown, not the national total
                row("IND", code, 2011, 9.9, UNIT_MULT=3),                          # a scaled value: never converted
                row("IND", code, 2012, "not a number"),                            # not a number
                row("IND", code, 2013, ""),                                        # no value
                row("IND", code, "20x4", 5.5),                                     # not a year
            ]
        return rows

    def fetch(self, url: str, headers: dict, timeout: float, body: bytes | None = None):
        parts, query = urlsplit(url), {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        route = parts.path.split("/data360/", 1)[-1].strip("/")
        self.calls.append({"method": "POST" if body is not None else "GET", "route": route, "query": query, "headers": dict(headers),
                           "body": json.loads(body) if body else None})
        if route == "data" and body is None:
            if self.fail_data_with_status:
                return self.fail_data_with_status, b"gateway trouble"
            indicator = query.get("INDICATOR", "")
            code = next((c for c in INDICATORS if "WB_WDI_" + c.replace(".", "_") == indicator and c not in NOT_CARRIED), None)
            every = self.rows_for(code) if code else []
            first, last = int(query.get("timePeriodFrom", 0)), int(query.get("timePeriodTo", 9999))
            every = [r for r in every if not r["TIME_PERIOD"].isdigit() or first <= int(r["TIME_PERIOD"]) <= last]
            skip = int(query.get("skip", 0))
            return 200, json.dumps({"count": len(every), "value": every[skip:skip + self.page_size]}).encode()
        if route == "metadata" and body is not None:
            wanted = re.search(r"idno eq '([^']*)'", json.loads(body).get("query", ""))
            found = [c for c in INDICATORS if wanted and "WB_WDI_" + c.replace(".", "_") == wanted.group(1) and c not in NOT_CARRIED]
            value = [{"@search.score": 1.0, "series_description": {
                "idno": "WB_WDI_" + c.replace(".", "_"), "name": INDICATORS[c][0], "database_id": "WB_WDI", "measurement_unit": "Unit",
                "definition_long": INDICATORS[c][1].replace("definition", "Data360 definition"),
                "authoring_entity": [{"name": None, "affiliation": INDICATORS[c][2] + " (via Data360)"}],
                "version_statement": {"version": None, "version_date": VERSION_DATE},
                "license": [{"name": "CC BY-4.0", "uri": "https://creativecommons.org/licenses/by/4.0/"}]}} for c in found]
            return 200, json.dumps({"@odata.count": len(value), "value": value}).encode()
        return 404, b"{}"
