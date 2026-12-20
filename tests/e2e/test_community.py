"""Accounts and discussions in a real browser, against the real application and a real database.

The people, posts and comments in these tests are invented (see community_helpers.py); they exist only in the
throw-away database of the `community` fixture and never in the project's real data.
"""
import re

import pytest
from playwright.sync_api import expect

from community_helpers import PASSWORD, sign_in_with_the_form, unique
from conftest import real_problems


def goto(page, site, name):
    page.goto(site.link(name))


# --------------------------------------------------------------------------------------------- reading
def test_anyone_can_read_discussions_without_an_account(page, community):
    author = community.member("Author")
    post = author.write_post("How is clean water reaching rural clinics?", "I would like to read about programmes that were evaluated, with sources if possible.")
    author.write_comment(post["id"], "The WHO and UNICEF joint monitoring programme publishes country figures.")

    goto(page, community, "community.html")
    card = page.locator(".post-card", has_text="clean water reaching rural clinics")
    expect(card).to_be_visible()
    expect(page.get_by_role("link", name="Sign in to start a discussion")).to_be_visible()
    card.get_by_role("link", name="Read the discussion").click()

    expect(page.get_by_role("heading", level=1)).to_have_text("How is clean water reaching rural clinics?")
    expect(page.locator("#d-body")).to_contain_text("programmes that were evaluated")
    expect(page.locator("#d-comments")).to_contain_text("joint monitoring programme")
    # Reading never asks for anything: the reaction buttons are switched off and the comment box says why.
    expect(page.locator("#d-reactions button").first).to_be_disabled()
    expect(page.locator("#d-comment-box")).to_contain_text("Sign in to join the discussion")
    assert real_problems(page) == []


def test_filters_and_search_narrow_the_list_and_live_in_the_address(page, community):
    member = community.member("Filterer")
    word = unique("zebrafish").replace(" ", "")
    member.write_post(f"A question about {word}", "Some ordinary text for the question that is long enough.", category="questions")
    member.write_post("An idea for change", "Another ordinary text that is long enough to be accepted.", category="ideas_for_change")

    page.goto(community.link("community.html") + f"?q={word}")
    expect(page.locator(".post-card")).to_have_count(1)
    expect(page.locator("#community-status")).to_contain_text("1–1 of 1")
    page.get_by_label("Search titles and text").fill("nothing-matches-this-xyz")
    page.get_by_role("button", name="Search").click()
    expect(page.locator("#community-status")).to_contain_text("No discussions match those filters")
    page.get_by_role("button", name="Clear").click()
    expect(page.locator(".post-card").first).to_be_visible()
    page.get_by_label("Category").select_option("ideas_for_change")
    expect(page.locator(".post-card").first).to_contain_text("Ideas for Change")
    assert "category=ideas_for_change" in page.url
    assert real_problems(page) == []


# ----------------------------------------------------------------------------- accounts: create and enter
def test_create_an_account_sign_out_and_sign_in_again(page, community):
    name = unique("Newcomer")
    email = name.lower().replace(" ", ".") + "@example.org"
    goto(page, community, "register.html")
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Display name").fill(name)
    page.get_by_label("Password", exact=True).fill(PASSWORD)

    # Not ticking the box is explained next to the box, not hidden.
    page.get_by_role("button", name="Create account").click()
    expect(page.locator("#reg-terms-error")).to_be_visible()
    expect(page.locator("#reg-terms")).to_have_attribute("aria-invalid", "true")

    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="Create account").click()
    expect(page.locator("#register-done")).to_be_visible()
    # This test server sends no mail, so the page says there is nothing to confirm.
    expect(page.locator("#register-done-text")).not_to_be_empty()
    expect(page.locator("#account-link")).to_contain_text(name)

    goto(page, community, "account.html")
    expect(page.locator("#acc-name")).to_have_text(name)
    expect(page.locator("#acc-email")).to_have_text(email)
    page.get_by_role("button", name="Sign out", exact=True).click()
    expect(page.locator("#account-needsignin")).to_be_visible()
    expect(page.locator("#account-link")).to_have_text("Sign in")

    goto(page, community, "login.html")
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password", exact=True).fill("Not-The-Right-Password-1")
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("#login-form-alert")).to_be_visible()
    expect(page).to_have_url(re.compile(r"login\.html"))
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(re.compile(r"community\.html"))
    expect(page.locator("#account-link")).to_contain_text(name)
    # The only thing the browser logged is the refused wrong-password attempt itself (HTTP 401).
    assert [p for p in real_problems(page) if "401" not in p] == []


