#!/usr/bin/env python3
"""Builds the public website: plain files that any file host can serve (GitHub Pages, for one).

    python tools/export_static.py --out _site --site-url https://example.github.io/health-

The site has no sign-in, no accounts, no comments or community and no form that sends anything, so it needs no server and no database
and stores nothing about its visitors. Everything it shows is built into the files:

* every public page, with the pages for accounts, the community, moderation and administration left out;
* the country list and every country profile, the sources, the indicator list, the Ways to Help directory with its filters, exactly as a
  freshly installed site shows them (a new empty database, the countries and sources, and the real listings in data/organizations/);
  the pages read these from saved files (api/*.json) through js/static-api.js, which applies the same filters the server applies;
* privacy and terms pages that describe a site with no accounts (the full-server versions are not published);
* the opening-tour photographs only if they carry a recorded review in data/media_manifest.json (a photograph without one is never copied);
* with --site-url: the sitemap, robots.txt, canonical and social-sharing tags that help search engines list the site, and a 404 page.

It never reads a real database, so no person's data can end up in it. It refuses to finish if any page links to a file that is missing.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# Pages that exist only for accounts, the community, moderation and administration. The public site leaves them out entirely.
REMOVED_PAGES = ("login", "register", "forgot", "reset", "verify", "account", "community", "discussion", "discussion-new",
                 "moderation", "admin", "guidelines")
SERVER_ONLY_SCRIPTS = {"auth.js", "account.js", "community.js", "discussion.js", "post-new.js", "moderation.js", "admin.js", "privacy.js"}
FORMS_SCRIPT = "forms.js"
DEFAULT_REPO_URL = "https://github.com/Aula22/health-"
GITHUB_PRIVACY_URL = "https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement"
INDEXED_PAGES = ("index.html", "explore.html", "issues.html", "help.html", "about.html", "privacy.html", "terms.html")
NOT_INDEXED_PAGES = ("search.html", "compare.html", "404.html")   # results pages and pages with nothing of their own to list
READ_LINKS = (("index.html", "nav.home"), ("explore.html", "nav.explore"), ("issues.html", "nav.issues"), ("help.html", "nav.help"), ("about.html", "nav.about"))
REVIEWER = "AI-assisted research, not a human review"      # the same label start.sh records for the real listings
LISTINGS = ROOT / "data" / "organizations" / "listings.json"
WORLD_BANK = ROOT / "data" / "worldbank"


class ExportError(Exception):
    pass


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def render_api(client, out: Path) -> dict:
    """Saves the answers the public API gives (read through `client`, a test client of the application) as JSON files under out/api."""
    def get(path: str):
        response = client.get("/api" + path)
        if response.status_code != 200:
            raise ExportError(f"GET /api{path} answered {response.status_code}")
        return response.json()

    def save(name: str, data) -> None:
        target = out / "api" / f"{name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    countries, offset = None, 0
    while True:
        page = get(f"/countries?limit=300&offset={offset}")
        countries = page if countries is None else {"total": page["total"], "items": countries["items"] + page["items"]}
        offset += len(page["items"])
        if not page["items"] or offset >= page["total"]:
            break
    save("countries", countries)
    for country in countries["items"]:
        save(f"profiles/{country['iso2']}", get(f"/countries/{country['iso2']}/profile"))
    indicators = get("/indicators")
    save("indicators", indicators)
    save("sources", get("/sources"))
    photos = get("/media/intro")
    save("media/intro", photos)
    save("organizations/filters", get("/organizations/filters"))
    listings, offset = [], 0
    while True:
        page = get(f"/organizations?limit=50&offset={offset}")
        listings += page["items"]
        offset += len(page["items"])
        if not page["items"] or offset >= page["total"]:
            break
    save("organizations", listings)
    return {"countries": len(countries["items"]), "organizations": len(listings), "indicators": len(indicators), "photos": photos}


def pre_render(out: Path) -> dict:
    """Builds a fresh database in a temporary folder (countries, sources, the real listings, the reviewed photographs) and saves what the API says about it."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app import charity, media, models, worldbank_replay  # noqa: F401
    from app.config import Settings
    from app.database import Base, make_engine
    from app.main import create_app
    from app.seed import seed_reference_data

    with tempfile.TemporaryDirectory(prefix="ga-export-") as tmp:
        url = f"sqlite:///{tmp}/export.db"
        engine = make_engine(url)
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            seed_reference_data(session)
            records = json.loads(LISTINGS.read_text(encoding="utf-8")) if LISTINGS.exists() else []
            for record in records if isinstance(records, list) else [records]:
                charity.import_organization(session, record, REVIEWER)
            # The photographs that were reviewed and approved (see data/media_manifest.json): sync_manifest records only photos whose
            # file is present and matches its recorded checksum, and approves only those that carry a recorded review. A photograph
            # without one (for example the one showing identifiable people) is never approved, so it is never copied.
            media.sync_manifest(session, media.load_json(media.MANIFEST_PATH, {"candidates": []}), media.load_json(media.LOCK_PATH, {}))
            # World Bank statistics: the recorded API answers in data/worldbank/ go through the same loader as a live load (see tools/worldbank_pack.py)
            if (WORLD_BANK / worldbank_replay.MANIFEST_NAME).is_file():
                worldbank_replay.load_recorded(session, WORLD_BANK)
        client = TestClient(create_app(Settings(_env_file=None, database_url=url, serve_frontend=False), engine=engine))
        return render_api(client, out)


