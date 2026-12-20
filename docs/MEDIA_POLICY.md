# Media policy and the opening intro

## What was requested
When the site first opens, show a short intro (about 25 seconds): a photo reel of four photographs, then the globe turns one full time with a few more photographs pinned on it, and then the page drops to the normal home screen. Each photograph must be credible and well sourced.

## How it works (Phase 2)
The intro is `frontend/js/intro.js`. It has two short parts. First comes a photo reel: up to four approved photographs, about 3.75 seconds each (15 seconds), each shown with its caption, credit, licence link, link to the original and link to the country profile as readable text. Then comes an automatic tour: the globe makes exactly one 360° turn, resting for under two seconds at each of up to three countries that have a further approved photograph, and fades out to the home page by itself (about 10 seconds). When there are enough photographs the reel and the globe show different ones, and the mix changes on each visit. A small circular thumbnail of each photograph is pinned on the globe at its country, and a larger card beside (or, on a phone, under) the globe shows the photograph with its caption, credit, licence link, a link to the original and a link to the country profile. Only photographs a person has approved in the `media_assets` table are used. With no approved photographs it is one plain turn of the globe (about five seconds) under the tagline, never a broken or empty box.

Pins mark a country, not an exact location: they sit at the country's label point on the map, so a photograph of one city appears on that city's country and its caption says what and where it is.

```
data/media_manifest.json     candidates, each with the license and creator copied from its Wikimedia Commons page
        │  python tools/fetch_media.py --contact you@example.org
        ▼                    asks the LIVE Commons API for creator and license, REFUSES on any mismatch or on a
frontend/media/*.jpg         non-commercial / no-derivatives license, then downloads and records a SHA-256
data/media_lock.json         in data/media_lock.json
        │  python -m app.cli load-media
        ▼
media_assets (not approved)  a changed file resets any earlier approval
        │  python tools/media_contact_sheet.py   →  open data/review/contact-sheet.html and LOOK at every photo
        │  python -m app.cli approve-media SLUG --reviewer "Your name" --people none|adults|minors [--consent-evidence "..."]
        ▼
GET /api/media/intro         only rows with approved_for_intro = true
        ▼
the intro                    credit, license link, source link, year and country shown with every photograph
```

Run the tools from a machine that can reach `commons.wikimedia.org`, `upload.wikimedia.org` and `thumb.wikimedia.org`. Wikimedia rate-limits (HTTP 429) shared networks, so the tool may need retrying with pauses. **First live run, 17 Dec 2026:** four of six photos downloaded and passed the live license and creator check; Oxfam was still rate-limited; Dharavi was refused because Commons labels its license `FAL` while the manifest lists the long name (a person must confirm the two are the same before adding `FAL` to `accepted_licenses`).

## Rules, and where they are enforced
| Rule | Enforcement |
|---|---|
| Every photo has a named creator and a license that allows reuse | `check_entry` in `app/commons.py` rejects non-commercial (NC), no-derivatives (ND) and unlisted licenses and creator mismatches; the database refuses approval without `credit` and `license_name` |
| Credit and license are shown to visitors | The intro prints the credit, a link to the license, a link to the original and the year with every photograph |
| Every photo has alt text | `alt_text` required before approval; the intro ignores any photo without it |
| A person has looked at the image | `reviewed_by` and `reviewed_at` required before approval (`intro_requires_review`) |
| Who is shown is recorded | `people_depicted` is `none`, `adults`, `minors` or `unknown`; `unknown` can never be approved |
| People shown have consented | adults or minors cannot be marked "not applicable" (`people_need_consent_decision`), and documented consent needs written evidence (`consent_has_evidence`). The CLI refuses `--people adults|minors` without `--consent-evidence` |
| Photos change if the file changes | A different checksum on re-sync resets approval, so a swapped image is never shown on the strength of an old review |
| Captions are factual and dated | Captions repeat only what the Commons description says and state the year ("photographed in 2012"), because conditions change |

