"""Moderation: who may do what, the review queue, sanctions, appeals and the decision trail (manual Part VIII)."""
import datetime as dt

import pytest
from sqlalchemy.orm import Session

from app import clock, models


def code(response):
    return response.json()["detail"]["code"]


def act(mod, kind, item_id, action, reason="This breaks the community guidelines."):
    return mod.post(f"/api/moderation/content/{kind}/{item_id}/action", {"action": action, "reason": reason})


@pytest.fixture()
def cast(people):
    """A small community: a regular author, a reader, a moderator, a second moderator and an administrator."""
    class Cast: pass
    c = Cast()
    c.ada, c.bob = people("Ada Reader"), people("Bob Reader")
    c.mod, c.mod2 = people("Kind Reviewer", role="moderator"), people("Calm Reviewer", role="moderator")
    c.boss = people("Site Owner", role="admin")
    return c


# ------------------------------------------------------------------------------------ authorization
def test_only_staff_can_use_moderation_routes(cast, visitor):
    pid = cast.ada.new_post().json()["post"]["id"]
    calls = [("GET", "/api/moderation/queue", None), ("GET", "/api/moderation/actions", None), ("GET", "/api/moderation/appeals", None),
             ("POST", f"/api/moderation/content/post/{pid}/action", {"action": "hide", "reason": "Because I said so."}),
             ("POST", "/api/moderation/reports/1/resolve", {"outcome": "dismissed", "note": "Nothing wrong here."}),
             ("POST", f"/api/moderation/users/{cast.ada.user_id}/sanction", {"action": "warn", "reason": "Please be kind."}),
             ("POST", "/api/moderation/appeals/1/decide", {"decision": "upheld", "note": "The decision stands."})]
    for method, path, body in calls:
        assert visitor.call(method, path, body).status_code == 401, path
        r = cast.bob.call(method, path, body)
        assert r.status_code == 403 and code(r) == "forbidden", path
        assert cast.mod.call(method, path, body).status_code != 403 or "users" in path, path
    assert cast.ada.get(f"/api/community/posts/{pid}").status_code == 200   # and nothing changed
    assert cast.mod.get("/api/moderation/queue").status_code == 200


def test_moderation_changes_need_csrf_and_a_same_site_origin(cast):
    pid = cast.ada.new_post().json()["post"]["id"]
    body = {"action": "hide", "reason": "Because of the guidelines."}
    path = f"/api/moderation/content/post/{pid}/action"
    saved, cast.mod.csrf = cast.mod.csrf, None
    assert code(cast.mod.post(path, body)) == "csrf_failed"
    cast.mod.csrf = saved
    assert code(cast.mod.post(path, body, headers={"Origin": "https://evil.example.net"})) == "origin_not_allowed"
    assert cast.mod.post(path, body).status_code == 200


def test_a_demoted_moderator_loses_access_immediately(cast, engine):
    assert cast.mod.get("/api/moderation/queue").status_code == 200
    with Session(engine) as s:
        s.get(models.User, cast.mod.user_id).role = "user"
        s.commit()
    assert cast.mod.get("/api/moderation/queue").status_code == 403


def test_a_suspended_moderator_has_no_powers(cast, engine):
    with Session(engine) as s:
        user = s.get(models.User, cast.mod.user_id)
        user.status, user.restricted_until = "suspended", clock.utcnow() + dt.timedelta(days=2)
        s.commit()
    assert cast.mod.get("/api/moderation/queue").status_code == 403


# ---------------------------------------------------------------------------------------- the queue
def test_queue_lists_held_items_and_open_reports_for_staff_only(cast, visitor, people):
    held = cast.ada.new_post(title="Contact me directly", content="Email jane@example.org to learn more about this.").json()["post"]["id"]
    ok = cast.ada.new_post(title="A perfectly fine post").json()["post"]["id"]
    cid = cast.bob.post(f"/api/community/posts/{ok}/comments", {"content": "Pay via paypal.me/bob for the details."}).json()["comment"]["id"]
    cast.bob.post(f"/api/community/posts/{ok}/reports", {"reason": "misinformation", "details": "No source is given."})
    queue = cast.mod.get("/api/moderation/queue").json()
    assert [h["content_id"] for h in queue["held"]] == [held, cid] and queue["held"][0]["content"]["screen_flags"] == ["personal_details"]
    assert [h["content_type"] for h in queue["held"]] == ["post", "comment"] and queue["held"][1]["post_id"] == ok
    assert len(queue["reported"]) == 1 and queue["reported"][0]["content_id"] == ok
    assert queue["reported"][0]["reports"][0]["reason"] == "misinformation" and queue["open_appeals"] == 0
    assert "reporter" not in str(queue).lower()     # who reported is not shown to the moderator list either
    assert cast.bob.get("/api/moderation/queue").status_code == 403