def copy_site(out: Path, photos: list[dict]) -> None:
    """Copies the pages, styles, scripts, words, fonts-free assets and the globe. Photographs only when a person approved them."""
    approved = {p["url"].lstrip("/") for p in photos}
    frontend = ROOT / "frontend"

    def skip(directory: str, names: list[str]) -> list[str]:
        relative = Path(directory).relative_to(frontend)
        if relative == Path("media"):
            return [n for n in names if f"media/{n}" not in approved]
        return [n for n in names if n in ("__pycache__", ".DS_Store")]

    shutil.copytree(frontend, out, ignore=skip, dirs_exist_ok=True)


def tx(locale: dict, key: str) -> str:
    return esc(locale[key])


def heading_block(locale: dict, title_key: str, lede_key: str) -> str:
    return ('  <div class="page-head"><div class="wrap">\n'
            f'    <h1 data-i18n="{title_key}">{tx(locale, title_key)}</h1>\n'
            f'    <p data-i18n="{lede_key}">{tx(locale, lede_key)}</p>\n'
            '  </div></div>\n')


def legal_section(locale: dict, ident: str, title_key: str, items: list) -> str:
    """A titled section of a legal page. An item is a locale key (a paragraph) or ("link", href, key) (a paragraph holding one link)."""
    out = [f'    <section aria-labelledby="{ident}"><h2 id="{ident}" data-i18n="{title_key}">{tx(locale, title_key)}</h2>']
    for item in items:
        if isinstance(item, tuple):
            _, href, key = item
            out.append(f'    <p><a href="{esc(href)}" rel="noopener noreferrer" data-i18n="{key}">{tx(locale, key)}</a></p>')
        else:
            out.append(f'    <p data-i18n="{item}">{tx(locale, item)}</p>')
    out.append("    </section>")
    return "\n".join(out) + "\n"


def privacy_main(locale: dict, issues_url: str) -> str:
    return ('<main id="main">\n' + heading_block(locale, "privacy.title", "static.privacy.lede") + '  <div class="wrap section legal">\n'
            + legal_section(locale, "privacy-collect", "static.privacy.collect.title", ["static.privacy.collect.1", "static.privacy.collect.2"])
            + legal_section(locale, "privacy-device", "static.privacy.device.title", ["static.privacy.device.1"])
            + legal_section(locale, "privacy-host", "static.privacy.host.title", ["static.privacy.host.1", ("link", GITHUB_PRIVACY_URL, "static.privacy.host.link")])
            + legal_section(locale, "privacy-others", "privacy.others.title", ["privacy.others.1"])
            + legal_section(locale, "privacy-fix", "static.privacy.fix.title", ["static.privacy.fix.1", ("link", issues_url, "static.fix.link")])
            + f'    <p class="hint" data-i18n="legal.updated">{tx(locale, "legal.updated")}</p>\n  </div>\n</main>')