@pytest.mark.parametrize("password,reason", [("short1", "too short"), ("passwordpassword", "common")])
def test_a_weak_password_is_explained_next_to_the_password_field(page, community, password, reason):
    name = unique("Weak")
    goto(page, community, "register.html")
    page.get_by_label("Email address").fill(name.lower().replace(" ", ".") + "@example.org")
    page.get_by_label("Display name").fill(name)
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="Create account").click()
    error = page.locator("#reg-password-error")
    expect(error).to_be_visible()
    expect(page.locator("#reg-password")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#reg-password")).to_be_focused()
    assert password not in error.inner_text()  # the page never echoes a password back


def test_the_address_after_sign_in_only_goes_to_this_sites_pages(page, community):
    person = community.member("Redirect")
    sign_in_with_the_form(page, community, person, next_page="https://example.org/steal")
    expect(page).to_have_url(re.compile(r"community\.html$"))  # an outside address is ignored
    sign_in_with_the_form(page, community, person, next_page="account.html")
    expect(page).to_have_url(re.compile(r"account\.html$"))


def test_the_sign_in_form_works_with_the_keyboard_alone(page, community):
    person = community.member("Keyboard")
    goto(page, community, "login.html")
    page.get_by_label("Email address").focus()
    page.keyboard.type(person.email)
    page.keyboard.press("Tab")
    page.keyboard.type(person.password)
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"community\.html"))


# -------------------------------------------------------------------------------------------- writing
def test_start_a_discussion_then_edit_and_delete_it(page, community):
    person = community.member("Writer")
    sign_in_with_the_form(page, community, person, next_page="discussion-new.html")
    expect(page.get_by_label("Title")).to_be_visible()

    page.get_by_label("Title").fill("Hi")
    page.get_by_label("Your message").fill("A message that is long enough to be accepted by the server.")
    page.get_by_label("Category").select_option("country_discussions")
    page.get_by_role("button", name="Post", exact=True).click()
    expect(page.locator("#pn-title-error")).to_be_visible()
    expect(page.get_by_label("Title")).to_be_focused()
    page.get_by_label("Title").fill("Learning from community health workers")
    page.get_by_role("button", name="Post", exact=True).click()

    expect(page).to_have_url(re.compile(r"discussion\.html\?id=\d+"))
    expect(page.get_by_role("heading", level=1)).to_have_text("Learning from community health workers")
    expect(page.locator("#d-meta")).to_contain_text(person.name)
    expect(page.locator("#d-meta")).to_contain_text("Country Discussions")

    page.get_by_role("button", name="Edit", exact=True).click()
    page.locator("[id^=edit-post-][id$=-content]").fill("The text after editing, which is still long enough to be accepted.")
    page.get_by_role("button", name="Save changes").click()
    expect(page.locator("#d-body")).to_have_text("The text after editing, which is still long enough to be accepted.")
    expect(page.locator("#d-meta")).to_contain_text("edited")

    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.get_by_text("Delete this? It cannot be undone.")).to_be_visible()
    page.get_by_role("button", name="Yes, delete it").click()
    expect(page.locator("#d-body")).to_have_text("This discussion was deleted by its author.")
    expect(page.locator("#d-status")).to_contain_text("Deleted by its author")
    # The only thing logged is the server refusing the two-letter title (HTTP 422), which the page explained.
    assert [p for p in real_problems(page) if "422" not in p] == []


