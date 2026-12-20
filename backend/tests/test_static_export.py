"""The public website built by tools/export_static.py: no accounts, nothing collected, complete, findable and safe (Phase 7)."""
import datetime as dt
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import export_static  # noqa: E402

BUILT_ON = dt.date(2026, 12, 18)
SITE_URL = "https://pages.example.test/global-awareness"
REPO_URL = "https://github.com/example-owner/example-repo"
REMOVED = {"login", "register", "forgot", "reset", "verify", "account", "community", "discussion", "discussion-new", "moderation", "admin", "guidelines"}
LOCALE = json.loads((ROOT / "frontend" / "locales" / "en.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("export") / "_site"
    summary = export_static.export(out, built_on=BUILT_ON, site_url=SITE_URL, repo_url=REPO_URL)
    return out, summary


@pytest.fixture(scope="module")
def plain_site(tmp_path_factory):
    """Built without an address for the site: no sitemap, robots.txt, canonical tags or 404 page can be made, and none is."""
    out = tmp_path_factory.mktemp("export-plain") / "_site"
    return out, export_static.export(out, built_on=BUILT_ON)


def page(site, name):
    return (site[0] / f"{name}.html").read_text(encoding="utf-8")


def text_of(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_every_page_of_the_site_is_in_the_copy_except_those_for_accounts_and_the_community(site):
    source = {p.stem for p in (ROOT / "frontend").glob("*.html")}
    exported = {p.stem for p in site[0].glob("*.html")}
    assert exported == (source - REMOVED) | {"404"}
    assert {"index", "explore", "country", "compare", "help", "issues", "about", "search", "privacy", "terms"} <= exported


def test_the_copy_carries_the_recorded_world_bank_statistics_with_their_provenance(site):
    manifest = json.loads((ROOT / "data" / "worldbank" / "MANIFEST.json").read_text(encoding="utf-8"))
    series = {e["code"] for e in manifest["files"].values() if e["code"] != "countries"}
    listed = json.loads((site[0] / "api" / "indicators.json").read_text(encoding="utf-8"))
    assert {i["code"] for i in listed} == {"wdi." + c for c in series} and site[1]["indicators"] == len(series)
    profile = json.loads((site[0] / "api" / "profiles" / "KE.json").read_text(encoding="utf-8"))
    latest = [i["latest"] for s in profile["sections"] for i in s["indicators"] if i["latest"]]
    assert latest and all(x["provenance"]["source_name"] == "World Bank Open Data" and x["provenance"]["retrieval_date"]
                          and x["provenance"]["license_url"] and x["verification_status"] == "unreviewed" for x in latest)
    assert profile["region"]["value"] and profile["income_group"]["value"]
    assert "TEST FIXTURE" not in (site[0] / "api" / "profiles" / "KE.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(REMOVED))
def test_a_page_for_accounts_or_the_community_does_not_exist_in_the_copy(site, name):
    assert not (site[0] / f"{name}.html").exists()


def test_the_scripts_that_talk_to_accounts_are_not_published(site):
    out = site[0]
    for script in ("auth", "account", "community", "discussion", "post-new", "moderation", "admin", "privacy"):
        assert not (out / "js" / "pages" / f"{script}.js").exists(), script
    assert not (out / "js" / "forms.js").exists()
    assert sorted(p.name for p in (out / "js" / "pages").glob("*.js")) == ["about.js", "compare.js", "country.js", "explore.js", "help.js", "home.js", "search.js"]


def test_no_page_offers_signing_in_registering_commenting_or_sending_anything(site):
    for path in site[0].glob("*.html"):
        html = path.read_text(encoding="utf-8")
        assert not re.search(r'href="[^"]*(login|register|forgot|reset|verify|account|community|discussion|moderation|admin|guidelines)\.html', html), path.name
        assert not re.search(r"<textarea|type=\"(email|password)\"|method=\"post\"|js/forms\.js|account-link|nav-account", html, re.I), path.name
        words = text_of(html).replace(LOCALE["static.privacy.lede"], "")      # the privacy page may say that there is nothing to sign in to
        assert not re.search(r"sign in|log in|create an account|community guidelines", words, re.I), path.name
        for form in re.findall(r"<form[^>]*>", html):                 # the only forms are the searches, which are read in the browser
            assert 'method="post"' not in form.lower(), (path.name, form)


def test_the_menu_has_the_five_reading_pages_and_the_footer_the_two_legal_pages(site):
    for path in site[0].glob("*.html"):
        html = path.read_text(encoding="utf-8")
        nav = re.search(r'<nav id="primary-nav".*?</nav>', html, re.S).group(0)
        assert re.findall(r'href="(?:/[a-z0-9-]+/)?([a-z]+\.html)"', nav) == ["index.html", "explore.html", "issues.html", "help.html", "about.html"], path.name
        legal = re.search(r'<p class="footer-legal">(.*?)</p>', html, re.S).group(1)
        assert re.findall(r'href="(?:/[a-z0-9-]+/)?([a-z]+\.html)"', legal) == ["privacy.html", "terms.html"], path.name


def test_the_footer_can_name_the_build_so_a_stale_copy_is_easy_to_spot(tmp_path):
    out = tmp_path / "_site"
    export_static.export(out, built_on=BUILT_ON, site_url=SITE_URL, repo_url=REPO_URL, commit="5b4d993abcdef0123456789")
    for path in out.glob("*.html"):
        html = path.read_text(encoding="utf-8").replace("/global-awareness/", "")
        built = re.search(r'<p class="footer-built">(.*?)</p>', html).group(1)
        assert built == LOCALE["static.built.commit"].replace("{date}", "18 December 2026").replace("{commit}", "5b4d993"), path.name
    assert export_static.check_commit(None) is None and export_static.check_commit("") is None
    for bad in ("main", "5b4d993; rm -rf", "<script>", "5b4d99", "GHIJKLM"):
        with pytest.raises(export_static.ExportError, match="build code"):
            export_static.check_commit(bad)


def test_every_page_says_when_the_site_was_published_and_loads_its_saved_answers_first(site):
    for path in site[0].glob("*.html"):
        html = path.read_text(encoding="utf-8").replace("/global-awareness/", "")       # the 404 page names files from the site's folder
        built = re.search(r'<p class="footer-built">(.*?)</p>', html).group(1)
        assert built == LOCALE["static.built"].replace("{date}", "18 December 2026"), path.name
        assert "data-i18n" not in re.search(r'<p class="footer-built"[^>]*>', html).group(0), "a translation would wipe the date"
        assert html.count('<script src="js/static-api.js" defer></script>') == 1, path.name
        assert html.index("js/static-api.js") < html.index("js/ga.js"), "the saved answers must be ready before the page scripts ask"
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), "no inline script"


def test_the_privacy_page_describes_a_site_that_collects_nothing(site):
    html = page(site, "privacy")
    words = text_of(html)
    for key in ("static.privacy.lede", "static.privacy.collect.1", "static.privacy.collect.2", "static.privacy.device.1", "static.privacy.host.1", "static.privacy.fix.1"):
        assert LOCALE[key] in words, key
    assert export_static.GITHUB_PRIVACY_URL in html and f'href="{REPO_URL}/issues"' in html
    assert "<form" not in html and "forms.js" not in html and "privacy.js" not in html
    assert not re.search(r"argon2|password|email address|moderator|cookie for readers|sign-in cookie", words, re.I)
    assert f"<title>{LOCALE['privacy.title']} – Global Awareness</title>" in html


def test_the_terms_page_has_no_accounts_posts_or_community_rules(site):
    html = page(site, "terms")
    words = text_of(html)
    for key in ("static.terms.lede", "static.terms.what.1", "static.terms.use.1", "static.terms.service.1", "terms.money.1", "static.privacy.fix.1"):
        assert LOCALE[key] in words, key
    rules = words.replace(LOCALE["static.privacy.fix.1"], "")           # that sentence says a GitHub account is needed to open an issue
    assert not re.search(r"account|password|you post|members|discussion|moderat|guidelines", rules, re.I)
    assert "<form" not in html


def test_the_ways_to_help_page_points_to_the_public_issue_page_instead_of_a_report_form(site):
    html = page(site, "help")
    assert f'<meta name="ga-issues-url" content="{REPO_URL}/issues">' in html
    assert LOCALE["static.help.how.5"] in text_of(html) and "Report a problem" not in text_of(html)


def test_the_pages_that_only_read_keep_their_own_content_and_scripts(site):
    for name in ("index", "explore", "country", "help", "about", "search", "compare"):
        assert re.search(r'<script src="js/pages/[a-z-]+\.js" defer></script>', page(site, name)), name
    assert "static-api.js" in page(site, "compare")                               # the copy answers comparisons itself (js/static-api.js)


def test_the_copy_carries_its_own_page_policy_and_no_other_host(site):
    for path in site[0].glob("*.html"):
        html = path.read_text(encoding="utf-8")
        policy = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', html).group(1)
        assert "script-src 'self'" in policy and "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy and "frame-ancestors" not in policy
        loaded = re.sub(r'<(?:a|link rel="canonical") [^>]*href="https?://[^"]*"[^>]*>', "", html)      # links the reader may follow, and the page's own address
        assert not re.findall(r'(?:src|href)="https?://', loaded), path.name


def test_everything_a_page_loads_exists_in_the_copy(site):
    out = site[0]
    export_static.check_links(out, SITE_URL)
    for path in out.glob("*.html"):
        for target in re.findall(r'(?<![-\w])(?:src|href)="([^"#?]+)', path.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            relative = target[len("/global-awareness/"):] if target.startswith("/") else target
            assert (out / relative).exists(), f"{path.name} loads {target}, which is not in the copy"


def test_a_page_that_links_to_a_missing_file_stops_the_build(tmp_path):
    (tmp_path / "index.html").write_text('<a href="login.html">Sign in</a><script src="js/ga.js"></script>', encoding="utf-8")
    with pytest.raises(export_static.ExportError, match="login.html"):
        export_static.check_links(tmp_path)
    (tmp_path / "login.html").write_text("", encoding="utf-8")
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "ga.js").write_text("", encoding="utf-8")
    export_static.check_links(tmp_path)


def test_the_saved_answers_are_all_there_and_there_is_no_personal_data(site):
    out, summary = site
    api = out / "api"
    assert summary["countries"] > 190 and summary["organizations"] >= 1
    assert len(list((api / "profiles").glob("*.json"))) == summary["countries"]
    for name in ("countries", "indicators", "sources", "media/intro", "organizations", "organizations/filters", "static-info"):
        json.loads((api / f"{name}.json").read_text(encoding="utf-8"))
    assert json.loads((api / "static-info.json").read_text())["built_on"] == "2026-12-18"
    everything = " ".join(p.read_text(encoding="utf-8") for p in api.rglob("*.json"))
    for forbidden in ("password", "csrf", "@example.org", "TEST FIXTURE", "session"):
        assert forbidden.lower() not in everything.lower(), forbidden
    assert not list(out.rglob("*.db")) and not list(out.rglob(".env*"))


def test_photographs_are_published_only_when_they_carry_a_recorded_review_and_show_no_one(site):
    out, summary = site
    manifest = json.loads((ROOT / "data" / "media_manifest.json").read_text(encoding="utf-8"))
    reviewed = {c["id"]: c["prefilled_review"] for c in manifest["candidates"] if c.get("prefilled_review")}
    shown = {p["slug"] for p in summary["photos"]}
    assert shown == set(reviewed) and shown, "exactly the photographs with a recorded review are published, and there is at least one"
    assert all(r["people_depicted"] == "none" and r["consent"] == "not_applicable" for r in reviewed.values())
    copied = {p.name for p in (out / "media").glob("*")}
    assert copied == {Path(p["url"]).name for p in summary["photos"]}, "only approved photographs are copied, and all of them"
    assert not (out / "media" / "kibagare-nairobi-2022.jpg").exists(), "the photograph showing identifiable people is never published"
    for photo in summary["photos"]:                              # every published photograph names its creator and licence
        assert photo["credit"] and photo["license_name"] and photo["license_url"].startswith("https://") and photo["source_url"].startswith("https://")


def test_the_real_listings_are_in_the_copy_with_their_honest_labels(site):
    listings = json.loads((site[0] / "api" / "organizations.json").read_text(encoding="utf-8"))
    assert listings and all(o["status"] in ("website_identified", "under_review") for o in listings), "nothing is shown as verified without a human review"


def test_the_copy_keeps_the_globe_library_the_map_and_the_marker_for_github_pages(site):
    out = site[0]
    assert (out / "vendor").is_dir() and (out / "data").is_dir() and (out / ".nojekyll").exists() and (out / "js" / "static-api.js").exists()


# ---- being found by search engines
def test_pages_with_a_content_of_their_own_say_where_they_live_and_how_to_share_them(site):
    for name in ("index", "explore", "issues", "help", "about", "privacy", "terms"):
        html = page(site, name)
        address = SITE_URL + "/" if name == "index" else f"{SITE_URL}/{name}.html"
        assert f'<link rel="canonical" href="{address}">' in html and f'<meta property="og:url" content="{address}">' in html, name
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        assert f'<meta property="og:title" content="{title}">' in html and 'name="robots"' not in html, name
        assert '<meta property="og:site_name" content="Global Awareness">' in html and '<meta name="twitter:card" content="summary">' in html


def test_results_pages_and_the_not_found_page_are_kept_out_of_search_engines_and_a_country_page_is_not_given_one_address(site):
    for name in ("search", "compare", "404"):
        assert '<meta name="robots" content="noindex">' in page(site, name), name
        assert "rel=\"canonical\"" not in page(site, name)
    assert 'rel="canonical"' not in page(site, "country"), "one address for 249 different countries would hide 248 of them"


def test_the_sitemap_lists_every_page_and_every_country_and_nothing_else(site):
    root = ElementTree.fromstring((site[0] / "sitemap.xml").read_text(encoding="utf-8"))
    namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    addresses = [u.find("s:loc", namespace).text for u in root.findall("s:url", namespace)]
    assert all(u.find("s:lastmod", namespace).text == "2026-12-18" for u in root.findall("s:url", namespace))
    countries = json.loads((site[0] / "api" / "countries.json").read_text(encoding="utf-8"))["items"]
    expected = [SITE_URL + "/"] + [f"{SITE_URL}/{n}.html" for n in ("explore", "issues", "help", "about", "privacy", "terms")]
    expected += [f"{SITE_URL}/country.html?code={c['iso2']}" for c in countries]
    assert addresses == expected and len(addresses) == len(set(addresses)) > 250
    assert not any(n in a for a in addresses for n in ("search.html", "compare.html", "404.html"))


def test_robots_txt_allows_everything_and_names_the_sitemap(site):
    assert (site[0] / "robots.txt").read_text(encoding="utf-8") == f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n"


def test_the_not_found_page_works_from_any_depth(site):
    html = page(site, "404")
    assert LOCALE["static.notfound.title"] in text_of(html) and "<form" not in html
    for target in re.findall(r'(?<![-\w])(?:src|href)="([^"#]+)', html):
        assert target.startswith(("/global-awareness/", "https://", "http://")), f"{target} would break when the page is shown for /a/b/c"
    assert not (re.search(r"<base ", html))


def test_without_an_address_there_is_no_sitemap_no_canonical_tag_and_no_404_page(plain_site):
    out = plain_site[0]
    assert not (out / "sitemap.xml").exists() and not (out / "robots.txt").exists() and not (out / "404.html").exists()
    for path in out.glob("*.html"):
        assert "canonical" not in path.read_text(encoding="utf-8") and "og:title" not in path.read_text(encoding="utf-8"), path.name
    assert (out / "index.html").exists() and not (out / "login.html").exists()


@pytest.mark.parametrize("address", ["ftp://example.org", "https://", "https://exa mple.org", "https://example.org/a b", "javascript:alert(1)", "https://example.org/?q=1", "https://example.org/<x>"])
def test_a_site_address_that_is_not_a_plain_web_address_is_refused(address):
    with pytest.raises(export_static.ExportError):
        export_static.check_site_url(address)


def test_a_plain_web_address_is_accepted_with_or_without_a_closing_slash():
    assert export_static.check_site_url("https://aula22.github.io/health-/") == "https://aula22.github.io/health-"
    assert export_static.check_site_url("https://www.example.org") == "https://www.example.org"
    assert export_static.check_site_url(None) is None


@pytest.mark.parametrize("address", ["https://example.org/x/y", "http://github.com/a/b", "https://github.com/a", "https://github.com/a/b/c", "https://github.com/a/b?x=1", "https://github.com/a/b\"><script>"])
def test_a_repository_address_that_is_not_a_github_repository_is_refused(address):
    with pytest.raises(export_static.ExportError):
        export_static.check_repo_url(address)


def test_a_page_that_cannot_be_transformed_stops_the_export_instead_of_shipping_half_a_page():
    with pytest.raises(export_static.ExportError):
        export_static.transform_page("<html><body>no landmarks here</body></html>", "x.html", LOCALE, BUILT_ON)


def test_the_comparison_page_stays_a_working_page_whether_or_not_there_are_statistics():
    html = (ROOT / "frontend" / "compare.html").read_text(encoding="utf-8")
    out = export_static.transform_page(html, "compare.html", LOCALE, BUILT_ON)
    assert 'js/pages/compare.js' in out and "<form" in out


# ---- where the tool may write. These tests only ask the guard a question: none of them can delete or change anything.
def test_the_guard_refuses_the_project_its_parents_the_home_folder_and_a_disk_root():
    for folder in (ROOT, ROOT / "frontend", ROOT.parent, Path.home(), Path("/")):
        if folder in (ROOT / "frontend",):
            continue          # an unmarked, non-empty folder: covered below
        with pytest.raises(export_static.ExportError):
            export_static.check_target(folder)


def test_the_guard_refuses_a_folder_that_is_not_empty_and_not_made_by_the_tool(tmp_path):
    (tmp_path / "somebody-elses-file.txt").write_text("keep me", encoding="utf-8")
    with pytest.raises(export_static.ExportError):
        export_static.check_target(tmp_path)
    with pytest.raises(export_static.ExportError):
        export_static.check_target(ROOT / "frontend")          # real, non-empty, not marked
    assert (tmp_path / "somebody-elses-file.txt").read_text(encoding="utf-8") == "keep me"


def test_the_guard_accepts_a_new_folder_an_empty_one_and_one_the_tool_made(tmp_path):
    export_static.check_target(tmp_path / "new")
    (tmp_path / "empty").mkdir()
    export_static.check_target(tmp_path / "empty")
    (tmp_path / "mine").mkdir()
    (tmp_path / "mine" / export_static.MARKER).write_text("", encoding="utf-8")
    (tmp_path / "mine" / "page.html").write_text("old", encoding="utf-8")
    export_static.check_target(tmp_path / "mine")


def test_a_second_export_replaces_the_first_and_leaves_nothing_stale(site):
    out, _ = site
    (out / "stale.html").write_text("left over", encoding="utf-8")
    export_static.export(out, built_on=BUILT_ON, site_url=SITE_URL, repo_url=REPO_URL)
    assert not (out / "stale.html").exists() and (out / "index.html").exists()
