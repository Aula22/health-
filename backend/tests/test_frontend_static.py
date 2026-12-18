"""Checks on the built pages that do not need a browser."""
import json
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

FRONT = Path(__file__).resolve().parents[2] / "frontend"
PAGES = sorted(p.name for p in FRONT.glob("*.html"))
EN = json.loads((FRONT / "locales/en.json").read_text(encoding="utf-8"))
NAV_LABELS = ["Home", "Explore Countries", "Global Issues", "Ways to Help", "Community", "About"]


def soup(name):
    return BeautifulSoup((FRONT / name).read_text(encoding="utf-8"), "html.parser")


MENU_PAGES = ["about.html", "community.html", "explore.html", "help.html", "index.html", "issues.html"]
ACCOUNT_PAGES = ["account.html", "forgot.html", "login.html", "register.html", "reset.html", "verify.html"]
COMMUNITY_PAGES = ["discussion-new.html", "discussion.html"]
OTHER_PAGES = ["admin.html", "compare.html", "country.html", "guidelines.html", "moderation.html", "privacy.html", "search.html", "terms.html"]


def test_all_pages_exist():
    """The eight pages of the manual, the account and discussion pages (Phase 5), and the pages that explain the rules."""
    assert PAGES == sorted(MENU_PAGES + ACCOUNT_PAGES + COMMUNITY_PAGES + OTHER_PAGES)


def test_brand_and_tagline_are_exact():
    assert EN["site.name"] == "Global Awareness"
    assert EN["site.tagline"] == "Global Awareness towards causes that matter"
    home = soup("index.html")
    assert home.h1.get_text(strip=True) == EN["site.tagline"]
    assert home.title.get_text() == "Global Awareness"
    for name in PAGES:
        page = soup(name)
        assert page.select_one(".brand").get_text(strip=True) == "Global Awareness"
        assert EN["site.tagline"] in page.select_one(".site-footer").get_text()


@pytest.mark.parametrize("name", PAGES)
def test_page_basics(name):
    page = soup(name)
    assert page.html["lang"] == "en"
    assert page.find("meta", charset=True)
    assert "width=device-width" in page.find("meta", attrs={"name": "viewport"})["content"]
    assert page.title and page.title.get_text(strip=True)
    assert len(page.find_all("h1")) == 1
    assert len(page.find_all("main")) == 1 and page.main["id"] == "main"
    skip = page.select_one("a.skip-link")
    assert skip and skip["href"] == "#main"


@pytest.mark.parametrize("name", PAGES)
def test_navigation_is_consistent(name):
    nav = soup(name).select_one("nav#primary-nav")
    assert nav["aria-label"] == "Primary"
    links = nav.select("a")
    assert [a.get_text(strip=True) for a in links[:-1]] == NAV_LABELS
    # The last link is the account link; scripts change its words and address once the session is known.
    account = links[-1]
    assert account["id"] == "account-link" and account["href"] in ("login.html", "account.html")
    current = nav.select("a[aria-current=page]")
    expected = 1 if name in MENU_PAGES + ACCOUNT_PAGES + COMMUNITY_PAGES else 0
    assert len(current) == expected
    if name in ACCOUNT_PAGES:
        assert current[0] is not None and current[0]["id"] == "account-link"
    if name in COMMUNITY_PAGES:
        assert current[0].get_text(strip=True) == "Community"


@pytest.mark.parametrize("name", PAGES)
def test_nav_toggle_is_a_real_button_with_state(name):
    button = soup(name).select_one("button.nav-toggle")
    assert button["type"] == "button"
    assert button["aria-expanded"] == "false" and button["aria-controls"] == "primary-nav"


@pytest.mark.parametrize("name", PAGES)
def test_no_inline_script_style_or_handlers(name):
    """The Content-Security-Policy forbids inline code, so none may exist."""
    page = soup(name)
    assert not [s for s in page.find_all("script") if not s.get("src")]
    assert not page.find_all("style")
    assert not [t for t in page.find_all(True) if t.get("style")]
    assert not [t for t in page.find_all(True) if any(a.startswith("on") for a in t.attrs)]