def test_a_message_the_checks_are_unsure_about_asks_before_posting(page, community):
    person = community.member("Careful")
    sign_in_with_the_form(page, community, person, next_page="discussion-new.html")
    page.get_by_label("Title").fill("Everybody please read this")
    page.get_by_label("Your message").fill("THIS IS COMPLETELY OUTRAGEOUS AND SHOULD STOP RIGHT NOW EVERYBODY")
    page.get_by_role("button", name="Post", exact=True).click()

    warning = page.locator("#pn-screen")
    expect(warning).to_be_visible()
    expect(warning).to_be_focused()
    expect(page.locator("#pn-screen-list li")).to_have_count(1)
    expect(page).to_have_url(re.compile(r"discussion-new\.html"))  # nothing was posted yet

    page.get_by_role("button", name="Go back and edit").click()
    expect(warning).to_be_hidden()
    expect(page.get_by_label("Your message")).to_be_focused()
    page.get_by_label("Your message").fill("this is completely outrageous and should stop right now, everybody")
    page.get_by_role("button", name="Post", exact=True).click()
    expect(page).to_have_url(re.compile(r"discussion\.html\?id=\d+"))


def test_confirming_a_warning_publishes_the_post_unchanged(page, community):
    person = community.member("Confirmer")
    sign_in_with_the_form(page, community, person, next_page="discussion-new.html")
    page.get_by_label("Title").fill("Another shouted title")
    page.get_by_label("Your message").fill("THIS IS COMPLETELY OUTRAGEOUS AND SHOULD STOP RIGHT NOW EVERYBODY")
    page.get_by_role("button", name="Post", exact=True).click()
    page.get_by_role("button", name="Post anyway").click()
    expect(page).to_have_url(re.compile(r"discussion\.html\?id=\d+"))
    expect(page.locator("#d-body")).to_have_text("THIS IS COMPLETELY OUTRAGEOUS AND SHOULD STOP RIGHT NOW EVERYBODY")


def test_a_held_post_is_private_until_a_moderator_approves_it(page, community):
    person = community.member("Held")
    moderator = community.staff("moderator")
    title = unique("Question with many links").replace(" ", "-")
    sign_in_with_the_form(page, community, person, next_page="discussion-new.html")
    page.get_by_label("Title").fill(title)
    page.get_by_label("Your message").fill("Sources: https://a.example.org https://b.example.org https://c.example.org https://d.example.org")
    page.get_by_role("button", name="Post", exact=True).click()
    expect(page.locator("#new-held")).to_be_visible()
    expect(page.locator("#new-held")).to_contain_text("A moderator will look at this")

    # Not in the public list, and a stranger gets "not found".
    stranger = community.member("Stranger")
    assert all(title != p["title"] for p in stranger.get("/community/posts", q=title).json()["items"])
    held_id = moderator.get("/moderation/queue").json()["held"][-1]["content_id"]
    assert stranger.get(f"/community/posts/{held_id}").status_code == 404

    # The moderator sees it with the reason it was held, and approves it with a reason.
    mod_page = page.context.browser.new_context()
    mod_page.add_init_script("window.sessionStorage.setItem('ga.introSeen', '1');")
    view = mod_page.new_page()
    sign_in_with_the_form(view, community, moderator, next_page="moderation.html")
    item = view.locator("#mod-held .mod-item", has_text=title)
    expect(item).to_be_visible()
    expect(item).to_contain_text("Held because the automatic checks flagged")
    item.get_by_text("Moderator tools").click()
    item.locator("[id^=mc-][id$=-reason]").fill("Links are to the organisations' own pages; fine to publish.")
    item.locator("[id^=mc-][id$=-choice]").select_option("approve")
    item.locator("form[id^=mc-]").get_by_role("button", name="Apply").click()
    expect(view.locator("#mod-status")).to_contain_text("Decision recorded")
    expect(view.locator("#mod-held .mod-item", has_text=title)).to_have_count(0)
    assert any(title == p["title"] for p in stranger.get("/community/posts", q=title).json()["items"])
    mod_page.close()