# ---------------------------------------------------------------------------------- content decisions
def test_hide_restore_and_remove_content_with_a_trail(cast, visitor, engine):
    pid = cast.ada.new_post().json()["post"]["id"]
    assert code(act(cast.mod, "post", pid, "hide", reason="no")) == "reason_required"
    assert code(act(cast.mod, "post", pid, "delete")) == "action_invalid"
    assert code(act(cast.mod, "post", 99999, "hide")) == "not_found"
    assert code(act(cast.mod, "post", pid, "approve")) == "action_invalid"      # nothing is waiting for approval
    assert act(cast.mod, "post", pid, "hide").json() == {"status": "hidden"}
    assert code(act(cast.mod, "post", pid, "hide")) == "action_invalid"          # already hidden
    assert visitor.get(f"/api/community/posts/{pid}").status_code == 404
    mine = cast.ada.get(f"/api/community/posts/{pid}").json()["post"]
    assert mine["status"] == "hidden" and mine["content"]                         # the author sees their post and its status
    assert code(cast.ada.put(f"/api/community/posts/{pid}", {"title": "A new title here", "content": "Rewritten content, long enough."})) == "forbidden"
    assert act(cast.mod2, "post", pid, "restore", reason="Reviewed again; it is fine.").json() == {"status": "published"}
    assert visitor.get(f"/api/community/posts/{pid}").status_code == 200
    assert act(cast.mod, "post", pid, "remove").json() == {"status": "removed"}
    assert cast.ada.get(f"/api/community/posts/{pid}").status_code == 404        # removed content is gone for its author too
    trail = cast.mod.get("/api/moderation/actions").json()["items"]
    assert [(t["action"], t["moderator"]) for t in trail] == [("remove", "Kind Reviewer"), ("restore", "Calm Reviewer"), ("hide", "Kind Reviewer")]
    assert all(t["reason"] and t["created_at"] for t in trail)
    assert "email" not in str(trail).lower()


def test_acting_on_a_report_closes_the_related_reports(cast, engine):
    pid = cast.ada.new_post().json()["post"]["id"]
    other = cast.ada.new_post(title="Another fine post").json()["post"]["id"]
    cast.bob.post(f"/api/community/posts/{pid}/reports", {"reason": "other"})
    cast.bob.post(f"/api/community/posts/{other}/reports", {"reason": "other"})
    act(cast.mod, "post", pid, "hide")
    with Session(engine) as s:
        rows = {r.content_id: r for r in s.query(models.ContentReport)}
        assert rows[pid].status == "upheld" and rows[pid].handled_by == cast.mod.user_id and rows[pid].resolution_note
        assert rows[other].status == "open"
    queue = cast.mod.get("/api/moderation/queue").json()
    assert [r["content_id"] for r in queue["reported"]] == [other]
    assert cast.mod.post("/api/moderation/reports/%d/resolve" % 2, {"outcome": "dismissed", "note": "Looks fine to me."}).status_code == 200
    assert code(cast.mod.post("/api/moderation/reports/2/resolve", {"outcome": "upheld", "note": "Changed my mind."})) == "already_decided"
    assert code(cast.mod.post("/api/moderation/reports/2/resolve", {"outcome": "maybe", "note": "Changed my mind."})) == "action_invalid"
    assert code(cast.mod.post("/api/moderation/reports/999/resolve", {"outcome": "upheld", "note": "Changed my mind."})) == "not_found"


def test_moderators_cannot_act_on_staff_or_themselves_but_admins_can_on_moderators(cast):
    mod_post = cast.mod.new_post(title="A post by a moderator").json()["post"]["id"]
    boss_post = cast.boss.new_post(title="A post by the owner").json()["post"]["id"]
    assert code(act(cast.mod, "post", mod_post, "hide")) == "cannot_act_on_self"
    assert code(act(cast.mod2, "post", mod_post, "hide")) == "cannot_act_on_staff"
    assert code(act(cast.mod, "post", boss_post, "hide")) == "cannot_act_on_staff"
    assert act(cast.boss, "post", mod_post, "hide").status_code == 200
    assert code(act(cast.boss, "post", boss_post, "hide")) == "cannot_act_on_self"


