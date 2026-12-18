# Global Awareness

*Global Awareness towards causes that matter.*

A website that helps people understand healthcare inequality and humanitarian challenges around the world, with every statistic traced to its source. **Status: Phase 3 (country profiles, charts and comparison) built and tested against a simulated data feed; real World Bank data is not loaded yet because the sandbox cannot reach the World Bank API (see `docs/DATA_SOURCES.md`).** See `docs/ARCHITECTURE.md` for the design and `docs/MEDIA_POLICY.md` for how photographs are sourced and approved.

## What works
- Eight responsive, accessible pages: Home, Explore Countries, Country profile, Compare countries, Global Issues, Ways to Help, Community, About.
- Live country list (249 ISO countries and territories) with accent-insensitive search by name or ISO code, letter navigation, and shareable `?q=` links.
- Country profile pages that show identity facts and say that no data is loaded for anything not yet sourced.
- The source registry (7 approved sources, 8 pending review) listed on the About page from the database.
- MySQL-compatible schema with sources, datasets, indicators, statistics and media tables and enforced rules.
- **Phase 2:** a turning 3D globe on the home page (drag, scroll or pinch, click a country to open its profile) with on-screen and keyboard controls, plus a country finder and search that do everything the globe does. Without WebGL, with a failed download or in data-saver mode the page says so and the finder still works.
- **Phase 2:** a first-visit intro: an automatic tour in which the globe makes one full 360° turn, credited photographs of living conditions, pollution and health challenges appear on it (once a person has approved them), and the page then fades to the normal home screen. It can be skipped, paused and replayed, and is shown once.
- **Phase 2:** a photo pipeline that only ever shows images whose license and creator were re-verified against Wikimedia Commons and that a named person has reviewed.
- **Phase 3:** a World Bank data loader (`python -m app.cli load-worldbank`) for 29 World Development Indicators series, with the source, definition, retrieval date and a link stored with every figure; figures are never labelled "observed" and never marked verified automatically.
- **Phase 3:** country profiles in the manual's eight sections (A to H): clickable and expandable indicator cards, value / year / type of figure / old-data badges, change over time, a chart for each series with at least two years (stored years only, dashed lines across gaps, a table alternative and a text description), filters (hide missing or old data), a progress summary, conflicts between sources explained, and "no approved data loaded" notices instead of gaps filled with guesses.
- **Phase 3:** a comparison tool for 2 to 5 countries on one numeric measure, with caveats for missing data, different years, old data, different types of figure and different sources, and with the same-year values when there are any.
- **Phase 3:** a "Licences and credit" section on the About page for World Bank data (CC BY 4.0).

## What is not built yet
Real statistics: the loader and the pages are built, but **no real figure has been loaded yet** (the World Bank API host is blocked in the development sandbox; every number seen in the tests is an invented, labelled test fixture). Topics with no approved series yet (rare diseases, neglected tropical diseases, humanitarian analysis) show a notice. Also not built: charity directory (Phase 4), community and accounts (5). Those pages are honest placeholders marked "In development", with no forms.

## Run it locally
Requires Python 3.12+.
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env              # defaults to a local SQLite file
python -m app.cli init-db         # create tables
python -m app.cli seed            # countries and source registry
uvicorn app.main:create_app --factory --reload
# open http://127.0.0.1:8000
```

### Using MySQL (the intended production database)
```sql
CREATE DATABASE global_awareness CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'ga_app'@'%' IDENTIFIED BY '<strong password>';
GRANT SELECT ON global_awareness.* TO 'ga_app'@'%';   -- the public API only reads
```
Create tables with a separate admin account (`docs/schema_mysql.sql` or `python -m app.cli init-db`), then set `GA_DATABASE_URL=mysql+pymysql://ga_app:<password>@host:3306/global_awareness?charset=utf8mb4`. Requires MySQL 8.0.13+ or MariaDB 10.5+.

