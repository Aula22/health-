# Global Issues and site search

This note explains how the **Global Issues** page (`frontend/issues.html`) and the **site search** (`frontend/search.html`) were
built, what they rely on, and how a person should review and update them. It is part of the data-review process: the manual says
nothing may be published without a source, so every claim on the issues page is traceable to one of the pages below.

## 1. Global Issues page

### What it is

Seven plain-language explainers, one per issue, each with the same four parts:

| Part | Purpose |
|------|---------|
| What it means | A definition in our own words. |
| How it is measured | The indicator, survey or classification the official sources use. |
| What to keep in mind | The limits of the measure: averages that hide inequality, definitions that differ, changes in method. |
| Official sources / On this site | Links to the pages the text was written from, to organizations working on the issue, and to measures that can be compared. |

**No statistics are printed on the page.** Estimates are revised every year or two, so a number copied here would go stale and
could mislead. The page sends readers to the official pages for current figures. A test (`test_page_carries_no_statistics`) fails if a
percentage, a population count or an unexpected number appears.

Neglected tropical diseases and rare diseases are **separate** sections, as the manual requires. They are defined differently (one
by poverty, geography and neglect; the other by how few people are affected) and a test checks that they stay apart.

### Where the text lives

* Wording: `frontend/locales/en.json`, keys `issues.<id>.title|what|measure|caveat|src.N|compare.N`.
* Structure, source links and links into the rest of the site: the `ISSUES` list in `tools/build_pages.py`.
* After any change run `python3 tools/build_pages.py`. A test fails if the generated page is out of date.

### Sources and the claims they support

Only intergovernmental bodies, their statistical portals and peer-reviewed literature are linked. A test restricts the allowed hosts.
Pages were last read in **December 2026**.

| Explainer | Sources | Claims taken from them |
|-----------|---------|------------------------|
| Healthcare access and universal health coverage | WHO, *Universal health coverage* fact sheet | Definition of UHC; the range of services; SDG indicators 3.8.1 (service coverage index) and 3.8.2 (financial hardship); national averages can hide inequalities linked to income, education and place. |
| Neglected tropical diseases | WHO, *Neglected tropical diseases* Q&A; *The Lancet Global Health* (2021), WHO criteria table | Mainly tropical areas, mainly people in poverty; many pathogen types; "neglected" because of little attention and funding; the four WHO criteria; progress tracked by people needing interventions and countries that eliminated at least one NTD. |
| Rare diseases | *Orphanet Journal of Rare Diseases* (2024), operational description; PubMed record of a systematic review of definitions in 32 jurisdictions | No single accepted definition; prevalence thresholds, fixed numbers or national lists; prevalence preferred over a count that grows with the population; rare cancers and infections often described by incidence. |
| Clean water, sanitation and hygiene | UNICEF Data (drinking water, sanitation); WHO water, sanitation and hygiene monitoring | WHO/UNICEF Joint Monitoring Programme since 1990; the service ladders; "basic" means an improved source within a 30-minute round trip (water), an improved facility not shared with other households (sanitation), handwashing with soap and water on the premises (hygiene); "safely managed" definitions; inequality between rural and urban, regions and wealth groups; water collection falls more on women and girls. |
| Child nutrition | UNICEF Data (child malnutrition); WHO publication on the joint estimates' standard methodology | Plain-language definitions of stunting, wasting and overweight; estimates by UNICEF, WHO and the World Bank every second year; SDG target 2.2; less data since COVID-19; no joint estimates for combined conditions. |
| Education and school enrolment | UNESCO Institute for Statistics fact sheet (2019); World Bank metadata for children out of school | Definition and calculation of the out-of-school rate (SDG indicator 4.1.4); data come from the UIS annual survey; method has changed over time; administrative records. |
| Child labor | UNICEF Data (child labour); ILO 2024 global estimates FAQ; ILOSTAT concepts and definitions | Definition; not all work is child labor; the three international standards; household surveys as the main source; different national definitions; MICS revision in 2010; hazardous household chores; "working children" is the broadest, wider group. |

### How to review it (every six months, and whenever a source page changes)

1. Open each linked source and check that every sentence in the locale file is still true.
2. Check that no source page has moved. A broken link is a reason to replace it, not to delete the claim silently.
3. Change `issues.how.4` ("last checked ... December 2026") to the new month **only after** the whole page was re-checked.
4. If a health, education or child-protection specialist reviews the page, record who and when here. **No specialist has reviewed it yet.**

### Links into the rest of the site

* "See organizations working on this issue" opens `help.html?issue=<category>`. If no organization is listed for that topic, the
  directory says so ("No organization is listed yet for ...") and shows every listing, rather than silently ignoring the link.
* "Compare countries on ..." opens `compare.html?indicator=<code>`. The compare page offers a measure only when real data for it has
  been loaded. If a source has not been loaded, the page says so; it never shows invented numbers.
* The children-in-employment measure is not presented as "child labor": the explainer says it counts all working children, a wider group.

## 2. Site search

`search.html` is reachable from the footer of every page and from the home page. It does not replace the country search on the home page.

### What it searches

| Group | Where the answers come from |
|-------|-----------------------------|
| Countries and territories | `GET /api/countries?q=` (ignores case and accents). |
| Global Issues explainers | The explainer text in the locale file, plus a short hidden list of everyday words (for example, "dengue" for neglected tropical diseases). |
| Ways to Help topics | The directory's topic categories and their everyday words (for example, "refugees" for emergency and humanitarian response). |
| Measures to compare | `GET /api/indicators`, filtered in the browser. Only measures with loaded data exist. |
| Organizations | `GET /api/organizations?q=`. Suspended listings are never returned by the API. |

Everything shown exists on this site. A search never asks an outside service, never stores the query, and never puts the query into
HTML (results are written with `textContent`). If one part cannot be reached, the others are still shown and the page says which part failed.

### The hidden word lists

`search.kw.*` keys in the locale file hold words people may type that are not in a topic's name. They are used only for matching and are
never shown. They contain no figures and name only well-known conditions that belong to the category (for example malaria under infectious
diseases, and dengue, rabies, leprosy and trachoma under neglected tropical diseases, which are on WHO's list). A person reviewing
the site should check these lists for errors, because a wrong word would send someone to the wrong topic.

### What it does not do

* It does not search the text of community discussions (those need an account and moderation rules of their own).
* It does not search inside country profiles' statistics.
* It has no spelling correction beyond ignoring case and accents. When nothing matches it says so and offers the three browsing pages.

## 3. Tests

* `backend/tests/test_frontend_issues_static.py`: structure, official https-only sources, no statistics, separate NTD/rare sections, valid directory and compare targets.
* `backend/tests/test_frontend_search_static.py`: form works without scripts, script and page ids agree, topics equal the directory categories, only read-only endpoints, no unsafe DOM writes.
* `tests/e2e/test_search.py`: the issues page and the search in a real browser (accents, plain words, organizations, measures, failures, history, keyboard, no scripts, unsafe input).
