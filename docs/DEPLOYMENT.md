# Deployment (Phase 7)

**The public website is plain files.** It has no sign-in, no accounts, no comments or community and no form that sends anything, and it needs no server and no database. It is published for free on GitHub Pages, and it stores nothing about the people who read it. The accounts, community and moderation software built in Phases 5 and 6 is still in the repository and tested, but it is **not part of the public website**, nothing on the public website links to it, and section 3 below (the server version) is only for someone who later decides to run it.

**What has actually been run.** The public website is built and tested in a real browser under a `/health-/` sub-path, the way GitHub Pages serves a project, and the launcher was run from a clean Python environment. **GitHub itself has not run the workflow yet**: the first run after the files are pushed is the real test (see "If the workflow fails" below). The server-version files (Docker, Compose, Caddy) were written and their structure checked, but **never built or started**: the development workspace has no Docker daemon, no domain and no public address.

## 1. Publishing the website on GitHub Pages

`.github/workflows/static.yml` runs on every push to `main` (and by hand from the *Actions* tab). It installs the libraries in `tools/requirements.txt`, builds the website with `python tools/export_static.py --out _site --site-url <the Pages address> --repo-url <this repository>`, and publishes only `_site`.

**One-time setting:** in the repository on GitHub, *Settings, Pages, Build and deployment, Source* must be **GitHub Actions**. The address is then `https://<user>.github.io/<repository>/`, for this repository `https://aula22.github.io/health-/`. GitHub shows the address on that settings page and on the finished workflow run.

**If the workflow fails**, open the *Actions* tab, open the failed run and read the failed step. Pushing a change to a file under `.github/workflows/` also needs a GitHub login that is allowed to change workflows; if a push is refused for that reason, add the files in the GitHub web page instead.

