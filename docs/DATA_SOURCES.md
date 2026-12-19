# Data sources, licences and what has been checked

*Read this before loading data or publishing a profile. It records what is loaded, on what terms, how each figure is labelled, and which parts have not yet been checked against the live service.*

## 1. Rules (from the project manual)
- Only sources in the registry with `approval_status = approved` can supply a statistic. The loader and the API both refuse anything else.
- Every statistic carries: indicator, original source, reporting year, retrieval date, link, definition and a pointer to the limits. Missing data shows "Data unavailable". Gaps are never filled.
- The type of figure is always stated: **observed**, **estimated**, **projected** or **modeled**. World Bank series are compilations, so the loader never labels one "observed" (see 3.3).
- Nothing the loader writes is marked `verified`. Every row starts as `unreviewed`, and a profile moves from `not_started` to `in_review`, never to published, without a person.
- Disagreeing sources are both kept and the profile shows them side by side with an explanation.
- The words "third world" are not used as a classification. Countries are grouped by World Bank income group, which is shown with the date it was retrieved.

## 2. What is loaded today

**Real World Bank statistics are loaded into the public website** from recorded API answers committed in `data/worldbank/` (see 3.6). The list of series, the day each was retrieved and a SHA-256 for every file are in `data/worldbank/MANIFEST.json`. **Status on 19 December 2026:** 26 of the 29 catalog series are recorded, plus each country's World Bank region and income group. Two (total population `SP.POP.TOTL`, population density `EN.POP.DNST`) were read from the World Bank's v2 API (`api.worldbank.org`), which holds the newer release (last updated 16 December 2026). The other 24 were read from the World Bank's **Data360** service (`data360api.worldbank.org`, database `WB_WDI`, the same World Development Indicators), because the v2 API answered every observation request with HTTP 502 or timed out for more than half a day. Data360 serves an older release of the database (2026-07-01): in a comparison of total population, 149 of 5,590 country-year values differed between the two releases (for example Portugal 2021, 10,407,707 in v2 and 10,361,831 in Data360), so figures from the two routes can disagree slightly. Every figure therefore says which route and which release it came from (the "original providers" note on the figure, and the version label), and nothing was blended or adjusted. The other three series, refugees by country of asylum (`SM.POP.REFG`), refugees by country of origin (`SM.POP.REFG.OR`) and internally displaced persons (`VC.IDP.TOCV`), are **not recorded, and cannot be from the current database**: when the v2 API answered again (later on 19 December 2026), its series records showed them under source 57, "WDI Database Archives", and a request for their figures from the current World Development Indicators (source 2) answers "The indicator was not found. It may have been deleted or archived." That is also why Data360's WDI list does not carry them. The loader will not present archived series as current World Development Indicators. Nothing was estimated or typed in to fill the gap; the humanitarian section of a profile says that no approved data is loaded. UNHCR, the usual publisher of refugee figures, is on the pending-review list in section 4 until a person approves it; the usual publisher of internal-displacement figures (IDMC) is on no list yet. Where the World Bank has no figure for a country, or a series was not recorded, the profile says so and nothing is estimated. Numbers in `backend/tests/worldbank_fake.py` are invented and labelled "TEST FIXTURE"; they live only in test databases and must never be loaded into the real one (a test checks that the committed recording contains no fixture text).

## 3. The World Bank loader

### 3.1 Series requested
Defined in `backend/app/indicator_catalog.py`. The catalog holds structure only (which series, which profile section, whether up or down is "better", how many decimals). **Names, units, definitions and notes always come from the publisher's own indicator record**, never from this project. 29 World Development Indicators series:

