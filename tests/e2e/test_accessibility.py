"""Accessibility checks in a real browser (manual Part XII, WCAG 2.2 AA) and a few low-bandwidth checks.

axe-core (pinned in tools/package.json, loaded from tools/node_modules) checks every page against the WCAG 2.0, 2.1 and 2.2 A and AA rules and axe's
best-practice rules. It runs in a browser context that ignores the site's Content-Security-Policy (only so the test can inject axe;
the policy itself is tested elsewhere).

What these tests cannot do: they are not a substitute for a person using a real screen reader, speech control, switch device or magnifier.
That test needs a person and is listed as open in docs/ACCESSIBILITY.md.
"""
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from community_helpers import sign_in_with_the_form
from conftest import INTRO_SEEN

AXE = Path(__file__).resolve().parents[2] / "tools/node_modules/axe-core/axe.min.js"
RULE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]

PUBLIC_PAGES = [
    "index.html", "explore.html?q=ke", "country.html?code=KE", "compare.html", "issues.html", "help.html", "community.html", "about.html",
    "search.html", "search.html?q=water", "login.html", "register.html", "forgot.html", "verify.html", "privacy.html", "terms.html", "guidelines.html",
]


def violations(page):
    page.wait_for_load_state("networkidle")
    page.add_script_tag(path=str(AXE))
    result = page.evaluate("async (tags) => await axe.run(document, {runOnly: {type: 'tag', values: tags}})", RULE_TAGS)
    return [(v["id"], v["impact"], [n["target"] for n in v["nodes"]][:4], v["help"]) for v in result["violations"]]


@pytest.fixture()
def axe_page(make_page):
    return make_page(init=[INTRO_SEEN], bypass_csp=True)


@pytest.fixture()
def axe_phone(make_page):
    return make_page(init=[INTRO_SEEN], bypass_csp=True, viewport={"width": 375, "height": 740}, has_touch=True, is_mobile=True)


# ------------------------------------------------------------------------------------------------- axe
@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_public_pages_pass_axe_on_a_desktop(axe_page, directory_url, path):
    axe_page.goto(f"{directory_url}/{path}")
    expect(axe_page.get_by_role("heading", level=1).first).to_be_visible()
    assert violations(axe_page) == []


@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_public_pages_pass_axe_on_a_phone(axe_phone, directory_url, path):
    axe_phone.goto(f"{directory_url}/{path}")
    expect(axe_phone.get_by_role("heading", level=1).first).to_be_visible()
    assert violations(axe_phone) == []


def test_directory_cards_pass_axe_with_every_detail_opened(axe_page, directory_url):
    axe_page.goto(f"{directory_url}/help.html")
    expect(axe_page.locator("article.org").first).to_be_visible()
    for summary in axe_page.locator("article.org summary").all():
        summary.click()
    assert violations(axe_page) == []


def test_the_first_visit_intro_dialog_passes_axe(make_page, base_url):
    page = make_page(bypass_csp=True)   # a first visit: the intro has not been seen
    page.goto(f"{base_url}/")
    expect(page.locator("#intro")).to_be_visible()
    assert violations(page) == []


def test_the_compare_page_passes_axe_with_a_result_shown(axe_page, loaded_url):
    axe_page.goto(f"{loaded_url}/compare.html?countries=IN,KE&indicator=wdi.SH.DYN.MORT")
    expect(axe_page.locator("#compare-result")).to_be_visible()
    assert violations(axe_page) == []


def test_a_profile_with_data_passes_axe(axe_page, loaded_url):
    axe_page.goto(f"{loaded_url}/country.html?code=IN")
    expect(axe_page.locator("#country-content")).to_be_visible()
    for summary in axe_page.locator("article.stat summary").all():
        summary.click()           # every "Definition, source and limits" panel open
    assert violations(axe_page) == []


def test_signed_in_pages_pass_axe(community, make_page):
    member = community.member("Axe")
    post = member.write_post("A question about clean water", "How do clinics keep their water supply safe in the rainy season?")
    member.write_comment(post["id"], "Chlorination and covered storage both help, according to the WHO guidance.")
    moderator, admin = community.staff("moderator"), community.staff("admin")
    page = make_page(init=[INTRO_SEEN], bypass_csp=True)
    sign_in_with_the_form(page, community, member)
    expect(page).not_to_have_url(re.compile("login"))
    for path in ("community.html", f"discussion.html?id={post['id']}", "discussion-new.html", "account.html"):
        page.goto(community.link(path))
        expect(page.get_by_role("heading", level=1).first).to_be_visible()
        assert violations(page) == [], path
    staff_page = make_page(init=[INTRO_SEEN], bypass_csp=True)
    sign_in_with_the_form(staff_page, community, admin)
    for path in ("moderation.html", "admin.html"):
        staff_page.goto(community.link(path))
        expect(staff_page.get_by_role("heading", level=1).first).to_be_visible()
        staff_page.wait_for_timeout(500)
        assert violations(staff_page) == [], path
    assert moderator.email  # the moderator exists so the queue has a second reviewer; nothing else is needed here