def test_text_that_looks_like_code_is_shown_as_plain_text(page, community):
    attacker = community.member("Mischief")
    hostile = '<img src=x onerror="document.title=\'pwned\'"><script>document.title="pwned"</script> **bold** [link](javascript:alert(1))'
    post = attacker.write_post("<b>Bold title</b> & more", hostile)
    attacker.write_comment(post["id"], '<svg onload="document.title=\'pwned\'"> text')
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))

    page.goto(community.link(f"discussion.html?id={post['id']}"))
    expect(page.get_by_role("heading", level=1)).to_have_text("<b>Bold title</b> & more")
    expect(page.locator("#d-body")).to_have_text(hostile)
    expect(page.locator("#d-comments")).to_contain_text("<svg onload=")
    assert page.locator("#d-post img, #d-post svg, #d-comments svg, #d-comments img, #d-body a").count() == 0
    assert "pwned" not in page.title()
    assert dialogs == []
    page.goto(community.link("community.html"))
    expect(page.locator(".post-card", has_text="Bold title").first).to_be_visible()
    assert page.locator(".post-card img, .post-card b").count() == 0
    assert real_problems(page) == []


# ----------------------------------------------------------------------- comments, reactions, reports
def test_comment_reply_react_and_report(page, community):
    author = community.member("Host")
    post = author.write_post("What should a first clinic visit cover?", "I would like to understand what basics a first visit should include.")
    reader = community.member("Guest")
    sign_in_with_the_form(page, community, reader, next_page=f"discussion.html?id={post['id']}")

    page.get_by_label("Your comment").fill("Vaccination records and a basic growth check are a good start.")
    page.get_by_role("button", name="Post comment").click()
    comment = page.locator(".comment", has_text="Vaccination records")
    expect(comment).to_be_visible()
    expect(comment).to_be_focused()
    expect(comment).to_contain_text("(you)")

    # Someone else replies to it; it appears nested under the comment.
    other = community.member("Replier")
    other.write_comment(post["id"], "Adding: hand-held records travel with the family.", parent_id=None)
    page.reload()
    comment = page.locator(".comment", has_text="Vaccination records")
    comment.get_by_role("button", name="Reply").click()
    page.locator("[id^=reply-][id$=-text]").fill("Thanks, I will add the growth chart too.")
    comment.get_by_role("button", name="Post comment").click()
    nested = comment.locator(".comment[data-depth='2']")
    expect(nested).to_contain_text("growth chart")

    # Reacting to someone else's post: pressed state, count, and taking it back.
    helpful = page.locator("#d-reactions button[data-reaction=helpful]")
    expect(helpful).to_have_text("Helpful: 0")
    helpful.click()
    expect(helpful).to_have_attribute("aria-pressed", "true")
    expect(helpful).to_have_text("Helpful: 1")
    expect(helpful).to_be_focused()
    helpful.click()
    expect(helpful).to_have_attribute("aria-pressed", "false")
    expect(helpful).to_have_text("Helpful: 0")

    # Reporting: choose a reason, nothing is shown to the author.
    page.locator("#d-actions").get_by_role("button", name="Report").click()
    page.get_by_label("What is wrong?").select_option("misinformation")
    page.get_by_role("button", name="Send report").click()
    expect(page.locator("#d-action-status")).to_contain_text("A moderator will take a look")
    moderator = community.staff("moderator")
    reported = moderator.get("/moderation/queue").json()["reported"]
    assert any(r["content_id"] == post["id"] and r["reports"][0]["reason"] == "misinformation" for r in reported)
    assert "Guest" not in str(reported)  # who reported is not part of what moderators see
    assert real_problems(page) == []


def test_you_cannot_react_to_or_report_your_own_post(page, community):
    person = community.member("Modest")
    post = person.write_post("My own question about nutrition", "A question long enough to be accepted by the server here.")
    sign_in_with_the_form(page, community, person, next_page=f"discussion.html?id={post['id']}")
    expect(page.locator("#d-reactions button").first).to_be_disabled()
    expect(page.locator("#d-actions").get_by_role("button", name="Report")).to_have_count(0)
    expect(page.locator("#d-actions").get_by_role("button", name="Edit")).to_be_visible()