| Series code | Section | Category | Direction used for "improved/worsened" | Extra comparability note |
|---|---|---|---|---|
| `SP.POP.TOTL` | A | demographics | neutral | |
| `EN.POP.DNST` | A | demographics | neutral | |
| `SH.XPD.CHEX.GD.ZS` | B | healthcare_access | neutral | |
| `SH.XPD.CHEX.PC.CD` | B | healthcare_access | neutral | |
| `SH.MED.PHYS.ZS` | B | healthcare_access | up is better | |
| `SH.MED.NUMW.P3` | B | healthcare_access | up is better | |
| `SH.MED.BEDS.ZS` | B | healthcare_access | up is better | |
| `SH.IMM.MEAS` | B | healthcare_access | up is better | |
| `SH.DYN.MORT` | B | healthcare_access | down is better | |
| `SH.STA.MMRT` | B | healthcare_access | down is better | |
| `SH.TBS.INCD` | C | disease_burden | down is better | |
| `SH.HIV.INCD.TL.P3` | C | disease_burden | down is better | |
| `SH.MLR.INCD.P3` | C | disease_burden | down is better | |
| `SH.H2O.BASW.ZS` | D | living_conditions | up is better | |
| `SH.STA.BASS.ZS` | D | living_conditions | up is better | |
| `EG.ELC.ACCS.ZS` | D | living_conditions | up is better | |
| `SN.ITK.DEFC.ZS` | D | living_conditions | down is better | |
| `SH.STA.STNT.ZS` | D | living_conditions | down is better | |
| `SI.POV.DDAY` | D | living_conditions | down is better | yes (poverty lines change between releases) |
| `SE.ADT.LITR.ZS` | E | education | up is better | |
| `SE.PRM.NENR` | E | education | up is better | |
| `SE.PRM.UNER` | E | education | down is better | |
| `SE.PRM.CMPT.ZS` | E | education | up is better | |
| `SL.TLF.0714.ZS` | F | child_labor | down is better | yes (survey definitions differ) |
| `SM.POP.REFG` | G | humanitarian | neutral | |
| `SM.POP.REFG.OR` | G | humanitarian | neutral | |
| `VC.IDP.TOCV` | G | humanitarian | neutral | |
| `SP.DYN.LE00.IN` | H | development | up is better | |
| `NY.GNP.PCAP.CD` | H | development | neutral | |

"Direction" only decides the word shown next to a change ("improved", "worsened", or the neutral "increased/decreased"). It is a reading aid, not a judgement, and is `neutral` wherever a rise or fall is not clearly good or bad.

Some manual topics have **no series yet** (rare diseases, neglected tropical diseases, most humanitarian analysis). They need WHO GHO, UNHCR, UNICEF and other approved sources, each reviewed one at a time. The profile names these topics and says nothing is loaded for them.

### 3.2 Licence and attribution (World Bank Open Data)
Read from <https://data.worldbank.org/summary-terms-of-use> during development (December 2026). **Re-read it before launch; terms can change.**
- Datasets are licensed under **Creative Commons Attribution 4.0 International (CC BY 4.0)** unless a dataset page says otherwise.
- Attribution format the Bank asks for: *The World Bank: Dataset name: Data source (if known)*.
- No implied endorsement, and the World Bank's name and logo are not used.
- Some datasets include third-party data with their own terms. The Bank names original providers in the series' `sourceOrganization` field; the loader stores that text and the profile shows it as "Original data providers named by the World Bank".

Each statistic links to its dataset page, the terms of use and the publisher's series notes (`https://databank.worldbank.org/metadataglossary/world-development-indicators/series/{code}`). The **site footer and the About page must carry the attribution line before any real World Bank figure is published** (still to do; tracked in the open items below).

### 3.3 How each row is labelled
| Field | Value | Why |
|---|---|---|
| `data_type` | `modeled` if the series name says "modeled estimate"; `projected` if the year is after the retrieval year; otherwise `estimated` | These series are compilations. Calling one "observed" would claim a direct count that the source does not state. |
| `verification_status` | `unreviewed` | Only a person sets `verified`. |
| `reporting_year` | the year of the observation | |
| dataset `retrieval_date` | the day the loader ran | A refresh creates a new dataset record; old ones are kept. |
| `limitations` | a pointer to the publisher's notes | The project does **not** invent limitations. The Metadata API format was not verified (3.5), so the loader does not parse it. |
| Region | `wb.region` text statistic, copied into `countries.region` | Taken from the country record the API returns. |
| Income group | `wb.income_group` text statistic; the year shown is the retrieval year | The API does not return the fiscal year of the classification. The Bank updates classifications each 1 July from the previous year's GNI per capita (Atlas method); see <https://datahelpdesk.worldbank.org/knowledgebase/articles/906519>. The profile says "as returned by the World Bank on <date>". |

### 3.4 Behaviour that is tested
Retries with back-off for 429 and 5xx; no retry for other errors; a rejected series code is skipped and reported, and the chunk of countries is bisected to find which code the API refused; nulls are counted and skipped, never stored as zero; non-numeric, non-finite, absurd or wrongly dated values are counted as malformed and skipped; aggregates (regions, income groups) are never loaded as countries; re-running is idempotent; a network failure stops the run but keeps what was already committed; only an approved source can be loaded. 90 loader tests plus 28 deliberate-breakage ("mutation") checks, all caught.