# ------------------------------------------------------------------------------------------ keyboard
MAX_TABS = 400   # the country list on the Explore page alone has about 250 links
FOCUS_STATE = """() => {
  const e = document.activeElement;
  if (!e || e === document.body) return null;
  const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  const ring = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== 'none');
  return {tag: e.tagName, text: (e.innerText || e.getAttribute('aria-label') || e.value || '').slice(0, 40), ring: !!ring,
          visible: r.width > 0 && r.height > 0, inView: r.bottom > 0 && r.top < innerHeight, id: e.id, skip: e.classList.contains('skip-link')};
}"""


@pytest.mark.parametrize("path", ["index.html", "explore.html", "issues.html", "help.html", "search.html", "login.html", "community.html", "about.html"])
def test_every_stop_of_the_tab_key_is_visible_has_a_focus_ring_and_the_skip_link_comes_first(axe_page, directory_url, path):
    axe_page.goto(f"{directory_url}/{path}")
    expect(axe_page.get_by_role("heading", level=1).first).to_be_visible()
    seen = []
    for _ in range(MAX_TABS):
        axe_page.keyboard.press("Tab")
        state = axe_page.evaluate(FOCUS_STATE)
        if state is None:
            break   # focus left the page content: no trap
        seen.append(state)
    assert seen and seen[0]["skip"], seen[:1]
    for state in seen:
        assert state["visible"] and state["ring"], state
    assert len(seen) < MAX_TABS, "the Tab key never left the page: a possible keyboard trap"


def test_the_skip_link_moves_focus_to_the_main_content(axe_page, directory_url):
    axe_page.goto(f"{directory_url}/issues.html")
    axe_page.keyboard.press("Tab")
    axe_page.keyboard.press("Enter")
    expect(axe_page).to_have_url(re.compile(r"issues\.html#main$"))
    axe_page.keyboard.press("Tab")
    assert axe_page.evaluate("document.querySelector('main').contains(document.activeElement)")


def test_the_intro_can_be_left_with_the_keyboard_and_focus_returns_to_the_page(make_page, base_url):
    page = make_page()
    page.goto(f"{base_url}/")
    expect(page.locator("#intro")).to_be_visible()
    page.get_by_role("button", name=re.compile("Skip")).focus()
    page.keyboard.press("Enter")
    expect(page.locator("#intro")).to_be_hidden()
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement !== document.body")


# ------------------------------------------------------------------------------------------- reflow
@pytest.mark.parametrize("path", PUBLIC_PAGES)
def test_pages_reflow_at_320_pixels_without_sideways_scrolling(make_page, directory_url, path):
    page = make_page(init=[INTRO_SEEN], viewport={"width": 320, "height": 640})
    page.goto(f"{directory_url}/{path}")
    expect(page.get_by_role("heading", level=1).first).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), path


@pytest.mark.parametrize("path", ["issues.html", "help.html", "search.html?q=water", "community.html", "about.html", "privacy.html"])
def test_text_can_be_spaced_out_without_losing_content(make_page, directory_url, path):
    """WCAG 1.4.12: with the text-spacing values from the standard applied, nothing is cut off or overlaps.
    (The page policy is bypassed only so the test can inject the stylesheet.)"""
    page = make_page(init=[INTRO_SEEN], viewport={"width": 390, "height": 800}, bypass_csp=True)
    page.goto(f"{directory_url}/{path}")
    page.wait_for_load_state("networkidle")
    page.add_style_tag(content="* { line-height: 1.5 !important; letter-spacing: .12em !important; word-spacing: .16em !important; } p { margin-bottom: 2em !important; }")
    page.wait_for_timeout(200)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    clipped = page.evaluate("""() => [...document.querySelectorAll('main h1, main h2, main h3, main p, main li, main a, main button')]
        .filter(e => { const s = getComputedStyle(e); return (s.overflow === 'hidden' || s.overflowX === 'hidden') && e.scrollWidth > e.clientWidth + 1; })
        .map(e => e.tagName + ':' + e.textContent.slice(0, 30))""")
    assert clipped == []


def test_page_text_scales_with_the_browser_font_size(make_page, directory_url):
    page = make_page(init=[INTRO_SEEN], viewport={"width": 1000, "height": 700})
    page.goto(f"{directory_url}/about.html")
    small = page.evaluate("parseFloat(getComputedStyle(document.querySelector('main p')).fontSize)")
    page.evaluate("document.documentElement.style.fontSize = '200%'")
    large = page.evaluate("parseFloat(getComputedStyle(document.querySelector('main p')).fontSize)")
    assert large >= small * 1.9, "text sizes are not relative to the browser setting"