def terms_main(locale: dict, issues_url: str) -> str:
    return ('<main id="main">\n' + heading_block(locale, "terms.title", "static.terms.lede") + '  <div class="wrap section legal">\n'
            + legal_section(locale, "terms-what", "terms.what.title", ["static.terms.what.1", "terms.what.2"])
            + legal_section(locale, "terms-money", "terms.money.title", ["terms.money.1"])
            + legal_section(locale, "terms-use", "static.terms.use.title", ["static.terms.use.1"])
            + legal_section(locale, "terms-service", "terms.service.title", ["static.terms.service.1"])
            + legal_section(locale, "terms-fix", "static.privacy.fix.title", ["static.privacy.fix.1", ("link", issues_url, "static.fix.link")])
            + f'    <p class="hint" data-i18n="legal.updated">{tx(locale, "legal.updated")}</p>\n  </div>\n</main>')


def notice_main(locale: dict, title_key: str, body_key: str, read_key: str) -> str:
    links = "".join(f'<li><a href="{href}" data-i18n="{key}">{tx(locale, key)}</a></li>' for href, key in READ_LINKS)
    return ('<main id="main">\n' + heading_block(locale, title_key, body_key) + '  <div class="wrap section">\n'
            f'    <p data-i18n="{read_key}">{tx(locale, read_key)}</p>\n'
            f'    <ul class="static-notice-links">{links}</ul>\n'
            '  </div>\n</main>')


def seo_tags(html: str, name: str, site_url: str) -> str:
    """Canonical address, social-sharing tags and (for pages with nothing of their own to list) a noindex, right after the description."""
    title = re.search(r"<title>(.*?)</title>", html, re.S).group(1)
    description = re.search(r'<meta name="description" content="([^"]*)">', html).group(1)
    tags = []
    if name in INDEXED_PAGES:
        address = site_url + "/" if name == "index.html" else f"{site_url}/{name}"
        tags += [f'<link rel="canonical" href="{esc(address)}">', f'<meta property="og:url" content="{esc(address)}">']
    if name in NOT_INDEXED_PAGES:
        tags.append('<meta name="robots" content="noindex">')
    tags += ['<meta property="og:type" content="website">', '<meta property="og:site_name" content="Global Awareness">',
             f'<meta property="og:title" content="{title}">', f'<meta property="og:description" content="{description}">',
             '<meta name="twitter:card" content="summary">']
    html, count = re.subn(r'(<meta name="description" content="[^"]*">\n)', lambda m: m.group(1) + "\n".join(tags) + "\n", html, count=1)
    if count != 1:
        raise ExportError(f"{name}: no description to put the sharing tags after")
    return html


