# Media policy and the opening intro

## What was requested
When the site first opens, show a short intro: the world turning, with photographs of living conditions, pollution and health challenges, each credible and well sourced.

## How it works (Phase 2)
The intro is `frontend/js/intro.js`. It shows a slowly turning globe and, only if a person has approved any, a slideshow of photographs from the `media_assets` table. With no approved photos it is still a globe and the tagline, never a broken or empty box.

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

Run the tools from a machine that can reach `commons.wikimedia.org` and `upload.wikimedia.org`. The build sandbox this project was developed in could not, so **no photographs are downloaded yet and the live fetch path has only been tested against a simulated network**.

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
The software can verify a license, a creator and a checksum. It cannot tell who is in a picture or whether they agreed to be photographed. **The assistant that built this could not view the images either**, so it approved nothing except one NASA satellite image, which cannot show people, and even that should be looked at once before launch.

Reviewing a photo means opening the contact sheet and checking that:
1. The picture matches its caption and alt text.
2. Nobody is shown in a degrading way, and no child is identifiable unless written consent exists.
3. The framing is dignified: people shown as people, with their circumstances described, not as props for pity.
4. Nothing in the frame identifies a private individual (a face next to a name, a house number, a document).

## Photos researched and held back
Candidates in `data/media_manifest.json` (each license and creator read from its Commons page; creator and license re-verified live by `fetch_media.py`):

| id | Country | Theme | License | People | Status |
|---|---|---|---|---|---|
| `oxfam-drc-water-2012` | Democratic Republic of the Congo | water and sanitation | CC BY 2.0 | adults | needs review; consent not stated on the page |
| `delhi-badarpur-2012` | India | air pollution | CC BY-SA 4.0 | none expected | needs review. The power plant in the picture closed in 2018, so the caption says "photographed in 2012" |
| `india-canal-2008` | India | water pollution | CC BY 2.0 | none expected | needs review |
| `kibagare-nairobi-2022` | Kenya | living conditions | CC BY 2.0 | possibly | needs review |
| `dharavi-mahim-2016` | India | living conditions | Free Art License 1.3 | possibly | needs review |
| `nasa-delhi-haze-2016` | India | air pollution | public domain (NASA) | none | pre-approved after metadata review; looking at it once is still advised |

Excluded, and why:
- **MSF photograph of a malnourished child at Dolo Ado:** shows an identifiable child, states no consent, and the page lists conflicting licenses.
- **CDC Public Health Image Library 23091 (girl on her mother's lap, Malawi):** public domain, but no consent or release is stated for a child.
- **USAID water-pump photograph:** the page does not say which country it is, so it cannot be linked to a country honestly.
- **Open-defecation photograph, Malawi:** could not be retrieved, so its license and creator are unverified.

Freely licensed photographs of children and patients almost never state consent. That is why child and health-subject images are held back until a person finds one with a documented release or the project obtains images directly from an organization that grants permission in writing (for example a charity partner). Requests for such partners belong in Phase 4.

## Balance and wording
The project manual asks for progress and local solutions alongside challenges, and for dignity over sensationalism. The current candidates all show conditions. Before launch, add a few photographs of clinics, schools, water points and community-led work so the intro does not show only hardship. Wording follows the manual: World Bank income groups and phrases such as "communities facing health and development challenges", never "third world".

## Adding a photograph
1. Add an entry to `data/media_manifest.json` (`id`, `commons_title`, `country`, `theme`, `creator`, `credit`, `license_name`, `license_url`, `accepted_licenses`, `taken_year`, `caption`, `alt_text`, `people_hint`). Copy the credit and license exactly from the Commons description. Write the caption from what the page says, not from what the picture seems to show.
2. Run the sequence above. `fetch_media.py --verify-only` checks licenses without downloading.
3. Look at the photograph, then approve it. `python -m app.cli unapprove-media SLUG` takes one down at once.

## Behaviour of the intro
- Shown once, on the home page, on a first visit; remembered with one value in the browser's local storage (`ga.introSeen`, no personal data). If storage is blocked it falls back to session storage, then to showing once per page load.
- **Skip intro** and **Esc** close it at any time; **Enter the site** does too. **Replay the intro** is on the home page.
- Fully usable by keyboard: focus moves into the dialog, cannot leave it while it is open, and returns to the page when it closes. The page behind it is inert for screen readers.
- Pause and play stop both the slideshow and the spinning globe. With "reduce motion" set in the operating system nothing moves by itself.
- Not shown automatically when the browser asks to save data.
- Without WebGL it shows the photographs and tagline only.