## Loading World Bank data (needs internet access to api.worldbank.org)
```bash
cd backend
python -m app.cli load-worldbank --contact you@example.org               # India, Kenya, DR Congo, Bangladesh, Nigeria
python -m app.cli load-worldbank --contact you@example.org --countries all
```
Use a real database, never a test database. Loaded profiles move to "in review"; a person must check them. Terms, what is assumed about the API and what is still to verify live are in `docs/DATA_SOURCES.md`.

## Intro photographs (needs internet access to Wikimedia Commons)
Three photographs (a coal-plant sunrise and a polluted canal in India, and a NASA satellite view of Delhi haze) are bundled and pre-approved after a visual review, so a fresh `python -m app.cli load-media` shows them in the intro tour. All three are in India, so the tour rests on India three times; a worldwide tour needs approved photographs from more countries. To add more, from a machine that can reach `commons.wikimedia.org`, `upload.wikimedia.org` and `thumb.wikimedia.org`:
```bash
python tools/fetch_media.py --contact you@example.org    # verifies license and creator live, then downloads
cd backend
python -m app.cli load-media                             # records them (not yet approved)
python ../tools/media_contact_sheet.py                   # open data/review/contact-sheet.html and look at each photo
python -m app.cli approve-media SLUG --reviewer "Your name" --people none
python -m app.cli approve-media SLUG --reviewer "Your name" --people adults --consent-evidence "where the written consent is recorded"
python -m app.cli list-media                             # status of every photo
python -m app.cli unapprove-media SLUG                   # take one down at once
```
Without any approved photo the intro is one plain turn of the globe under the tagline. Photographs showing identifiable people (above all children) are never approved without documented consent. Details, candidates and exclusions are in `docs/MEDIA_POLICY.md`.

## Tests
```bash
cd backend
pytest                      # database, API and static-page tests (about 2 s)
pytest ../tests/e2e         # real-browser tests (needs: playwright install chromium)
# Same suites against MySQL/MariaDB:
GA_TEST_DATABASE_URL='mysql+pymysql://user:pass@127.0.0.1/testdb?charset=utf8mb4' pytest
GA_E2E_DATABASE_URL='mysql+pymysql://user:pass@127.0.0.1/e2edb?charset=utf8mb4' pytest ../tests/e2e
```
Phase 3 results: 576 backend tests and 130 browser tests (706 in all), passing on SQLite and on MariaDB 10.11. The profile and comparison tests run against a database filled by the real loader from a **simulated** World Bank API (`backend/tests/worldbank_fake.py`), whose numbers are invented. The chart axis arithmetic is also tested in Node (`backend/tests/test_chart_axis.py`; skipped if Node is missing). The browser tests use software-rendered WebGL, so the full browser run takes a few minutes. Photo data in them is clearly labelled test fixtures. Test databases are dropped and recreated by the tests, so use dedicated ones.

## Rebuilding the globe data (only when upgrading libraries)
```bash
cd tools && npm install            # globe.gl, world-atlas, topojson-client (versions pinned in package.json)
cd .. && python tools/build_globe_data.py && python tools/build_notices.py
```
globe.gl injects a few style rules; if its CSS changes a browser test fails until `GLOBE_STYLE_HASHES` in `backend/app/main.py` is reviewed and updated.

## Editing text and pages
Edit `frontend/locales/en.json` (or the templates in `tools/build_pages.py`) and run `python tools/build_pages.py`. A test fails if the generated pages are out of date.

## Project layout
```
backend/app/        FastAPI app: models, routers, seed data, CLI
backend/tests/      database, API and static-page tests
frontend/           pages, css, js (chart.js is a small dependency-free SVG chart), locales
tests/e2e/          browser tests
data/               photo manifest and lock file
tools/              page generator, schema exporter, media fetch and review tools, globe data and notices builders
frontend/vendor/    globe.gl bundle (MIT); full licenses in frontend/third-party-notices.txt
docs/               architecture, data sources and licences, media policy, MySQL schema
```
