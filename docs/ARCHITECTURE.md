# Global Awareness: architecture and database design

*Tagline: Global Awareness towards causes that matter.*
Source of truth for requirements: the **MedAccess Project Manual** (the project's working name before it became Global Awareness). This document explains how the manual is turned into software, and where this design deliberately differs from it.

## 1. Architecture

```
 Browser (HTML / CSS / vanilla JS, globe.gl from Phase 2, a small SVG chart script from Phase 3)
    │  HTTPS, JSON (reads are open; writes need a signed-in person, see section 3d)
    ▼
 FastAPI application  ──►  SQLAlchemy ORM  ──►  MySQL 8 (SQLite for quick local development)
   /api/health               (parameterised SQL only)
   /api/countries            Visitors never reach the database directly.
   /api/countries/{code}
   /api/sources
   /api/media/intro        (Phase 2: approved intro photographs, possibly none)
   /api/countries/{code}/profile   (Phase 3: the eight profile sections with full provenance)
   /api/indicators                 (Phase 3: measures that have data)
   /api/compare                    (Phase 3: 2 to 5 countries, one numeric measure, with caveats)
   static frontend (development only; in production a separate static host such as Vercel)
```

| Layer | Choice | Why |
|---|---|---|
| Frontend | Plain HTML, CSS and JavaScript, no framework | Matches the manual; lightweight pages for slow connections; no build step to maintain. Page HTML is generated from `locales/en.json` by `tools/build_pages.py` so text lives in one place. |
| Backend | Python 3.12+, FastAPI | Matches the manual; automatic input validation and an OpenAPI description in development. |
| Database | MySQL 8 (tested on MariaDB 10.11) | Matches the manual; relational integrity for the source registry. |
| Data access | SQLAlchemy 2 | Parameterised queries (SQL injection protection) and one model definition that exports MySQL DDL. |
| Tests | pytest, Playwright (Chromium) | API and database tests plus real-browser tests against the running app. |

**Why the frontend and backend are separate.** The manual asks for the frontend on a static host and the backend on a secure host. For local development FastAPI also serves the frontend so one command starts everything. In production set `GA_SERVE_FRONTEND=false`, host `frontend/` statically, set `window.GA_CONFIG = {apiBase: "https://api.example"}` in a small config script, and list the frontend origin in `GA_CORS_ORIGINS`.

**Security built in at Phase 1.** The public data API is read-only: any method other than GET returns 405 on those routes. Two kinds of write exist: the anonymous listing-report endpoint added in Phase 4 (section 3c) and the account, community, moderation and administrator endpoints added in Phase 5 (section 3d), which need a signed-in person, a CSRF token and a same-site origin. Strict Content-Security-Policy (no inline scripts or styles, so none exist), `X-Frame-Options: DENY`, `nosniff`, referrer and permissions policies, HSTS in production. API documentation endpoints are disabled in production. Database errors return a generic message, never connection details. Secrets come only from `GA_*` environment variables; `.env` is git-ignored. All page text inserted by JavaScript uses `textContent`, never `innerHTML`.

## 2. Database design

### Principles taken from the manual
1. **Every statistic is traceable.** A statistic points to a dataset, which points to an approved source. Foreign keys use `ON DELETE RESTRICT`, so history cannot be orphaned.
2. **Missing data is absence, not a value.** No row means the interface shows "Data unavailable". Nothing is seeded with numbers.
3. **Measured, estimated, projected and modeled are different.** `data_type` is required on every statistic.
4. **Disagreeing sources are both kept.** The uniqueness rule includes `dataset_id`, so two reputable sources can report different figures for the same country, year and indicator; the interface explains the difference.
5. **Rules live in the database, not only in code.** CHECK constraints refuse invalid rows even if application code has a bug (tested on SQLite and MariaDB).

### Phase 1 tables (implemented, in `docs/schema_mysql.sql`)

```
 sources 1───* source_datasets 1───* country_statistics *───1 countries
                                              *
                                              └───1 indicators
 media_assets *───0..1 countries
```

| Table | Purpose | Key rules |
|---|---|---|
| `countries` | ISO 3166-1 identity: alpha-2, alpha-3, numeric code, name, official name, region, profile status. | `region` stays empty until filled from a cited source. `sort_name` is an accent-folded copy so ordering and search behave identically on every database collation. |
| `sources` | The source registry: publisher, homepage, type, approval status, license and attribution text. | `approval_status` is `approved`, `pending_review` or `rejected`; an approved source must have an approval date. The seven sources in manual Part V are seeded as approved. Sources suggested in the research notes (IHME, JMP, FAOSTAT, NTD, Orphanet, GARD, UNHCR, HDX) are seeded as **pending review**: the manual says additional sources are accepted only after review. |
| `source_datasets` | One specific dataset or publication: URL, methodology URL, license URL, version, publication date, **retrieval date**, geographic coverage. | Lets a figure be refreshed without losing the old record. |
| `indicators` | What is measured: code, name, category, unit, **definition**, value kind, comparability note. | Categories keep `neglected_tropical_disease` and `rare_disease` separate, as the research notes require. |
| `country_statistics` | One observation: country, indicator, dataset, value (numeric **or** text), reporting year, `data_type`, sex, age group, geographic scope, original indicator code, methodology notes, limitations, verification status. | Exactly one of `value_numeric` / `value_text`. Year 1900-2100. One row per country+indicator+dataset+year+sex+age+scope. |
| `media_assets` | Photos for the site: file path and SHA-256, creator credit, license and links, alt text, `people_depicted`, consent and its written evidence, and the review record. | Redesigned in Phase 2 (see `docs/MEDIA_POLICY.md`). Three CHECK constraints: `intro_requires_review` (approval needs credit, license, alt text, a named reviewer and date, a known `people_depicted` and consent documented or not applicable), `people_need_consent_decision` (people shown can never be "not applicable") and `consent_has_evidence`. **Existing development databases must be recreated; Alembic migrations are planned before the first deployment.** |

### Planned tables (designed now, created in the phase that uses them)
- **Phase 4 (implemented, see section 3c):** `organizations`, `organization_programs`, `program_countries`, `organization_checks` (the manual's verification records; one append-only row per check, with outcome, date, reviewer and evidence URL), `listing_reports`, `audit_log`.
- **Phase 5 (implemented, see section 3d):** `users` (the manual's minimum plus role, status and tombstone fields), `sessions`, `email_tokens`, `posts`, `comments` (self-referencing parent), `post_reactions` and `comment_reactions` (two tables instead of one with an either-or column, because MySQL forbids the CHECK that would enforce "exactly one target" on columns with delete rules), `content_reports`, `moderation_actions`, `appeals`, `privacy_requests`. Roles are a column with a CHECK rather than a table, because there are exactly three and they are fixed in code. Administrator actions use the existing `audit_log`.
- Tables are not created before the phase that uses them, so nothing untested ships.

### Deliberate differences from the manual's table list
| Manual | This design | Reason |
|---|---|---|
| `countries` holds `population`, `income_classification`, `classification_year` | These become **statistics** (indicators such as population, and the World Bank income group) | They change over time and need a source and year like every other figure. A column on `countries` would have no source. |
| One `sources` table with `source_url`, `publication_date`, `retrieval_date` | `sources` (the publisher) plus `source_datasets` (each retrieved dataset) | The publisher's approval status is separate from each dataset's URL and retrieval date; avoids repeating publisher details on every row. |
| Statistic has `value`, `unit`, `notes` | Numeric or text value; unit lives on the indicator; `methodology_notes` and `limitations` are separate | The manual requires limitations to be shown with every statistic. |

## 3. Phase 2: the globe and the intro

**Libraries (vendored, no CDN at runtime).** `globe.gl` 2.46.2 (MIT, bundles three.js) in `frontend/vendor/`, and Natural Earth 110 m country boundaries (public domain) from the `world-atlas` package, converted to `frontend/data/countries-110m.geo.json` by `tools/build_globe_data.py`. The Blue Marble photo texture shipped with some globe examples was **not** used because its provenance could not be verified; the globe is plain ocean and land. See `THIRD_PARTY_NOTICES.md`.

**Data on the globe.** 174 shapes carry an ISO 3166-1 code and link to a profile. Three shapes have no ISO code (Kosovo, Northern Cyprus, Somaliland) and are drawn but not clickable. 75 ISO countries, mostly small islands and city-states, are too small for a 110 m map; they are reachable through the country finder and search, and the finder says so when one is chosen. This is a limit of the map resolution, not a ranking of importance.

**The globe is never the only way in** (manual Part XIV). Beside every globe there is a skip link, a labelled country `<select>` listing every seeded country, a "Browse all countries" link, on-screen buttons for rotate, zoom and pause, and the hero search box. Without WebGL, with a failed script or data download, or in data-saver mode, the page says so in words and these still work. Dragging stops the automatic spin; reduced-motion users get no automatic movement and no pause button to look for.

**Loading.** The globe library (1.9 MB, about 0.5 MB compressed) and the boundary file (180 KB, about 60 KB compressed) load only when the globe scrolls into view (or when asked, in data-saver mode) and drawing pauses when the tab is hidden or the globe is off-screen. Only one WebGL scene exists at a time: the home globe waits until the first-visit intro, which has its own, has closed.

**Security.** The strict CSP is kept (`script-src 'self'`, no `unsafe-inline` or `unsafe-eval`). globe.gl injects three small `<style>` blocks (the photo pins use inline styles set through the DOM, which the CSP allows; a browser test checks that the tour injects no other `<style>` block), so `style-src` also lists the SHA-256 of exactly those blocks and of the empty string (`GLOBE_STYLE_HASHES` in `app/main.py`). A browser test recomputes the hashes from the library and fails if they drift, so upgrading globe.gl forces a review. Tooltip text is HTML-escaped; photo captions and credits are inserted with `textContent`; links from the API are accepted only if they are `http(s)`; image paths only if they are `media/<safe name>`.

**The intro: reel, then tour.** The intro has two parts and takes about 25 seconds. First a photo reel (`startReel`, `applyReel`): up to four approved photographs, each on screen for 3.75 s, fading in over the one before and drifting slowly, with its caption, credit, license and links as real text. Then the globe tour below, which rests on up to three further photographs (the reel and the globe use different photographs when there are enough, so the whole intro shows as many places as it can; the mix is shuffled on every visit). Both parts run on one clock that advances only while playing, so pause, skip and Escape work in both, and the progress bar covers the whole intro. The photographs are fetched three at a time in the order they are needed and the intro starts once there are enough for a reel and a tour (`preload`: after 5 s at the soonest, 15 s at the latest), so a slow connection gets a shorter intro with pictures rather than a globe with none. Fewer than two photographs means no reel (they go on the globe); without WebGL the reel is the whole intro; with reduced motion neither plays and a still gallery is shown instead.

**The intro tour.** `intro.js` computes a camera path from the countries of the approved photographs (`buildPlan`): it starts inside the widest empty stretch of longitude, turns east, rests at each country in turn and ends exactly 360° from where it began. A `requestAnimationFrame` loop advances a clock (only while playing, at most 0.1 s per frame) and moves the camera with `setView`, so pausing, skipping and hiding the tab all behave. Pins are small HTML elements placed by the globe library at each country's label point (`setPins`); a card per photograph is shown while the globe rests on its country. The same photographs are used by a still gallery when motion is reduced or 3D is unavailable. The tour speed can be scaled with `GA_CONFIG.introTimeScale` (used only by tests), and `GAIntro.status()`, `_plan()`, `_seek()`, `_seekReel()` and `_skipReel()` exist for tests.

**Intro state.** `boot.js` (blocking, in `<head>`) decides before first paint whether the intro opens, so the page never flashes underneath it. If `intro.js` has not started after 8 seconds `boot.js` removes the overlay, so a failed script can never trap anyone.

## 3b. Phase 3: country profiles, charts and comparison

**Data flow.** `python -m app.cli load-worldbank` (`app/worldbank.py`) reads the World Bank's public API (series list in `app/indicator_catalog.py`) and writes `indicators`, `source_datasets` and `country_statistics` rows. The API layer (`app/profile.py`, `routers/profile.py`) reads only statistics whose source is approved and whose sex, age and scope are the defaults (`all`, `all`, `national`), and assembles them into the manual's eight sections. The browser pages (`country.js`, `compare.js`, `chart.js`) only draw what the API returns. See `docs/DATA_SOURCES.md` for licences, labelling rules and what is still unverified against the live service.

**The catalog holds structure, not facts.** `indicator_catalog.py` says which series go in which section, whether up or down is better, how many decimals to show, and a comparability note for two series. Names, units and definitions always come from the publisher's own indicator record, and a series with no published definition is not loaded.

**Rules enforced in code and tests.**
- One value per country, indicator and year is shown: when several datasets report the same year, the latest retrieval wins, and different sources that disagree are listed side by side (`find_conflicts`).
- Data older than 5 years is flagged (`OUTDATED_AFTER_YEARS`); change over time needs at least 5 years between the first and last stored value (`MIN_CHANGE_SPAN`); two countries' values are called "the same year" only when the years match, and a gap of up to 2 years is a note rather than a warning (`COMPARABLE_YEAR_GAP`).
- "Improved" and "worsened" appear only for series whose direction is clearly good or bad; others say "increased" or "decreased".
- Comparisons are refused for text-valued series, fewer than 2 or more than 5 countries, duplicated countries and unknown indicators (404 or 422).
- A topic with no approved series is shown with a notice, never hidden and never filled.

**Charts.** `chart.js` draws an SVG line chart from stored points only: dots for reported years, a solid segment between consecutive years, a dashed segment across years with no reported value, hollow dots for projections. Axes start at zero with round steps (`niceStep`), large numbers on the axis are abbreviated while every table and card shows the full number, the chart has a title and description for screen readers, and a "Show this chart as a table" alternative follows each chart. A series with a single stored year gets no chart. Wide tables sit in a labelled, keyboard-focusable scroll region on phones with the title above it.

**Security and privacy.** No new inline code. Every string from the API is inserted with `textContent`; links from data are accepted only when they are `http(s)` (`GA.safeUrl`) and open with `rel="noopener noreferrer"`; browser tests feed hostile text (script tags, `javascript:` links) through the real loader and check it is displayed as text. The pages make requests only to this site's API.

## 3c. Phase 4: the charity directory

Full rules, labels, JSON import format and admin commands are in `docs/CHARITY_DIRECTORY.md`. In short:

**Data flow.** An administrator imports a JSON file with `python -m app.cli org-import` (`app/charity.py` validates it) and records checks with `org-check`; `org-status` moves a listing between `website_identified`, `under_review`, `verified` and `suspended`. The public API (`app/directory.py`, `routers/organizations.py`) lists listings, filtered by country, topic, label and a search text; `help.js` draws the cards and the filter form; `country.js` adds a "Ways to Help" section to each country profile from the same API.

**Tables.** `organizations`, `organization_programs` (one documented program per row, with the page it was read on and the date), `program_countries`, `organization_checks` (append-only), `listing_reports`, `audit_log`. CHECK constraints enforce: verified needs a reviewer and date; suspended needs a reason; every stored address is https; a check that passed needs an evidence link and any other outcome needs a note; a donation kind other than "not disclosed" needs a donation link; a closed report names who handled it. Enum CHECKs are tested with raw SQL against SQLite and MariaDB (MariaDB reports a failed CHECK as `OperationalError` 4025, so the tests accept both).

**Rules in code.** "Verified" can only be set through `set_status` after all seven checks passed within 365 days (only `legal_identity` may be "not applicable") and the listing has a program; editing the content of a verified listing drops it to `under_review` (fingerprint comparison). The audit note appears only if an `independent_audit` check passed with evidence. Imports can never set `verified` or `suspended`. Suspended listings are absent from all lists and the detail address returns a stripped record. Ordering is verified first, then alphabetical (never by size, popularity or cost-effectiveness).

**The one public write.** `POST /api/organizations/{slug}/reports`: JSON only (415 otherwise), at most 8 KB (413), validated (422), rate-limited in memory with salted hashes of the client address (5 per hour per client, 200 per hour overall; 429 with `Retry-After`), a hidden honeypot field that stores nothing when filled. No IP address, e-mail or name is stored. Reports are never readable through the API; CORS allows only GET and POST.

**Frontend.** All text comes from `en.json` keys built from the codes (`help.issue.<code>` and so on; a static test checks that every code has text). Links from data are followed only if they are `https` (`httpsUrl` in `help.js`); donation buttons are plain links followed by the host name, never scripts; text is inserted with `textContent`; the URL keeps the filters so a view can be shared; unknown filter values from the address bar are ignored and never sent to the API.

**Honesty about content.** The directory starts empty. The twelve organizations in `data/organizations/listings.json` were read from their own official pages and are labelled "Official website identified"; none is verified and nobody has reviewed them yet. Test fixtures (invented organizations named "TEST FIXTURE …" on `example.org`) exist only inside the test suites and are never loaded into a real database.

## 3d. Phase 5: accounts, community and moderation

The full reference is `docs/COMMUNITY.md`. In short:

**Backend.** `accounts.py` (sign-up, sessions, tokens, changes, deletion, export), `security.py` (Argon2id, password policy, names, tokens), `deps.py` (who is signed in, CSRF, origin, roles, rate limits), `community.py` (posts, comments, reactions, reports), `screening.py` (the automatic first look), `moderation.py` (decisions, sanctions, appeals, roles), `admin.py` (overview, users, privacy requests, audit, data review, health), `mailer.py` (optional SMTP), and routers `auth`, `community`, `moderation`, `admin`, `privacy`.

**Sessions, not tokens in the page.** The browser holds one `HttpOnly`, `SameSite=Lax` cookie; the server stores only its SHA-256. Page scripts never see it and never keep anything in browser storage (a static test enforces this). The CSRF token comes from `GET /api/auth/me`, lives in a variable and is sent as a header. `Origin` is checked on every change, and responses from account and community routes carry `Cache-Control: no-store`.

**Frontend.** Thirteen new pages and a rebuilt community page, generated by `tools/build_pages.py` (accounts, community list, discussion, new discussion, moderation, administrator dashboard, privacy, terms, guidelines). `forms.js` holds the shared form helpers (field errors that screen readers announce, busy buttons, links inside sentences); `ga.js` gained `request`, `getSession` and `safeNext`. All user text is placed with `textContent`; links in posts are not clickable; a hostile post is displayed as text (browser test). The pages hide controls a person cannot use, but the server decides: staff and administrator endpoints answer 403 to everyone else (browser and API tests).

**Pages and the stored session.** Sign-in state is asked from the server on each page; an unreachable server means "not signed in" and the rest of the site works.

**Single origin.** Cookie sign-in needs the pages and the API on one site name. The development server does this; for production see section 7 of `docs/COMMUNITY.md` and the Phase 7 deployment notes.

**Honesty.** The automatic screening is a small rule set that catches a few clear patterns, not a hate-speech detector (there is no slur list, deliberately). There are no moderators yet. Mail has been tested only against a local test SMTP server. `privacy.html` and `terms.html` describe what the software does and have not been reviewed by a lawyer.

## 3e. Phase 6: security, accessibility and low bandwidth

The references are `docs/SECURITY.md`, `docs/ACCESSIBILITY.md` and `docs/PRIVACY_REVIEW.md`. In short:

**Middleware (`app/middleware.py`, `app/main.py`).** `BodyLimit` refuses API writes over 128 KiB (by declared length, or by counting a streamed body) with 413 before the application reads them. `SelectiveGZip` compresses text for slow connections but never the private answers (BREACH). The security-headers middleware also turns any unhandled exception into a plain JSON 500 that shows nothing about the inside, and sets the cache rules: pages, scripts, styles and words are revalidated on every visit, the heavy globe library and map data may be kept for a day, API data is never cached by the browser.

**Tests that fail when a rule is forgotten.** `tests/test_security.py` derives the list of routes from the running application and requires every one to have a written access rule (visitor, member, moderator, administrator), so a new route cannot ship unprotected by accident. `tests/test_least_privilege.py` proves a database user with only `SELECT, INSERT, UPDATE, DELETE` can run the whole journey. `tests/e2e/test_accessibility.py` (axe-core, keyboard, reflow, text spacing, zoom) and `tests/e2e/test_low_bandwidth.py` (throttled network, Data Saver, 2G) run in a real browser.

**Retention.** `accounts.purge_expired` and `python -m app.cli purge-expired` delete sessions and e-mail links that can never be used again; run it daily.

**Data saver.** `boot.js` and `globe.js` treat `saveData` and 2G connections the same way: no opening tour, no automatic download of the globe, a button to ask for it.

## 3f. Phase 7: deployment

The reference is `docs/DEPLOYMENT.md`. In short:

- **Migrations** (`backend/migrations`, Alembic): one revision builds the whole schema; `test_migrations.py` requires it to match `init-db` exactly (columns, indexes, keys, check rules) and to match the models, and runs the exact sequence the compose file runs (migrate as the owner; seed, import, create the administrator and check the configuration as the restricted user).
- **Production check** (`app/deployment.py`, `python -m app.cli check-config`): refuses an unsafe production setup in words; `--connect` also warns when the application's database account can change the schema.
- **Container files** (`Dockerfile`, `docker-compose.yml`, `deploy/`): MariaDB with two users, a one-shot migrate step, the app as a non-root user with a read-only file system and one worker, and Caddy for HTTPS at a fixed address that the app alone trusts for visitors' real addresses. Written and structure-checked, **never built or started** (no Docker daemon in the workspace).
- **Public website** (`tools/export_static.py`, `frontend/js/static-api.js`, `.github/workflows/static.yml`): the public API's answers are saved as JSON from a fresh database and the page scripts get them from `GAStatic`, which applies the server's own filters (tested against the real server in Node). The pages for accounts, the community, moderation and administration, and their scripts, are left out; menus and footers carry no link to them; the privacy and terms pages are replaced by versions that describe a site that collects nothing; the build stops if any page links to a missing file. With the site's address it also writes `sitemap.xml`, `robots.txt`, canonical and sharing tags and a 404 page. Published to GitHub Pages; never reads a real database. The server software (accounts, community) stays in the repository and is tested, but is not part of what is published.
- **Continuous tests** (`.github/workflows/ci.yml`): backend on SQLite and MariaDB, browser tests, `pip-audit`, the static export. Not yet run by GitHub.

## 4. Internationalization
All interface text is in `frontend/locales/en.json`. Pages ship with the English text already in the HTML (works without JavaScript); `ga.js` loads the locale file and swaps text by `data-i18n` key, so a second language is a new JSON file plus `GA_CONFIG.locale`. Country names are stored in the database separately from interface text. Medical and humanitarian content is not machine-translated.

## 5. Testing strategy
- **Database:** constraints, uniqueness, deletion rules, idempotent seeding, media rules. Run on SQLite and MariaDB.
- **API:** search (case, accents, ISO codes, SQL-like input, wildcards), pagination limits, validation errors, 404/422/405, generic 503, security headers, production hardening.
- **Static pages:** structure, one `h1`, consistent navigation, labelled form controls, no inline code, translation keys present and matching, links and anchors resolve, WCAG contrast calculations for every color pair, no invented numbers on any page, "third world" used only on the page that explains why it is avoided.
- **Globe data:** 174 mapped ISO codes all in the seed, the three unmapped shapes named, the 75 missing small countries counted, and every label point inside its country (including Russia across the antimeridian).
- **Media:** license and creator checks, manifest sanity, the fetch tool against a simulated Commons, approval rules, intro API, contact sheet.
- **Loader:** a simulated World Bank API (invented, labelled numbers) served over real HTTP: retries, rate limiting, rejected series codes, silent gaps, malformed values, aggregates, idempotence, early stop, approved-source rule; plus deliberate-breakage ("mutation") checks that each break one rule in `worldbank.py` and must be caught.
- **Profile and comparison API:** provenance on every figure, latest-per-year, conflicts, old data, change over time, caveats, validation errors; mutation checks as above.
- **Charity directory:** about 160 database and API tests on SQLite and MariaDB (constraints, verification rules, downgrade on change, suspended listings, filters, report limits and honeypot, CORS), the CLI, and a test that checks the committed real listings for form (https, own-domain donation links, real countries, no verification claims); 29 browser tests (filters, URL sharing, report flow against a real server, hostile data, phone layout, country page section). Mutation checks break one rule at a time and must be caught.
- **Accounts and community:** about 350 backend tests (sign-up, passwords, sessions and their limits, lockout, CSRF and origin checks, e-mail against a real local SMTP server, every screening rule and false-positive guards, posting, comments, reactions, reports and automatic holds, moderation permissions and appeals, role changes, administrator API, deletion and export, raw-SQL database constraints, the staff command-line tool) on SQLite and MariaDB; static checks that every server code, rule, role, status and action has text and that every element a page script needs exists; 34 browser tests of the real pages against a real server and database (see `docs/COMMUNITY.md` section 8); and `tools/mutation_check.py`, which breaks one security or moderation rule at a time in a throw-away copy and requires the tests to notice.
- **Chart axes:** the real `chart.js` arithmetic run in Node.
- **Browser (Chromium):** full user journeys, mobile menu, keyboard-only use, no horizontal scroll at 320 px, 44 px touch targets, JavaScript-disabled fallback, 200% text size, API failure and retry, no console or CSP errors on any page. Phase 2 adds: clicking and dragging the globe, finder and keyboard controls, no-WebGL, script-failure, data-saver and reduced-motion fallbacks, the intro's focus trap, Esc, skip, replay, show-once, hostile photo data, broken images, blocked storage, 320 px phones, and the CSP hash check. Photo data in these tests is labelled test fixtures served by route mocks.

## 6. Phase plan
1. **Foundation (done).** Project, API, database, navigation, design, responsive layout, country list and profile shell, source registry.
2. **Interactive globe and opening intro (done).** Globe, country selection, non-globe navigation, intro, photo pipeline. Photographs themselves still need to be fetched and reviewed by a person (see `docs/MEDIA_POLICY.md`).
3. **Country profiles (this release, built and tested; real data still to load).** Loader, profile and comparison API, profile page, charts with text alternatives, comparison page. Real World Bank figures are not loaded yet because the API host is blocked in the development sandbox (see `docs/DATA_SOURCES.md`).
4. **Charity directory (built and tested; twelve unverified listings loaded).** Verification checks, public reports and admin commands are in place; no listing has been reviewed by a person yet.
5. **Community with accounts and moderation (built and tested).** Backend, sixteen pages, administrator dashboard, privacy, terms and guidelines pages. Needs people (moderators) and a legal review before it is opened to the public; see `docs/COMMUNITY.md` section 7.
6. **Security and accessibility (built and tested by software).** Hardening, access-rule tests, least-privilege database test, axe and keyboard tests, low-bandwidth tests, the three review documents. A person must still test with screen readers, and an outside security review has not happened.
7. **Deployment (files written and tested as far as this workspace allows).** Migrations, production check, Docker/Compose/Caddy files, CI, the public website (plain files, no accounts) built for GitHub Pages. GitHub has not run the workflow yet, the server version has not been deployed anywhere, and Docker was never run.

## 7. Open decisions
1. **Country naming policy.** Names follow ISO 3166 (via `pycountry`). Some are politically sensitive, and Kosovo is not in ISO 3166. Decide whether to follow ISO, UN or World Bank naming and how to treat territories.
2. **Which first countries** to research thoroughly (the manual prefers a few reliable profiles over many incomplete ones). Default used by the loader: India, Kenya, DR Congo, Bangladesh, Nigeria; change with `--countries`.
3. **Region field**: now filled from the World Bank region the loader receives (shown on the profile with the retrieval date). Confirm this choice.
4. **License review** of each approved source's reuse terms before charts are published. World Bank terms (CC BY 4.0) were read in December 2026; re-read before launch and fill `sources.license_summary`. Other sources are not reviewed.
5. **Hosting providers** for Phase 7.
6. **Photo review.** Who reviews and approves intro photographs, and whether to obtain consent-documented images from partner organizations.
7. **Alembic migrations** exist now (`backend/migrations`). A database made earlier with `init-db` has no history: rebuild it or `alembic stamp head`.