def test_a_restricted_account_can_read_but_not_write(page, community):
    person = community.member("Quiet")
    moderator = community.staff("moderator")
    rows = moderator.post(f"/moderation/users/{_user_id(community, person)}/sanction", {"action": "suspend", "reason": "Repeated off-topic posts.", "days": 3})
    assert rows.status_code == 200, rows.text
    post = community.member("Other").write_post("A calm thread about vaccines", "Some ordinary text that is long enough to be accepted.")
    sign_in_with_the_form(page, community, person, next_page=f"discussion.html?id={post['id']}")
    expect(page.locator("#d-comment-box")).to_contain_text("cannot post right now")
    page.goto(community.link("discussion-new.html"))
    expect(page.locator("#new-blocked")).to_contain_text("cannot post right now")
    expect(page.locator("#post-form")).to_be_hidden()
    # The account page explains the decision and offers an appeal.
    page.goto(community.link("account.html"))
    notice = page.locator("#acc-notices .mod-item").first
    expect(notice).to_contain_text("Repeated off-topic posts.")


def _user_id(site, person):
    """The id of a person (staff may look people up through the admin list; here the command line is simpler)."""
    from sqlalchemy import text
    from app.database import make_engine

    engine = make_engine(site.env["GA_DATABASE_URL"])
    with engine.connect() as connection:
        value = connection.execute(text("SELECT user_id FROM users WHERE email = :e"), {"e": person.email}).scalar_one()
    engine.dispose()
    return value


# ------------------------------------------------------------------ moderation: decisions and appeals
def _open_as(browser, site, person, next_page):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.add_init_script("window.sessionStorage.setItem('ga.introSeen', '1');")
    view = context.new_page()
    view.problems = []
    view.on("console", lambda m: view.problems.append(m.text) if m.type in ("error", "warning") else None)
    view.on("pageerror", lambda e: view.problems.append(str(e)))
    sign_in_with_the_form(view, site, person, next_page=next_page)
    return context, view


def test_a_moderator_hides_a_post_the_author_appeals_and_another_moderator_overturns_it(page, community, browser):
    author = community.member("Appealer")
    first, second = community.staff("moderator"), community.staff("moderator")
    title = unique("Off topic rant").replace(" ", "-")
    post = author.write_post(title, "This is a post about something that has nothing to do with the topic at all.")
    # A reader's report puts it in front of the first moderator.
    community.member("Reporter").post(f"/community/posts/{post['id']}/reports", {"reason": "off_topic", "details": None})

    context, view = _open_as(browser, community, first, "moderation.html")
    item = view.locator("#mod-reported .mod-item", has_text=title)
    expect(item).to_contain_text("1 open report")
    expect(item).to_contain_text("Off topic")
    item.get_by_text("Moderator tools").click()
    item.locator("[id^=mc-][id$=-reason]").fill("Not about healthcare or humanitarian work.")
    item.locator("[id^=mc-][id$=-choice]").select_option("hide")
    item.locator("form[id^=mc-]").get_by_role("button", name="Apply").click()
    expect(view.locator("#mod-status")).to_contain_text("Decision recorded")
    expect(view.locator("#mod-trail")).to_contain_text("Hide")
    expect(view.locator("#mod-trail")).to_contain_text("Not about healthcare")
    context.close()

    # The author is told, with the reason, and appeals.
    context, mine = _open_as(browser, community, author, "account.html")
    notice = mine.locator("#acc-notices .mod-item").first
    expect(notice).to_contain_text("Not about healthcare or humanitarian work.")
    notice.get_by_text("Appeal this decision").click()
    notice.locator("textarea").fill("It was about how clinics reach villages, which is the topic.")
    notice.get_by_role("button", name="Send appeal").click()
    expect(mine.locator("#acc-notices")).to_contain_text("appeal")
    context.close()

    # The moderator who made the decision cannot decide the appeal; a different one can overturn it.
    context, view = _open_as(browser, community, first, "moderation.html")
    expect(view.locator("#mod-appeals")).to_contain_text("someone else must decide")
    expect(view.get_by_role("button", name="Record decision")).to_have_count(0)
    context.close()
    context, view = _open_as(browser, community, second, "moderation.html")
    appeal = view.locator("#mod-appeals .mod-item").first
    expect(appeal).to_contain_text("It was about how clinics reach villages")
    appeal.get_by_text("Decide this appeal").click()
    appeal.locator("[id^=ma-][id$=-choice]").select_option("overturned")
    appeal.locator("[id^=ma-][id$=-reason]").fill("The post does relate to access to care.")
    appeal.get_by_role("button", name="Record decision").click()
    expect(view.locator("#mod-status")).to_contain_text("Decision recorded")
    expect(view.locator("#mod-appeals")).to_contain_text("No open appeals")
    assert real_problems(view) == []
    context.close()
    assert any(post["id"] == p["id"] for p in community.member("Observer").get("/community/posts", q=title).json()["items"])


