# Accounts, community and moderation (Phase 5)

This is the reference for everything that involves a person's account: what is stored, what the rules are, how the
pages talk to the server, how moderation works, and what is **not** done yet. It follows manual Parts VIII (community),
IX (privacy) and XIII (security). Where the software cannot keep a promise the manual would like, this page says so.

## 1. What a visitor can and cannot do

| | No account | Signed in, active | Moderator | Administrator |
|---|---|---|---|---|
| Read every page, post and comment | yes | yes | yes | yes |
| Post, comment, react, report | no | yes (address confirmed, when this site can send e-mail) | yes | yes |
| Edit or delete their own post or comment | no | yes (a moderator-hidden item can only be appealed) | yes | yes |
| See held or hidden items of other people | no | no | yes | yes |
| Approve, hide, remove, restore; warn; suspend (at most 30 days) | no | no | yes (not on staff, not on themselves) | yes (suspend up to 365 days) |
| Ban or lift a ban, change roles | no | no | no | yes |
| Read the audit log, privacy requests, directory admin | no | no | no | yes |

Accounts are optional. There is **no private messaging**, so every conversation can be seen and reported.

## 2. What is stored about a person

`users`: internal id, e-mail address, Argon2id password hash, display name (and a normalized copy used for uniqueness),
role, status (`active`, `suspended`, `banned`, `deleted`), the dates the account was created and the address confirmed, and the
end of a suspension. Nothing else. The site never asks for a real name, address, identification, health history,
demographic details or money, and the privacy page asks people not to post them.

Other tables that mention a person: `sessions` (a SHA-256 of the cookie value, never the value; the CSRF token; dates), `email_tokens`
(SHA-256 of the one-time link value), `posts`, `comments`, `post_reactions`, `comment_reactions`, `content_reports`,
`moderation_actions`, `appeals`, `privacy_requests`, and `audit_log` (administrator actions). The full column list is in
`docs/schema_mysql.sql`.

E-mail addresses are never shown to other members. Administrators see a masked address in lists and the full address only
when they open an account; **each such view is written to the audit log**.

**Deleting an account** erases the e-mail address, password hash and display name (the row stays as a tombstone so moderation records keep
their meaning), ends all sessions and removes reactions and appeals. Posts and comments stay and show "Deleted user", unless the
person ticks the box to remove them as well. The person must give their password.

**Export.** `GET /api/account/export` returns everything held about the signed-in person as a JSON download.

**People without a working account** can use the form on the privacy page (`POST /api/privacy-requests`). The contact address and the
text are erased once an administrator marks the request done or declined.

## 3. Sign-in design

- **Server-side sessions.** One cookie (`ga_session`, or `__Host-ga_session` when cookies are secure) holding a random value; only its SHA-256 is stored.
  `HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` in production. A session ends after 14 days, after 7 days without use, on sign-out, on "sign out on every device",
  and whenever the password changes or is reset. At most 10 sessions per person; signing in again creates a new session (the old value is never reused).
- **CSRF.** Every change made while signed in must carry the `X-CSRF-Token` header (the value comes from `GET /api/auth/me`; the page script adds it). In
  addition, a global check refuses any state-changing request whose `Origin` header names a different site than the one it was sent to
  (or an origin not in `GA_CORS_ORIGINS`).
- **Passwords.** 10 to 128 characters, no composition rules, but refused when: in a list of common passwords (also with digits added, or repeated), or when they contain
  the person's e-mail name or display name. Hashing is Argon2id. The fast test hasher exists only behind `GA_INSECURE_FAST_PASSWORD_HASH`, and the app refuses to start in production with it set.
- **Brute force.** Per-address limits on registration, sign-in, token use and password-reset requests; after 5 wrong passwords the account is locked for 15 minutes.
  Locking tells an attacker that the account exists. That is a documented trade-off: without it a determined guesser is not slowed per account.