# -------------------------------------------------------------------------------------- sanctions
def sanction(mod, user, action, reason="Repeated personal attacks.", **extra):
    return mod.post(f"/api/moderation/users/{user.user_id}/sanction", {"action": action, "reason": reason, **extra})


def test_warning_suspension_and_expiry(cast, engine, monkeypatch):
    assert sanction(cast.mod, cast.ada, "warn").json() == {"status": "active"}
    assert code(sanction(cast.mod, cast.ada, "suspend")) == "action_invalid"              # a suspension needs a length
    assert code(sanction(cast.mod, cast.ada, "suspend", days=31)) == "action_invalid"     # moderators: 30 days at most
    assert code(sanction(cast.mod, cast.ada, "suspend", days=0)) == "request_invalid"
    assert sanction(cast.mod, cast.ada, "suspend", days=7).json() == {"status": "suspended"}
    assert code(cast.ada.new_post()) == "account_restricted"
    me = cast.ada.get("/api/auth/me").json()["user"]
    assert me["status"] == "suspended" and me["restricted_until"] and me["can_write"] is False
    assert code(sanction(cast.mod, cast.ada, "unban")) == "forbidden"
    assert sanction(cast.mod2, cast.ada, "unsuspend").json() == {"status": "active"}
    assert cast.ada.new_post().status_code == 201
    assert code(sanction(cast.mod, cast.ada, "unsuspend")) == "action_invalid"
    assert sanction(cast.boss, cast.ada, "suspend", days=90).status_code == 200            # administrators may go longer
    with Session(engine) as s:
        kinds = [a.action_type for a in s.query(models.ModerationAction).order_by(models.ModerationAction.action_id)]
    assert kinds == ["warn", "suspend", "unsuspend", "suspend"]


def test_only_administrators_ban_and_unban(cast, visitor):
    assert code(sanction(cast.mod, cast.bob, "ban")) == "forbidden"
    assert sanction(cast.boss, cast.bob, "ban").json() == {"status": "banned"}
    assert code(sanction(cast.boss, cast.bob, "ban")) == "action_invalid"
    assert code(cast.bob.new_post()) == "account_restricted"
    assert cast.bob.get("/api/community/posts").status_code == 200 and cast.bob.login().status_code == 200   # can still sign in and read
    assert sanction(cast.boss, cast.bob, "unban").json() == {"status": "active"}
    assert cast.bob.new_post().status_code == 201


def test_sanction_edge_cases(cast):
    assert code(sanction(cast.mod, cast.mod, "warn")) == "cannot_act_on_self"
    assert code(sanction(cast.mod, cast.mod2, "warn")) == "cannot_act_on_staff"
    assert code(sanction(cast.mod, cast.boss, "suspend", days=3)) == "cannot_act_on_staff"
    assert sanction(cast.boss, cast.mod2, "warn").status_code == 200
    assert code(sanction(cast.mod, cast.ada, "warn", reason="ok")) == "reason_required"
    assert code(sanction(cast.mod, cast.ada, "kick")) == "action_invalid"
    assert code(cast.mod.post("/api/moderation/users/99999/sanction", {"action": "warn", "reason": "Nobody home."})) == "user_not_found"


# --------------------------------------------------------------------------- notices and appeals
def test_the_affected_person_sees_a_notice_and_can_appeal_once(cast, visitor):
    pid = cast.ada.new_post().json()["post"]["id"]
    act(cast.mod, "post", pid, "hide", reason="Contains a personal attack.")
    notice = cast.ada.get("/api/account/notices").json()["items"][0]
    assert notice["action"] == "hide" and notice["reason"] == "Contains a personal attack." and notice["can_appeal"] is True
    assert cast.bob.get("/api/account/notices").json()["items"] == []
    aid = notice["action_id"]
    assert code(cast.bob.post("/api/account/appeals", {"action_id": aid, "message": "This was not about me at all."})) == "not_found"
    assert code(cast.ada.post("/api/account/appeals", {"action_id": aid, "message": "short"})) == "request_invalid"
    assert code(cast.ada.post("/api/account/appeals", {"action_id": 9999, "message": "Please look again at this."})) == "not_found"
    assert cast.ada.post("/api/account/appeals", {"action_id": aid, "message": "I was quoting the person, not agreeing."}).status_code == 201
    assert code(cast.ada.post("/api/account/appeals", {"action_id": aid, "message": "Asking a second time, please."})) == "already_appealed"
    assert cast.ada.get("/api/account/notices").json()["items"][0]["appealed"] is True
    assert cast.mod.get("/api/moderation/queue").json()["open_appeals"] == 1


