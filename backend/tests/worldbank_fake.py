"""A simulated World Bank Indicators API for tests.

EVERY NUMBER, NAME OF A SERIES' DEFINITION AND ORGANISATION HERE IS A TEST FIXTURE. These are not real
statistics and must never be loaded into a real database. Only the *shape* of the responses is meant to
match the World Bank's documented API:

* every successful call returns [header, rows], the header holding page, pages, per_page, total,
  sourceid and lastupdated;
* observation rows carry indicator{id,value}, country{id (ISO2),value}, countryiso3code, date (string),
  value (number or null), unit, obs_status, decimal;
* the API pads every year of the requested range with null;
* country rows carry id (ISO3), iso2Code, name, region{id,iso2code,value}, incomeLevel{...};
* aggregates (e.g. "World") are listed with region id "NA";
* errors arrive as [{"message": [{"id", "key", "value"}]}]. (The exact wording of that message is an
  assumption; the loader only relies on the "message" key.)
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

LAST_UPDATED = "2026-07-01"

# iso3: (iso2, name, region id, region, income id, income group)
COUNTRIES = {
    "IND": ("IN", "India", "SAS", "South Asia", "LMC", "Lower middle income"),
    "KEN": ("KE", "Kenya", "SSF", "Sub-Saharan Africa", "LMC", "Lower middle income"),
    "COD": ("CD", "Congo, Dem. Rep.", "SSF", "Sub-Saharan Africa", "LIC", "Low income"),
    # Namibia's ISO 3166-1 alpha-2 code is the two letters "NA", which is also the World Bank's marker for aggregates.
    "NAM": ("NA", "Namibia", "SSF", "Sub-Saharan Africa", "UMC", "Upper middle income"),
    "BRA": ("BR", "Brazil", "LCN", "Latin America & Caribbean", "UMC", "Upper middle income"),
}

# code: (name as the API words it, sourceNote, sourceOrganization)
INDICATORS = {
    "SH.DYN.MORT": ("Mortality rate, under-5 (per 1,000 live births)",
                    "TEST FIXTURE definition of under-five mortality.", "TEST FIXTURE organisation A"),
    "SH.STA.MMRT": ("Maternal mortality ratio (modeled estimate, per 100,000 live births)",
                    "TEST FIXTURE definition of maternal mortality.", "TEST FIXTURE organisation B"),
    "SP.POP.TOTL": ("Population, total", "TEST FIXTURE definition of population.", "TEST FIXTURE organisation C"),
    "SI.POV.DDAY": ("Poverty headcount ratio at $3.00 a day (2021 PPP) (% of population)",
                    "TEST FIXTURE definition of poverty.", "TEST FIXTURE organisation D"),
    "SE.PRM.CMPT.ZS": ("Primary completion rate, total (% of relevant age group)", "", "TEST FIXTURE organisation E"),
}

# (iso3, code): {year: value}. Invented numbers, deliberately easy to recognise.
SERIES = {
    ("IND", "SH.DYN.MORT"): {2000: 111.1, 2010: 77.7, 2022: 33.3},
    ("KEN", "SH.DYN.MORT"): {2000: 122.2, 2022: 44.4},
    ("COD", "SH.DYN.MORT"): {2001: 133.3},
    ("NAM", "SH.DYN.MORT"): {2022: 55.5},
    ("IND", "SH.STA.MMRT"): {2015: 200.0, 2020: 150.0},
    ("KEN", "SH.STA.MMRT"): {2020: 300.0},
    ("IND", "SP.POP.TOTL"): {2022: 1_000_000_007, 2023: 1_000_000_008},
    ("KEN", "SP.POP.TOTL"): {2023: 50_000_001},
    ("IND", "SI.POV.DDAY"): {2011: 25.5, 2021: 12.5},
    ("KEN", "SI.POV.DDAY"): {2015: 30.5},
    ("IND", "SE.PRM.CMPT.ZS"): {2020: 90.0},
}


def error_payload(key="Invalid value", value="The provided parameter value is not valid", code="120"):
    return [{"message": [{"id": code, "key": key, "value": value}]}]


class FakeWorldBank:
    def __init__(self):
        self.series = {k: dict(v) for k, v in SERIES.items()}
        self.indicators = dict(INDICATORS)
        self.countries = dict(COUNTRIES)
        self.requests: list[tuple[str, dict]] = []
        self.user_agents: list[str] = []
        self.reject_codes: set[str] = set()  # any list containing one of these gets an error message
        self.silent_missing: set[str] = set()  # accepted but absent from the answer
        self.fail_with_status: dict[str, int] = {}  # indicator code -> HTTP status for its data call
        self.rate_limit_first = 0
        self.last_updated = LAST_UPDATED

    # -- plumbing ---------------------------------------------------------------------------------
    def fetch(self, url: str, headers: dict, timeout: float):
        self.user_agents.append(headers.get("User-Agent", ""))
        status, body = self.respond(urlsplit(url).path, parse_qs(urlsplit(url).query))
        return status, body

    def respond(self, path: str, query: dict) -> tuple[int, bytes]:
        self.requests.append((path, {k: v[0] for k, v in query.items()}))
        if self.rate_limit_first > 0:
            self.rate_limit_first -= 1
            return 429, b"slow down"
        route = path.split("/v2/", 1)[-1].strip("/")
        per_page, page = int(query.get("per_page", ["50"])[0]), int(query.get("page", ["1"])[0])
        if (m := re.fullmatch(r"country/([^/]+)/indicator/([^/]+)", route)):
            status, payload = self._observations(m.group(1), m.group(2), query.get("date", [""])[0], per_page, page)
        elif (m := re.fullmatch(r"indicators?/([^/]+)", route)):
            status, payload = self._indicator(m.group(1))
        elif (m := re.fullmatch(r"country/([^/]+)", route)):
            status, payload = self._countries(m.group(1), per_page, page)
        else:
            status, payload = 404, error_payload("Invalid format", "The requested resource was not found", "175")
        return status, json.dumps(payload).encode()

    # -- routes -----------------------------------------------------------------------------------
    def _header(self, total, per_page, page):
        pages = max(1, -(-total // per_page)) if total else 0
        return {"page": page, "pages": pages, "per_page": per_page, "total": total,
                "sourceid": "2", "lastupdated": self.last_updated}

    def _codes(self, text):
        return [c.upper() for c in text.split(";") if c]

    def _bad(self, codes):
        return any(c in self.reject_codes for c in codes)

    def _countries(self, codes_text, per_page, page):
        codes = self._codes(codes_text)
        if self._bad(codes):
            return 200, error_payload()
        rows = []
        for iso3 in codes:
            if iso3 in self.silent_missing or iso3 not in self.countries:
                continue
            iso2, name, region_id, region, income_id, income = self.countries[iso3]
            rows.append({"id": iso3, "iso2Code": iso2, "name": name,
                         "region": {"id": region_id, "iso2code": "XX", "value": region},
                         "adminregion": {"id": "", "iso2code": "", "value": ""},
                         "incomeLevel": {"id": income_id, "iso2code": "XX", "value": income},
                         "lendingType": {"id": "IDX", "iso2code": "XX", "value": "IDA"},
                         "capitalCity": "Test City", "longitude": "0", "latitude": "0"})
        if "WLD" in codes:
            rows.append({"id": "WLD", "iso2Code": "1W", "name": "World",
                         "region": {"id": "NA", "iso2code": "NA", "value": "Aggregates"},
                         "incomeLevel": {"id": "NA", "iso2code": "NA", "value": "Aggregates"}})
        window = rows[(page - 1) * per_page: page * per_page]
        return 200, [self._header(len(rows), per_page, page), window or None]

    def _indicator(self, code):
        code = code.upper()
        if code not in self.indicators:
            return 200, error_payload("Invalid format", "The indicator was not found. It may have been deleted or archived.", "175")
        name, note, org = self.indicators[code]
        row = {"id": code, "name": name, "unit": "", "source": {"id": "2", "value": "World Development Indicators"},
               "sourceNote": note, "sourceOrganization": org, "topics": [{"id": "8", "value": "Health"}]}
        return 200, [self._header(1, 50, 1), [row]]

    def _observations(self, codes_text, code, date, per_page, page):
        codes, code = self._codes(codes_text), code.upper()
        if code in self.fail_with_status:
            return self.fail_with_status[code], {}
        if self._bad(codes):
            return 200, error_payload()
        if code not in self.indicators:
            return 200, error_payload("Invalid format", "The indicator was not found. It may have been deleted or archived.", "175")
        first, last = (int(x) for x in date.split(":"))
        rows = []
        for iso3 in codes:
            if iso3 in self.silent_missing or iso3 not in self.countries:
                continue
            values = self.series.get((iso3, code), {})
            for year in range(last, first - 1, -1):  # the API lists newest first and pads every year
                rows.append({"indicator": {"id": code, "value": self.indicators[code][0]},
                             "country": {"id": self.countries[iso3][0], "value": self.countries[iso3][1]},
                             "countryiso3code": iso3, "date": str(year), "value": values.get(year),
                             "unit": "", "obs_status": "", "decimal": 1})
        window = rows[(page - 1) * per_page: page * per_page]
        return 200, [self._header(len(rows), per_page, page), window or None]


class LocalServer:
    """The same fake behind a real HTTP socket, so urllib and URL building are exercised for real."""

    def __init__(self, fake: FakeWorldBank):
        outer = fake

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.user_agents.append(self.headers.get("User-Agent", ""))
                parts = urlsplit(self.path)
                status, body = outer.respond(parts.path, parse_qs(parts.query))
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/v2"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def load_into(session, fake=None, countries=("IN", "KE", "CD", "NA", "BR"),
              codes=("SH.DYN.MORT", "SH.STA.MMRT", "SP.POP.TOTL", "SI.POV.DDAY"), today=None):
    """Run the real loader against the simulated API. Test databases only: the numbers are invented."""
    import datetime as dt

    from app import indicator_catalog, worldbank

    fake = fake or FakeWorldBank()
    client = worldbank.Client(fetch=fake.fetch, sleep=lambda s: None, pause=0)
    entries = [indicator_catalog.BY_CODE[c] for c in codes]
    worldbank.load_worldbank(session, client, list(countries), entries=entries, today=today or dt.date(2026, 12, 18))
    return fake