def test_a_decision_without_a_reason_is_refused_on_the_page(page, community, browser):
    author = community.member("Reasoned")
    moderator = community.staff("moderator")
    post = author.write_post(unique("Needs reason").replace(" ", "-"), "A perfectly ordinary post that is long enough to be accepted.")
    sign_in_with_the_form(page, community, moderator, next_page=f"discussion.html?id={post['id']}")
    expect(page.locator("#d-mod")).to_be_visible()
    page.locator("#d-mod form").get_by_role("button", name="Apply").click()
    expect(page.locator("#d-mod form [id$=-reason-error]")).to_be_visible()
    # Nothing changed.
    assert community.member("Peek").get(f"/community/posts/{post['id']}").status_code == 200


def test_a_moderator_can_warn_the_author_of_a_held_post_from_the_queue(page, community, browser):
    author = community.member("Warned")
    moderator = community.staff("moderator")
    title = unique("Threat").replace(" ", "-")
    author.write_post(title, "I will hurt you tomorrow when we meet, you will see what happens.")
    context, view = _open_as(browser, community, moderator, "moderation.html")
    item = view.locator("#mod-held .mod-item", has_text=title)
    expect(item).to_contain_text("Held because the automatic checks flagged")
    item.get_by_text("Act on this person").click()
    item.locator("[id^=mp-][id$=-choice]").select_option("warn")
    item.locator("[id^=mp-][id$=-reason]").fill("Threats are not allowed here.")
    item.locator("form[id^=mp-]").get_by_role("button", name="Apply").click()
    expect(view.locator("#mod-status")).to_contain_text("Done")
    context.close()
    notices = author.get("/account/notices").json()["items"]
    assert [n["action"] for n in notices][:1] == ["warn"]


# ------------------------------------------------------------------------- who may see staff pages
def test_staff_pages_refuse_visitors_and_ordinary_members(page, community, browser):
    for name, message in (("moderation.html", "Please sign in with a moderator account"), ("admin.html", "Please sign in with an administrator account")):
        page.goto(community.link(name))
        expect(page.locator("#mod-denied, #admin-denied").first).to_contain_text(message)
        expect(page.locator("#mod-content, #admin-content").first).to_be_hidden()

    member = community.member("Ordinary")
    context, view = _open_as(browser, community, member, "moderation.html")
    expect(view.locator("#mod-denied")).to_contain_text("only for moderators and administrators")
    expect(view.locator("#mod-content")).to_be_hidden()
    view.goto(community.link("admin.html"))
    expect(view.locator("#admin-denied")).to_contain_text("only for administrators")
    context.close()

    # Even with the page's script out of the way, the server refuses.
    assert member.get("/moderation/queue").status_code == 403
    assert member.get("/admin/overview").status_code == 403
    moderator = community.staff("moderator")
    assert moderator.get("/admin/overview").status_code == 403
    context, view = _open_as(browser, community, moderator, "admin.html")
    expect(view.locator("#admin-denied")).to_contain_text("only for administrators")
    context.close()