def test_a_restricted_person_can_still_appeal(cast):
    sanction(cast.boss, cast.ada, "ban", reason="Repeated harassment of other members.")
    aid = cast.ada.get("/api/account/notices").json()["items"][0]["action_id"]
    assert cast.ada.post("/api/account/appeals", {"action_id": aid, "message": "I would like this reviewed, please."}).status_code == 201


def test_appeals_are_decided_by_someone_else_and_overturning_reverses_the_action(cast, visitor):
    pid = cast.ada.new_post().json()["post"]["id"]
    act(cast.mod, "post", pid, "hide", reason="Contains a personal attack.")
    sanction(cast.mod, cast.ada, "suspend", days=5, reason="Personal attacks on other members.")
    notices = cast.ada.get("/api/account/notices").json()["items"]
    hide_id = next(n["action_id"] for n in notices if n["action"] == "hide")
    suspend_id = next(n["action_id"] for n in notices if n["action"] == "suspend")
    cast.ada.post("/api/account/appeals", {"action_id": hide_id, "message": "I was quoting the person, not agreeing."})
    cast.ada.post("/api/account/appeals", {"action_id": suspend_id, "message": "One post should not mean a suspension."})
    listing = cast.mod2.get("/api/moderation/appeals").json()["items"]
    assert {a["action"]["action"] for a in listing} == {"hide", "suspend"} and all(a["user"]["display_name"] == "Ada Reader" for a in listing)
    # The page uses this to tell a moderator that someone else must decide an appeal against their own decision.
    assert [a["decided_by_you"] for a in listing] == [False, False]
    assert [a["decided_by_you"] for a in cast.mod.get("/api/moderation/appeals").json()["items"]] == [True, True]
    assert "moderator_id" not in str(listing)
    first, second = sorted(listing, key=lambda a: a["appeal_id"])
    assert code(cast.mod.post(f"/api/moderation/appeals/{first['appeal_id']}/decide", {"decision": "overturned", "note": "Fine by me."})) == "forbidden"
    assert code(cast.mod2.post(f"/api/moderation/appeals/{first['appeal_id']}/decide", {"decision": "perhaps", "note": "Fine by me."})) == "action_invalid"
    assert code(cast.mod2.post(f"/api/moderation/appeals/{first['appeal_id']}/decide", {"decision": "overturned", "note": "x"})) == "reason_required"
    assert cast.mod2.post(f"/api/moderation/appeals/{first['appeal_id']}/decide", {"decision": "overturned", "note": "Context shows it was a quote."}).status_code == 200
    assert visitor.get(f"/api/community/posts/{pid}").status_code == 200           # the post is back
    assert code(cast.mod2.post(f"/api/moderation/appeals/{first['appeal_id']}/decide", {"decision": "upheld", "note": "Changed my mind."})) == "already_decided"
    assert cast.boss.post(f"/api/moderation/appeals/{second['appeal_id']}/decide", {"decision": "upheld", "note": "The suspension stands."}).status_code == 200
    assert cast.ada.get("/api/auth/me").json()["user"]["status"] == "suspended"    # an upheld decision changes nothing
    assert cast.mod2.get("/api/moderation/appeals").json()["items"] == []
    assert len(cast.mod2.get("/api/moderation/appeals?status=overturned").json()["items"]) == 1
    trail = [t["action"] for t in cast.mod.get("/api/moderation/actions").json()["items"]]
    assert trail.count("restore") == 1 and trail[0] == "restore"                    # the reversal is recorded, not erased


def test_overturning_a_suspension_lifts_it(cast):
    sanction(cast.mod, cast.ada, "suspend", days=5, reason="Personal attacks on other members.")
    aid = cast.ada.get("/api/account/notices").json()["items"][0]["action_id"]
    cast.ada.post("/api/account/appeals", {"action_id": aid, "message": "I was provoked and have calmed down."})
    appeal = cast.mod2.get("/api/moderation/appeals").json()["items"][0]["appeal_id"]
    cast.mod2.post(f"/api/moderation/appeals/{appeal}/decide", {"decision": "overturned", "note": "First offence; lifting it."})
    assert cast.ada.get("/api/auth/me").json()["user"]["status"] == "active" and cast.ada.new_post().status_code == 201


