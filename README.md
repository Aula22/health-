# Global Awareness

*Global Awareness towards causes that matter.*

A website that helps people understand healthcare inequality and humanitarian challenges around the world, with every statistic traced to its source. **Status: Phase 4 (Ways to Help, the charity directory) built and tested, on top of Phase 3 (country profiles, charts and comparison). Real World Bank data is not loaded yet because the sandbox cannot reach the World Bank API (see `docs/DATA_SOURCES.md`), and no charity is marked verified: the two organizations in the directory are labelled "Official website identified" (see `docs/CHARITY_DIRECTORY.md`).** See `docs/ARCHITECTURE.md` for the design and `docs/MEDIA_POLICY.md` for how photographs are sourced and approved.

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
- **Phase 4:** the Ways to Help directory: filters by country, topic and label, cards with the organization's own mission page, programs and countries (only those its own pages name), a donation button that is only a link to the organization's own site with the host name shown, and a "What we checked" list. Labels say exactly what was done ("Official website identified" is not a verification); "Verified" needs seven recorded checks with evidence links and expires after a year. Anyone can anonymously report a broken link, outdated information or suspected fraud. Every country profile has a Ways to Help section. The site never collects donations.
- **Phase 4:** administrator commands (`org-import`, `org-list`, `org-check`, `org-status`, `reports-list`, `report-handle`, `audit-list`) with an audit log of every change.

## What is not built yet
Real statistics: the loader and the pages are built, but **no real figure has been loaded yet** (the World Bank API host is blocked in the development sandbox; every number seen in the tests is an invented, labelled test fixture). Topics with no approved series yet (rare diseases, neglected tropical diseases, humanitarian analysis) show a notice. Also not built: community and accounts (Phase 5) and an administrator web page (the directory is administered from the command line). The directory holds two real organizations read from their own pages (`data/organizations/`); no person has reviewed them yet and none is verified. Those pages are honest placeholders marked "In development", with no forms.

## Open it on your computer (quickest way)
Install Python 3.12 or newer from python.org, then:
- **Linux or Mac:** run `./start.sh` in a terminal (on a Mac you can also double-click `start.command`).
- **Windows:** double-click `start.bat`.

The first run installs the libraries (it needs an internet connection), creates a small local database, loads the two organizations in the Ways to Help directory, and prints the address to open, normally http://127.0.0.1:8000. Press Ctrl+C (or close the window) to stop it. `start.sh` has been tested on Linux only; `start.command` and `start.bat` were written but **not tested on a Mac or on Windows**. The site is not hosted anywhere yet (that is Phase 7), so this runs only on your own computer.

## Run it locally (step by step)
Requires Python 3.12+.
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env              # defaults to a local SQLite file
python -m app.cli init-db         # create tables
python -m app.cli seed            # countries and source registry
python -m app.cli org-import ../data/organizations/listings.json --reviewer "Your name"   # optional: the Ways to Help listings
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
Phase 4 results: 759 backend tests and 162 browser tests (921 in all), passing on SQLite and on MariaDB 10.11. Deliberate-breakage ("mutation") checks on the charity code (68) and on the directory page scripts (38) are all caught. The profile and comparison tests run against a database filled by the real loader from a **simulated** World Bank API (`backend/tests/worldbank_fake.py`), whose numbers are invented. The chart axis arithmetic is also tested in Node (`backend/tests/test_chart_axis.py`; skipped if Node is missing). The browser tests use software-rendered WebGL, so the full browser run takes a few minutes. Photo data and every organization in the directory tests are clearly labelled, invented test fixtures ("TEST FIXTURE …", addresses on example.org) that exist only inside the tests and are never loaded into a real database. Test databases are dropped and recreated by the tests, so use dedicated ones.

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
data/               photo manifest and lock file; organizations/ (real charity listings and their sources)
tools/              page generator, schema exporter, media fetch and review tools, globe data and notices builders
frontend/vendor/    globe.gl bundle (MIT); full licenses in frontend/third-party-notices.txt
docs/               architecture, data sources and licences, media policy, charity directory, MySQL schema
```