## What a database check cannot do: the human review
The software can verify a license, a creator and a checksum. It cannot tell who is in a picture or whether they agreed to be photographed. The assistant that built this can look at an image file, and did for each downloaded photo, but looking is not consent: a photograph cannot tell it whether the people in it agreed to be photographed. It therefore approved only photographs with no identifiable people (reviewer recorded as "Claude (visual and metadata review)"), and a person should still look at those before launch.

Reviewing a photo means opening the contact sheet and checking that:
1. The picture matches its caption and alt text.
2. Nobody is shown in a degrading way, and no child is identifiable unless written consent exists.
3. The framing is dignified: people shown as people, with their circumstances described, not as props for pity.
4. Nothing in the frame identifies a private individual (a face next to a name, a house number, a document).

## Photos researched and held back
Candidates in `data/media_manifest.json` (each license and creator read from its Commons page; creator and license re-verified live by `fetch_media.py`):

| id | Country | Theme | License | People | Status |
|---|---|---|---|---|---|
| `oxfam-drc-water-2012` | Democratic Republic of the Congo | water and sanitation | CC BY 2.0 | adults | not downloaded yet (rate-limited); consent not stated on the page, so it cannot be approved without documented consent |
| `delhi-badarpur-2012` | India | air pollution | CC BY-SA 4.0 | none identifiable (tiny distant silhouettes) | **approved** after visual review. The plant closed in 2018, so the caption says "photographed in 2012" |
| `india-canal-2008` | India | water pollution | CC BY 2.0 | none | **approved** after visual review |
| `kibagare-nairobi-2022` | Kenya | living conditions | CC BY 2.0 | many identifiable people including children, and a readable vehicle plate | downloaded for review, **held back**: no consent documented. Not published in this repository |
| `dharavi-mahim-2016` | India | living conditions | Free Art License 1.3 | possibly | refused by the live check (license label `FAL`); not downloaded |
| `nasa-delhi-haze-2016` | India | air pollution | public domain (NASA) | none | **approved**; viewed: two satellite panels, no people |

