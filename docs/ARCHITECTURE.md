# Global Awareness: architecture and database design

*Tagline: Global Awareness towards causes that matter.*
Source of truth for requirements: the **MedAccess Project Manual** (the project's working name before it became Global Awareness). This document explains how the manual is turned into software, and where this design deliberately differs from it.

## 1. Architecture

```
 Browser (HTML / CSS / vanilla JS, globe.gl from Phase 2, Chart.js in later phases)
    │  HTTPS, JSON, GET only so far
    ▼
 FastAPI application  ──►  SQLAlchemy ORM  ──►  MySQL 8 (SQLite for quick local development)
   /api/health               (parameterised SQL only)
   /api/countries            Visitors never reach the database directly.
   /api/countries/{code}
   /api/sources
   /api/media/intro        (Phase 2: approved intro photographs, possibly none)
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

**Security built in at Phase 1.** Read-only API (any non-GET method returns 405). Strict Content-Security-Policy (no inline scripts or styles, so none exist), `X-Frame-Options: DENY`, `nosniff`, referrer and permissions policies, HSTS in production. API documentation endpoints are disabled in production. Database errors return a generic message, never connection details. Secrets come only from `GA_*` environment variables; `.env` is git-ignored. All page text inserted by JavaScript uses `textContent`, never `innerHTML`.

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
- **Phase 4:** `organizations` (name, website, mission, `verification_status`, `last_reviewed`), `organization_programs` (program, issue category, donation URL, donation type), `program_countries`, `verification_records` (separate rows for registration, financial transparency, program evidence, each with date, reviewer and evidence URL), `listing_reports` (broken link / fraud reports).
- **Phase 5:** `users` (id, email, password hash, display name, status, created date; nothing else), `roles`, `posts`, `comments` (self-referencing parent for replies), `reports`, `moderation_actions`, `admin_audit_log`.
- Charity and community tables are not created early, so nothing untested ships.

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

**The intro tour.** `intro.js` computes a camera path from the countries of the approved photographs (`buildPlan`): it starts inside the widest empty stretch of longitude, turns east, rests at each country in turn and ends exactly 360° from where it began. A `requestAnimationFrame` loop advances a clock (only while playing, at most 0.1 s per frame) and moves the camera with `setView`, so pausing, skipping and hiding the tab all behave. Pins are small HTML elements placed by the globe library at each country's label point (`setPins`); a card per photograph is shown while the globe rests on its country. The same photographs are used by a still gallery when motion is reduced or 3D is unavailable. The tour speed can be scaled with `GA_CONFIG.introTimeScale` (used only by tests), and `GAIntro.status()`, `_plan()` and `_seek()` exist for tests.

**Intro state.** `boot.js` (blocking, in `<head>`) decides before first paint whether the intro opens, so the page never flashes underneath it. If `intro.js` has not started after 8 seconds `boot.js` removes the overlay, so a failed script can never trap anyone.

## 4. Internationalization
All interface text is in `frontend/locales/en.json`. Pages ship with the English text already in the HTML (works without JavaScript); `ga.js` loads the locale file and swaps text by `data-i18n` key, so a second language is a new JSON file plus `GA_CONFIG.locale`. Country names are stored in the database separately from interface text. Medical and humanitarian content is not machine-translated.

## 5. Testing strategy
- **Database:** constraints, uniqueness, deletion rules, idempotent seeding, media rules. Run on SQLite and MariaDB.
- **API:** search (case, accents, ISO codes, SQL-like input, wildcards), pagination limits, validation errors, 404/422/405, generic 503, security headers, production hardening.
- **Static pages:** structure, one `h1`, consistent navigation, labelled form controls, no inline code, translation keys present and matching, links and anchors resolve, WCAG contrast calculations for every color pair, no invented numbers on any page, "third world" used only on the page that explains why it is avoided.
- **Globe data:** 174 mapped ISO codes all in the seed, the three unmapped shapes named, the 75 missing small countries counted, and every label point inside its country (including Russia across the antimeridian).
- **Media:** license and creator checks, manifest sanity, the fetch tool against a simulated Commons, approval rules, intro API, contact sheet.
- **Browser (Chromium):** full user journeys, mobile menu, keyboard-only use, no horizontal scroll at 320 px, 44 px touch targets, JavaScript-disabled fallback, 200% text size, API failure and retry, no console or CSP errors on any page. Phase 2 adds: clicking and dragging the globe, finder and keyboard controls, no-WebGL, script-failure, data-saver and reduced-motion fallbacks, the intro's focus trap, Esc, skip, replay, show-once, hostile photo data, broken images, blocked storage, 320 px phones, and the CSP hash check. Photo data in these tests is labelled test fixtures served by route mocks.

## 6. Phase plan
1. **Foundation (done).** Project, API, database, navigation, design, responsive layout, country list and profile shell, source registry.
2. **Interactive globe and opening intro (this release).** Globe, country selection, non-globe navigation, intro, photo pipeline. Photographs themselves still need to be fetched and reviewed by a person (see `docs/MEDIA_POLICY.md`).
3. **Country profiles** with real, sourced statistics for a small number of countries, charts with text alternatives, comparisons.
4. **Charity directory** with per-listing verification records.
5. **Community** with accounts and moderation.
6. **Security and accessibility** audit (screen-reader testing, penetration review).
7. **Deployment.**

## 7. Open decisions
1. **Country naming policy.** Names follow ISO 3166 (via `pycountry`). Some are politically sensitive, and Kosovo is not in ISO 3166. Decide whether to follow ISO, UN or World Bank naming and how to treat territories.
2. **Which first countries** to research thoroughly (the manual prefers a few reliable profiles over many incomplete ones).
3. **Region field**: fill from World Bank regions with a citation.
4. **License review** of each approved source's reuse terms before charts are published (`sources.license_summary` is empty on purpose until reviewed).
5. **Hosting providers** for Phase 7.
6. **Photo review.** Who reviews and approves intro photographs, and whether to obtain consent-documented images from partner organizations.
7. **Alembic migrations** before the first deployment (the Phase 2 `media_assets` change was made by recreating the table).
