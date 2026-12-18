# Security (Phase 6)

> **The public website is plain files** (no server code, no database, no sign-in, nothing to log in to or to submit), which removes most of what this page protects. What remains for it: a content policy in each page (scripts only from the site itself, tested in a browser), no inline code, links to other sites marked `noopener`, and a build that publishes only what the repository holds, never a database. **The rest of this page describes the server version** (accounts and community), which is not published.

This page says what the software does to protect people and the site, how each protection is tested, what the person
who runs the site must still do, and what is **not** covered. It follows manual Part XIII. It does not promise perfect
security: nothing can, and this project has not had an outside security review or a penetration test.

## 1. What is protected, from whom

| Threat | What the software does | Where it is tested |
|---|---|---|
| Someone guesses or steals a password | Argon2id hashing (64 MiB, 3 passes); common and personal passwords refused; per-address limits on sign-in; 5 wrong passwords lock an account for 15 minutes; a changed or reset password ends every session | `test_accounts_api.py`, `test_account_email.py` |
| A copied or planted session cookie | Cookie holds a random value, the database keeps only its SHA-256; a new value is made at every sign-in (a cookie planted before sign-in is never adopted); sign-out kills the copied cookie; `HttpOnly`, `SameSite=Lax`, `Secure` + `__Host-` prefix in production; at most 10 sessions per person; 14-day and 7-day-idle limits | `test_security.py` (session fixation, copied cookie, flags), `test_accounts_api.py` |
| Another website makes a visitor's browser act (CSRF) | Every change while signed in needs the `X-CSRF-Token` header **and** a same-site `Origin`; the Origin check covers every write route, signed in or not | `test_security.py::test_no_state_changing_route_accepts_another_site_as_origin` |
| A member reaches what only staff may | Every one of the 62 routes has a written access rule (visitor / member / moderator / administrator); the test derives the rules from the real routes, so a **new route without a rule fails the suite**. Staff powers stop at once when a role is removed or an account is suspended or banned | `test_security.py` (access matrix), `test_moderation_api.py`, `test_admin_api.py` |
| SQL injection | All queries go through SQLAlchemy with bound parameters; 15 injection-style payloads are sent to every query parameter and a search made of SQL matches nothing instead of everything | `test_security.py` |
| Script injection (XSS) | The API only answers JSON with `nosniff`; page scripts write text with `textContent`, never HTML; the page policy (CSP) allows no inline script, no `eval`, no other host; three small style blocks from the globe library are allowed by their exact SHA-256 hashes (a test recomputes them) | `test_security.py`, `test_frontend_static.py`, `tests/e2e` |
| Clickjacking, content sniffing, referrer leaks | `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`; on every kind of response (pages, API, errors, 404s) | `test_security.py::test_every_kind_of_response_carries_the_security_headers` |
| Oversized or endless uploads | API writes over 128 KiB are refused with 413 before the app reads them: by the declared length, and by counting a body sent in chunks or one that lies about its length | `test_security.py` |
| Secrets in answers | A password never appears in any response; validation errors on account and community routes never echo what was typed; an internal error returns a plain message and logs only the method and path, never the query, body or cookies | `test_security.py` |
| Private answers stored or leaked by caches | Account, community-write, moderation, admin and privacy-request answers are sent `Cache-Control: no-store` and are **never compressed** (compressing a page that holds a secret next to attacker-influenced text is the BREACH attack). Public data is never cached by the browser, so a suspended charity disappears at once | `test_security.py`, `test_low_bandwidth.py` |
| Reading files that are not public | Only the `frontend/` folder is served; a list of traversal tricks (`..`, encoded dots, backslashes, null bytes) returns 404; the frontend folder holds only public file types; API documentation and the schema are not served in production | `test_security.py` |
| Secrets committed to the public repository | A test scans every tracked file for key shapes (private keys, GitHub, AWS, Slack, API keys) and checks that only `.env.example` is tracked | `test_security.py` |
| A vulnerable dependency | `pip-audit` on `backend/requirements.txt` and `requirements-dev.txt` reported no known vulnerabilities on 18 December 2026. This is a point-in-time result: run it again before every deployment (`.github/workflows/ci.yml` does; GitHub has not run it yet) | `pip-audit` |

Moderation, appeals, the audit log, listing-report handling and the rules for who may suspend or ban whom are described in `docs/COMMUNITY.md`.

## 2. Database accounts: least privilege

The website needs to **read and write rows**. It never needs to create, alter or drop tables, to grant rights, or to read other
databases. Use two database users:

| User | Rights | Used for |
|---|---|---|
| owner (for example `ga_owner`) | `ALL PRIVILEGES ON global_awareness.*` | `init-db`, migrations, backups' restore. Never given to the running website |
| application (for example `ga_app`) | `SELECT, INSERT, UPDATE, DELETE ON global_awareness.*` | the running website and the command-line tools that only change rows (`seed`, `create-staff`, `purge-expired`, `org-*`, `load-worldbank`) |