**Checking the published site.** After a run succeeds, `python tools/smoke_test.py --static https://aula22.github.io/health-` reads about two dozen things from the live address (pages and saved answers load, the sitemap and canonical tags use that address, no sign-in or community page exists, a missing page gets the site's own 404 page, no cookie is set) and prints what it saw. It only reads.

### How the website is built

The build makes a **new empty database** in a temporary folder (the countries, the source list and the real listings in `data/organizations/`), asks the public API every question the pages can ask, and saves the answers in `_site/api/*.json`. `js/static-api.js` gives the page scripts those answers and applies the same filters the server applies; `backend/tests/test_static_api.py` asks the real server and the script several hundred identical questions and requires identical answers.

It then copies the pages and leaves out everything for accounts and the community (the sign-in, registration, account, community, discussion, moderation and administrator pages and their scripts, and the community guidelines), takes the sign-in and community links out of the menu and footer, and replaces the privacy and terms pages with versions that describe a site with no accounts. The build **stops** if any page links to a file that is missing, so a half-built site cannot be published.

What the website will and will not show:

- It never touches a real database, so **no account, post or report can end up in it**. The tests check that no saved answer mentions passwords, sessions or test data.
- **Photographs** are published only if they carry a recorded review in `data/media_manifest.json` (and their file matches its recorded checksum). Today that is 34 photographs from 31 countries, none showing identifiable people, so the opening reel and globe tour show them, each with its creator, licence and a link to the original, and each country page lists the photographs taken there. Any photograph without a recorded review, including the one that shows identifiable people, is never copied. Adding photographs from more countries means adding reviewed entries to the manifest (see `docs/MEDIA_POLICY.md`).
- **Statistics:** the build loads the recorded World Bank answers in `data/worldbank/` through the normal loader (`backend/app/worldbank_replay.py`; how they are made and refreshed is in `docs/DATA_SOURCES.md`, section 3.6). The build needs no network access for this (refreshing the recording needs `api.worldbank.org` or, if that is down, `data360api.worldbank.org`), and it stops if a recorded file no longer matches its checksum. Every figure on a country page shows its source, series code, year and retrieval date and is labelled "unreviewed". The comparison page works without a server: `frontend/js/static-api.js` answers `/compare` from the countries' saved profiles, and `backend/tests/test_static_api.py` requires the same answers as the real server for several thousand questions.
- **Corrections** are not collected by the site. Every listing and the privacy and terms pages link to the project's public GitHub issue page (a free GitHub account is needed there, and what is written is public).
- The website changes only when something is pushed. The "review overdue" labels on directory listings are as of the build date, and every page's footer says when the site was last published and, when GitHub built it, the first seven characters of the commit it was built from (for example "build 5b4d993"). If the site looks out of date, compare that code with the newest commit on the repository's front page: if they differ, the newest push has not been published, and the Actions tab shows why.
- GitHub Pages cannot send security headers. The pages carry a content policy as a `<meta>` tag instead (tested in a browser), which covers scripts, styles and connections but not clickjacking protection (`frame-ancestors`). Nothing on the website needs to be protected from framing, since there is no sign-in.
- **The privacy page says the site is hosted by GitHub Pages and that GitHub logs visitors' IP addresses.** If you move the site to another host, change that text (`static.privacy.host.*` in `frontend/locales/en.json`).

To see it on your own computer: run `start.sh` (Linux, Mac) or `start.bat` (Windows). They build the site into `_site` and show it at `http://127.0.0.1:8000`. The build refuses to write into any folder that is not new, empty or one it made itself (and never into the project, its parents or your home folder).

## 2. Making the link easy to share and to find

**The address.** The default is `https://aula22.github.io/health-/`. A shorter, nicer address is worth choosing **before** you share the link, because changing it later breaks links people already have:

| Option | Address | What it takes |
|---|---|---|
| Rename the repository (for example to `global-awareness`) | `https://aula22.github.io/global-awareness/` | *Settings, General, Repository name*. Assume the old Pages address stops working (GitHub does not forward Pages addresses). Free. |
| Name the repository `aula22.github.io` | `https://aula22.github.io/` | One such repository per account. Free. |
| Your own domain name | for example `https://www.yourname.org/` | Buy the name from a registrar (a yearly fee), then *Settings, Pages, Custom domain* and the DNS records GitHub's own guide describes. GitHub provides the HTTPS certificate. |

The build learns the address from GitHub (`actions/configure-pages`), so the sitemap, canonical tags and 404 page follow any of these without editing anything.

**What the site already does for search engines:** a sitemap (`sitemap.xml`, every page and all 249 country pages), `robots.txt`, a canonical address and sharing tags (title, description, address) on every page worth listing, `noindex` on search results and the not-found page, a clear title and description per page, and one real `<h1>` per page.

**What only you can do, and what nobody can promise.**

1. **Tell the search engines.** Create a free account at Google Search Console, add the site's address, prove that you own it, and submit `sitemap.xml` (Bing Webmaster Tools works the same way). I cannot do this: it needs your Google or Microsoft login and your ownership of the address.
2. **Be patient.** A search engine decides itself whether, when and where to list a page. A new site is usually found within days to weeks after its sitemap is submitted, and **nobody can promise a place in the results**. "Global Awareness" is an ordinary phrase that many organizations use, so searching those two words may not show this site near the top for a long time; searching its exact address works at once, and a distinctive name (or your own domain) helps a great deal.
3. **Get linked.** Links from other websites (a school, a charity, a social profile, a resource list) are what move a site up. Share the address.
4. **Note on `robots.txt`:** crawlers read it only at the very top of a web address. On a project address such as `.../health-/` it is not read (harmless; the Search Console submission replaces it). It works on `aula22.github.io` or your own domain.

## 3. The server version (not part of the public website): Docker Compose

This is only for someone who later wants accounts, discussions and moderation. Nothing in the public website depends on it.


### What you need first

1. A server (a small virtual machine is enough to start) with Docker and the Compose plugin, ports 80 and 443 open to the internet, and a domain name whose DNS record points at it.
2. **People, not just software.** Read `docs/COMMUNITY.md` section 7 and `docs/PRIVACY_REVIEW.md` section 3. Before the community is open to the public you need at least one appointed moderator and a way for them to be reached, a lawyer's review of the privacy, terms and guidelines pages for where you operate, a decision on how long logs, backups and the audit log are kept, a private contact for privacy and security reports, and an authenticated mail sender (SPF and DKIM) if you want people to confirm addresses and reset passwords.
3. If you do not want a community yet, you can still run the full website: nobody has to register, and the account pages simply sit unused. (Turning registration off is not built; ask for it if you want it.)

### Steps

```bash
git clone https://github.com/Aula22/health-.git && cd health-
cp deploy/.env.example deploy/.env
# edit deploy/.env: your domain, three long random passwords (python3 -c "import secrets; print(secrets.token_urlsafe(32))"), optional mail settings
docker compose --env-file deploy/.env up -d --build
docker compose logs -f app caddy        # watch the first start; Caddy fetches the HTTPS certificate when the domain points at the server
```

What starts, in order:

1. **db**: MariaDB 10.11. The first time, `deploy/mariadb-init.sh` creates two database users: `ga_owner` (may build tables) and `ga_app` (may only SELECT, INSERT, UPDATE, DELETE). The database is not published on any port.
2. **migrate**: runs `alembic upgrade head` as the owner (builds or updates the tables) and `python -m app.cli seed` (countries and sources; safe to repeat), then exits.
3. **app**: the website as the restricted `ga_app` user, as a non-root user, with a read-only file system. It first runs `python -m app.cli check-config`, which **refuses to start** with an unsafe production setup (for example a SQLite file, the `root` database user, an `http://` public address, the test-only fast password hash, insecure cookies, or an unencrypted mail password) and prints each problem in words. It runs one worker, because the rate limits are kept in memory.
4. **caddy**: terminates HTTPS, renews certificates, and forwards visitors to the app. It sits at the fixed address `172.28.0.10`; the app trusts `X-Forwarded-For` **only from that address**, so each visitor's rate limits count against their own address and nobody can fake one (`backend/tests/test_proxy_headers.py` runs a real server both ways).

### First administrator and the real listings

```bash
docker compose exec app sh -c 'GA_NEW_PASSWORD="<a long passphrase>" python -m app.cli create-staff --email you@example.org --name "Your name" --role admin'
docker compose exec app python -m app.cli org-import ../data/organizations/listings.json --reviewer "Your name"
```

(`GA_NEW_PASSWORD` can be left out; you are then asked for it.) The listings are imported as "Official website identified", never "Verified": see `docs/CHARITY_DIRECTORY.md` for how a person verifies one.
Real statistics need the World Bank host to be reachable from the server: `docker compose exec app python -m app.cli load-worldbank --help`.

### Every day

```
# crontab on the server:
17 3 * * *  cd /path/to/health- && docker compose exec -T app python -m app.cli purge-expired
```

Back up the database (for example `docker compose exec db sh -c 'mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" --single-transaction global_awareness' | gzip > backup.sql.gz`), keep backups encrypted and for the period you state on the privacy page, and **test a restore** at least once. After a restore, delete again any account that was deleted since the backup was taken.

### Updating

```bash
git pull && docker compose --env-file deploy/.env up -d --build
```

The `migrate` step runs first, so tables are updated before the new code starts. Take a backup before updating.
To check the safety of a running site: `docker compose exec app python -m app.cli check-config --connect` (also asks the database what the account may do and warns if it can change the schema).

## 3. Migrations

`backend/migrations/versions/0001_initial_schema.py` creates every table of Phases 1 to 5. Run from `backend/`:

```bash
alembic upgrade head            # build or update (GA_MIGRATE_DATABASE_URL, or GA_DATABASE_URL, must name the OWNER account)
alembic downgrade -1            # undo the latest change (test it on a copy first: undoing deletes the data the change added)
```

When a model changes: `alembic revision --autogenerate -m "what changed"` against an empty throw-away database, read the generated file (autogenerate misses some things, and writes `%` signs doubled inside check constraints, which must be turned back into single ones), then run the tests.
`backend/tests/test_migrations.py` fails if the models and the migrations disagree, if a database built by migrations differs in any column, index, key or check rule from one built by `init-db`, or if there are two heads. These tests need a MariaDB administrator account (`GA_TEST_ROOT_DATABASE_URL`) and are skipped without one.
Existing development databases made with `init-db` have no migration history: either rebuild them, or run `alembic stamp head` once if their tables already match.

## 4. Without Docker (also the server version)

Any Linux server with Python 3.12+ works: create the two database users as in `docs/SECURITY.md` section 2, set `GA_ENVIRONMENT=production`, `GA_DATABASE_URL` (the restricted user), `GA_PUBLIC_BASE_URL` and the mail settings in the service's environment, run `alembic upgrade head` with the owner's address, `python -m app.cli seed`, `python -m app.cli check-config`, and start
`uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1` under systemd (as an unprivileged user), with a reverse proxy (Caddy or nginx) in front that sends `X-Forwarded-For` and `Host`, terminates HTTPS and sends nothing but that to the application.
`start.sh`, `start.bat` and `start.command` build the public website for your own computer; they do not start the server version (for that, see the README's "Run the server version locally").

## 5. What is not tested

A real Docker build or run; the compose file as a whole; Caddy and certificate issuance; a real domain; a real mail provider; the daily job on a schedule; backups and restores; load; a real security review; the GitHub Actions workflows themselves (their commands were run by hand, but GitHub has not run the workflow files yet: the first run is the test).
