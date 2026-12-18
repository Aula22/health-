"""Accounts: sign-up, sign-in, sessions, CSRF, lockout, changes, deletion and export (manual Part IX)."""
import datetime as dt

import pytest
from sqlalchemy.orm import Session

from app import clock, models
from app.main import create_app
from tests.conftest import PASSWORD, Person, make_settings


def code(response):
    return response.json()["detail"]["code"]


# ------------------------------------------------------------------------------------------- sign-up
def test_signed_out_visitor_is_simply_null(visitor):
    body = visitor.get("/api/auth/me").json()
    assert body["user"] is None and body["csrf_token"] is None and body["email_enabled"] is False


def test_register_signs_in_and_stores_no_plaintext(app, engine):
    ada = Person(app, "Ada Reader")
    r = ada.register()
    body = r.json()
    assert body["user"]["display_name"] == "Ada Reader" and body["user"]["email"] == "ada.reader@example.org"
    assert body["csrf_token"] and "password" not in r.text and "hash" not in r.text
    cookie = r.headers["set-cookie"].lower()
    assert "ga_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    assert ada.get("/api/auth/me").json()["user"]["display_name"] == "Ada Reader"
    with Session(engine) as s:
        user = s.query(models.User).one()
        assert user.password_hash.startswith("$argon2id$") and PASSWORD not in user.password_hash
        raw = ada.client.cookies.get("ga_session")
        session = s.query(models.UserSession).one()
        assert raw and raw != session.token_hash and len(session.token_hash) == 64  # only a hash is stored


@pytest.mark.parametrize("change,expected", [
    ({"accept_terms": False}, "terms_not_accepted"),
    ({"email": "not-an-email"}, "email_invalid"),
    ({"email": "a..b@example.org"}, "email_invalid"),
    ({"display_name": "ab"}, "display_name_invalid"),
    ({"display_name": "Visit http://spam.example"}, "display_name_invalid"),
    ({"display_name": "Bad<script>"}, "display_name_invalid"),
    ({"display_name": "Administrator"}, "display_name_reserved"),
    ({"display_name": "Mod erator"}, "display_name_reserved"),
    ({"display_name": "Admin Sarah"}, "display_name_reserved"),
    ({"display_name": "the.moderator_jo"}, "display_name_reserved"),
    ({"display_name": "GlobalAwareness Team"}, "display_name_reserved"),
    ({"display_name": "Support2"}, "display_name_reserved"),
    ({"password": "Short1!"}, "password_too_short"),
    ({"password": "passwordpassword"}, "password_common"),
    ({"password": "aaaaaaaaaaaa"}, "password_common"),
    ({"password": "1234567890123"}, "password_common"),
    ({"password": "x" * 129}, "password_too_long"),
])
def test_register_rejects_bad_input(visitor, change, expected):
    body = {"email": "new.person@example.org", "password": PASSWORD, "display_name": "New Person", "accept_terms": True, **change}
    r = visitor.client.post("/api/auth/register", json=body)
    assert r.status_code in (409, 422) and code(r) == expected


def test_password_may_not_contain_email_or_name(visitor):
    for password in ("zebra-newperson-zebra", "NEW.PERSON-1234567"):
        r = visitor.client.post("/api/auth/register", json={"email": "new.person@example.org", "password": password,
                                                            "display_name": "Quiet Owl", "accept_terms": True})
        assert code(r) == "password_personal"
    r = visitor.client.post("/api/auth/register", json={"email": "someone@example.org", "password": "xxQuiet Owlxx99",
                                                        "display_name": "Quiet Owl", "accept_terms": True})
    assert code(r) == "password_personal"


def test_duplicate_email_and_name_are_refused_case_and_space_insensitively(app):
    Person(app, "Ada Reader").register()
    again = Person(app, "Someone Else", email="ADA.READER@example.org")
    assert code(again.client.post("/api/auth/register", json={"email": again.email, "password": PASSWORD, "display_name": "Someone Else", "accept_terms": True})) == "email_taken"
    clash = Person(app, "a d a.Reader", email="other@example.org")
    r = clash.client.post("/api/auth/register", json={"email": clash.email, "password": PASSWORD, "display_name": "a d a.Reader", "accept_terms": True})
    assert code(r) == "display_name_taken"


