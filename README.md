# Global Awareness

*Global Awareness towards causes that matter.*

A website that helps people understand healthcare inequality and humanitarian challenges around the world, with every statistic traced to its source. **Status: the public website is a plain, read-only site: no sign-in, no accounts, no comments, no forms, and nothing about its visitors is stored. `.github/workflows/static.yml` builds it and publishes it to GitHub Pages (`docs/DEPLOYMENT.md` explains the address and how to make it easy to find). Real World Bank statistics are recorded in `data/worldbank/` and shown on every country page with their source, year and retrieval date, labelled "unreviewed" (see `docs/DATA_SOURCES.md`, section 3.6), and no charity is marked verified (the two organizations in the directory are labelled "Official website identified", see `docs/CHARITY_DIRECTORY.md`). The accounts, community and moderation software (Phases 5 and 6) stays in the repository and is tested, but it is not part of the public website and nobody has been appointed as a moderator (see `docs/COMMUNITY.md`).** See `docs/ARCHITECTURE.md` for the design and `docs/MEDIA_POLICY.md` for how photographs are sourced and approved.

## What works
- Responsive, accessible pages: Home, Explore Countries, Country profile, Compare countries, Global Issues, Ways to Help, About, Search, and the privacy and terms pages. (The server version also has Community, account, discussion, moderation and administrator pages; the public website leaves those out.)
- Live country list (249 ISO countries and territories) with accent-insensitive search by name or ISO code, letter navigation, and shareable `?q=` links.
- Country profile pages that show identity facts and say that no data is loaded for anything not yet sourced.
- The source registry (7 approved sources, 8 pending review) listed on the About page from the database.
- MySQL-compatible schema with sources, datasets, indicators, statistics and media tables and enforced rules.
- **Phase 2:** a turning 3D globe on the home page (drag, scroll or pinch, click a country to open its profile) with on-screen and keyboard controls, plus a country finder and search that do everything the globe does. Without WebGL, with a failed download or in data-saver mode the page says so and the finder still works.
- **Phase 2:** an intro of about 25 seconds in two parts (it plays whenever the site is opened or the home page is refreshed): a short photo reel (four credited photographs, about 15 seconds), then an automatic tour in which the globe makes one full 360° turn with a few more photographs pinned on it (about 10 seconds). Only photographs a person has approved are used, and the page then fades to the normal home screen. It can be skipped, paused and replayed. On a slow connection it starts with the photographs that have arrived instead of waiting for all of them.
- **Phase 2:** a photo pipeline that only ever shows images whose license and creator were re-verified against Wikimedia Commons and that a named person has reviewed.
- **Phase 3:** a World Bank data loader (`python -m app.cli load-worldbank`) for 29 World Development Indicators series, with the source, definition, retrieval date and a link stored with every figure; figures are never labelled "observed" and never marked verified automatically.
- **Phase 3:** country profiles in the manual's eight sections (A to H): clickable and expandable indicator cards, value / year / type of figure / old-data badges, change over time, a chart for each series with at least two years (stored years only, dashed lines across gaps, a table alternative and a text description), filters (hide missing or old data), a progress summary, conflicts between sources explained, and "no approved data loaded" notices instead of gaps filled with guesses.
- **Phase 3:** a comparison tool for 2 to 5 countries on one numeric measure, with caveats for missing data, different years, old data, different types of figure and different sources, and with the same-year values when there are any.
- **Phase 3:** a "Licences and credit" section on the About page for World Bank data (CC BY 4.0).
- **Phase 4:** the Ways to Help directory: filters by country, topic and label, cards with the organization's own mission page, programs and countries (only those its own pages name), a donation button that is only a link to the organization's own site with the host name shown, and a "What we checked" list. Labels say exactly what was done ("Official website identified" is not a verification); "Verified" needs seven recorded checks with evidence links and expires after a year. Anyone can anonymously report a broken link, outdated information or suspected fraud. Every country profile has a Ways to Help section. The site never collects donations.
- **Phase 4:** administrator commands (`org-import`, `org-list`, `org-check`, `org-status`, `reports-list`, `report-handle`, `audit-list`) with an audit log of every change.
- **Phase 5 (server version only, not on the public website):** optional accounts (e-mail, password, display name; nothing else is asked), server-side sessions, lockout and rate limits, e-mail confirmation and password reset when mail is configured, a data download and account deletion. Public reading needs no account.
- **Phase 5 (server version only):** community discussions: posts, replies, reactions and reports, with a screening step that warns about or holds risky text (insults, street addresses, contact details, threats, fundraising and payment wording, link shorteners), automatic holds after reports from several established accounts, a moderation queue, reasoned decisions, appeals decided by a different moderator, and an administrator dashboard with an audit trail. Privacy policy, terms and community guidelines pages. Read `docs/COMMUNITY.md` for how it works and what the operator must still provide.
- **Phase 6 (mostly the server version):** a written access rule for every API route (a test fails when a route has none), request-size limits, an error handler that leaks nothing, compression that skips private answers, cache rules, a `purge-expired` clean-up command, a data export that includes the person's own reports and appeals, and a test that runs the whole account and community journey on MariaDB with a database user that can only read and write rows. Automated accessibility checks (axe-core on every page, keyboard, 320 px reflow, text spacing, 200% text) and slow-connection tests (Data Saver and 2G do not start the opening tour or download the globe). See `docs/SECURITY.md`, `docs/ACCESSIBILITY.md` and `docs/PRIVACY_REVIEW.md`.
- **Phase 7:** `tools/export_static.py` builds the **public website**: plain files with no server or database, the accounts and community pages left out, privacy and terms pages that describe a site with no accounts, and a sitemap, `robots.txt`, canonical and sharing tags and a 404 page so search engines can list it. `.github/workflows/static.yml` publishes it to GitHub Pages. Also written and tested as far as this workspace allows, for anyone who later wants the server version: database migrations (Alembic), a `check-config` command that refuses an unsafe production setup, a Dockerfile, a Docker Compose file (MariaDB with a restricted application user, the app, Caddy for HTTPS) and a test workflow for GitHub Actions. Read `docs/DEPLOYMENT.md`: the Docker files and the workflows were written and checked but never run here.
- **Global Issues:** seven sourced explainers (healthcare access, neglected tropical diseases, rare diseases, water and sanitation, child nutrition, education, child labor), each with a definition, how it is measured, what to keep in mind and links to the official WHO, UNICEF, ILO, UNESCO and World Bank pages. No statistics are printed there. See `docs/ISSUES.md`.
- **Search:** one search page across countries, the explainers, Ways to Help topics, measures that have loaded data, and listed organizations. It shows only what exists on the site.

