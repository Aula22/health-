# Ways to Help: the charity directory

This page explains how listings get into the directory, what each label means, what the site does and does not claim, and how an administrator works with it. The directory is a list of **official pages that people can follow**. It is not a rating, a ranking or advice about where to give.

## What the site promises (and what it never does)

- It **never collects donations or payment details.** Every donation button is a plain link to the organization's own web page, and the host name (for example `www.pih.org`) is printed next to it.
- It **never promises where a gift ends up.** It shows what the organization's own page says about general-fund versus restricted gifts, or says that the page does not say.
- It **never says an organization is "independently audited" or "financially verified"** unless an `independent_audit` check passed with a link to the evidence. The site shows an audit note only in that case.
- It **never shows a verification label that was not earned.** `verified` can only be set after seven recorded checks (below), and editing a verified listing sends it back to `under_review`.
- A suspended listing **disappears from every public list**. The public detail address answers with a stripped-down record that says the listing is not available.

## Labels

| Label shown | Code | Meaning |
|---|---|---|
| Official website identified | `website_identified` | Someone found the organization's official website and read what it says about itself. Not a verification. This is the status every imported listing starts with. |
| Listing under review | `under_review` | A review is in progress, or the listing changed after an earlier review. |
| Verified organization | `verified` | All seven checks below passed, each with a link to the evidence and none older than 365 days, and at least one documented program exists. Counts for one year, then the page shows an "overdue" badge. |
| (not shown) | `suspended` | Removed from public view while a serious problem is looked into. Needs a written reason. |

### The seven checks for "verified"
`legal_identity` (may be `not_applicable` for an informal community group; no other check may), `official_website`, `published_mission`, `documented_activities`, `country_relationship`, `financial_transparency`, `donation_destination`. Each is recorded with an outcome (`passed`, `failed`, `unclear`, `not_applicable`), the date, the reviewer and, for a pass, an https evidence link. Checks are append-only: a later check does not erase an earlier one, and the latest per type counts. An eighth, optional check, `independent_audit`, is what allows the audit note.

## Listing format (JSON for `org-import`)

`python -m app.cli org-import FILE --reviewer "Your name"` takes one object or a list. Unknown fields are rejected. An import can only set `website_identified` or `under_review`; it can never mark a listing verified or suspended. The record is authoritative for the organization's programs (programs missing from it are removed).

```json
{
  "slug": "example-organization",            // lower-case letters, digits, single hyphens
  "name": "Example Organization",
  "org_type": "international_ngo",           // international_ngo | un_agency | national_ngo | community_organization | foundation | other
  "official_website": "https://www.example.org/",
  "mission": "A short paraphrase of the mission, marked as ours.",
  "mission_source_url": "https://www.example.org/about",
  "registration_note": "What the page says about registration, and that we have not checked it.",
  "registration_url": "https://www.example.org/about",
  "transparency_url": "https://www.example.org/reports",
  "transparency_note": "What is published there. We have not reviewed it.",
  "status": "website_identified",
  "programs": [{
    "name": "Name as the organization uses it",
    "description": "One or two sentences, our paraphrase of its page.",
    "issue_category": "primary_care_clinics",  // see the list in backend/app/models.py (ISSUE_CATEGORIES)
    "operating_mode": "direct",                // direct | through_partners | both
    "countries": ["KE", "UG"],                 // ISO 3166-1 alpha-2, only countries the page names
    "source_url": "https://www.example.org/programs/clinics",
    "source_checked_on": "2026-12-18",         // the day the page was read
    "donation_url": "https://www.example.org/donate",
    "donation_type": "not_disclosed",          // general_fund | restricted_program | not_disclosed
    "donation_note": "What the donation page says about how gifts are used."
  }]
}
```

Rules enforced by the code, the database and the tests: every address is `https` with a real host (no user names, IP addresses or `localhost`); text has control characters removed; a program can name a kind of gift (`general_fund` or `restricted_program`) only if it has a donation link, and `not_disclosed` is the honest choice when the page says nothing; program names are unique per organization.

### Writing a record honestly
1. Find the page with a web search, open it, and **read it yourself**. Do not copy a mission statement; paraphrase it and say so ("Our paraphrase").
2. List only **countries the page names**. A country shown only in a photo caption, or a region that is not a country, is left out.
3. Copy **no figures** (percentages, "x% of every gift", beneficiary counts) into a listing. They are claims about effectiveness that we have not checked.
4. Say what you did **not** check ("We have not checked this against a government register").
5. `donation_url` must be the organization's own page, on its own domain. Read what the page says about restricted and general gifts and record that; if it says nothing, use `not_disclosed`.
6. Put the day you read each page in `source_checked_on`.

`backend/tests/test_real_listings.py` checks the committed file for these rules in form (valid, https, donation links on the organization's own domain, real country codes, a plausible retrieval date, no verification or audit claims, paraphrases marked). It cannot check that what the page says is true: that is what a human review is for.

## Administrator commands

| Command | What it does |
|---|---|
| `org-import FILE --reviewer NAME` | Create or update listings from JSON. |
| `org-list` | Every listing, its status, last review date and what is still missing for verification. |
| `org-check SLUG CHECK OUTCOME --reviewer NAME [--evidence-url URL] [--note TEXT] [--on DATE]` | Record one check. A pass needs an evidence link; any other outcome needs a note. |
| `org-status SLUG STATUS --reviewer NAME [--note TEXT]` | Change status. `verified` is refused unless all seven checks have passed within 365 days and the listing has a program. `suspended` needs a note. |
| `reports-list [--status S]` | Public reports about listings. |
| `report-handle ID in_review\|resolved\|dismissed --handler NAME [--note TEXT]` | Work through a report. |
| `audit-list [--limit N]` | The log of every administrative change: who, when, what. |

The reviewer name is written to the audit log. If a listing was prepared by an AI assistant from its official pages and has **not** been reviewed by a person, say so in `--reviewer` (for example `"Claude (AI-assisted research, not a human review)"`); the public page then reads "Not yet reviewed by a person" because no review date is set.

## Public reports

Anyone can report a broken link, outdated information or suspected fraud from a listing: `POST /api/organizations/{slug}/reports` with JSON `{report_type, message (10 to 1000 characters), program_id?}`. This is the only public write in the API.

- **Anonymous.** No name, e-mail or IP address is stored. For rate limiting the server keeps a salted hash of the client address in memory only; it is never written to the database or a log and is lost on restart.
- **Limits.** 5 reports per hour per client and 200 per hour overall (`GA_REPORTS_PER_HOUR_PER_CLIENT`, `GA_REPORTS_PER_HOUR_OVERALL`); JSON only; at most 8 KB; a hidden field that people never see traps simple bots (a filled field is answered with success and stores nothing).
- **Not public.** Reports are never shown on the site. Administrators read them with `reports-list`.

## Where each listing's data comes from
Every record states its source pages. The first real listings (read on 18 December 2026) are in `data/organizations/listings.json` with their sources listed in `data/organizations/README.md`. Nothing in the directory is invented: if no listing exists for a country, the page says so.

## Not done yet
- No person has reviewed any listing; none is `verified`.
- There is no administrator web page; the command line is the only admin tool until the community and accounts work (Phase 5).
- Reports go to the database only; nobody is notified automatically.
- The directory has twelve organizations, a small and uneven sample (several of them describe themselves as faith-based relief charities, and large parts of the world have few or no listings). It is not a list of "the best" or "the most needed" charities and should not be read as one.