def transform_page(html: str, name: str, locale: dict, built_on: dt.date,
                   site_url: str | None = None, issues_url: str = DEFAULT_REPO_URL + "/issues", commit: str | None = None) -> str:
    """Makes one page public-site ready: no account links, honest legal pages, saved answers instead of a server, a page policy, search tags."""
    from app.main import PAGE_CSP

    replacement = None
    if name == "privacy.html":
        replacement = privacy_main(locale, issues_url)
    elif name == "terms.html":
        replacement = terms_main(locale, issues_url)
    elif name == "404.html":
        replacement = notice_main(locale, "static.notfound.title", "static.notfound.body", "static.notfound.read")
    if replacement is not None:
        html, count = re.subn(r'<main id="main">.*?</main>', lambda _: replacement, html, count=1, flags=re.S)
        if count != 1:
            raise ExportError(f'{name}: no <main id="main"> to replace')
        html = re.sub(r'<script src="js/(?:forms\.js|pages/[a-z-]+\.js)" defer></script>\n?', "", html)
        replaced = {"privacy.html": ("privacy.title", "static.privacy.lede"), "terms.html": ("terms.title", "static.terms.lede"),
                    "404.html": ("static.notfound.title", "static.notfound.body")}[name]
        html = re.sub(r"<title>.*?</title>", lambda _: f"<title>{tx(locale, replaced[0])} – {tx(locale, 'site.name')}</title>", html, count=1, flags=re.S)
        html = re.sub(r'<meta name="description" content="[^"]*">', lambda _: f'<meta name="description" content="{tx(locale, replaced[1])}">', html, count=1)

    # No account, community or sign-in links anywhere.
    html = re.sub(r'[ \t]*<li><a href="community\.html"[^>]*>.*?</a></li>\n', "", html)
    html = re.sub(r'[ \t]*<li class="nav-account">.*?</li>\n', "", html)
    html = re.sub(r' · <a href="guidelines\.html"[^>]*>.*?</a>', "", html)

    if name == "help.html":     # listings cannot be reported through a form here: the page points to the project's public issue page
        html = re.sub(r'<li data-i18n="help\.how\.5">.*?</li>', lambda _: f'<li data-i18n="static.help.how.5">{tx(locale, "static.help.how.5")}</li>', html, count=1, flags=re.S)
        html = re.sub(r'(<meta name="viewport"[^>]*>\n)', lambda m: m.group(1) + f'<meta name="ga-issues-url" content="{esc(issues_url)}">\n', html, count=1)

    when = f"{built_on.day} {built_on.strftime('%B %Y')}"
    sentence = locale["static.built.commit"].replace("{commit}", commit) if commit else locale["static.built"]
    built = f'    <p class="footer-built">{esc(sentence.replace("{date}", when))}</p>\n'
    html, count = re.subn(r'(    <p class="footer-tagline"[^>]*>.*?</p>\n)', lambda m: m.group(1) + built, html, count=1, flags=re.S)
    if count != 1:
        raise ExportError(f"{name}: no footer tagline to put the publication date after")
    html, count = re.subn(r'(<script src="js/ga\.js" defer></script>)', r'<script src="js/static-api.js" defer></script>\n\1', html, count=1)
    if count != 1:
        raise ExportError(f"{name}: no js/ga.js to put static-api.js before")
    # A page policy as a <meta> tag: a plain file host cannot send headers. (frame-ancestors only works as a header.)
    policy = PAGE_CSP.replace("; frame-ancestors 'none'", "")
    head = f'<meta http-equiv="Content-Security-Policy" content="{esc(policy)}">\n'
    html, count = re.subn(r'(<meta charset="utf-8">\n)', lambda m: m.group(1) + head, html, count=1)
    if count != 1:
        raise ExportError(f"{name}: no <meta charset> to put the page policy after")
    if site_url:
        html = seo_tags(html, name, site_url)
    if name == "404.html" and site_url:     # a missing page can be asked for at any depth, so its addresses start at the site's own folder
        folder = urlsplit(site_url).path.rstrip("/") + "/"
        html = re.sub(r'(?<![-\w])(href|src)="(?![a-z]+:|#|/)([^"]*)"', lambda m: f'{m.group(1)}="{folder}{m.group(2)}"', html)
    return html


def sitemap_xml(site_url: str, countries: list[dict], built_on: dt.date) -> str:
    addresses = [site_url + "/"] + [f"{site_url}/{n}" for n in INDEXED_PAGES if n != "index.html"]
    addresses += [f"{site_url}/country.html?code={c['iso2']}" for c in countries]
    rows = "\n".join(f"  <url><loc>{esc(a)}</loc><lastmod>{built_on.isoformat()}</lastmod></url>" for a in addresses)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}\n</urlset>\n'


def robots_txt(site_url: str) -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {site_url}/sitemap.xml\n"


def remove_account_features(out: Path) -> None:
    for name in REMOVED_PAGES:
        (out / f"{name}.html").unlink(missing_ok=True)
    for script in SERVER_ONLY_SCRIPTS:
        (out / "js" / "pages" / script).unlink(missing_ok=True)
    (out / "js" / FORMS_SCRIPT).unlink(missing_ok=True)


def check_links(out: Path, site_url: str | None = None) -> None:
    """Every page, script, style and image a page names must exist in the copy, and nothing may point at a removed page."""
    folder = urlsplit(site_url).path.rstrip("/") + "/" if site_url else None      # the 404 page names files from the site's own folder
    problems = []
    for page in sorted(out.glob("*.html")):
        for value in re.findall(r'(?<![-\w])(?:href|src)="([^"]*)"', page.read_text(encoding="utf-8")):
            if not value or re.match(r"^(https?:|mailto:|data:|#)", value):
                continue
            target = value.split("#")[0].split("?")[0]
            if target.startswith("/"):
                target = target[len(folder):] if folder and target.startswith(folder) else None
            if target is None or (target and not (out / target).exists()):
                problems.append(f"{page.name}: {value}")
    if problems:
        raise ExportError("links to files that are not in the copy: " + "; ".join(problems[:10]))


MARKER = ".ga-static-export"