def test_validation_errors_never_echo_the_password(visitor):
    secret = "Tr0ub4dor&3-never-echo-me"
    r = visitor.client.post("/api/auth/register", json={"email": "a@example.org", "password": secret, "display_name": "Quiet Owl", "accept_terms": True, "surprise": 1})
    assert r.status_code == 422 and code(r) == "request_invalid"
    assert secret not in r.text and "surprise" in r.json()["detail"]["fields"]
    r = visitor.client.post("/api/auth/login", json={"email": "a@example.org", "password": secret, "extra": "x"})
    assert r.status_code == 422 and secret not in r.text
    r = visitor.client.post("/api/auth/login", content=secret, headers={"content-type": "application/json"})
    assert r.status_code == 422 and secret not in r.text


def test_other_endpoints_keep_the_standard_validation_shape(client):
    r = client.get("/api/organizations?limit=0")
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)


# ------------------------------------------------------------------------------------------- sign-in
def test_login_logout_and_cookie_rotation(app):
    ada = Person(app, "Ada Reader")
    ada.register()
    first = ada.client.cookies.get("ga_session")
    ada.post("/api/auth/logout")
    assert ada.get("/api/auth/me").json()["user"] is None
    assert ada.login().status_code == 200
    second = ada.client.cookies.get("ga_session")
    assert second and second != first
    # the old cookie is dead even if someone kept a copy
    stranger = Person(app, "Nobody")
    stranger.client.cookies.set("ga_session", first)
    assert stranger.get("/api/auth/me").json()["user"] is None


