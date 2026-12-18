#!/usr/bin/env python3
"""A short check of a deployed site: run it right after deploying, and again after every update.

    python tools/smoke_test.py --static https://aula22.github.io/health-     (the public website on GitHub Pages)
    python tools/smoke_test.py https://www.example.org                       (the server version, section 2 of docs/DEPLOYMENT.md)

With --static it checks the public website (plain files): the pages and saved answers load, the sitemap and the canonical tag use the
address you give, there are no sign-in or community pages, a missing page gets the site's own 404 page, and no cookie is set.
Without it, it checks the server version.

It only READS (GET requests). It creates no account, posts nothing and sends no form, and it needs no password. It checks the things that
tend to go wrong on the first deployment: the site answers, the data is there, the security headers are present, the API documentation is
not published, private answers are not cacheable, and the browser is told to use HTTPS. Each line says what was checked and what was seen;
the exit status is 1 if anything failed.

It cannot replace a person walking through the site (sign-up, e-mail confirmation, a post, a report, a moderation decision): do that once
by hand as well, with a test account, before telling anyone about the address.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request

PAGES = ("", "explore.html", "country.html?code=KE", "help.html", "issues.html", "about.html", "privacy.html", "login.html")


def fetch(url: str, headers: dict | None = None):
    request = urllib.request.Request(url, headers={"User-Agent": "global-awareness-smoke-test", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def run(base: str, allow_http: bool = False) -> list[tuple[bool, str]]:
    base = base.rstrip("/")
    results: list[tuple[bool, str]] = []

    def check(ok: bool, what: str, seen: str = "") -> None:
        results.append((bool(ok), f"{what}" + (f" ({seen})" if seen else "")))

    check(base.startswith("https://") or allow_http, "the address uses https", base.split(":")[0])
    status, headers, body = fetch(base + "/api/health")
    check(status == 200, "the API answers /api/health", f"status {status}")
    status, headers, body = fetch(base + "/api/countries?limit=300")
    total = json.loads(body).get("total", 0) if status == 200 else 0
    check(total > 190, "the country list is loaded", f"{total} countries")

    for page in PAGES:
        status, headers, body = fetch(f"{base}/{page}")
        h = {k.lower(): v for k, v in headers.items()}
        check(status == 200 and b"Global Awareness" in body, f"page /{page} loads", f"status {status}")
        if page == "":
            policy = h.get("content-security-policy", "")
            check("script-src 'self'" in policy and "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy, "the page policy allows no inline or eval scripts", policy[:60])
            check(h.get("x-content-type-options") == "nosniff", "nosniff is set")
            check(h.get("x-frame-options") == "DENY" and "frame-ancestors 'none'" in policy, "framing is refused")
            check("strict-origin" in h.get("referrer-policy", ""), "the referrer policy is set", h.get("referrer-policy", ""))
            if base.startswith("https://"):
                check("max-age=" in h.get("strict-transport-security", ""), "the browser is told to use https (HSTS)")
            check("no-cache" in h.get("cache-control", "") or "max-age" in h.get("cache-control", ""), "pages are revalidated or cached on purpose", h.get("cache-control", ""))
            check("server" not in h or "uvicorn" not in h["server"].lower(), "the server does not announce its software", h.get("server", ""))

    for path in ("/api/docs", "/api/openapi.json"):
        status, _, _ = fetch(base + path)
        check(status == 404, f"{path} is not published", f"status {status}")
    status, headers, body = fetch(base + "/api/auth/me")
    h = {k.lower(): v for k, v in headers.items()}
    check(status == 200 and json.loads(body).get("user") is None, "a visitor who is not signed in is told so", f"status {status}")
    check("no-store" in h.get("cache-control", ""), "private answers are not stored by browsers or caches", h.get("cache-control", ""))
    status, headers, _ = fetch(base + "/api/auth/me", {"Accept-Encoding": "gzip"})
    check("content-encoding" not in {k.lower() for k in headers}, "private answers are not compressed")
    status, _, _ = fetch(base + "/..%2f..%2fetc/passwd")
    check(status in (400, 404), "a path-traversal attempt is refused", f"status {status}")
    status, headers, body = fetch(base + "/api/organizations")
    check(status == 200 and all(o["status"] != "suspended" for o in json.loads(body)["items"]), "the directory never lists a suspended organization")
    return results


STATIC_PAGES = ("", "explore.html", "country.html?code=KE", "help.html", "issues.html", "about.html", "privacy.html", "terms.html")
REMOVED_PAGES = ("login.html", "register.html", "community.html", "account.html", "admin.html", "moderation.html")


def run_static(base: str, allow_http: bool = False) -> list[tuple[bool, str]]:
    """Checks the public website (plain files) at `base`, for example https://aula22.github.io/health-"""
    base = base.rstrip("/")
    results: list[tuple[bool, str]] = []

    def check(ok: bool, what: str, seen: str = "") -> None:
        results.append((bool(ok), f"{what}" + (f" ({seen})" if seen else "")))

    check(base.startswith("https://") or allow_http, "the address uses https", base.split(":")[0])
    for page in STATIC_PAGES:
        status, headers, body = fetch(f"{base}/{page}")
        text = body.decode("utf-8", "replace")
        check(status == 200 and "Global Awareness" in text, f"page /{page} loads", f"status {status}")
        if page == "":
            canonical = re.search(r'<link rel="canonical" href="([^"]*)"', text)
            check(canonical and canonical.group(1) == base + "/", "the home page names its own address as canonical", canonical.group(1) if canonical else "no canonical tag")
            check(not re.search(r"sign in|log in|create an account", text, re.I), "the home page offers no sign-in")
            check("set-cookie" not in {k.lower() for k in headers}, "the page sets no cookie (as the privacy page says)")
        if page == "privacy.html":
            check("There are no accounts, no comments" in text, "the privacy page describes a site with no accounts")
    status, _, body = fetch(f"{base}/api/countries.json")
    total = len(json.loads(body)["items"]) if status == 200 else 0
    check(total > 190, "the country list is there", f"{total} countries")
    status, _, body = fetch(f"{base}/api/organizations.json")
    check(status == 200 and isinstance(json.loads(body), list) and json.loads(body), "the Ways to Help directory is there", f"status {status}")
    status, _, body = fetch(f"{base}/sitemap.xml")
    locations = re.findall(r"<loc>([^<]*)</loc>", body.decode("utf-8", "replace")) if status == 200 else []
    check(len(locations) > 250 and all(u.startswith(base + "/") for u in locations), "the sitemap lists every page and country under this address", f"{len(locations)} addresses")
    status, _, body = fetch(f"{base}/robots.txt")
    check(status == 200 and b"Sitemap:" in body, "robots.txt names the sitemap", f"status {status}")
    for page in REMOVED_PAGES:
        status, _, _ = fetch(f"{base}/{page}")
        check(status == 404, f"/{page} does not exist", f"status {status}")
    status, _, body = fetch(f"{base}/no/such/page.html")
    check(status == 404 and b"Page not found" in body and b'name="robots" content="noindex"' in body, "a missing page gets the site's own 404 page", f"status {status}")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("url", help="the site's address, for example https://www.example.org")
    parser.add_argument("--static", action="store_true", help="check the public website (plain files, as on GitHub Pages) instead of the server version")
    parser.add_argument("--allow-http", action="store_true", help="accept http:// (only for trying this tool on your own computer)")
    args = parser.parse_args()
    try:
        results = (run_static if args.static else run)(args.url, args.allow_http)
    except (urllib.error.URLError, OSError, ValueError) as error:
        sys.exit(f"Could not reach {args.url}: {error}")
    failed = [what for ok, what in results if not ok]
    for ok, what in results:
        print(("ok     " if ok else "FAILED ") + what)
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