def check_target(out: Path) -> None:
    """Refuses any folder the tool could harm. It writes only into a folder that does not exist, is empty, or was made by this tool before."""
    out = out.resolve()
    if out == ROOT or out in ROOT.parents or out == Path(out.anchor) or out == Path.home().resolve():
        raise ExportError(f"{out} is the project, one of its parents, the home folder or the root of a disk: choose a new folder such as _site")
    if out.exists():
        if not out.is_dir():
            raise ExportError(f"{out} is a file")
        if any(out.iterdir()) and not (out / MARKER).exists():
            raise ExportError(f"{out} is not empty and was not made by this tool: choose a new or empty folder (nothing was changed)")


def check_site_url(site_url: str | None) -> str | None:
    if site_url is None:
        return None
    site_url = site_url.rstrip("/")
    if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~-]+)*", site_url):
        raise ExportError(f"{site_url!r} is not a site address such as https://example.github.io/health-")
    return site_url


def check_repo_url(repo_url: str) -> str:
    repo_url = repo_url.rstrip("/")
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo_url):
        raise ExportError(f"{repo_url!r} is not a GitHub repository address such as {DEFAULT_REPO_URL}")
    return repo_url


def check_commit(commit: str | None) -> str | None:
    """The short build code shown in the footer (the first seven characters of the commit the site was built from)."""
    if not commit:
        return None
    if not re.fullmatch(r"[0-9a-f]{7,64}", commit):
        raise ExportError(f"the build code must be a commit hash (hexadecimal), not {commit!r}")
    return commit[:7]


def export(out: Path, built_on: dt.date | None = None, site_url: str | None = None, repo_url: str = DEFAULT_REPO_URL,
           commit: str | None = None) -> dict:
    out = out.resolve()
    check_target(out)
    commit = check_commit(commit)
    site_url, repo_url = check_site_url(site_url), check_repo_url(repo_url)
    if out.exists() and (out / MARKER).exists():
        shutil.rmtree(out)                                       # only ever a folder that this tool made
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("made by tools/export_static.py; safe to delete and rebuild\n", encoding="utf-8")
    built_on = built_on or dt.date.today()
    summary = pre_render(out)
    copy_site(out, summary["photos"])
    remove_account_features(out)
    locale = json.loads((ROOT / "frontend" / "locales" / "en.json").read_text(encoding="utf-8"))
    issues_url = repo_url + "/issues"
    if site_url:
        shutil.copyfile(out / "about.html", out / "404.html")
    for page in sorted(out.glob("*.html")):
        page.write_text(transform_page(page.read_text(encoding="utf-8"), page.name, locale, built_on, site_url, issues_url, commit), encoding="utf-8")
    if site_url:
        countries = json.loads((out / "api" / "countries.json").read_text(encoding="utf-8"))["items"]
        (out / "sitemap.xml").write_text(sitemap_xml(site_url, countries, built_on), encoding="utf-8")
        (out / "robots.txt").write_text(robots_txt(site_url), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")        # GitHub Pages: serve the files exactly as they are
    (out / "api" / "static-info.json").write_text(json.dumps({"built_on": built_on.isoformat(), "countries": summary["countries"],
                                                              "organizations": summary["organizations"], "indicators": summary["indicators"]}), encoding="utf-8")
    check_links(out, site_url)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=Path("_site"), help="folder to write (deleted and recreated)")
    parser.add_argument("--site-url", help="the address the site will have, such as https://example.github.io/health- (needed for the sitemap, robots.txt, canonical tags and the 404 page)")
    parser.add_argument("--repo-url", default=os.environ.get("GITHUB_REPOSITORY") and f"https://github.com/{os.environ['GITHUB_REPOSITORY']}" or DEFAULT_REPO_URL,
                        help="the project's GitHub address; its issue page is where corrections are sent")
    args = parser.parse_args()
    try:
        summary = export(args.out, site_url=args.site_url, repo_url=args.repo_url, commit=os.environ.get("GITHUB_SHA"))
    except ExportError as error:
        sys.exit(f"Not done: {error}")
    print(f"Wrote {args.out}: {summary['countries']} countries, {summary['organizations']} directory listings, "
          f"{summary['indicators']} measures with data, {len(summary['photos'])} approved photos.")


if __name__ == "__main__":
    main()