def test_the_admin_dashboard_shows_real_numbers_and_changes_a_role(page, community):
    admin = community.staff("admin")
    person = community.member("Promotable")
    sign_in_with_the_form(page, community, admin, next_page="admin.html")
    expect(page.locator("#admin-content")).to_be_visible()
    overview = page.locator("#adm-overview-body")
    expect(overview).to_contain_text("Accounts")
    expect(overview).to_contain_text("Statistics loaded")
    # No statistics are loaded in this test database, and the page says 0 rather than inventing a figure.
    expect(overview.locator(".kv", has_text="Statistics loaded").locator(".kv-n")).to_have_text("0")

    page.get_by_label("Search by display name").fill(person.name)
    page.get_by_role("button", name="Find").click()
    row = page.locator("#adm-users-list tr", has_text=person.name)
    expect(row).to_be_visible()
    expect(row).not_to_contain_text(person.email)  # the list shows a masked address
    row.get_by_role("button", name="Details").click()
    detail = page.locator("#adm-users-detail")
    expect(detail).to_contain_text(person.email)  # the full address is shown only here, and the audit log records it
    detail.locator("select").select_option("moderator")
    detail.locator("textarea").fill("Trusted volunteer, agreed in the team meeting.")
    detail.get_by_role("button", name="Change role").click()
    expect(page.locator("#admin-status")).to_contain_text("Role changed")
    assert person.get("/auth/me").json()["user"]["role"] == "moderator"
    expect(page.locator("#adm-audit-body")).to_contain_text("user.role")
    expect(page.locator("#adm-audit-body")).to_contain_text("user.view")
    expect(page.locator("#adm-health-body")).to_contain_text("ok")
    assert real_problems(page) == []


# ---------------------------------------------------------------------------------------- the account
def test_change_name_and_password_then_sign_in_with_the_new_one(page, community):
    person = community.member("Changer")
    sign_in_with_the_form(page, community, person, next_page="account.html")
    new_name = unique("Renamed")
    page.get_by_label("New display name").fill(new_name)
    page.get_by_role("button", name="Change display name").click()
    expect(page.locator("#acc-name")).to_have_text(new_name)
    expect(page.locator("#account-link")).to_contain_text(new_name)

    page.get_by_label("Current password", exact=True).first.fill(person.password)
    page.get_by_label("New password").fill("Another-Quiet-Harbour-77")
    page.get_by_role("button", name="Change password").click()
    expect(page.locator("#account-status")).to_contain_text("password")
    page.get_by_role("button", name="Sign out", exact=True).click()
    person.password = "Another-Quiet-Harbour-77"
    sign_in_with_the_form(page, community, person)
    expect(page).to_have_url(re.compile(r"community\.html"))


def test_a_wrong_current_password_is_explained_next_to_that_field(page, community):
    person = community.member("Mistyped")
    sign_in_with_the_form(page, community, person, next_page="account.html")
    page.get_by_label("Current password", exact=True).first.fill("Not-My-Password-9")
    page.get_by_label("New password").fill("Another-Quiet-Harbour-77")
    page.get_by_role("button", name="Change password").click()
    expect(page.locator("#pw-current-error")).to_be_visible()
    expect(page.locator("#pw-current")).to_be_focused()


def test_the_account_page_offers_a_download_and_deleting_asks_twice(page, community):
    person = community.member("Leaver")
    post = person.write_post(unique("Goodbye post").replace(" ", "-"), "A post that will stay behind after the account has gone away.")
    sign_in_with_the_form(page, community, person, next_page="account.html")
    link = page.locator("#acc-export")
    expect(link).to_have_attribute("href", re.compile(r"/api/account/export$"))
    with page.expect_download() as download:
        link.click()
    assert download.value.suggested_filename == "global-awareness-my-data.json"

    page.get_by_label("Your password, to confirm").fill(person.password)
    page.get_by_role("button", name="Delete my account").click()
    expect(page.get_by_text("cannot be undone", exact=False).first).to_be_visible()
    page.get_by_role("button", name="No, keep it").click()
    assert person.get("/auth/me").json()["user"] is not None  # still there
    page.get_by_role("button", name="Delete my account").click()
    page.get_by_role("button", name="Yes, delete my account").click()
    expect(page.locator("#account-status")).to_contain_text("deleted")
    expect(page.locator("#account-content")).to_be_hidden()
    # The post stays, now by "Deleted user".
    page.goto(community.link(f"discussion.html?id={post['id']}"))
    expect(page.locator("#d-meta")).to_contain_text("Deleted user")
    assert person.post("/auth/login", {"email": person.email, "password": person.password}).status_code == 401


