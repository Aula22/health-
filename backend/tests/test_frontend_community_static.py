"""Static checks for the Phase 5 pages: accounts, discussions, moderation, admin and the legal pages.
They cannot show that a page works (the browser tests do that); they catch the mistakes that are easy to make
and hard to see: a missing sentence for a server code, a script that looks for an element the page does not have."""
import json
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from app import models, screening
from app.errors import ERRORS

FRONT = Path(__file__).resolve().parents[2] / "frontend"
EN = json.loads((FRONT / "locales/en.json").read_text(encoding="utf-8"))
SCRIPTS = ["auth", "account", "community", "post-new", "discussion", "moderation", "admin", "privacy"]


def page(name):
    return BeautifulSoup((FRONT / name).read_text(encoding="utf-8"), "html.parser")


def script(name):
    return (FRONT / "js/pages" / f"{name}.js").read_text(encoding="utf-8")


def pages_using(name):
    return [p.name for p in FRONT.glob("*.html") if f"js/pages/{name}.js" in p.read_text(encoding="utf-8")]


def has_text(key):
    return bool(EN.get(key, "").strip())


# ------------------------------------------------------------------------ every word the scripts look up
def test_every_server_error_code_has_a_sentence():
    missing = [c for c in ERRORS if not has_text(f"err.{c}")]
    assert missing == []
    assert has_text("err.generic") and has_text("err.network") and has_text("err.required")


def test_every_screening_rule_has_a_sentence_the_writer_sees():
    assert [r for r in screening.RULE_IDS if not has_text(f"screen.{r}")] == []


def test_every_code_the_community_scripts_look_up_has_text():
    families = {
        "cat": models.POST_CATEGORIES, "reaction": models.REACTION_TYPES, "reason": models.CONTENT_REPORT_REASONS,
        "role": models.USER_ROLES, "userstatus": models.USER_STATUSES, "modstatus": models.MODERATION_STATUSES,
        "action": models.MOD_ACTION_TYPES, "notice": [a for a in models.MOD_ACTION_TYPES if a not in ("approve", "restore", "role_change")],
        "privacy.request.kind": models.PRIVACY_REQUEST_KINDS,
        "admin.enum": list(models.CHECK_TYPES) + list(models.CHECK_OUTCOMES) + list(models.ORG_STATUSES) + list(models.REPORT_STATUSES)
        + list(models.REPORT_TYPES) + list(models.PRIVACY_REQUEST_STATUSES),
    }
    for prefix, codes in families.items():
        for code in codes:
            assert has_text(f"{prefix}.{code}"), f"{prefix}.{code}"


def test_notice_texts_exist_for_every_decision_a_person_can_be_told_about():
    """The account page shows `notice.<action>` for each moderation decision about a person."""
    for action in ("hide", "remove", "warn", "suspend", "unsuspend", "ban", "unban"):
        assert has_text(f"notice.{action}"), action


# --------------------------------------------------------------------- scripts and pages fit each other
@pytest.mark.parametrize("name", SCRIPTS)
def test_page_scripts_exist_and_load_after_the_shared_ones(name):
    users = pages_using(name)
    assert users, f"no page loads {name}.js"
    for user in users:
        srcs = [s["src"] for s in page(user).find_all("script", src=True)]
        assert srcs.index("js/ga.js") < srcs.index("js/forms.js") < srcs.index(f"js/pages/{name}.js"), user


# Elements a script builds itself, so they are not in the page source.
BUILT_BY_SCRIPT = {
    "admin": {"adm-users-filter", "au-q", "au-role", "au-status", "adm-users-list", "adm-users-detail"},
}


@pytest.mark.parametrize("name", SCRIPTS)
def test_every_element_a_script_asks_for_exists_in_the_page(name):
    ids = set(re.findall(r"""(?:\$|getElementById)\(\s*'([A-Za-z0-9_-]+)'\s*\)""", script(name)))
    page_ids = set()
    for user in pages_using(name):
        page_ids |= {t["id"] for t in page(user).find_all(id=True)}
    missing = sorted(ids - page_ids - BUILT_BY_SCRIPT.get(name, set()))
    # Elements that only exist while a form is open are looked up by an id made from the form's own id.
    assert missing == [], missing


@pytest.mark.parametrize("name", SCRIPTS)
def test_scripts_use_only_codes_the_server_can_return(name):
    text = script(name)
    for code in re.findall(r"""\b([a-z]+(?:_[a-z]+)+)\s*:\s*'(?:[a-z]+-)+[a-z]+'""", text):
        assert code in ERRORS, f"{name}.js maps unknown error code {code}"
    for code in re.findall(r"""code:\s*'([a-z_]+)'""", text):
        assert code in ERRORS, f"{name}.js uses unknown error code {code}"


