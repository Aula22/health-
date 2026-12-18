# Third-party notices

| Component | Use | License |
|---|---|---|
| [globe.gl](https://globe.gl) 2.46.2 and its dependencies (three.js, three-globe, d3 modules and others) | The interactive globe, vendored as `frontend/vendor/globe.gl.min.js` | MIT, ISC and other permissive licenses; full texts in `frontend/third-party-notices.txt`, which the site serves |
| [Natural Earth](https://www.naturalearthdata.com) 110 m admin-0 boundaries, via `world-atlas` 2.0.2 | Country shapes on the globe | Public domain (package under ISC) |
| `topojson-client` 3.1.0 | Build-time conversion of the boundaries | ISC |
| [pycountry](https://pypi.org/project/pycountry/) | ISO 3166-1 country list used to seed the database (server side, not sent to visitors) | LGPL-2.1 |
| FastAPI, SQLAlchemy, PyMySQL, pydantic, uvicorn, Alembic (database migrations), argon2-cffi | Backend | MIT / BSD / MPL, see each package |
| [axe-core](https://github.com/dequelabs/axe-core) | Used only by the automated accessibility tests (`tools/package.json`); not part of the site and not shipped | MPL 2.0 |
| [World Bank Open Data](https://data.worldbank.org/) (World Development Indicators and other World Bank datasets) | Country statistics, once loaded with `python -m app.cli load-worldbank` | CC BY 4.0 unless a dataset says otherwise; some datasets carry third-party terms named in each series' record. Terms: <https://data.worldbank.org/summary-terms-of-use>. No figure has been loaded yet; the World Bank has not endorsed this site. See `docs/DATA_SOURCES.md` |
| Wikimedia Commons photographs | Intro photographs, when added | Per photo (for example CC BY 2.0, CC BY-SA 4.0, public domain); credit and license are displayed with each photograph and stored in the database |

The Blue Marble globe texture that ships with some three-globe examples is deliberately **not** used because its provenance was not verified.

Regenerate the globe notices with `python tools/build_notices.py` after upgrading libraries.
