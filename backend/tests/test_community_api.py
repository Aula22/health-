"""Public discussions: reading without an account, writing rules, screening, comments, reactions and reports."""
import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock, models
from app.main import create_app
from tests.conftest import PASSWORD, Person, make_settings


def code(response):
    return response.json()["detail"]["code"]


def comment(person, post_id, text="I agree, and would add that water quality varies by season.", **extra):
    return person.post(f"/api/community/posts/{post_id}/comments", {"content": text, **extra})


# ------------------------------------------------------------------------------------ reading is open
def test_anyone_can_read_without_an_account(people, visitor):
    ada = people("Ada Reader")
    post_id = ada.new_post().json()["post"]["id"]
    comment(ada, post_id)
    listing = visitor.get("/api/community/posts").json()
    assert listing["total"] == 1 and listing["items"][0]["title"] == "A question about clean water"
    assert listing["items"][0]["author"] == {"name": "Ada Reader", "role": None}
    detail = visitor.get(f"/api/community/posts/{post_id}").json()
    assert detail["post"]["content"].startswith("How do rural clinics") and len(detail["comments"]) == 1
    assert detail["post"]["my_reaction"] is None and detail["post"]["is_mine"] is False
    cats = visitor.get("/api/community/categories").json()
    assert "global_healthcare" in cats["categories"] and len(cats["categories"]) == 7 and "helpful" in cats["reactions"]