```sql
CREATE DATABASE global_awareness CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'ga_owner'@'%' IDENTIFIED BY '<long random password>';
CREATE USER 'ga_app'@'%'   IDENTIFIED BY '<a different long random password>';
GRANT ALL PRIVILEGES ON global_awareness.* TO 'ga_owner'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON global_awareness.* TO 'ga_app'@'%';
```

Restrict `'%'` to the address the website runs from. `backend/tests/test_least_privilege.py` **proves** these rights are enough: it creates a throw-away
database with exactly these two users on MariaDB, then runs the whole journey (sign-up, e-mail confirmation, password reset, posting, commenting, reactions,
reports, moderation, appeals, sanctions, privacy requests, the administrator pages, export and deletion) as the application user, and checks that
`CREATE`, `ALTER`, `DROP`, `TRUNCATE`, `CREATE INDEX`, `GRANT`, `CREATE DATABASE`, `CREATE USER` and reading `mysql.user` are all refused. It runs when
`GA_TEST_ROOT_DATABASE_URL` names an administrator account of a test server and is skipped otherwise.

## 3. What the person running the site must do

These cannot be done by software that does not control the server. None of them has been tested here (there is no live deployment).

1. **HTTPS only.** Serve the site over HTTPS and set `GA_ENVIRONMENT=production`: that turns on `Secure` cookies with the `__Host-` prefix, HSTS, and hides the API documentation. `deploy/Caddyfile` (used by `docker-compose.yml`, see `docs/DEPLOYMENT.md`) obtains and renews certificates automatically; it has not been run against a real domain.
2. **Real client addresses.** The rate limits count by the address that connects. Behind a reverse proxy that is the proxy, so every visitor would share one limit unless the proxy's forwarded address is trusted. The Docker image starts the server with proxy headers trusted **only from the proxy's own address** (`GA_TRUSTED_PROXY`); `test_proxy_headers.py` runs a real server both ways, including a forged first address in the chain. `python -m app.cli check-config` refuses an unsafe production setup (docs/DEPLOYMENT.md).
3. **Rate limits are kept in memory, per process.** They reset when the server restarts and are multiplied by the number of worker processes. Run one worker, or accept looser limits. (Sessions live in the database, so several workers work for sign-in.)
4. **Strong secrets, never in the repository.** Database passwords and the SMTP password are environment variables (`GA_DATABASE_URL`, `GA_SMTP_PASSWORD`), not code. `.env` files are ignored by git.
5. **The first administrator** is created on the server with `python -m app.cli create-staff` (the password comes from the environment or a prompt, never an argument). There is no way to become an administrator through the website.
6. **Daily clean-up.** Schedule `python -m app.cli purge-expired` once a day. It deletes sessions that have ended or been idle for more than seven days, and e-mail links that are used or expired. It cannot sign anyone out who could still sign in.
7. **Backups.** Back up the database, keep the backups as long as the privacy page says (it asks the operator to state the period), and encrypt them. A restored backup can contain accounts that were deleted after the backup was taken: delete them again after any restore.
8. **Logs.** Web-server logs contain IP addresses, times and paths (a search shows up as `?q=…`). The privacy page says so. Decide how long they are kept (30 days is a common choice) and who can read them.
9. **Updates.** Re-run `pip-audit` and the tests before each deployment; apply operating-system and database security updates.
10. **E-mail.** Without `GA_SMTP_HOST` and `GA_SMTP_FROM` the site sends no mail and people cannot confirm addresses or reset passwords (the site says so on the pages). Use an authenticated sender domain (SPF, DKIM) so messages are not treated as spam. Sending through a real provider has **not** been tested; only a local test server was used.

## 4. Known limits, said plainly

- **No penetration test, no third-party review, no load test.** Automated tests prove the protections above exist and behave as written; they do not prove nothing was missed.
- **Registration reveals that an address is taken** (the form could not work otherwise). Sign-in and "forgot password" do not reveal whether an account exists. Locking an account after five wrong passwords tells an attacker the account exists; the alternative (no per-account lock) lets a patient guesser try without limit.
- **Anyone who controls the database can read** e-mail addresses, posts and moderation records; administrators can open accounts (each full-address view is logged).
- **No two-factor sign-in** and no CAPTCHA. Posting needs a confirmed address when the site can send mail, posts are limited per hour, and text that shares contact details or asks for payments is held for a moderator.
- **A distributed attack** (many addresses at once) is a job for the hosting provider or a network-level service, not for this application.
- **Moderators are people.** None has been appointed yet. The rules, limits on suspensions, the appeals path and the audit log are in place; the judgement is human.

## 5. Reporting a problem

Security problems should not be posted in a public issue. The privacy and guidelines pages point to the project's public issue page for ordinary questions; the person running a live site should add a private contact address (for example a `security@` mailbox) and publish it at `/.well-known/security.txt`. That file is not in the repository because it must carry the real address of the operator.