### 3.5 Facts about the API that have **not** been checked live
Taken from the public documentation (WebSearch results opened with WebFetch). When `api.worldbank.org` becomes reachable, run the loader once and compare with this list.
- Base `https://api.worldbank.org/v2`; `format=json`; `per_page` (default 50) and `page`; `date=2000:2010`; countries separated by `;` (the documentation's examples use ISO 3 codes); at most 60 indicators per request and 4,000 characters per URL; no rate limits stated.
- Observation response is `[header, rows]`; header has `page`, `pages`, `per_page`, `total`, `sourceid`, `lastupdated`; a row has `indicator{id,value}`, `country{id,value}`, `countryiso3code`, `date` (a year as text), `value` (a number or `null`), `unit`, `obs_status`, `decimal`.
- Indicator record `https://api.worldbank.org/v2/indicators/{code}?format=json` has `id`, `name`, `unit`, `source{id,value}`, `sourceNote`, `sourceOrganization`, `topics`. **If `sourceNote` (the definition) is missing the loader refuses the series** rather than show a figure without one.
- Country record has `id` (ISO 3), `iso2Code`, `name`, `region{id,iso2code,value}`, `incomeLevel{...}`. Aggregates have region id `NA` (the loader tests the region, not the ISO 2 code, because Namibia's ISO 2 code is "NA").
- **Assumed, not documented in JSON:** the shape of a JSON error (`[{"message":[{"id","key","value"}]}]`). Only the XML form is documented. The client treats any HTTP 400/404 as an error either way.
- The loader sends a `User-Agent` containing the contact address given with `--contact`. Do not fabricate one.

### 3.6 How the public website gets its statistics
The website is a static build with no server, so it cannot call the World Bank when someone visits. Instead:
1. Someone with network access runs `python -m app.cli load-worldbank --countries all --from-year 2000 --contact you@example.org --snapshot-dir DIR`. The loader saves every raw API answer in `DIR` (one file per series, plus the country list). If the v2 API is down, add `--api data360` (host `data360api.worldbank.org`, which the sandbox must allow); `--only CODE,CODE` limits the run to some series, so a long download can be done in pieces. The Data360 route reads the same World Development Indicators database (`WB_WDI`) through `GET /data360/data?DATABASE_ID=WB_WDI&INDICATOR=WB_WDI_<code>` (1,000 rows a page) and `POST /data360/metadata` for the series description, and keeps only the all-ages, both-sexes, whole-country, unscaled, annual rows. It says on every figure that it came from Data360 and which release.
2. `python tools/worldbank_pack.py DIR` checks each recording, compresses it (no other change) and writes it to `data/worldbank/` with `MANIFEST.json` (series code, retrieval date taken from the file name, SHA-256 and size). Nothing is typed in or edited by hand.
3. `tools/export_static.py` loads that folder through the **same loader code** (`backend/app/worldbank_replay.py` answers the loader's requests from the recording, `requests_made` is 0), so the same checks, units, definitions, labels ("estimated" or "modeled", never "observed"), `unreviewed` status, source links and retrieval dates apply. A recording whose checksum no longer matches, or whose series is missing or not in the catalog, stops the build. `MANIFEST.json` says for each series whether it came from `v2` or `data360`.
4. To refresh, repeat step 1 and 2 and commit the new folder. A refresh keeps old dataset records in a database, but the website is always built from the newest recording.

What was observed live (December 2026): the countries answer, the indicator record and the observation rows have the shapes listed in 3.5 (`id`, `name`, `unit`, `source`, `sourceNote`, `sourceOrganization`, `topics`; rows with `countryiso3code`, `date`, `value`, `unit`, `obs_status`, `decimal`; header with `lastupdated`). The JSON error shape is still not observed (the errors seen were gateway errors, HTTP 502, with no JSON body).

## 4. Other approved sources (registry only, nothing loaded)
WHO Data, WHO Global Health Observatory, UNICEF Data, UNESCO Institute for Statistics, ILOSTAT and UNDP Human Development Reports (approved in the manual, seeded as approved). Each needs the same steps as the World Bank before use: read the terms of use from the publisher's own page, confirm the API or download format, write a loader with tests, load into a fixture first, and record the licence summary. Each additional host must be allowed in the sandbox by the project owner; the agent does not work around network blocks.

Sources suggested in the research notes (IHME, JMP, FAOSTAT, NTD, Orphanet, GARD, UNHCR, HDX) stay **pending review** until a person approves them.

### 4.1 Statements from official sources (added 19 December 2026)
Three profile topics have no loaded country statistics: neglected tropical diseases, rare diseases and humanitarian figures (the World Bank archived its refugee and displacement series, see the status paragraph at the top, and nothing else on the approved list carries the other two). On 19 December 2026 the project owner asked in chat that the site "only add information you can get and use other credible peer reviewed articles, websites". Those pages therefore carry **statements and figures that a publisher states on its own page**, kept in `frontend/data/sourced-facts.json` and written by `tools/build_sourced_facts.py` (run it, commit the result; `--check` compares). They are not loaded statistics, never enter the database, and are shown under a separate heading, "From official sources", with the country's own statements first and the worldwide ones after (labelled as the same on every country page).

Rules for an entry (enforced by `backend/tests/test_sourced_facts.py`):
- It is written in our own words; any number must appear in the wording of the page or document itself. A figure known only from a tool's summary of a page is left out (several were, after two summaries mislabelled percentages). Where one page was unclear, a second page of the same publisher was read (for example UNHCR's press summary for the host-country figures).
- It names the publisher, links to the page (https only, from a short list of hosts: WHO and its regional offices, UNHCR, IDMC and the Norwegian Refugee Council's press release on IDMC's report, and the DOI resolver for the one journal article), says the period it covers and the day it was read, and adds a note where the source itself states a limit.
- It makes no claim the site cannot back: no "verified", no endorsement. A person at this project has not reviewed any of it, and the page says so.
- A statement about one country is shown on that country only; a worldwide figure is never shown as a country figure.

Sources used: the World Health Organization (neglected tropical diseases: the NTD Day 2026 page, Global Health Observatory page, questions and answers, the December 2025 progress update, the Kenya sleeping-sickness release, the African Region message, the 2025 lymphatic-filariasis report; rare diseases: the World Health Assembly daily update of 24 May 2025, with PAHO's summary of the resolution); one peer-reviewed article (Nguengang Wakap and others, *European Journal of Human Genetics* 28:165-173, 2020, doi 10.1038/s41431-019-0508-0, which also states its own limits); UNHCR (*Global Trends 2025*, published June 2026, its web summary, press release and refugee-statistics page); and the Internal Displacement Monitoring Centre (*Global Report on Internal Displacement 2026*, summary, with the Norwegian Refugee Council's press release repeating its country figures). These are intergovernmental agencies, an international monitoring body and a peer-reviewed journal; none is a campaigning group. Known limits: UNHCR and IDMC figures are reported by governments and agencies and IDMC itself says nearly three-quarters of the countries hosting conflict-displaced people lacked up-to-date data at the end of 2025; WHO's count of countries that have eliminated at least one NTD changes as countries are acknowledged (the file says "as of 1 December 2026"); the rare-disease prevalence is an estimate from partial data. To refresh: read the newer editions, edit `FACTS` in the script, and update `READ`.

## 5. How to load real data
```bash
cd backend
python -m app.cli init-db && python -m app.cli seed
python -m app.cli load-worldbank --contact you@example.org               # default countries: IN, KE, CD, BD, NG
python -m app.cli load-worldbank --contact you@example.org --countries all
python -m app.cli load-worldbank --contact you@example.org --snapshot-dir data/snapshots   # optional: keep raw responses
python -m app.cli load-worldbank --contact you@example.org --timeout 12 --retries 8          # if some requests hang: wait less per try, try more often
```
Exit status is 1 if the run stopped early (the report says why and what was kept). Review what was loaded before any profile is published; use a database that is **not** a test database.

## 6. Known limits of the current profile pages
- **Flags** are emoji. Windows browsers show the two letters of the country code instead of a flag, so the flag is decorative (`aria-hidden`) and the country name always appears in text.
- **Country names and groupings** follow ISO 3166 (pycountry) and World Bank regions and income groups. This is a default, not a final decision (see ARCHITECTURE.md, open decisions).
- **Comparisons** are offered only for numeric indicators of 2 to 5 countries, always list caveats (missing data, different years, old data, different figure types, different sources, sources that disagree), and show the same-year values when there are any.
- **Charts** draw stored years only; dashed segments cross years with no reported value and are not data. Axes start at zero. Every chart has a table alternative and a text description.
- **Changes over time** need at least 5 years between the first and last stored value; the shown change is first to last stored value, not a trend line.

## 7. Open items before real data goes live
1. Re-read the World Bank terms of use (3.2) before launch; terms can change.
2. Fill `sources.license_summary` for the World Bank from 3.2 (the About page already carries the CC BY 4.0 attribution text and links to the terms).
3. A person reviews each loaded profile (the verification workflow is part of the later admin phase). Until then every figure says "unreviewed".
4. Add approved sources for the topics that currently have none (section 3.1), and have a person review the statements in 4.1 (they are labelled unreviewed).
5. Refresh `data/worldbank/` at least once a year (3.6) and commit it.
6. Decide whether to approve a source for refugee and displacement figures (UNHCR is pending review; IDMC is on no list), since the World Bank has archived its own series (section 1, status paragraph). Optionally refresh the 24 Data360 series from the v2 API's newer release now that it answers again (3.6).