@pytest.mark.parametrize("name", PAGES)
def test_internal_links_and_assets_resolve(name):
    page = soup(name)
    targets = [a["href"] for a in page.find_all("a", href=True)]
    targets += [s["src"] for s in page.find_all("script", src=True)]
    targets += [l["href"] for l in page.find_all("link", href=True)]
    for target in targets:
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        path, _, fragment = target.partition("#")
        path = path.partition("?")[0]
        if path:
            assert (FRONT / path).is_file(), f"{name}: broken link {target}"
        if fragment:
            doc = soup(path or name)
            assert doc.find(id=fragment), f"{name}: missing anchor #{fragment} in {path or name}"


@pytest.mark.parametrize("name", PAGES)
def test_form_controls_have_labels(name):
    page = soup(name)
    for field in page.find_all(["input", "select", "textarea"]):
        if field.get("type") in ("hidden", "submit"):
            continue
        assert field.get("id"), f"{name}: control without id"
        assert page.find("label", attrs={"for": field["id"]}), f"{name}: no label for #{field['id']}"


@pytest.mark.parametrize("name", PAGES)
def test_svg_is_decorative_or_named(name):
    for svg in soup(name).find_all("svg"):
        assert svg.get("aria-hidden") == "true" or svg.find("title")


@pytest.mark.parametrize("name", PAGES)
def test_every_translation_key_exists(name):
    page = soup(name)
    keys = [t["data-i18n"] for t in page.find_all(attrs={"data-i18n": True})]
    keys += [t["data-i18n-aria-label"] for t in page.find_all(attrs={"data-i18n-aria-label": True})]
    missing = [k for k in keys if k not in EN]
    assert not missing, missing


@pytest.mark.parametrize("name", PAGES)
def test_page_text_matches_translation_file(name):
    """The English baked into each page must equal the centralized strings."""
    for tag in soup(name).find_all(attrs={"data-i18n": True}):
        assert tag.get_text(strip=True) == EN[tag["data-i18n"]].strip(), tag["data-i18n"]


def test_pages_are_up_to_date_with_generator(tmp_path):
    """Run `python tools/build_pages.py` after editing en.json or the page templates."""
    before = {n: (FRONT / n).read_text(encoding="utf-8") for n in PAGES}
    import subprocess, sys
    subprocess.run([sys.executable, str(FRONT.parent / "tools/build_pages.py")], check=True, capture_output=True)
    after = {n: (FRONT / n).read_text(encoding="utf-8") for n in PAGES}
    assert before == after


def test_outdated_term_not_used_as_classification():
    """Manual Part I: avoid 'third world' as a classification. It may appear only in the page that explains why."""
    for name in PAGES:
        text = soup(name).get_text(" ")
        if name == "about.html":
            assert "third world" in text.lower()  # explanation of why we avoid it
        else:
            assert "third world" not in text.lower() and "third-world" not in text.lower()


def test_no_invented_statistics_in_pages():
    """No percentages or population-style numbers appear in any page. The only large numbers allowed are the
    length limits of the posting form ("10,000 characters"), which are rules of this site and not data."""
    for name in PAGES:
        text = re.sub(r"\b(10,000|1,000) characters", "", soup(name).get_text(" "))
        assert not re.search(r"\d+(\.\d+)?\s?%", text), name
        assert not re.search(r"\b\d{1,3}(,\d{3})+\b", text), name


def test_no_external_hosts_are_loaded():
    for name in PAGES:
        page = soup(name)
        for tag in page.find_all(["script", "link", "img", "iframe"]):
            url = tag.get("src") or tag.get("href") or ""
            assert not url.startswith(("http://", "https://", "//")), f"{name}: external resource {url}"