- **Not revealing accounts.** Wrong e-mail and wrong password give the same answer; "forgot password" gives the same answer whether or not the address has an account.
  Registration does tell a person that an address is taken (it has to, for the form to be usable); this is a known limit.
- **E-mail.** Confirmation links last 24 hours, reset links 60 minutes, both single-use. The secret sits after a `#` in the link (`verify.html#token=...`) so it is not
  sent to any server in a request line or a `Referer`, and the page removes it from the address bar. **If `GA_SMTP_HOST` and `GA_SMTP_FROM` are not set the site sends no mail:**
  nothing then needs confirming, and "forgot password" answers that it is not available instead of pretending. Real mail delivery has been tested only against a local test SMTP
  server in the test suite, never against a provider.
- **Display names.** 3 to 30 characters; names that imitate staff or the site (for example "admin", "moderator", "support", "Global Awareness", with digits or spacing) are refused;
  uniqueness ignores case, spaces and `. _ -`.

## 4. Posts, comments, reactions

Seven categories (Global Healthcare, Country Discussions, Education and Child Welfare, Humanitarian Initiatives, Research and Resources,
Questions and Discussions, Ideas for Change), an optional country. A title has 5 to 150 characters and a post 10 to 10,000; a comment has 2 to 3,000 and may nest three levels deep.
**Everything is plain text**: links are not clickable, markup is displayed as text, and the browser tests post `<script>` and `onerror` payloads to prove it.
Reactions are `helpful`, `insightful` or `supportive`, one per person per post or comment, never on your own. Other people see only totals.

Rate limits (per account, per hour, configurable): 6 posts, 30 comments, 120 reactions, 20 reports.

## 5. Layers of moderation (manual Part VIII)

1. **Automatic screening** (`screening.py`). A small rule set, deliberately simple and explained to writers:

   | Result | Rules |
   |---|---|
   | *warn* (the writer is shown why and may post anyway or edit) | insults aimed at a person ("you are an idiot"), a street address, a miracle-cure or similar health claim, text that is mostly capital letters, one word or sentence repeated over and over, three links |
   | *hold* (saved, visible only to the author and staff until a person decides) | a threat against a person, dehumanizing phrases, an e-mail address or phone number, payment or fundraising wording (for example a wallet address, "send me money", gift cards), a link-shortener, four or more links, any link from an account under 24 hours old |

   **It is not an understanding of language.** It misses things, flags harmless text and has **no list of slurs**: shipping one needs a reviewed, multilingual list kept by people who read the languages, and an English-only list would give a false sense of safety.
   It cannot judge misinformation or context. Treat it as a way to put some things in front of a person sooner, never as the moderation itself.
2. **Warning and confirmation.** A *warn* result returns HTTP 409 `needs_confirmation` with the reasons; the page shows them and offers "Post anyway" or "Go back and edit".
3. **Human review.** The queue (`moderation.html`) lists held items with the reason they were held, and items with open reader reports.
4. **Reader reports.** Anyone signed in can report a post or comment once. Reports from three different accounts, each older than 24 hours, hold the item automatically (recorded as an automatic action) until a moderator looks.
   The author never sees who reported.
5. **Moderator decisions.** Approve, restore, hide or remove; warn or suspend a person. Every decision needs a written reason (5 to 500 characters) and is recorded in `moderation_actions`
   with who decided and when. Moderators cannot act on staff or on themselves.
6. **Warnings, suspensions, bans.** Administrators can ban and lift bans and can suspend for up to a year. A suspended or banned person can still read and can still appeal.
7. **Appeals.** The affected person sees every decision about them, with the reason, on their account page and can appeal each decision once. A **different** moderator decides (an administrator may decide any appeal); overturning
   reverses the decision (content published again, suspension or ban lifted) and is recorded.
8. **Audit trail.** `moderation_actions` records decisions; `audit_log` records administrator actions (role changes, viewing full addresses, privacy requests, directory changes). Role changes are written to both. The last administrator cannot be demoted.

