# Privacy review (Phase 6)

> **The public website holds nothing about a person.** It has no accounts, comments, forms or analytics, sets no cookies and keeps one note in the reader's own browser (that the opening tour has been seen). Its privacy page says so and names GitHub Pages as the host, which logs visitor IP addresses under GitHub's own statement (`docs/DEPLOYMENT.md` section 1; `tests/e2e/test_static_site.py` checks that no cookie is set). **The rest of this review covers the server version** (accounts and community), which is not published.

Each item the software holds about a person, why, where, for how long, who can see it, and whether the public privacy page says so.
It was written by reading the code, not from memory, and it follows manual Part IX (collect the minimum, say what you collect, let people see, correct and delete).

**This is an engineering review, not legal advice.** The privacy, terms and guidelines pages describe what the software does. They have **not** been reviewed by a lawyer,
and what the law requires depends on where the site is run and where its visitors live (for example the GDPR, the UK GDPR, or US state laws). Have them reviewed before launch.

## 1. Data items

| Item | Purpose | Where | How long | Who can see it | On the privacy page |
|---|---|---|---|---|---|
| E-mail address | Sign in; confirm the address; reset a password | `users.email` | While the account exists; erased on deletion | The person; administrators who open the account (each view is written to the audit log, lists show it masked) | Yes |
| Password hash (Argon2id) | Check the password | `users.password_hash` | While the account exists; erased on deletion | Nobody (not shown by any route or tool) | Yes |
| Display name | Shown next to posts and comments | `users.display_name` (+ a lower-case copy to keep names unique) | While the account exists; erased on deletion (posts then show "Deleted user") | Everyone | Yes |
| Created, confirmed and restricted-until dates; role; status | Run the account, sanctions and staff powers | `users` | While the account exists | The person; staff | Yes |
| Session | Stay signed in | `sessions`: SHA-256 of the cookie value, CSRF token, created, last used, expires | Ends after 14 days, 7 days idle, on sign-out, on password change; **rows are removed by the daily `purge-expired` job** | Nobody | Yes (the cookie and its limits) |
| One-time e-mail link | Confirm an address; reset a password | `email_tokens`: SHA-256 only, purpose, dates | Valid 24 hours (confirm) or 60 minutes (reset); **removed by `purge-expired` once used or expired** | Nobody | Yes |
| Posts, comments | The community | `posts`, `comments` (with the author's id) | Until the author or a moderator removes them; an author may delete them with the account | Everyone (held or hidden items: the author and staff) | Yes |
| Reactions | Show helpful, insightful, supportive totals | `post_reactions`, `comment_reactions` | Removed with the account | Others see totals only | Yes |
| Content report | Let people flag a post or comment | `content_reports` (reporter's id, reason, details) | Kept after the account is deleted, with the reporter's id emptied | Staff (not the author of the reported item, never shown to the reported person) | Yes |
| Moderation action, appeal | Record who decided what, when and why; allow an appeal | `moderation_actions`, `appeals` | Actions are kept (without e-mail or name once the account is deleted); appeals are removed with the account | The affected person sees decisions about them; staff see all | Yes |
| Audit log | Accountability for administrator actions | `audit_log` (who, what, when, a short note) | **No limit is set in the software.** The operator must decide (see section 3) | Administrators | Partly: the page mentions the record of account views and moderation, not the whole log |
| Privacy request (no account) | Answer a deletion, access or correction request | `privacy_requests`: contact address and text | Contact and text are erased when an administrator marks the request done or declined | Administrators | Yes |
| Public listing report (broken link, suspected fraud) | Keep the charity directory accurate | `listing_reports` (type, free text, status, who handled it): no name, e-mail address or IP address is stored; the free text could still contain whatever a person types, so reviewers should not copy it elsewhere | Never deleted by the software; see section 3 | Administrators | The report form says reports are anonymous and that no name, e-mail or address is stored |
| IP address, in memory | Rate limits and brute-force limits | Hashed with a random salt, held in the application's memory only | Seconds to hours (the longest window is a day); lost on restart; never in the database | Nobody | Yes |
| IP address, time, path, browser name | Ordinary web-server logs | The web server or reverse proxy, **outside this software** | Whatever the operator sets | The operator | Yes ("may keep ordinary technical logs") |
| "The intro has played" note | Do not replay the opening tour when the visitor returns to the home page from another page of the site | The visitor's own browser, in session storage (this tab only) | Until the tab is closed | The visitor | Yes |

**Not collected, by design:** real names, postal addresses, phone numbers, government or financial identifiers, health history, demographic details, location, advertising or analytics identifiers, fingerprints. There are no third-party scripts, fonts, maps or trackers: the site makes no request to any other host (a test fails if it does), and cookies are set only by signing in.

## 2. People's rights, and how each one works

| Right | How it works | Tested |
|---|---|---|
| See my data | `GET /api/account/export` (a button on the account page) returns the account details, every post and comment, the number of reactions given, every moderation decision about the person, and the reports and appeals the person made, as JSON. It leaves out the password hash, other people's accounts, and who reported the person's posts (the privacy page says reports are never shown to the person reported). The signed-in devices and the individual reactions are not itemised | `test_accounts_api.py` |
| Correct my data | Change display name, e-mail (needs the password and a new confirmation) and password on the account page | `test_accounts_api.py` |
| Delete my data | The account page's delete button (needs the password) erases e-mail, password hash and display name, ends all sessions, removes reactions and appeals; posts and comments are kept as "Deleted user" unless the person ticks the box to remove them too. The database itself refuses a deleted account that still holds an e-mail or password | `test_accounts_api.py`, `test_community_database.py` |
| Ask without an account | The form on the privacy page (`POST /api/privacy-requests`, limited per address and per day; a hidden field catches bots) | `test_admin_api.py` |

A request made without an account is handled by an administrator by hand, which means by a person reading the request and the database. The site cannot verify
that the person who wrote to the contact address owns an account, so an administrator should confirm by sending a message to the account's own address before showing or deleting anything.

## 3. Decisions that belong to the person who runs the site

1. **Retention of the audit log and of handled listing reports.** The software never deletes them. Choose a period (for example 2 years), write it on the privacy page, and delete older rows with a scheduled job. Deleting audit rows is itself a decision that should be recorded.
2. **Backups.** State how long they are kept and encrypt them (the page already says older copies can hold deleted data until they expire).
3. **Web-server logs.** State the period, limit who can read them, and consider shortening or anonymising IP addresses in the log format.
4. **Accounts that never confirm their address.** The software does not delete them. If the site can send mail, consider removing accounts older than, say, 30 days that never confirmed, with a notice on the privacy page.
5. **A named contact** for privacy questions that is not a public issue page, and a named person responsible for answering requests within the time the applicable law sets.
6. **Age.** The pages say accounts are for people aged 16 or older. The software cannot check this and does not ask for a birth date (asking would collect more data). If the site is aimed at young people, the law may require more.
7. **Where the data lives.** Cross-border transfers and the host's own terms may matter; the software has no opinion.

## 4. Things a reviewer should look at again after any change

- A new table or column that can identify a person: add it to the table above and to the privacy page, and to the export in `accounts.export_account` (the export tests check the parts they name, so extend them: nothing compares the export with every column automatically).
- A new log line: logs must never contain a password, token, cookie, e-mail address or post text.
- A new third-party request of any kind (script, font, image, analytics): the privacy page says there are none, and a test enforces it.