Excluded, and why:
- **MSF photograph of a malnourished child at Dolo Ado:** shows an identifiable child, states no consent, and the page lists conflicting licenses.
- **CDC Public Health Image Library 23091 (girl on her mother's lap, Malawi):** public domain, but no consent or release is stated for a child.
- **USAID water-pump photograph:** the page does not say which country it is, so it cannot be linked to a country honestly.
- **Open-defecation photograph, Malawi:** could not be retrieved, so its license and creator are unverified.

### Photographs from thirty-one countries (December 2026)
After the first three, Commons categories such as "Floods in <country>", "Waste in <country>", "Slums in <country>" and "Water pollution in <country>" were read one request at a time (about 110 countries), and each candidate was filtered by a rule before anyone looked at it: a Commons license that allows reuse, a named creator, a description, at least 1000 pixels wide, and no people-words in the title or description. The survivors were downloaded and **each was looked at** (and, when in doubt, a crop of it at full size). A photograph was refused when **any person was visible at the size shown**, apart from specks of distant figures that cannot be identified (the Egypt and Bolivia photographs, noted in their review text). 34 photographs from 31 countries passed. The list with every credit, license, checksum and review note is `docs/MEDIA_CREDITS.md` (generated by `tools/media_credits.py`; a test fails if it is out of date).

Looked at and **not used** (the reason is recorded here so the choice can be checked):
- people visible, so no consent could exist: Papua New Guinea harbour (workers at boats, distant but visible), Brazil monitoring exhibition, Benin flood (a woman carrying a baby), Cambodia (Kampot) flood, Sri Lanka (Batticaloa) flood road, Malaysia (Mentakab) flood, Sierra Leone shore (many people including children), Rwanda vehicle smoke, Nigeria (Lagos) waterside, Uganda (Nansana) drainage street;
- does not show a condition, or the condition cannot be seen: Bosnia river, Mongolia meadow, Venezuela creek (looks clean), El Salvador water plants, Algeria spring, Costa Rica hurricane photograph (poultry), Botswana road (the description does not mention a flood), Hong Kong shop front, Uzbekistan pavement litter, Kazakhstan puddle, Vietnam riverside (mostly sky and water);
- not a photograph: the Angola ECHO situation map;
- not read or downloaded because they are historical, not current conditions: Cuba (1926), Lebanon (about 1920), Thailand (1986-1991).

Photographs whose description is in another language carry a caption that says "our translation". Where the Commons description does not name the country (Zimbabwe, Nigeria), the caption says what the file's Commons category or title says. Licenses and creators were read from the Commons API on the day each file was downloaded; `python tools/fetch_media.py --contact you@example.org --verify-only` re-checks them live.

Freely licensed photographs of children and patients almost never state consent. That is why child and health-subject images are held back until a person finds one with a documented release or the project obtains images directly from an organization that grants permission in writing (for example a charity partner). Requests for such partners belong in Phase 4.

## Balance and wording
The project manual asks for progress and local solutions alongside challenges, and for dignity over sensationalism. The current candidates all show conditions. Before launch, add a few photographs of clinics, schools, water points and community-led work so the intro does not show only hardship. Wording follows the manual: World Bank income groups and phrases such as "communities facing health and development challenges", never "third world".

## Adding a photograph
1. Add an entry to `data/media_manifest.json` (`id`, `commons_title`, `country`, `theme`, `creator`, `credit`, `license_name`, `license_url`, `accepted_licenses`, `taken_year`, `caption`, `alt_text`, `people_hint`). Copy the credit and license exactly from the Commons description. Write the caption from what the page says, not from what the picture seems to show.
2. Run the sequence above. `fetch_media.py --verify-only` checks licenses without downloading.
3. Look at the photograph, then approve it. `python -m app.cli unapprove-media SLUG` takes one down at once.

## Behaviour of the intro
- Plays on the home page whenever the site is opened (a new tab, a bookmark, a search result, a link from another site) and whenever the home page is refreshed. It stays out of the way only once it has played in the same tab and the visitor returns to the home page from another page of the site (or with the Back button). That note is one value in the tab's session storage (`ga.introSeen`, no personal data) and disappears when the tab is closed; an earlier version kept it for good in local storage, and the page now removes that old note. If storage is blocked the intro simply plays on every visit to the home page. Data saver and 2G connections get no automatic intro.
- **Slow connections.** The photographs are large (about 0.5 to 1 MB each), so they are fetched three at a time in the order the intro needs them (reel and globe alternating). The intro starts when everything has arrived or, after 5 seconds, as soon as there are two photographs for the reel and two for the globe; after 15 seconds it starts with whatever has arrived. A photograph that has not arrived is left out of that run and is never shown half-loaded. While it waits the overlay says "Loading the photographs…".
- **Skip intro** and **Esc** close it at any time. **Replay the intro** is on the home page. There is nothing to click through and nothing that must be pressed to reach the site: when the turn is complete the overlay fades and closes by itself.
- **Pause animation** freezes the tour (the camera and the clock) and **Play animation** carries on. Moving keyboard focus onto a photograph's links pauses it too, so they cannot vanish while someone is reading them.
- The tour visits photographs in the order the globe reaches them going east, starting in the widest empty stretch of longitude so the single turn passes each country once. At most six photographs are used, one country at a time in turn, so a long list still covers as many places as possible. A photograph whose country the map cannot draw is left out of the tour rather than placed wrongly.
- Fully usable by keyboard: focus moves into the dialog, cannot leave it while it is open, and returns to the page when it closes. The page behind it is inert for screen readers.
- A screen reader is told about each photograph once, in a polite live region ("Photo 2 of 3. India. caption"). The pins and the globe picture are decorative and hidden from it.
- With "reduce motion" set in the operating system there is no reel and no globe tour: the same photographs appear as a still gallery, all at once, with their credits, and a **Continue to the site** button. Nothing closes by itself. If there are no photographs to show in that case, the intro does not appear (and, unless motion was switched off on purpose, it is tried again next visit).
- On a device without WebGL (or if the globe script fails to load) the photo reel still plays and then the intro ends; the globe is simply left out. With no photographs at all in that case, the intro does not appear and is tried again next visit.
- Fewer than two approved photographs is not a reel: they are shown on the globe tour instead.
- Not shown automatically when the browser asks to save data.
- If the photograph service is down, or every image fails to load, the tour is the plain turn of the globe.