def test_wrong_password_and_unknown_email_look_identical(app):
    Person(app, "Ada Reader").register()
    stranger = Person(app, "Nobody")
    wrong = stranger.client.post("/api/auth/login", json={"email": "ada.reader@example.org", "password": "Wrong-Password-99"})
    unknown = stranger.client.post("/api/auth/login", json={"email": "ghost@example.org", "password": "Wrong-Password-99"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() and code(wrong) == "bad_credentials"
    assert "ga_session" not in wrong.headers.get("set-cookie", "")


def test_lockout_after_five_wrong_passwords_then_recovers(app, monkeypatch):
    ada = Person(app, "Ada Reader")
    ada.register()
    ada.post("/api/auth/logout")
    for _ in range(5):
        assert code(ada.client.post("/api/auth/login", json={"email": ada.email, "password": "Wrong-Password-99"})) == "bad_credentials"
    locked = ada.client.post("/api/auth/login", json={"email": ada.email, "password": PASSWORD})
    assert locked.status_code == 429 and code(locked) == "account_locked"  # even the right password waits
    later = clock.utcnow() + dt.timedelta(minutes=16)
    monkeypatch.setattr(clock, "utcnow", lambda: later)
    assert ada.login().status_code == 200


def test_successful_login_resets_the_failure_counter(app, engine):
    ada = Person(app, "Ada Reader")
    ada.register()
    for _ in range(4):
        ada.client.post("/api/auth/login", json={"email": ada.email, "password": "Wrong-Password-99"})
    assert ada.login().status_code == 200
    for _ in range(4):
        ada.client.post("/api/auth/login", json={"email": ada.email, "password": "Wrong-Password-99"})
    assert ada.login().status_code == 200  # 4 + 4 failures never reach 5 in a row


def test_login_is_rate_limited_per_client(engine, seeded):
    app = create_app(make_settings(logins_per_10min_per_client=3), engine=engine)
    visitor = Person(app, "Nobody")
    for _ in range(3):
        assert visitor.client.post("/api/auth/login", json={"email": "x@example.org", "password": "Wrong-Password-99"}).status_code == 401
    r = visitor.client.post("/api/auth/login", json={"email": "x@example.org", "password": "Wrong-Password-99"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_registration_is_rate_limited_per_client(engine, seeded):
    app = create_app(make_settings(registrations_per_hour_per_client=2), engine=engine)
    for n in range(2):
        Person(app, f"Reader Number{n}").register()
    r = Person(app, "Reader Three").client.post("/api/auth/register", json={"email": "three@example.org", "password": PASSWORD, "display_name": "Reader Three", "accept_terms": True})
    assert r.status_code == 429


# ---------------------------------------------------------------------------- sessions, CSRF, origin
def test_changes_need_the_csrf_token(app):
    ada = Person(app, "Ada Reader")
    ada.register()
    good = ada.csrf
    ada.csrf = None
    r = ada.post("/api/account/display-name", {"display_name": "Ada Two"})
    assert r.status_code == 403 and code(r) == "csrf_failed"
    ada.csrf = "x" * 43
    assert code(ada.post("/api/account/display-name", {"display_name": "Ada Two"})) == "csrf_failed"
    ada.csrf = good
    assert ada.post("/api/account/display-name", {"display_name": "Ada Two"}).status_code == 200


def test_a_csrf_token_from_another_session_does_not_work(app):
    ada, bob = Person(app, "Ada Reader"), Person(app, "Bob Reader")
    ada.register()
    bob.register()
    ada.csrf = bob.csrf
    assert code(ada.post("/api/account/display-name", {"display_name": "Ada Two"})) == "csrf_failed"


def test_cross_site_origin_is_refused_everywhere_for_changes(app):
    ada = Person(app, "Ada Reader")
    ada.register()
    evil = {"Origin": "https://evil.example.net"}
    for method, path, body in [("POST", "/api/account/display-name", {"display_name": "Ada Two"}),
                               ("POST", "/api/community/posts", {"title": "Hello there", "content": "A long enough post.", "category": "global_healthcare"}),
                               ("POST", "/api/auth/login", {"email": ada.email, "password": PASSWORD}),
                               ("POST", "/api/auth/register", {}), ("POST", "/api/privacy-requests", {}),
                               ("DELETE", "/api/community/posts/1", None)]:
        r = ada.call(method, path, body, headers=evil)
        assert r.status_code == 403 and code(r) == "origin_not_allowed", path
    ok = ada.post("/api/account/display-name", {"display_name": "Ada Two"}, headers={"Origin": "http://testserver"})
    assert ok.status_code == 200
    assert ada.get("/api/auth/me", headers=evil).status_code == 200  # reading is not a change


def test_configured_origin_is_allowed(engine, seeded):
    app = create_app(make_settings(cors_origins=["https://site.example.org"]), engine=engine)
    ada = Person(app, "Ada Reader")
    ada.register()
    assert ada.post("/api/account/display-name", {"display_name": "Ada Two"}, headers={"Origin": "https://site.example.org"}).status_code == 200


def test_sessions_expire_absolutely_and_when_idle(app, monkeypatch):
    ada = Person(app, "Ada Reader")
    ada.register()
    now = clock.utcnow()
    monkeypatch.setattr(clock, "utcnow", lambda: now + dt.timedelta(days=6))
    assert ada.get("/api/auth/me").json()["user"] is not None          # used within 7 days: still fine
    # Unused for 7 days and an hour. This is still inside the 14-day absolute limit, so only the idle limit can end it.
    monkeypatch.setattr(clock, "utcnow", lambda: now + dt.timedelta(days=6) + dt.timedelta(days=7, hours=1))
    assert ada.get("/api/auth/me").json()["user"] is None
    ada.login()
    start = clock.utcnow()
    for day in range(1, 14):                                            # a daily visitor stays signed in...
        monkeypatch.setattr(clock, "utcnow", lambda day=day: start + dt.timedelta(days=day))
        assert ada.get("/api/auth/me").json()["user"] is not None
    monkeypatch.setattr(clock, "utcnow", lambda: start + dt.timedelta(days=14, minutes=1))
    assert ada.get("/api/auth/me").json()["user"] is None              # ...until the 14-day limit


def test_private_responses_are_not_cacheable(app):
    ada = Person(app, "Ada Reader")
    ada.register()
    for path in ("/api/auth/me", "/api/community/posts", "/api/community/categories", "/api/account/notices"):
        r = ada.get(path)
        assert r.headers["cache-control"] == "no-store" and "cookie" in r.headers["vary"].lower(), path
    assert "no-store" not in ada.get("/api/health").headers.get("cache-control", "")


def test_at_most_ten_sessions_per_account(app, engine):
    ada = Person(app, "Ada Reader")
    ada.register()
    for _ in range(14):
        ada.login()
    with Session(engine) as s:
        assert s.query(models.UserSession).count() == 10


# ------------------------------------------------------------------------------------- account changes
def test_change_password_revokes_other_sessions_only(app):
    laptop, phone = Person(app, "Ada Reader"), Person(app, "Ada Reader")
    laptop.register()
    phone.email = laptop.email
    phone.login()
    wrong = laptop.post("/api/account/password", {"current_password": "Wrong-Password-99", "new_password": "Another-Green-Kettle-77"})
    assert code(wrong) == "wrong_password"
    weak = laptop.post("/api/account/password", {"current_password": PASSWORD, "new_password": "short"})
    assert code(weak) == "password_too_short"
    assert laptop.post("/api/account/password", {"current_password": PASSWORD, "new_password": "Another-Green-Kettle-77"}).status_code == 200
    assert laptop.get("/api/auth/me").json()["user"] is not None
    assert phone.get("/api/auth/me").json()["user"] is None
    laptop.post("/api/auth/logout")
    assert laptop.login().status_code == 401
    laptop.password = "Another-Green-Kettle-77"
    assert laptop.login().status_code == 200


def test_sign_out_everywhere(app):
    laptop, phone = Person(app, "Ada Reader"), Person(app, "Ada Reader")
    laptop.register()
    phone.email = laptop.email
    phone.login()
    assert laptop.post("/api/account/sign-out-everywhere").status_code == 200
    assert laptop.get("/api/auth/me").json()["user"] is None and phone.get("/api/auth/me").json()["user"] is None


def test_change_display_name_rules(app):
    ada, bob = Person(app, "Ada Reader"), Person(app, "Bob Reader")
    ada.register()
    bob.register()
    assert code(ada.post("/api/account/display-name", {"display_name": "Ada Reader"})) == "no_change"
    assert code(ada.post("/api/account/display-name", {"display_name": "bob_reader"})) == "display_name_taken"
    assert code(ada.post("/api/account/display-name", {"display_name": "Support"})) == "display_name_reserved"
    assert ada.post("/api/account/display-name", {"display_name": "Ada R. Two"}).json()["user"]["display_name"] == "Ada R. Two"


def test_change_email_needs_the_password(app):
    ada = Person(app, "Ada Reader")
    ada.register()
    assert code(ada.post("/api/account/email", {"password": "Wrong-Password-99", "new_email": "new@example.org"})) == "wrong_password"
    assert code(ada.post("/api/account/email", {"password": PASSWORD, "new_email": "nonsense"})) == "email_invalid"
    assert code(ada.post("/api/account/email", {"password": PASSWORD, "new_email": ada.email})) == "no_change"
    assert ada.post("/api/account/email", {"password": PASSWORD, "new_email": "NEW@example.org"}).json()["user"]["email"] == "new@example.org"


def test_email_features_are_unavailable_without_a_mail_server(app):
    ada = Person(app, "Ada Reader")
    ada.register()
    assert ada.get("/api/auth/me").json()["user"]["can_write"] is True  # nothing to verify when no mail can be sent
    assert ada.post("/api/auth/forgot-password", {"email": ada.email}).status_code == 503
    assert ada.post("/api/auth/resend-verification").status_code == 503


# ---------------------------------------------------------------------------------- delete and export
def test_delete_account_erases_personal_data_and_keeps_posts_anonymous(app, engine):
    ada = Person(app, "Ada Reader")
    ada.register()
    post_id = ada.new_post().json()["post"]["id"]
    assert code(ada.post("/api/account/delete", {"password": "Wrong-Password-99"})) == "wrong_password"
    assert ada.post("/api/account/delete", {"password": PASSWORD}).status_code == 200
    assert ada.get("/api/auth/me").json()["user"] is None
    assert ada.login().status_code == 401
    shown = Person(app, "Nobody").get(f"/api/community/posts/{post_id}").json()["post"]
    assert shown["author"]["name"] is None and shown["content"].startswith("How do rural clinics")
    with Session(engine) as s:
        user = s.query(models.User).one()
        assert (user.email, user.password_hash, user.status) == (None, None, "deleted") and user.display_name == f"deleted-{user.user_id}"
        assert s.query(models.UserSession).count() == 0
        entry = s.query(models.AuditLog).filter_by(action="account.delete").one()
        assert "ada" not in (entry.detail or "").lower() and "ada" not in entry.actor.lower()
    # the e-mail address and display name are free to use again
    again = Person(app, "Ada Reader")
    assert again.register().status_code == 201


def test_delete_account_can_also_remove_content(app, engine):
    ada = Person(app, "Ada Reader")
    ada.register()
    post_id = ada.new_post().json()["post"]["id"]
    ada.post(f"/api/community/posts/{post_id}/comments", {"content": "A follow-up thought."})
    assert ada.post("/api/account/delete", {"password": PASSWORD, "delete_content": True}).status_code == 200
    with Session(engine) as s:
        post = s.query(models.Post).one()
        assert post.content == "[deleted by its author]" and post.title == "[deleted]" and post.moderation_status == "deleted_by_author"
        assert s.query(models.Comment).one().content == "[deleted by its author]"


def test_the_last_administrator_cannot_delete_their_account(app, people):
    boss = people("Boss Owner", role="admin")
    r = boss.post("/api/account/delete", {"password": PASSWORD})
    assert r.status_code == 409 and code(r) == "last_admin"
    other = people("Second Owner", role="admin")
    assert boss.post("/api/account/delete", {"password": PASSWORD}).status_code == 200
    assert code(other.post("/api/account/delete", {"password": PASSWORD})) == "last_admin"


def test_export_holds_the_appeals_and_reports_the_person_made_but_never_who_reported_them(app, people):
    ada, bob, mod, boss = people("Ada Reader"), people("Bob Reader"), people("Kind Reviewer", role="moderator"), people("Site Owner", role="admin")
    pid = ada.new_post(title="A question for everyone").json()["post"]["id"]
    other = bob.new_post(title="Bob asks about clinics").json()["post"]["id"]
    assert ada.post(f"/api/community/posts/{other}/reports", {"reason": "misinformation", "details": "No source is given."}).status_code == 201
    assert mod.post(f"/api/moderation/content/post/{pid}/action", {"action": "hide", "reason": "Contains a personal attack."}).status_code == 200
    action_id = ada.get("/api/account/notices").json()["items"][0]["action_id"]
    assert ada.post("/api/account/appeals", {"action_id": action_id, "message": "I was quoting the person, not agreeing."}).status_code == 201

    mine = ada.get("/api/account/export").json()
    assert [a["message"] for a in mine["appeals_you_made"]] == ["I was quoting the person, not agreeing."]
    assert [(r["about"], r["item_id"], r["reason"], r["details"]) for r in mine["reports_you_made"]] == [("post", other, "misinformation", "No source is given.")]
    theirs = bob.get("/api/account/export").json()          # Bob was reported, and must not learn by whom
    assert theirs["reports_you_made"] == [] and theirs["appeals_you_made"] == [] and "Ada" not in str(theirs)


def test_export_contains_own_data_and_no_hash(app):
    ada = Person(app, "Ada Reader")
    ada.register()
    ada.new_post(title="My first post here")
    r = ada.get("/api/account/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["account"]["email"] == ada.email and [p["title"] for p in data["posts"]] == ["My first post here"]
    assert "argon2" not in r.text and PASSWORD not in r.text and "password_hash" not in r.text
    assert Person(app, "Nobody").get("/api/account/export").status_code == 401


def test_signed_out_visitors_cannot_use_account_routes(visitor):
    for method, path in [("GET", "/api/account/export"), ("GET", "/api/account/notices"), ("POST", "/api/account/delete"),
                         ("POST", "/api/account/password"), ("POST", "/api/auth/logout"), ("POST", "/api/community/posts")]:
        assert visitor.call(method, path, {} if method == "POST" else None).status_code == 401, path


# -------------------------------------------------------------------------------------- production
def test_production_cookie_is_host_only_and_secure(engine, seeded):
    app = create_app(make_settings(environment="production", insecure_fast_password_hash=False), engine=engine)
    from fastapi.testclient import TestClient
    client = TestClient(app, base_url="https://testserver")
    r = client.post("/api/auth/register", json={"email": "ada@example.org", "password": PASSWORD, "display_name": "Ada Reader", "accept_terms": True})
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("__Host-ga_session=") and "Secure" in cookie and "HttpOnly" in cookie and "Path=/" in cookie and "Domain" not in cookie
    assert "max-age=31536000" in r.headers["strict-transport-security"]


def test_production_refuses_the_test_only_fast_hash(engine, seeded):
    with pytest.raises(RuntimeError, match="insecure_fast_password_hash"):
        create_app(make_settings(environment="production", insecure_fast_password_hash=True), engine=engine)