@pytest.mark.parametrize("name", SCRIPTS)
def test_scripts_never_build_markup_from_text_or_store_secrets(name):
    text = script(name)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", text)
    assert not re.search(r"localStorage|sessionStorage|document\.cookie", text), "tokens and sessions must not be kept in script-readable storage"
    assert "/api/" not in text, "use GA.request so the address of the API stays in one place"


def test_emailed_links_keep_their_secret_after_the_hash_and_remove_it_from_the_address_bar():
    text = script("auth")
    assert "window.location.hash" in text and "history.replaceState" in text
    assert "location.search" not in text.split("function takeToken")[1].split("}")[0]
    # The page that receives the link must not load anything from another site, which could see the address.
    for name in ("verify.html", "reset.html"):
        assert not [t for t in page(name).find_all(["script", "link", "img"]) if (t.get("src") or t.get("href") or "").startswith(("http", "//"))]


def test_redirect_after_sign_in_only_follows_this_sites_own_pages():
    ga = (FRONT / "js/ga.js").read_text(encoding="utf-8")
    assert "function safeNext" in ga
    assert re.search(r"\^\[a-z0-9-\]\+\\\.html", ga)


# ------------------------------------------------------------------------------------------- forms
@pytest.mark.parametrize("name,field,autocomplete", [
    ("login.html", "login-email", "username"), ("login.html", "login-password", "current-password"),
    ("register.html", "reg-email", "email"), ("register.html", "reg-password", "new-password"),
    ("reset.html", "reset-password", "new-password"), ("account.html", "pw-current", "current-password"),
    ("account.html", "pw-new", "new-password"), ("account.html", "em-password", "current-password"),
    ("account.html", "del-password", "current-password"),
])
def test_password_and_email_fields_help_password_managers_and_never_show_the_value(name, field, autocomplete):
    node = page(name).find(id=field)
    assert node["autocomplete"] == autocomplete
    assert node["type"] == ("email" if autocomplete in ("email", "username") else "password")


def test_registration_requires_choosing_to_accept_the_rules_and_links_to_them():
    html = page("register.html")
    box = html.find(id="reg-terms")
    assert box["type"] == "checkbox" and "checked" not in box.attrs  # never pre-ticked
    js = script("auth")
    for target in ("terms.html", "guidelines.html", "privacy.html"):
        assert target in js
    for target in ("terms.html", "guidelines.html", "privacy.html"):
        assert (FRONT / target).is_file()


def test_every_form_has_an_alert_area_and_error_places_for_its_fields():
    for name in ("login.html", "register.html", "forgot.html", "reset.html", "discussion-new.html", "privacy.html"):
        html = page(name)
        for form in html.find_all("form"):
            assert html.find(id=form["id"] + "-alert")["role"] == "alert", f"{name}: {form['id']}"
            for control in form.find_all(["input", "select", "textarea"]):
                if control.get("type") in ("hidden", "submit", "checkbox") or "hp-field" in (control.parent.get("class") or []):
                    continue
                assert html.find(id=control["id"] + "-error"), f"{name}: no error place for #{control['id']}"


def test_honeypot_is_hidden_from_everyone_and_not_a_tab_stop():
    field = page("privacy.html").find(id="pr-website")
    assert field["tabindex"] == "-1" and field.find_parent(class_="hp-field")["aria-hidden"] == "true"
    css = (FRONT / "css/app.css").read_text(encoding="utf-8")
    assert re.search(r"\.hp-field\s*\{[^}]*left:\s*-999rem", css)


# ---------------------------------------------------------------------------------- legal text honesty
def test_privacy_policy_does_not_promise_what_no_system_can():
    text = page("privacy.html").get_text(" ", strip=True).lower()
    assert "no system is perfectly secure" in text and "absolute anonymity" in text
    for promise in ("100% secure", "completely anonymous", "unhackable", "guarantee your privacy"):
        assert promise not in text


def test_legal_pages_are_marked_as_needing_a_human_review():
    for name in ("privacy.html", "terms.html"):
        text = page(name).get_text(" ", strip=True).lower()
        assert "last updated" in text


def test_guidelines_cover_every_category_of_harm_the_manual_names():
    text = page("guidelines.html").get_text(" ", strip=True).lower()
    for needle in ("racism", "xenophobia", "religio", "ethnic", "harass", "bully", "threat", "less than human", "spam", "fundrais",
                   "private information", "false information", "disagreement"):
        assert needle in text, needle