**Not done, and why it matters:** the project has no moderators yet. Someone has to be chosen, trained, told the guidelines and given a way to say they are overloaded. Software cannot supply that.
Until then, the site should not be opened to the public with the community switched on.

## 6. The pages

| Page | Purpose |
|---|---|
| `community.html` | List with category, country and text filters (kept in the address so a view can be shared), 20 per page |
| `discussion.html?id=` | A post, reactions, comment tree, edit/delete/report for the right people, moderator tools for staff |
| `discussion-new.html` | Posting form with the warn-and-confirm step |
| `login.html`, `register.html`, `forgot.html`, `reset.html`, `verify.html` | Accounts. `?next=` only follows this site's own pages (`GA.safeNext`) |
| `account.html` | The person's details, change name, password, e-mail, download, sign out everywhere, delete, moderation notices and appeals |
| `moderation.html` | Review queue, appeals, recent decisions (moderators and administrators) |
| `admin.html` | Overview, accounts and roles, directory checks and status, listing reports, privacy requests, audit log, data review, platform health |
| `privacy.html`, `terms.html`, `guidelines.html` | The rules, written to match what the software does |

Pages hide what a person cannot use, but **the server decides**: browser tests also call the staff endpoints as an ordinary member and as a moderator and expect HTTP 403.

## 7. Facts the operator must decide or provide

- **Moderators and a moderation policy** (see above).
- **Legal review of `privacy.html` and `terms.html`.** They describe what the software does, in plain language. They are not legal advice, they have not been reviewed by a lawyer, and
  requirements differ by country (for example, rules for children's data and for data protection regulators). Review before opening registrations.
- **Minimum age.** The pages say accounts are for people aged 16 or older. The software does not check age and cannot. Decide the age for the audience and the law that applies.
- **Backups.** Say how long backups are kept; deleted data can survive in them.
- **Mail.** Set `GA_SMTP_*` and `GA_PUBLIC_BASE_URL` to enable address confirmation and password reset, and test with a real provider.
- **Single origin.** Sign-in cookies use `SameSite=Lax`. Serve the pages and the API from the same site name (for example `/api` behind one reverse proxy). Hosting the pages on one domain and the API on another will not keep people signed in.
- **Creating the first administrator**: `python -m app.cli create-staff --email … --name … --role admin` (the password is read from the `GA_NEW_PASSWORD` environment variable or asked for; never put it on the command line).

## 8. What the tests cover

- Backend (about 350 tests for this phase, counting the parametrised static checks; on SQLite and MariaDB): registration, passwords, sign-in, lockout, sessions and their limits, CSRF and origin checks, caching headers, e-mail with a real local SMTP server, every screening rule and some false-positive guards,
  posting, comments, reactions, reports and automatic holds, moderation permissions, appeals, role changes, the admin API, deletion and export, database-level constraints written as raw SQL, the staff command-line tool.
- Static: every server error code, screening rule, category, reason, role, status and action has text; every element a page script asks for exists in its page; scripts never build markup from text or use browser storage for secrets; password fields have the right `autocomplete`; the legal pages make no impossible promises.
- Mutation checks (`python tools/mutation_check.py`): 65 deliberate breaks of the account, session, posting, moderation and privacy code; all are caught by the tests (two were not at first, and tests were added for them).
- Browser (Chromium, 34 tests for this phase): reading without an account, sign-up, sign-in and out with a wrong password, keyboard-only sign-in, weak passwords explained beside the field, redirects, posting, editing and deleting, the warn-and-confirm step, a held post that stays private until approved, hostile text shown as text, comments, replies, reactions and reports, suspended accounts, moderator decisions and appeals between two moderators, access control for visitors, members and moderators, the admin dashboard and a role change,
  changing name and password, the data download, two-step account deletion, signing out everywhere, the privacy form, 375 px phone layout and touch-target size.

**Not tested:** real screen readers, real mail providers, HTTPS cookies in a deployed setting (`Secure`, `__Host-`), and behaviour under real load.