# ---- WCAG 2.2 contrast ------------------------------------------------------
def _hex(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _luminance(rgb):
    def channel(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg, bg):
    a, b = sorted((_luminance(_hex(fg)), _luminance(_hex(bg))), reverse=True)
    return (a + 0.05) / (b + 0.05)


TOKENS = dict(re.findall(r"--([a-z-]+):\s*(#[0-9A-Fa-f]{6})", (FRONT / "css/tokens.css").read_text()))

TEXT_PAIRS = [
    ("ga-text", "ga-bg"), ("ga-text", "ga-surface"), ("ga-text", "ga-sky"), ("ga-text", "ga-pale-green"),
    ("ga-text", "ga-sage"), ("ga-text", "ga-blue"),
    ("ga-text-muted", "ga-bg"), ("ga-text-muted", "ga-surface"),
    ("ga-accent-strong", "ga-bg"), ("ga-accent-strong", "ga-surface"), ("ga-accent-strong", "ga-sky"),
    ("ga-accent-strong", "ga-pale-green"), ("ga-accent-strong-hover", "ga-pale-green"),
    ("ga-on-dark", "ga-accent-strong"), ("ga-on-dark", "ga-accent-strong-hover"), ("ga-on-dark", "ga-text"),
    ("ga-sky", "ga-text"),  # footer link hover on the dark footer
]


@pytest.mark.parametrize("fg,bg", TEXT_PAIRS)
def test_text_contrast_meets_aa(fg, bg):
    assert contrast(TOKENS[fg], TOKENS[bg]) >= 4.5, f"{fg} on {bg}: {contrast(TOKENS[fg], TOKENS[bg]):.2f}"


@pytest.mark.parametrize("fg,bg", [("ga-control-border", "ga-surface"), ("ga-focus", "ga-bg"),
                                    ("ga-focus", "ga-surface"), ("ga-accent-strong", "ga-sky")])
def test_non_text_contrast_meets_3_to_1(fg, bg):
    assert contrast(TOKENS[fg], TOKENS[bg]) >= 3.0


def test_manual_values_that_fail_are_not_used_for_text():
    """Manual secondary text #667C80 is below 4.5:1 on tinted backgrounds, which is why we darkened it."""
    assert contrast("#667C80", TOKENS["ga-pale-green"]) < 4.5 or contrast("#667C80", TOKENS["ga-sky"]) < 4.5
    assert contrast("#438D91", TOKENS["ga-bg"]) < 4.5  # accent teal is decorative only


def test_stylesheet_has_focus_and_reduced_motion():
    css = (FRONT / "css/app.css").read_text()
    assert ":focus-visible" in css and "prefers-reduced-motion: reduce" in css
    assert "outline: none" not in css and "outline:none" not in css


def test_touch_targets_at_least_44px_for_controls():
    css = (FRONT / "css/app.css").read_text()
    assert re.search(r"\.btn\s*\{[^}]*min-height:\s*2\.75rem", css)  # 2.75rem = 44px
    assert re.search(r"\.nav-toggle\s*\{[^}]*min-height:\s*2\.75rem", css)


# ---- Phase 2: globe and first-visit intro ---------------------------------------------------

JS_FILES = sorted(p for p in (FRONT / "js").rglob("*.js"))


def js_text(name):
    return (FRONT / "js" / name).read_text(encoding="utf-8")


def test_home_page_loads_scripts_in_the_right_order_and_they_exist():
    srcs = [s["src"] for s in soup("index.html").find_all("script", src=True)]
    assert srcs == ["js/boot.js", "js/ga.js", "js/globe.js", "js/intro.js", "js/pages/home.js"]
    for src in srcs:
        assert (FRONT / src).is_file(), src


def test_only_the_home_page_has_the_intro_dialog():
    for name in PAGES:
        assert bool(soup(name).select("#intro")) == (name == "index.html"), name


def test_intro_dialog_is_labelled_modal_and_outside_main():
    page = soup("index.html")
    dialog = page.select_one("#intro")
    assert dialog["role"] == "dialog" and dialog["aria-modal"] == "true"
    assert page.find(id=dialog["aria-labelledby"]).get_text(strip=True) == EN["site.tagline"]
    assert page.find(id=dialog["aria-describedby"]).get_text(strip=True) == EN["intro.desc"]
    assert dialog.find_parent("main") is None
    for button in ("intro-skip", "intro-toggle", "intro-continue"):
        assert page.find("button", id=button), button
    # It is an automatic tour: nothing to click through, and nothing that has to be pressed to reach the site.
    for gone in ("intro-enter", "intro-prev", "intro-next", "intro-counter", "intro-img"):
        assert page.find(id=gone) is None, gone
    assert dialog.select_one("#intro-cards[role=group][aria-label]") and not dialog.select_one("#intro-cards").find_all(True)  # filled by the script
    live = dialog.select_one("#intro-live")
    assert live["role"] == "status" and live["aria-live"] == "polite" and "visually-hidden" in live["class"]
    assert dialog.select_one(".intro-progress")["aria-hidden"] == "true"  # decoration
    assert dialog.select_one("#intro-globe")["aria-hidden"] == "true"  # the photographs carry the information, not the picture of a globe


def test_script_dependent_controls_are_hidden_until_javascript_runs():
    page = soup("index.html")
    for selector in (".globe-controls", "#globe-finder", "#replay-intro", "#intro-toggle", "#intro-continue"):
        assert page.select_one(selector).has_attr("hidden"), selector


def test_globe_has_a_non_globe_way_to_reach_every_country():
    page = soup("index.html")
    assert page.select_one("#globe")["role"] == "group" and page.select_one("#globe")["aria-label"]
    assert page.select_one("a.skip-inline[href='#after-globe']")
    assert page.select_one("#globe-country").name == "select"
    assert page.select_one("#after-globe a[href='explore.html']")
    assert page.select_one("form.hero-search[action='explore.html'] input#home-search[name=q]")


def test_every_translation_key_used_in_html_or_scripts_exists():
    used = set()
    for name in PAGES:
        for node in soup(name).find_all(True):
            for attr, value in node.attrs.items():
                if attr.startswith("data-i18n"):
                    used.add(value)
    for path in JS_FILES:
        used |= set(re.findall(r"""GA\.t\(\s*['"]([a-z0-9_.]+)['"]\s*[,)]""", path.read_text(encoding="utf-8")))
        used |= set(re.findall(r"""(?:showFallback|showNote)\(\s*['"]([a-z0-9_.]+)['"]\s*\)""", path.read_text(encoding="utf-8")))
    used |= {f"intro.{n}" for n in ("pause", "play")}  # chosen through a conditional in intro.js
    used |= {f"globe.{n}" for n in ("pause", "resume")}
    missing = sorted(k for k in used if k not in EN)
    assert missing == []


def test_intro_remembers_with_the_same_key_in_both_scripts():
    assert re.search(r"KEY = 'ga\.introSeen'", js_text("boot.js"))
    assert re.search(r"KEY = 'ga\.introSeen'", js_text("intro.js"))


def test_intro_script_reads_only_fields_the_api_provides():
    from app.schemas import IntroPhoto

    read = set(re.findall(r"(?<![\w.])photo\.([A-Za-z_0-9]+)", js_text("intro.js")))
    assert read and read <= set(IntroPhoto.model_fields), read - set(IntroPhoto.model_fields)


@pytest.mark.parametrize("path", JS_FILES, ids=lambda p: p.name)
def test_scripts_do_not_use_dangerous_apis(path):
    text = path.read_text(encoding="utf-8")
    if path.name == "globe.gl.min.js":
        return
    assert not re.search(r"\b(eval|document\.write)\s*\(|new Function\(|\.innerHTML\s*=|insertAdjacentHTML", text), path.name


def test_pages_have_no_inline_scripts_or_style_attributes():
    for name in PAGES:
        page = soup(name)
        assert not [s for s in page.find_all("script") if not s.get("src")], name
        assert not page.find_all(style=True), name
        assert not page.find_all("style"), name
        assert not [t for t in page.find_all(True) if any(a.startswith("on") for a in t.attrs)], name


def test_media_directory_only_holds_reviewed_files_listed_in_the_lock():
    lock = FRONT.parent / "data/media_lock.json"
    listed = set(json.loads(lock.read_text(encoding="utf-8"))) if lock.exists() else set()
    on_disk = {p.stem for p in (FRONT / "media").glob("*") if p.is_file() and not p.name.startswith(".")}
    assert on_disk <= listed, f"unrecorded files in frontend/media: {sorted(on_disk - listed)}"


def test_third_party_notices_cover_what_the_globe_bundle_is_built_from():
    text = (FRONT / "third-party-notices.txt").read_text(encoding="utf-8")
    for needle in ("globe.gl 2.46.2", "three 0.", "three-globe", "Natural Earth", "MIT License", "Permission is hereby granted"):
        assert needle in text, needle
    # The version in the notices must match the bundled library's.
    bundle = (FRONT / "vendor/globe.gl.min.js").read_bytes()[:400].decode("utf-8", "ignore")
    assert "Version 2.46.2 globe.gl" in bundle
    assert "third-party-notices.txt" in (FRONT / "index.html").read_text(encoding="utf-8")


def test_every_page_links_to_the_licence_and_credit_section():
    for name in PAGES:
        links = [a["href"] for a in soup(name).select(".site-footer a")]
        assert "about.html#credit" in links, name


def test_about_page_credits_the_world_bank_under_its_licence_without_claiming_endorsement():
    about = soup("about.html")
    section = about.find(id="credit")
    assert section is not None and section.name == "h2"
    text = section.find_next("p").get_text(" ", strip=True)
    assert "CC BY 4.0" in text and "Creative Commons Attribution 4.0" in text
    assert "has not reviewed or endorsed" in text
    link = section.find_next("p").find_next("p").find("a")
    assert link["href"] == "https://data.worldbank.org/summary-terms-of-use"
    assert "noopener" in link["rel"] and "noreferrer" in link["rel"]
    # Nothing on any page claims that World Bank figures are already loaded or implies endorsement.
    for name in PAGES:
        body = soup(name).get_text(" ", strip=True).lower()
        assert "endorsed by the world bank" not in body and "in partnership with the world bank" not in body


# ---- Ways to Help (charity directory) --------------------------------------------------------------------
def test_every_code_the_directory_api_can_return_has_text_in_the_locale_file():
    # help.js looks these up with dynamically built keys, so the generic key test cannot see them.
    from app import models

    expected = {
        "help.issue": models.ISSUE_CATEGORIES, "help.orgtype": models.ORG_TYPES, "help.mode": models.OPERATING_MODES,
        "help.donation": models.DONATION_TYPES, "help.check": models.CHECK_TYPES, "help.outcome": models.CHECK_OUTCOMES,
        "help.reporttype": models.REPORT_TYPES,
        "help.status": [s for s in models.ORG_STATUSES if s != "suspended"],  # suspended listings are never shown
    }
    for prefix, codes in expected.items():
        for code in codes:
            key = f"{prefix}.{code}"
            assert EN.get(key, "").strip(), key
    for code in [s for s in models.ORG_STATUSES if s != "suspended"]:
        assert EN.get(f"help.status.{code}.def", "").strip(), code


def test_directory_page_structure_is_accessible_and_has_no_built_in_links_to_organizations():
    page = soup("help.html")
    assert len(page.find_all("h1")) == 1
    form = page.find("form", id="directory-filter")
    for field in ("f-country", "f-issue", "f-status", "f-q"):
        assert form.find(id=field) is not None and page.find("label", attrs={"for": field}), field
    assert page.find(id="directory-status")["role"] == "status"
    assert page.find(id="directory-list") is not None and page.find(id="directory-error") is not None
    assert page.find("noscript") is not None
    # The page itself holds no organization, donation link or outside address: all of it comes from the API.
    assert [a["href"] for a in page.select("main a[href]") if a["href"].startswith(("http:", "https:", "//"))] == []
    text = page.get_text(" ", strip=True).lower()
    assert "we never collect donations or payment details" in text
    assert "not a verification" in text and "verified organization" in text
    for claim in ("independently audited", "financially verified"):  # only ever mentioned as things we do NOT say
        assert text.count(claim) <= 1
    scripts = [s["src"] for s in page.find_all("script", src=True)]
    assert scripts[-1] == "js/pages/help.js" and (FRONT / scripts[-1]).is_file()


def test_country_page_has_a_ways_to_help_section_that_is_filled_from_the_api():
    page = soup("country.html")
    section = page.find("section", id="ways-to-help")
    assert section is not None and section.find("h2") is not None
    assert section.find(id="ways-intro") is not None and section.find(id="ways-list") is not None
    assert [a for a in section.find_all("a", href=True) if a["href"].startswith("http")] == []


def test_directory_script_follows_only_https_links_and_never_sends_money_data():
    source = (FRONT / "js/pages/help.js").read_text(encoding="utf-8")
    assert "function httpsUrl" in source and "/^https:/i" in source
    assert "GA.safeUrl(program.donation_url)" not in source  # donation links go through the https-only check
    for forbidden in ("card", "iban", "cvv", "payment"):
        assert not re.search(rf"name\s*[:=]\s*['\"]{forbidden}", source, re.I), forbidden
    assert not re.search(r"window\.open|location\.(href|assign|replace)\s*=", source)  # the person always chooses the click