def test_signing_out_everywhere_ends_the_other_device_too(page, community):
    person = community.member("Everywhere")
    other_device = community.member("Placeholder")  # a second, separate session for the same kind of account
    second = type(person)(community, person.name, person.email, person.password).sign_in()
    sign_in_with_the_form(page, community, person, next_page="account.html")
    page.get_by_role("button", name="Sign out on every device").click()
    expect(page.locator("#account-needsignin")).to_be_visible()
    assert second.get("/auth/me").json()["user"] is None
    assert other_device.get("/auth/me").json()["user"] is not None  # someone else's session is untouched


def test_forgot_password_says_plainly_when_this_site_cannot_send_mail(page, community):
    goto(page, community, "forgot.html")
    page.get_by_label("Email address").fill("anyone@example.org")
    page.get_by_role("button", name="Send the link").click()
    # This test server has no mail settings: it must say so instead of pretending a message was sent.
    expect(page.locator("#forgot-form-alert")).to_be_visible()
    expect(page.locator("#forgot-sent")).to_be_hidden()


def test_the_reset_page_without_a_link_explains_what_to_do(page, community):
    goto(page, community, "reset.html")
    expect(page.locator("#reset-missing")).to_be_visible()
    expect(page.locator("#reset-form")).to_be_hidden()
    goto(page, community, "verify.html")
    expect(page.locator("#verify-status")).to_contain_text("link")


def test_the_privacy_request_form_needs_no_account(page, community):
    goto(page, community, "privacy.html")
    page.get_by_label("Email address to answer at").fill("someone@example.org")
    page.get_by_label("What should we know?").fill("Please show me what you hold about me.")
    page.get_by_role("button", name="Send request").click()
    expect(page.locator("#privacy-done")).to_be_visible()
    assert real_problems(page) == []
    admin = community.staff("admin")
    requests_ = admin.get("/admin/privacy-requests").json()["items"]
    assert any(r["contact"] == "someone@example.org" and r["status"] == "new" for r in requests_)


# --------------------------------------------------------------------------------- phones and layout
@pytest.mark.parametrize("name", ["community.html", "login.html", "register.html", "privacy.html", "terms.html", "guidelines.html"])
def test_pages_fit_a_phone_without_sideways_scrolling(mobile, community, name):
    mobile.goto(community.link(name))
    mobile.wait_for_load_state("networkidle")
    overflow = mobile.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0, f"{name} is {overflow}px wider than the screen"
    assert real_problems(mobile) == []


def test_a_discussion_with_nested_comments_fits_a_phone(mobile, community):
    host = community.member("PhoneHost")
    post = host.write_post("Thread to read on a phone", "A thread with replies, written to check how it looks on a narrow screen.")
    first = host.write_comment(post["id"], "First comment with a fairly long line of ordinary words in it.")
    second = community.member("PhoneReplier").write_comment(post["id"], "A reply to the first one, also with some words.", parent_id=first["id"])
    community.member("PhoneThird").write_comment(post["id"], "A deeper reply that sits at the third level of the thread.", parent_id=second["id"])
    mobile.goto(community.link(f"discussion.html?id={post['id']}"))
    expect(mobile.locator(".comment[data-depth='3']")).to_be_visible()
    overflow = mobile.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0
    for button in mobile.locator("#d-reactions button, .comment .btn").all():
        box = button.bounding_box()
        assert box is None or box["height"] >= 43, "touch target smaller than 44px"