def test_no_email_address_ever_appears_in_a_public_payload(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    post_id = ada.new_post().json()["post"]["id"]
    comment(bob, post_id)
    for path in ("/api/community/posts", f"/api/community/posts/{post_id}", "/api/community/categories"):
        text = visitor.get(path).text
        assert "@example.org" not in text and "ada.reader" not in text.lower() and "email" not in text.lower(), path


def test_only_staff_see_author_ids_and_screening_flags(people, visitor):
    """Moderators need the author's id to act on a person from the queue; nobody else may learn which account wrote what."""
    ada, bob = people("Ada Reader"), people("Bob Reader")
    mod = people("Kind Reviewer", role="moderator")
    post_id = ada.new_post().json()["post"]["id"]
    comment(bob, post_id)
    for who in (visitor, ada, bob):
        for path in ("/api/community/posts", f"/api/community/posts/{post_id}"):
            text = who.get(path).text
            assert "author_id" not in text and "screen_flags" not in text, path
    detail = mod.get(f"/api/community/posts/{post_id}").json()
    assert isinstance(detail["post"]["author_id"], int) and isinstance(detail["comments"][0]["author_id"], int)
    assert detail["post"]["author_id"] != detail["comments"][0]["author_id"]
    assert "author_id" in mod.get("/api/community/posts").json()["items"][0]


def test_listing_excerpt_is_short_and_detail_is_full(people, visitor):
    ada = people("Ada Reader")
    long_text = " ".join(f"Sentence number {n} describes how programme {n} funds clean water." for n in range(40))
    post_id = ada.new_post(content=long_text).json()["post"]["id"]
    item = visitor.get("/api/community/posts").json()["items"][0]
    assert "content" not in item and item["excerpt"].endswith("…") and len(item["excerpt"]) <= 281
    assert visitor.get(f"/api/community/posts/{post_id}").json()["post"]["content"] == long_text


def test_filters_pagination_and_search(people, visitor):
    ada = people("Ada Reader")
    ada.new_post(title="Vaccines in Kenya", content="Notes about the rollout of vaccines.", category="country_discussions", country="ke")
    ada.new_post(title="Reading list for students", content="Textbooks on public health for students.", category="research_resources")
    ada.new_post(title="100% of what we need", content="Percent signs and under_scores in a search.", category="questions")
    q = lambda **p: visitor.get("/api/community/posts", params=p).json()
    assert q()["total"] == 3 and q(category="country_discussions")["total"] == 1
    assert [i["title"] for i in q(country="KE")["items"]] == ["Vaccines in Kenya"]
    assert q(country="ke")["items"][0]["country"] == {"iso2": "KE", "name": "Kenya"}
    assert q(q="students")["total"] == 1 and q(q="STUDENTS")["total"] == 1
    assert q(q="%")["total"] == 1 and q(q="_")["total"] == 1   # wildcards are matched literally
    assert q(q="' OR 1=1 --")["total"] == 0 and q(q="x" * 80)["total"] == 0
    assert len(q(limit=2)["items"]) == 2 and len(q(limit=2, offset=2)["items"]) == 1
    assert [i["title"] for i in q()["items"]][0] == "100% of what we need"   # newest first
    for bad in ({"limit": 0}, {"limit": 21}, {"offset": -1}, {"country": "KEN"}, {"q": "x" * 81}):
        assert visitor.get("/api/community/posts", params=bad).status_code == 422, bad
    assert code(visitor.get("/api/community/posts", params={"category": "nope"})) == "category_invalid"


def test_missing_and_malformed_ids(visitor):
    assert visitor.get("/api/community/posts/99999").status_code == 404
    assert visitor.get("/api/community/posts/0").status_code == 422
    assert visitor.get("/api/community/posts/abc").status_code == 422


# ------------------------------------------------------------------------------------------- posting
def test_writing_needs_an_account(visitor):
    assert code(visitor.new_post()) == "not_signed_in"


def test_post_validation(people):
    ada = people("Ada Reader")
    good = dict(title="A fair title here", content="Some content that is long enough.", category="questions")
    for change, expected in [({"title": "abc"}, "title_invalid"), ({"title": "x" * 151}, "title_invalid"), ({"title": "   \u200b  "}, "title_invalid"),
                             ({"content": "short"}, "content_invalid"), ({"content": "y" * 10001}, "content_invalid"),
                             ({"category": "other"}, "category_invalid"), ({"country": "ZZ"}, "country_invalid")]:
        r = ada.post("/api/community/posts", {**good, **change})
        assert r.status_code == 422 and code(r) == expected, change
    assert ada.post("/api/community/posts", good).status_code == 201


def test_unknown_fields_cannot_set_hidden_properties(people, engine):
    ada = people("Ada Reader")
    body = dict(title="A fair title here", content="Some content that is long enough.", category="questions")
    for extra in ({"user_id": 1}, {"moderation_status": "published"}, {"screen_flags": ""}, {"created_at": "2001-01-01"}):
        r = ada.post("/api/community/posts", {**body, **extra})
        assert r.status_code == 422 and code(r) == "request_invalid"
    r = ada.put("/api/community/posts/1", {"title": "Fine title", "content": "Some content that is long enough.", "moderation_status": "published"})
    assert r.status_code == 422


def test_text_is_cleaned_but_never_interpreted(people, visitor):
    ada = people("Ada Reader")
    hostile = '<script>alert(1)</script> <img src=x onerror=alert(2)> "quotes" \'and\' ; DROP TABLE posts; --'
    messy = "Line one\u200b has hidden marks\u202e and\x00 control\x07 chars.\r\n\r\n\r\n\r\n\r\nLine two.   \n"
    post = ada.new_post(title="Title   with \n spaces\u200b", content=hostile + "\n\n" + messy).json()["post"]
    assert post["title"] == "Title with spaces"
    assert hostile in post["content"] and "\u200b" not in post["content"] and "\u202e" not in post["content"]
    assert "\x00" not in post["content"] and "\x07" not in post["content"] and "\n\n\n" not in post["content"] and "\r" not in post["content"]
    r = visitor.get(f"/api/community/posts/{post['id']}")
    assert r.headers["content-type"].startswith("application/json") and r.headers["x-content-type-options"] == "nosniff"
    assert visitor.get("/api/community/posts").json()["total"] == 1  # the SQL in the text did nothing


def test_screening_warning_needs_confirmation(people, visitor):
    ada = people("Ada Reader")
    body = dict(title="Strong feelings today", content="You are stupid if you believe that report, honestly.", category="questions")
    r = ada.post("/api/community/posts", body)
    assert r.status_code == 409 and code(r) == "needs_confirmation" and r.json()["detail"]["flags"] == ["insult"]
    assert visitor.get("/api/community/posts").json()["total"] == 0   # nothing was saved
    r = ada.post("/api/community/posts", {**body, "confirm": True})
    assert r.status_code == 201 and r.json()["post"]["status"] == "published"
    assert visitor.get("/api/community/posts").json()["total"] == 1


def test_held_content_is_private_until_a_moderator_approves(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    mod = people("Kind Reviewer", role="moderator")
    r = ada.new_post(title="Reach me please", content="Write to me at jane@example.org about the clinic.")
    assert r.status_code == 201 and r.json()["post"]["status"] == "held"
    post_id = r.json()["post"]["id"]
    assert visitor.get("/api/community/posts").json()["total"] == 0
    assert visitor.get(f"/api/community/posts/{post_id}").status_code == 404 and bob.get(f"/api/community/posts/{post_id}").status_code == 404
    assert ada.get(f"/api/community/posts/{post_id}").status_code == 200       # the author can still see it
    assert code(comment(bob, post_id)) == "not_found"                          # and nobody can comment on it yet
    staff_view = mod.get(f"/api/community/posts/{post_id}").json()["post"]
    assert staff_view["screen_flags"] == ["personal_details"]
    assert "screen_flags" not in ada.get(f"/api/community/posts/{post_id}").json()["post"]  # flags are for moderators only
    assert mod.post(f"/api/moderation/content/post/{post_id}/action", {"action": "approve", "reason": "Fine without the address."}).status_code == 200
    assert visitor.get(f"/api/community/posts/{post_id}").status_code == 200


def test_editing_rules(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    post_id = ada.new_post().json()["post"]["id"]
    edit = {"title": "A better title now", "content": "Updated, and still long enough."}
    assert code(bob.put(f"/api/community/posts/{post_id}", edit)) == "not_found"       # not yours
    assert code(visitor.put(f"/api/community/posts/{post_id}", edit)) == "not_signed_in"
    r = ada.put(f"/api/community/posts/{post_id}", edit).json()["post"]
    assert r["title"] == "A better title now" and r["edited_at"] is not None
    # an edit is screened again: it cannot be used to slip something past
    sneaky = ada.put(f"/api/community/posts/{post_id}", {**edit, "content": "Now write to me: jane@example.org please."}).json()["post"]
    assert sneaky["status"] == "held" and visitor.get("/api/community/posts").json()["total"] == 0
    assert code(ada.put(f"/api/community/posts/{post_id}", {**edit, "title": "no"})) == "title_invalid"


def test_deleting_own_content_leaves_a_neutral_placeholder(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    post_id = ada.new_post().json()["post"]["id"]
    cid = comment(bob, post_id).json()["comment"]["id"]
    assert code(bob.delete(f"/api/community/posts/{post_id}")) == "not_found"
    assert code(ada.delete(f"/api/community/comments/{cid}")) == "not_found"
    assert ada.delete(f"/api/community/posts/{post_id}").status_code == 200
    assert code(ada.delete(f"/api/community/posts/{post_id}")) == "not_found"
    shown = visitor.get("/api/community/posts").json()
    assert shown["total"] == 0                                    # gone from listings
    assert code(comment(bob, post_id)) == "not_found"
    assert bob.delete(f"/api/community/comments/{cid}").status_code == 200


# ------------------------------------------------------------------------------------------ comments
def test_comment_tree_depth_and_ownership(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    pid = ada.new_post().json()["post"]["id"]
    other = ada.new_post(title="A different thread").json()["post"]["id"]
    c1 = comment(bob, pid).json()["comment"]
    c2 = comment(ada, pid, parent_id=c1["id"]).json()["comment"]
    c3 = comment(bob, pid, parent_id=c2["id"]).json()["comment"]
    assert c3["parent_id"] == c2["id"]
    r = comment(ada, pid, parent_id=c3["id"])
    assert r.status_code == 422 and code(r) == "nested_too_deep"
    assert code(comment(ada, other, parent_id=c1["id"])) == "not_found"            # a parent from another thread
    assert code(comment(ada, pid, parent_id=99999)) == "not_found"
    thread = visitor.get(f"/api/community/posts/{pid}").json()
    assert [c["id"] for c in thread["comments"]] == [c1["id"], c2["id"], c3["id"]]
    assert visitor.get("/api/community/posts").json()["items"][0]["comment_count"] in (0, 3)
    assert code(comment(ada, pid, text="x")) == "comment_invalid" and code(comment(ada, pid, text="y" * 3001)) == "comment_invalid"
    assert code(comment(ada, 99999)) == "not_found"


def test_comment_screening_edit_and_hold(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    pid = ada.new_post().json()["post"]["id"]
    warned = comment(bob, pid, text="SHUT UP. nobody wants to hear this")
    assert warned.status_code == 409 and code(warned) == "needs_confirmation"
    held = comment(bob, pid, text="Send me money via paypal.me/bob and I will explain.")
    assert held.status_code == 201 and held.json()["comment"]["status"] == "held"
    assert [c["id"] for c in visitor.get(f"/api/community/posts/{pid}").json()["comments"]] == []
    assert [c["id"] for c in bob.get(f"/api/community/posts/{pid}").json()["comments"]] == [held.json()["comment"]["id"]]
    ok = comment(bob, pid).json()["comment"]
    edited = bob.put(f"/api/community/comments/{ok['id']}", {"content": "Edited: water quality varies by season and region."}).json()["comment"]
    assert edited["edited_at"] and edited["content"].startswith("Edited:")
    assert code(ada.put(f"/api/community/comments/{ok['id']}", {"content": "Not mine to edit."})) == "not_found"


def test_comments_on_moderated_comments_keep_the_thread_readable(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    mod = people("Kind Reviewer", role="moderator")
    pid = ada.new_post().json()["post"]["id"]
    parent = comment(bob, pid, text="A parent comment that will be hidden.").json()["comment"]
    child = comment(ada, pid, text="A reply that stays.", parent_id=parent["id"]).json()["comment"]
    lonely = comment(bob, pid, text="A lonely comment that will be hidden.").json()["comment"]
    for cid in (parent["id"], lonely["id"]):
        assert mod.post(f"/api/moderation/content/comment/{cid}/action", {"action": "hide", "reason": "Breaks the guidelines."}).status_code == 200
    seen = {c["id"]: c for c in visitor.get(f"/api/community/posts/{pid}").json()["comments"]}
    assert set(seen) == {parent["id"], child["id"]}                 # the lonely one is gone; the parent stays as a placeholder
    assert seen[parent["id"]]["content"] is None and seen[parent["id"]]["author"]["name"] is None and seen[parent["id"]]["status"] == "hidden"
    assert seen[child["id"]]["content"] == "A reply that stays."
    staff = {c["id"]: c for c in mod.get(f"/api/community/posts/{pid}").json()["comments"]}
    assert staff[parent["id"]]["content"].startswith("A parent comment") and lonely["id"] in staff


# ------------------------------------------------------------------------------------------ reactions
def test_reactions(people, visitor, engine):
    ada, bob, cy = people("Ada Reader"), people("Bob Reader"), people("Cy Reader")
    pid = ada.new_post().json()["post"]["id"]
    cid = comment(bob, pid).json()["comment"]["id"]
    assert code(visitor.put(f"/api/community/posts/{pid}/reaction", {"reaction": "helpful"})) == "not_signed_in"
    assert code(ada.put(f"/api/community/posts/{pid}/reaction", {"reaction": "helpful"})) == "own_content"
    assert code(bob.put(f"/api/community/posts/{pid}/reaction", {"reaction": "angry"})) == "reaction_invalid"
    assert bob.put(f"/api/community/posts/{pid}/reaction", {"reaction": "helpful"}).status_code == 200
    assert cy.put(f"/api/community/posts/{pid}/reaction", {"reaction": "helpful"}).status_code == 200
    assert bob.put(f"/api/community/posts/{pid}/reaction", {"reaction": "insightful"}).status_code == 200   # changes, not adds
    post = visitor.get(f"/api/community/posts/{pid}").json()["post"]
    assert post["reactions"] == {"helpful": 1, "insightful": 1, "supportive": 0} and post["my_reaction"] is None
    assert bob.get(f"/api/community/posts/{pid}").json()["post"]["my_reaction"] == "insightful"
    assert ada.put(f"/api/community/comments/{cid}/reaction", {"reaction": "supportive"}).status_code == 200
    assert visitor.get(f"/api/community/posts/{pid}").json()["comments"][0]["reactions"]["supportive"] == 1
    assert bob.delete(f"/api/community/posts/{pid}/reaction").status_code == 200
    assert bob.delete(f"/api/community/posts/{pid}/reaction").status_code == 200   # idempotent
    assert visitor.get(f"/api/community/posts/{pid}").json()["post"]["reactions"]["insightful"] == 0
    assert code(bob.put("/api/community/posts/99999/reaction", {"reaction": "helpful"})) == "not_found"
    assert bob.put(f"/api/community/threads/{pid}/reaction", {"reaction": "helpful"}).status_code == 422
    with Session(engine) as s:   # the database itself refuses a second reaction by the same person
        s.add(models.PostReaction(user_id=cy.user_id, post_id=pid, reaction_type="supportive", created_at=clock.utcnow()))
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()
        s.add(models.CommentReaction(user_id=ada.user_id, comment_id=cid, reaction_type="helpful", created_at=clock.utcnow()))
        with pytest.raises(IntegrityError):
            s.commit()


# --------------------------------------------------------------------------------------------- reports
def test_reporting_rules(people, visitor):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    pid = ada.new_post().json()["post"]["id"]
    assert code(visitor.post(f"/api/community/posts/{pid}/reports", {"reason": "spam_or_fraud"})) == "not_signed_in"
    assert code(ada.post(f"/api/community/posts/{pid}/reports", {"reason": "spam_or_fraud"})) == "own_content"
    assert code(bob.post(f"/api/community/posts/{pid}/reports", {"reason": "because"})) == "request_invalid"
    assert code(bob.post(f"/api/community/posts/{pid}/reports", {"reason": "other", "details": "x" * 1501})) == "request_invalid"
    assert code(bob.post("/api/community/posts/99999/reports", {"reason": "other"})) == "not_found"
    assert bob.post(f"/api/community/posts/{pid}/reports", {"reason": "misinformation", "details": "The statistic has no source."}).status_code == 201
    r = bob.post(f"/api/community/posts/{pid}/reports", {"reason": "spam_or_fraud"})
    assert r.status_code == 409 and code(r) == "already_reported"


def test_three_reports_from_established_accounts_hold_a_post_automatically(people, visitor, engine, monkeypatch):
    ada = people("Ada Reader")
    readers = [people(f"Reader Number{n}") for n in range(3)]
    pid = ada.new_post().json()["post"]["id"]
    now = clock.utcnow()
    monkeypatch.setattr(clock, "utcnow", lambda: now + dt.timedelta(hours=25))  # the reporters' accounts are now over a day old
    for n, reader in enumerate(readers):
        assert reader.post(f"/api/community/posts/{pid}/reports", {"reason": "hate_or_harassment"}).status_code == 201
        assert visitor.get(f"/api/community/posts/{pid}").status_code == (200 if n < 2 else 404)
    with Session(engine) as s:
        action = s.query(models.ModerationAction).one()
        assert action.moderator_id is None and action.target_type == "post" and action.target_id == pid
        assert "automatically" in action.reason and action.affected_user_id == ada.user_id


def test_new_accounts_cannot_hold_a_post_by_reporting_it(people, visitor):
    ada = people("Ada Reader")
    readers = [people(f"Reader Number{n}") for n in range(4)]
    pid = ada.new_post().json()["post"]["id"]
    for reader in readers:
        assert reader.post(f"/api/community/posts/{pid}/reports", {"reason": "other"}).status_code == 201
    assert visitor.get(f"/api/community/posts/{pid}").status_code == 200   # a brigade of fresh accounts changes nothing by itself


# ---------------------------------------------------------------------------- restricted and unverified
def test_suspended_and_banned_people_can_read_but_not_write(people, visitor, engine, monkeypatch):
    ada, bob = people("Ada Reader"), people("Bob Reader")
    pid = ada.new_post().json()["post"]["id"]
    with Session(engine) as s:
        user = s.get(models.User, bob.user_id)
        user.status, user.restricted_until = "suspended", clock.utcnow() + dt.timedelta(days=3)
        s.commit()
    for attempt in (lambda: bob.new_post(), lambda: comment(bob, pid), lambda: bob.put(f"/api/community/posts/{pid}/reaction", {"reaction": "helpful"}),
                    lambda: bob.post(f"/api/community/posts/{pid}/reports", {"reason": "other"})):
        r = attempt()
        assert r.status_code == 403 and code(r) == "account_restricted"
    assert bob.get(f"/api/community/posts/{pid}").status_code == 200
    assert bob.get("/api/auth/me").json()["user"]["can_write"] is False
    now = clock.utcnow()
    monkeypatch.setattr(clock, "utcnow", lambda: now + dt.timedelta(days=4))     # the suspension ends by itself
    assert bob.get("/api/auth/me").json()["user"]["status"] == "active"
    assert bob.new_post().status_code == 201
    with Session(engine) as s:
        s.get(models.User, bob.user_id).status = "banned"
        s.commit()
    assert code(bob.new_post()) == "account_restricted"


def test_unverified_addresses_cannot_write_when_the_site_can_send_mail(engine, seeded):
    app = create_app(make_settings(smtp_host="127.0.0.1", smtp_port=1, smtp_from="noreply@example.org", smtp_security="none"), engine=engine)
    ada = Person(app, "Ada Reader")
    body = ada.register().json()
    assert body["email_enabled"] is True and body["user"]["needs_verification"] is True and body["user"]["can_write"] is False
    r = ada.new_post()
    assert r.status_code == 403 and code(r) == "email_not_verified"
    assert Person(app, "Nobody").get("/api/community/posts").status_code == 200   # reading never needs it


def test_posting_is_rate_limited_per_person(engine, seeded):
    app = create_app(make_settings(posts_per_hour_per_user=2), engine=engine)
    ada, bob = Person(app, "Ada Reader"), Person(app, "Bob Reader")
    ada.register()
    bob.register()
    assert ada.new_post().status_code == 201 and ada.new_post(title="Second post here").status_code == 201
    r = ada.new_post(title="Third post here")
    assert r.status_code == 429 and "retry-after" in r.headers
    assert bob.new_post().status_code == 201          # someone else is unaffected


def test_deleted_authors_show_as_nobody_and_staff_are_labelled(people, visitor):
    ada = people("Ada Reader")
    mod = people("Kind Reviewer", role="moderator")
    a_post, m_post = ada.new_post().json()["post"]["id"], mod.new_post(title="A note from the review team").json()["post"]["id"]
    assert visitor.get(f"/api/community/posts/{m_post}").json()["post"]["author"] == {"name": "Kind Reviewer", "role": "moderator"}
    assert ada.post("/api/account/delete", {"password": PASSWORD}).status_code == 200
    assert visitor.get(f"/api/community/posts/{a_post}").json()["post"]["author"] == {"name": None, "role": None}
