# Accessibility and low-bandwidth use (Phase 6)

The aim is WCAG 2.2 level AA (manual Part XII). **This site has not been audited by a person who uses assistive technology, so it
makes no claim of conformance.** What follows is what is built, what has been checked by software, and what only people can check.

## 1. What is built in

- One `<main>` landmark, a skip link that is the first tab stop on every page, one `h1` per page, headings in order, labelled regions and a language attribute on every page.
- Every control is a real button, link, input or select with a visible label; errors are announced in a live region and tied to the field they belong to; no information is carried by colour alone.
- A visible focus ring on everything that can be focused (the stylesheet never removes the outline: a test fails if `outline: none` appears), target sizes of at least 24 by 24 CSS pixels, and layouts that stay usable at 320 px width, at 200% text size and with widened text spacing.
- Motion: the opening globe tour and the globe respect "reduce motion", can be skipped at any moment from the keyboard, and are never the only way to reach a country (the country finder and the full list do the same).
- Every chart has a text description of its values and a button ("Show this chart as a table") that shows the same numbers as a table; the globe has a text alternative and photos carry text alternatives and credits.
- Plain language: the explainers, the legal pages and the help pages are written to be read without specialist knowledge; every measure names its source and its limits.

## 2. What is tested by software

`tests/e2e/test_accessibility.py` (real Chromium, axe-core 4.14.1 with the WCAG 2.0, 2.1 and 2.2 A and AA rules plus its best-practice rules):

| Check | Pages |
|---|---|
| No axe violations, desktop and phone width | every public page |
| No axe violations with every detail opened | the directory cards; a country profile with data; the compare page with a result |
| No axe violations in the first-visit intro dialog | home page, first visit |
| No axe violations when signed in | account, community, moderation and administrator pages |
| Every tab stop is visible and shows a focus ring; the skip link comes first and moves focus into `main` | every public page |
| The intro can be left with the keyboard and focus returns to the page | home page |
| No sideways scrolling at 320 px | every public page |
| Content survives the WCAG 1.4.12 text-spacing settings and a larger browser font | every public page |

`backend/tests/test_frontend_static.py` and the related static tests check, without a browser, that every page has the landmarks,
language attribute, labels, no inline styles or scripts, and that every piece of visible text comes from the locale file (so it can be translated).

On the last run all of these passed, and the first run also found one real problem that is now fixed (the privacy, terms and guidelines pages scrolled
sideways at 320 px because of one long web address).

Automated tools find only part of the problems that exist. A page that passes axe can still be confusing to use.

## 3. What only people can check (not done)

1. **Screen readers**: NVDA or JAWS on Windows, VoiceOver on macOS and iOS, TalkBack on Android. Names, order of reading, live announcements, the intro dialog and the charts' tables need to be heard, not just inspected.
2. **Voice control and switch access** (Dragon, Voice Control, Switch Control).
3. **Zoom and magnification** by people who rely on them, and high-contrast and forced-colour modes of the operating system.
4. **Cognitive and reading accessibility**: whether the wording is clear to people who are not specialists, and whether the Global Issues explainers are understood as intended.
5. **Real low-bandwidth, low-power phones.** The slow-link tests use Chromium's network throttling, not a real handset.
6. **Languages.** All text is in `frontend/locales/en.json` and the layout was built to take translation, but only English exists and no right-to-left layout has been tested.
7. **Someone with lived experience** of the conditions the site discusses should read the pages for dignity and tone.

Until a person has done 1 to 4, describe the site as "built to WCAG 2.2 AA and checked with automated tools", not as "WCAG 2.2 AA conformant".

## 4. Low-bandwidth design and its tests

The manual asks for a site that works for people on slow or metered connections. What is done:

- **Text first.** Pages are plain HTML with deferred scripts; the heavy globe library (about 1.9 MB, roughly 0.5 MB compressed) and the map data are named only by the globe scripts and are fetched only when the globe is shown.
- **Data saver and slow links.** If the browser reports Data Saver, or a 2G / slow-2G connection, the opening tour is not started, the globe is not downloaded, and a button ("Load the interactive globe") lets the person choose to download it. The country finder and the full list work without it.
- **Compression.** Text, JSON and the map data are compressed when the browser accepts it, except private answers (see `docs/SECURITY.md`).
- **Caching.** Pages, scripts, styles and words are checked with the server on each visit and answered with a short "not modified" when unchanged; the heavy library and map data may be kept for a day.
- **Budgets enforced by tests** (`backend/tests/test_low_bandwidth.py`): every page's HTML plus its stylesheet and scripts is at most 40,000 bytes compressed (the largest is about 27,000), and the locale file is at most 40,000 bytes compressed. **Browser tests** (`tests/e2e/test_low_bandwidth.py`) slow the connection to about 400 kbit/s with a 400 ms round trip and check that the country list appears with less than 90,000 bytes transferred, that other pages stay under 80,000, that a repeat visit moves less than 8,000, and that Data Saver and 2G never trigger the globe download.

Not tested: a real 2G network, a real handset, and the time it takes on one particular host (that depends on the server and its distance from the visitor).