def test_warnings_without_content_can_be_appealed_but_approvals_cannot(cast):
    pid = cast.ada.new_post(title="Reach me please", content="Email jane@example.org to learn more about this.").json()["post"]["id"]
    act(cast.mod, "post", pid, "approve", reason="No address, after all; fine.")
    approved = cast.ada.get("/api/account/notices").json()["items"][0]
    assert approved["action"] == "approve" and approved["can_appeal"] is False
    assert code(cast.ada.post("/api/account/appeals", {"action_id": approved["action_id"], "message": "Appealing a good result."})) == "appeal_not_allowed"


# --------------------------------------------------------------------------------------- roles
def test_only_administrators_change_roles_and_the_last_admin_stays(cast, engine):
    path = lambda u: f"/api/admin/users/{u.user_id}/role"
    assert cast.mod.post(path(cast.bob), {"role": "moderator", "reason": "Trusted helper."}).status_code == 403
    assert cast.bob.post(path(cast.bob), {"role": "admin", "reason": "Let me in please."}).status_code == 403
    assert cast.boss.post(path(cast.bob), {"role": "moderator", "reason": "Trusted helper."}).status_code == 200
    assert cast.bob.get("/api/moderation/queue").status_code == 200
    assert code(cast.boss.post(path(cast.bob), {"role": "moderator", "reason": "Trusted helper."})) == "no_change"
    assert code(cast.boss.post(path(cast.boss), {"role": "user", "reason": "Stepping down now."})) == "cannot_act_on_self"
    assert code(cast.boss.post(path(cast.ada), {"role": "superuser", "reason": "Not a real role."})) == "action_invalid"
    assert code(cast.boss.post("/api/admin/users/9999/role", {"role": "user", "reason": "Not a real person."})) == "user_not_found"
    assert cast.boss.post(path(cast.mod), {"role": "admin", "reason": "A second administrator."}).status_code == 200
    assert cast.boss.post(path(cast.mod), {"role": "user", "reason": "Back to being a reader."}).status_code == 200
    with Session(engine) as s:
        entry = s.query(models.AuditLog).filter_by(action="user.role").first()
        assert entry.actor == f"user:{cast.boss.user_id}" and "->" in entry.detail
        assert s.query(models.ModerationAction).filter_by(action_type="role_change").count() == 3


def test_the_last_administrator_guard_in_the_service(cast, engine):
    """Not reachable through the API (an admin cannot demote themselves), so checked directly: it is a safety net."""
    from app import moderation
    from app.errors import ApiError
    with Session(engine) as s:
        actor, target = s.get(models.User, cast.boss.user_id), s.get(models.User, cast.mod.user_id)
        target.role = "admin"
        s.commit()
        with pytest.raises(ApiError) as caught:
            moderation.set_role(s, actor, target.user_id, "user", "Stepping down for a while.", lambda db: 1)
        assert caught.value.detail["code"] == "last_admin"
        moderation.set_role(s, actor, target.user_id, "user", "Stepping down for a while.", lambda db: 2)
        assert s.get(models.User, cast.mod.user_id).role == "user"


def test_longest_allowed_reasons_still_fit_in_the_trail(cast, visitor):
    """A 500-character note plus the words added around it must not overflow the column (MariaDB would refuse it)."""
    long_note = "n" * 500
    pid = cast.ada.new_post().json()["post"]["id"]
    act(cast.mod, "post", pid, "hide", reason=long_note)
    aid = cast.ada.get("/api/account/notices").json()["items"][0]["action_id"]
    cast.ada.post("/api/account/appeals", {"action_id": aid, "message": "m" * 1000})
    appeal = cast.mod2.get("/api/moderation/appeals").json()["items"][0]["appeal_id"]
    assert cast.mod2.post(f"/api/moderation/appeals/{appeal}/decide", {"decision": "overturned", "note": long_note}).status_code == 200
    assert cast.boss.post(f"/api/admin/users/{cast.bob.user_id}/role", {"role": "moderator", "reason": long_note}).status_code == 200
    assert code(act(cast.mod, "post", pid, "hide", reason="n" * 501)) == "reason_required"