## What is not built yet
Real statistics: 26 of the 29 World Development Indicators series are recorded in `data/worldbank/` and shown on the public website (the three refugee and displacement series are missing because the World Bank has moved them to its archive; two series come from the World Bank's v2 API and 24 from its Data360 service, which serves an older release, and every figure says which; see `docs/DATA_SOURCES.md`). Every number seen in the tests is an invented, labelled test fixture. Topics with no loaded series (rare diseases, neglected tropical diseases, humanitarian figures) say so and show statements from official sources (WHO, UNHCR, IDMC and one peer-reviewed article), each linked to its source, with the period it covers and the day it was read; they are kept in `frontend/data/sourced-facts.json` (see `docs/DATA_SOURCES.md`, section 4.1). The directory holds twelve real organizations read from their own pages (`data/organizations/`); no person has reviewed them yet and none is verified. **Also still to do:** the publishing workflow has run and the site is live on GitHub Pages, but nobody has submitted the site to Google or Bing (`docs/DEPLOYMENT.md` section 2), and Docker, Caddy, a real domain and the CI workflow have never been run. No person has audited the site with a screen reader, and there has been no outside security review (see `docs/ACCESSIBILITY.md` section 3 and `docs/SECURITY.md` section 4). If the server version with the community is ever opened, it needs a real moderator first. The legal pages have not been reviewed by a lawyer, the Global Issues explainers have not been reviewed by a health or education specialist, and real screen readers and a real mail provider have not been tested.

## Open it on your computer (quickest way)
Install Python 3.12 or newer from python.org, then:
- **Linux or Mac:** run `./start.sh` in a terminal (on a Mac you can also double-click `start.command`).
- **Windows:** double-click `start.bat`.

The first run installs the libraries (it needs an internet connection), builds the website into the folder `_site`, and prints the address to open, normally http://127.0.0.1:8000. This is the same website that GitHub Pages publishes. Press Ctrl+C (or close the window) to stop it. `start.sh` has been tested on Linux only; `start.command` and `start.bat` were written but **not tested on a Mac or on Windows**.

## Run the server version locally (developers; accounts and community, not the public website)
Requires Python 3.12+.
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env              # defaults to a local SQLite file
python -m app.cli init-db         # create tables
python -m app.cli seed            # countries and source registry
python -m app.cli org-import ../data/organizations/listings.json --reviewer "Your name"   # optional: the Ways to Help listings
python -m app.cli create-staff --email you@example.org --name "Your name" --role admin   # optional: the first administrator (the password is asked for; see docs/COMMUNITY.md)
uvicorn app.main:create_app --factory --reload
# open http://127.0.0.1:8000
# once a day on a live site:  python -m app.cli purge-expired   (removes sign-in records that can never be used again)
```

### Using MySQL (the intended production database)
```sql
CREATE DATABASE global_awareness CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'ga_owner'@'%' IDENTIFIED BY '<strong password>';
CREATE USER 'ga_app'@'%'   IDENTIFIED BY '<a different strong password>';
GRANT ALL PRIVILEGES ON global_awareness.* TO 'ga_owner'@'%';                  -- creates the tables; never used by the running site
GRANT SELECT, INSERT, UPDATE, DELETE ON global_awareness.* TO 'ga_app'@'%';    -- the running site: rows only (proven by a test, docs/SECURITY.md)
```
Create tables with the owner account (`docs/schema_mysql.sql` or `python -m app.cli init-db` with `GA_DATABASE_URL` set to the owner), then run the site with the application account and set `GA_DATABASE_URL=mysql+pymysql://ga_app:<password>@host:3306/global_awareness?charset=utf8mb4`. Requires MySQL 8.0.13+ or MariaDB 10.5+.

## Publishing
- **The public website (GitHub Pages):** `python tools/export_static.py --out _site --site-url https://<user>.github.io/<repository>` builds it; `.github/workflows/static.yml` does this on every push and publishes it (set *Settings, Pages, Source* to **GitHub Actions** once). `python tools/smoke_test.py --static <address>` checks the published site. `docs/DEPLOYMENT.md` section 2 explains how to choose an address people can remember and how to get it listed by search engines.
- **The server version (accounts and community; optional, not part of the public website):** `docker compose --env-file deploy/.env up -d --build` (see `docs/DEPLOYMENT.md` first: it lists what is untested and what people must provide). `python -m app.cli check-config` checks a deployment's settings; `alembic upgrade head` (from `backend/`) builds or updates the tables.

## Loading World Bank data (needs internet access to api.worldbank.org, or data360api.worldbank.org with `--api data360`)
```bash
cd backend
python -m app.cli load-worldbank --contact you@example.org               # India, Kenya, DR Congo, Bangladesh, Nigeria
python -m app.cli load-worldbank --contact you@example.org --countries all
python -m app.cli load-worldbank --contact you@example.org --countries all --api data360 --only SH.DYN.MORT   # if the v2 API is down
```
Use a real database, never a test database. Loaded profiles move to "in review"; a person must check them. Terms, what is assumed about the API and what is still to verify live are in `docs/DATA_SOURCES.md`.

## Intro photographs (needs internet access to Wikimedia Commons)
Thirty-four photographs from thirty-one countries (floods, pollution, waste, drought, haze and living conditions; satellite pictures and photographs with no identifiable people) are bundled and pre-approved after a visual review, so a fresh `python -m app.cli load-media` shows them in the opening photo reel and globe tour, and on each country's page. The public website build (`tools/export_static.py`) publishes them too (only photographs that carry a recorded review in `data/media_manifest.json`; the photograph with identifiable people is never copied). Every credit and license is listed in `docs/MEDIA_CREDITS.md`, which `tools/media_credits.py` generates. To add more, from a machine that can reach `commons.wikimedia.org`, `upload.wikimedia.org` and `thumb.wikimedia.org`:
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
Results at the end of Phase 7: 1419 backend tests on SQLite (8 skipped: they need a MariaDB administrator account) and 331 browser tests on SQLite; on MariaDB 10.11 the backend suite passed all 1427 tests, including the least-privilege journey and the migration tests, and the browser suite passed 331 (the community file on a new, empty database: see the note on test databases below). Deliberate-breakage ("mutation") checks on the charity code (68), on the directory page scripts (38) and on the account, session, community, moderation, hardening, retention, deployment and public-website build code (`python tools/mutation_check.py`, 112 entries) were each caught when they were added. The profile and comparison tests run against a database filled by the real loader from a **simulated** World Bank API (`backend/tests/worldbank_fake.py`), whose numbers are invented; separate tests check the committed recording of the real answers (`backend/tests/test_worldbank_recorded_data.py`). The chart axis arithmetic is also tested in Node (`backend/tests/test_chart_axis.py`; skipped if Node is missing). The browser tests use software-rendered WebGL, so the full browser run takes a few minutes. Photo data and every organization in the directory tests are clearly labelled, invented test fixtures ("TEST FIXTURE …", addresses on example.org) that exist only inside the tests and are never loaded into a real database. The backend tests drop and recreate their tables in the database you point them at, so use a dedicated one. The browser tests do **not** empty the database named by `GA_E2E_COMMUNITY_DATABASE_URL`: use a new empty database for each full run, or posts from earlier runs make some tests fail.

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
tools/              page generator, schema exporter, mutation checker, media fetch and review tools, globe data and notices builders
frontend/vendor/    globe.gl bundle (MIT); full licenses in frontend/third-party-notices.txt
docs/               architecture, data sources and licences, media policy, charity directory, community and moderation, global issues and search, security, accessibility, privacy review, MySQL schema
```
