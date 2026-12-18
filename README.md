# Global Awareness

*Global Awareness towards causes that matter.*

A website that helps people understand healthcare inequality and humanitarian challenges around the world, with every statistic traced to its source. **Status: Phase 2 (interactive globe and opening intro) built and tested; the intro photographs still need to be fetched and reviewed by a person.** See `docs/ARCHITECTURE.md` for the design and `docs/MEDIA_POLICY.md` for how photographs are sourced and approved.

## What works
- Seven responsive, accessible pages: Home, Explore Countries, Country profile, Global Issues, Ways to Help, Community, About.
- Live country list (249 ISO countries and territories) with accent-insensitive search by name or ISO code, letter navigation, and shareable `?q=` links.
- Country profile pages that show identity facts and say "Data unavailable" for anything not yet sourced.
- The source registry (7 approved sources, 8 pending review) listed on the About page from the database.
- MySQL-compatible schema with sources, datasets, indicators, statistics and media tables and enforced rules.
- **Phase 2:** a turning 3D globe on the home page (drag, scroll or pinch, click a country to open its profile) with on-screen and keyboard controls, plus a country finder and search that do everything the globe does. Without WebGL, with a failed download or in data-saver mode the page says so and the finder still works.
- **Phase 2:** a first-visit intro: an automatic tour in which the globe makes one full 360° turn, credited photographs of living conditions, pollution and health challenges appear on it (once a person has approved them), and the page then fades to the normal home screen. It can be skipped, paused and replayed, and is shown once.
- **Phase 2:** a photo pipeline that only ever shows images whose license and creator were re-verified against Wikimedia Commons and that a named person has reviewed.

## What is not built yet
Statistics and charts (Phase 3), charity directory (4), community and accounts (5). Those pages are honest placeholders marked "In development", with no forms and no statistics. **No statistics exist anywhere in the project yet.**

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
Phase 2 results: 379 backend tests and 92 browser tests (471 in all), passing on SQLite and on MariaDB 10.11. The browser tests use software-rendered WebGL, so the full browser run takes a few minutes. Photo data in them is clearly labelled test fixtures. Test databases are dropped and recreated by the tests, so use dedicated ones.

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
frontend/           pages, css, js, locales
tests/e2e/          browser tests
data/               photo manifest and lock file
tools/              page generator, schema exporter, media fetch and review tools, globe data and notices builders
frontend/vendor/    globe.gl bundle (MIT); full licenses in frontend/third-party-notices.txt
docs/               architecture, media policy, MySQL schema
```
