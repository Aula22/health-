"""The administrator dashboard API and privacy requests (manual Parts IX and XIII)."""
import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app import clock, models
from app.main import create_app
from tests import charity_fixtures as fx
from tests.conftest import Person, make_settings


def code(response):
    return response.json()["detail"]["code"]


@pytest.fixture()
def staff(people, monkeypatch):
    monkeypatch.setattr(clock, "utcnow", lambda: dt.datetime.combine(fx.TODAY, dt.time(12, 0)))
    class Cast: pass
    c = Cast()
    c.boss, c.mod, c.ada = people("Site Owner", role="admin"), people("Kind Reviewer", role="moderator"), people("Ada Reader")
    return c


GET_ROUTES = ["/api/admin/overview", "/api/admin/health", "/api/admin/users", "/api/admin/users/1", "/api/admin/organizations",
              "/api/admin/listing-reports", "/api/admin/privacy-requests", "/api/admin/audit", "/api/admin/data-review"]
POST_ROUTES = ["/api/admin/users/1/role", "/api/admin/organizations/x/status", "/api/admin/organizations/x/checks",
               "/api/admin/listing-reports/1", "/api/admin/privacy-requests/1"]


def test_only_administrators_reach_the_dashboard(staff, visitor):
    for path in GET_ROUTES:
        assert visitor.get(path).status_code == 401, path
        assert staff.ada.get(path).status_code == 403, path
        assert staff.mod.get(path).status_code == 403, path        # moderators moderate; they do not administer
        assert staff.boss.get(path).status_code in (200, 404), path
    for path in POST_ROUTES:
        assert visitor.post(path, {}).status_code == 401, path
        assert staff.mod.post(path, {}).status_code == 403, path
    assert staff.boss.get("/api/admin/health").status_code == 200


def test_staff_who_are_suspended_or_banned_lose_access_until_it_ends(staff, engine):
    """The role stays on the account, but a suspended or banned administrator or moderator can do nothing with it."""
    for status in ("suspended", "banned"):
        with Session(engine) as s:
            for user in s.query(models.User).filter(models.User.role.in_(("admin", "moderator"))):
                user.status = status
                user.restricted_until = clock.utcnow() + dt.timedelta(days=10) if status == "suspended" else None
            s.commit()
        assert staff.boss.get("/api/admin/health").status_code == 403, status
        assert staff.mod.get("/api/moderation/queue").status_code == 403, status
        assert staff.boss.get("/api/moderation/queue").status_code == 403, status
    with Session(engine) as s:   # a suspension that has run out gives the access back
        for user in s.query(models.User).filter(models.User.role.in_(("admin", "moderator"))):
            user.status, user.restricted_until = "suspended", clock.utcnow() - dt.timedelta(minutes=1)
        s.commit()
    assert staff.boss.get("/api/admin/health").status_code == 200
    assert staff.mod.get("/api/moderation/queue").status_code == 200


def test_admin_changes_need_csrf_and_a_same_site_origin(staff):
    saved, staff.boss.csrf = staff.boss.csrf, None
    assert code(staff.boss.post("/api/admin/users/1/role", {"role": "user", "reason": "Because."})) == "csrf_failed"
    staff.boss.csrf = saved
    assert code(staff.boss.post("/api/admin/users/1/role", {"role": "user", "reason": "Because."}, headers={"Origin": "https://evil.example.net"})) == "origin_not_allowed"


def test_overview_counts_real_rows_and_health_is_honest(staff, engine):
    pid = staff.ada.new_post(title="Contact me", content="Email jane@example.org about it.").json()["post"]["id"]
    overview = staff.boss.get("/api/admin/overview").json()
    assert overview["users"] == {"total": 3, "moderators": 1, "admins": 1, "suspended_or_banned": 0}
    assert overview["community"]["held_for_review"] == 1 and overview["community"]["posts_published"] == 0
    assert overview["statistics_loaded"] == 0 and overview["directory"]["organizations"] == 0
    health = staff.boss.get("/api/admin/health").json()
    assert health["database"] == "ok" and health["email_sending_configured"] is False and health["dialect"] in ("sqlite", "mysql")
    assert health["environment"] == "development" and health["server_time_utc"].startswith("2026-12-18")


def test_user_list_masks_emails_and_detail_logs_the_view(staff, engine):
    listing = staff.boss.get("/api/admin/users").json()
    assert listing["total"] == 3
    assert all("@example.org" in u["email"] and u["email"].count("*") >= 2 for u in listing["items"])
    assert "ada.reader" not in str(listing)
    assert [u["display_name"] for u in staff.boss.get("/api/admin/users?q=ada").json()["items"]] == ["Ada Reader"]
    # Names are matched without case, spaces or separators, so the full name as typed finds the person too.
    for typed in ("Ada Reader", "ada-reader", "ADA_READER", "a r"):
        assert [u["display_name"] for u in staff.boss.get("/api/admin/users", params={"q": typed}).json()["items"]] == ["Ada Reader"], typed
    assert [u["role"] for u in staff.boss.get("/api/admin/users?role=moderator").json()["items"]] == ["moderator"]
    assert staff.boss.get("/api/admin/users?status=banned").json()["total"] == 0
    assert len(staff.boss.get("/api/admin/users?limit=2").json()["items"]) == 2
    for bad in ("role=king", "status=gone", "limit=0", "limit=101", "offset=-1"):
        assert staff.boss.get(f"/api/admin/users?{bad}").status_code in (422,), bad
    detail = staff.boss.get(f"/api/admin/users/{staff.ada.user_id}").json()
    assert detail["email"] == "ada.reader@example.org" and detail["posts"] == 0 and "password" not in str(detail)
    assert staff.boss.get("/api/admin/users/9999").status_code == 404
    with Session(engine) as s:
        entry = s.query(models.AuditLog).filter_by(action="user.view").one()
        assert entry.target_id == staff.ada.user_id and entry.actor == f"user:{staff.boss.user_id}"
        assert "ada" not in (entry.detail or "").lower()   # the log says that someone looked, not what they saw


# ----------------------------------------------------------------------------------- organizations
def test_organization_verification_follows_the_same_rules_as_the_command_line(staff, engine):
    with Session(engine) as s:
        fx.add(s)
    boss = staff.boss
    listing = boss.get("/api/admin/organizations").json()["items"]
    assert listing[0]["slug"] == "fixture-aid-one" and listing[0]["status"] == "website_identified"
    assert len(listing[0]["missing_for_verification"]) >= 7
    r = boss.post("/api/admin/organizations/fixture-aid-one/status", {"status": "verified"})
    assert r.status_code == 422 and "Not verified" in r.json()["detail"]["detail_text"]
    assert boss.post("/api/admin/organizations/nope/status", {"status": "under_review"}).status_code == 422
    assert boss.post("/api/admin/organizations/fixture-aid-one/status", {"status": "suspended"}).status_code == 422   # needs a reason
    # a passed check needs evidence
    bad = boss.post("/api/admin/organizations/fixture-aid-one/checks", {"check_type": "legal_identity", "outcome": "passed"})
    assert bad.status_code == 422 and "evidence" in bad.json()["detail"]["detail_text"]
    assert boss.post("/api/admin/organizations/fixture-aid-one/checks", {"check_type": "telepathy", "outcome": "passed"}).status_code == 422
    for name in models.REQUIRED_CHECKS:
        r = boss.post("/api/admin/organizations/fixture-aid-one/checks",
                      {"check_type": name, "outcome": "passed", "evidence_url": f"https://evidence.example.org/{name}"})
        assert r.status_code == 201, r.text
    assert boss.post("/api/admin/organizations/fixture-aid-one/status", {"status": "verified"}).json() == {"status": "verified"}
    assert boss.post("/api/admin/organizations/fixture-aid-one/status", {"status": "suspended", "note": "Reports of misuse."}).json() == {"status": "suspended"}
    with Session(engine) as s:
        org = s.query(models.Organization).one()
        assert org.status_note == "Reports of misuse."
        actors = {a.actor for a in s.query(models.AuditLog).filter(models.AuditLog.action.in_(("check.record", "organization.status")))}
        assert actors == {f"user:{boss.user_id}"}
    assert boss.get("/api/admin/organizations").json()["items"][0]["status"] == "suspended"


def test_listing_reports_can_be_reviewed_and_closed(staff, engine, client):
    with Session(engine) as s:
        fx.add(s)
    public = Person(client.app, "Passing Visitor")
    assert public.client.post("/api/organizations/fixture-aid-one/reports", json={"report_type": "broken_link", "message": "The donate link gives an error."}).status_code == 201
    items = staff.boss.get("/api/admin/listing-reports").json()["items"]
    assert len(items) == 1 and items[0]["type"] == "broken_link" and items[0]["status"] == "new"
    rid = items[0]["report_id"]
    assert staff.boss.post(f"/api/admin/listing-reports/{rid}", {"status": "resolved"}).status_code == 422       # a closing note is required
    assert staff.boss.post(f"/api/admin/listing-reports/{rid}", {"status": "pending"}).status_code == 422
    assert staff.boss.post(f"/api/admin/listing-reports/{rid}", {"status": "resolved", "note": "Link fixed on the site."}).status_code == 200
    assert staff.boss.get("/api/admin/listing-reports?status=new").json()["items"] == []
    assert staff.boss.get("/api/admin/listing-reports?status=bogus").status_code == 422
    assert staff.boss.post("/api/admin/listing-reports/999", {"status": "dismissed", "note": "No such report."}).status_code == 422


# ----------------------------------------------------------------------------------- privacy requests
def privacy(person, **change):
    body = {"kind": "delete_data", "contact": "someone@example.org", "details": "Please delete the account I made last week."}
    body.update(change)
    return person.client.post("/api/privacy-requests", json=body)


def test_anyone_can_file_a_privacy_request_and_only_admins_see_it(staff, visitor, engine):
    assert privacy(visitor).status_code == 202
    for bad in ({"kind": "gossip"}, {"contact": "not an address"}, {"details": "short"}, {"details": "x" * 2001}, {"extra": 1}):
        assert privacy(visitor, **bad).status_code == 422, bad
    assert privacy(visitor, website="http://bot.example").status_code == 202       # the hidden field: looks successful...
    items = staff.boss.get("/api/admin/privacy-requests").json()["items"]
    assert len(items) == 1 and items[0]["contact"] == "someone@example.org" and items[0]["status"] == "new"   # ...but stores nothing
    assert staff.mod.get("/api/admin/privacy-requests").status_code == 403
    rid = items[0]["request_id"]
    assert staff.boss.post(f"/api/admin/privacy-requests/{rid}", {"status": "in_progress"}).status_code == 200
    assert staff.boss.get("/api/admin/privacy-requests?status=in_progress").json()["items"][0]["contact"] == "someone@example.org"
    assert staff.boss.post(f"/api/admin/privacy-requests/{rid}", {"status": "done"}).status_code == 200
    closed = staff.boss.get("/api/admin/privacy-requests").json()["items"][0]
    assert closed["contact"] == "[erased]" and closed["details"].startswith("[erased") and closed["status"] == "done"
    assert code(staff.boss.post(f"/api/admin/privacy-requests/{rid}", {"status": "declined"})) == "already_decided"
    assert staff.boss.post(f"/api/admin/privacy-requests/{rid}", {"status": "new"}).status_code == 422
    assert staff.boss.post("/api/admin/privacy-requests/999", {"status": "done"}).status_code == 404
    assert staff.boss.get("/api/admin/overview").json()["privacy_requests_open"] == 0


def test_privacy_requests_are_limited_and_refuse_other_sites(engine, seeded):
    app = create_app(make_settings(privacy_requests_per_day_per_client=2), engine=engine)
    visitor = Person(app, "Passing Visitor")
    assert privacy(visitor).status_code == 202 and privacy(visitor).status_code == 202
    r = privacy(visitor)
    assert r.status_code == 429 and "retry-after" in r.headers
    other = Person(app, "Other Visitor")
    assert other.client.post("/api/privacy-requests", json={}, headers={"Origin": "https://evil.example.net"}).status_code == 403


# ----------------------------------------------------------------------------------------- audit trail
def test_audit_trail_lists_actions_without_personal_data(staff, engine):
    staff.boss.get(f"/api/admin/users/{staff.ada.user_id}")
    staff.boss.post(f"/api/admin/users/{staff.ada.user_id}/role", {"role": "moderator", "reason": "A trusted helper."})
    entries = staff.boss.get("/api/admin/audit").json()["audit"]
    assert [e["action"] for e in entries] == ["user.role", "user.view"]
    assert entries[0]["actor"] == f"user:{staff.boss.user_id}" and entries[0]["detail"] == "user -> moderator"
    assert "example.org" not in str(entries)


# ----------------------------------------------------------------------------------------- data review
def test_data_review_with_nothing_loaded_is_empty_and_says_so(staff, engine):
    body = staff.boss.get("/api/admin/data-review").json()
    assert body["outdated_statistics"] == [] and body["conflicting_figures"] == [] and body["organizations_unreviewed"] == []
    assert body["statistics_from_unapproved_sources"] == 0 and "not checked automatically" in body["note"]
    assert any("World Bank" in s["name"] for s in body["approved_sources_without_license_summary"])  # a real open item


def test_data_review_flags_outdated_and_conflicting_statistics(staff, engine):
    with Session(engine) as s:
        kenya = s.query(models.Country).filter_by(iso2="KE").one()
        peru = s.query(models.Country).filter_by(iso2="PE").one()
        indicator = models.Indicator(code="test.fixture", name="TEST FIXTURE indicator", category="demographics", definition="TEST FIXTURE: invented")
        wb = s.query(models.Source).filter_by(approval_status="approved").first()
        pending = s.query(models.Source).filter_by(approval_status="pending_review").first()
        s.add(indicator)
        d1 = models.SourceDataset(source_id=wb.source_id, title="TEST FIXTURE dataset one", dataset_url="https://example.org/1", retrieval_date=fx.TODAY)
        d2 = models.SourceDataset(source_id=wb.source_id, title="TEST FIXTURE dataset two", dataset_url="https://example.org/2", retrieval_date=fx.TODAY)
        d3 = models.SourceDataset(source_id=pending.source_id, title="TEST FIXTURE unapproved", dataset_url="https://example.org/3", retrieval_date=fx.TODAY)
        s.add_all([d1, d2, d3])
        s.flush()
        def stat(country, dataset, year, value):
            s.add(models.CountryStatistic(country_id=country.country_id, indicator_id=indicator.indicator_id, dataset_id=dataset.dataset_id,
                                          value_numeric=Decimal(value), reporting_year=year, data_type="observed"))
        stat(kenya, d1, 2024, "100"); stat(kenya, d2, 2024, "120")      # two sources 20% apart
        stat(peru, d1, 2012, "50"); stat(peru, d3, 2012, "50.5")        # the same figure twice; old; one source not approved
        s.commit()
    body = staff.boss.get("/api/admin/data-review").json()
    assert [(c["lowest"], c["highest"], c["year"]) for c in body["conflicting_figures"]] == [(100.0, 120.0, 2024)]
    assert body["outdated_statistics"] == [{"country": "Peru", "indicator": "TEST FIXTURE indicator", "latest_year": 2012}]
    assert body["statistics_from_unapproved_sources"] == 1


def test_data_review_lists_directory_items_needing_attention(staff, engine):
    with Session(engine) as s:
        fx.build_directory(s)
        fx.make_verified(s, "fixture-aid-one")
        s.query(models.Organization).filter_by(slug="fixture-aid-one").one().last_reviewed = fx.TODAY - dt.timedelta(days=400)
        s.commit()
    body = staff.boss.get("/api/admin/data-review").json()
    assert [o["slug"] for o in body["organizations_review_overdue"]] == ["fixture-aid-one"]
    assert body["organizations_review_overdue"][0]["last_reviewed"] == (fx.TODAY - dt.timedelta(days=400)).isoformat()
    unreviewed = {o["slug"] for o in body["organizations_unreviewed"]}
    assert "fixture-aid-one" not in unreviewed and unreviewed            # the listings nobody has reviewed yet
    assert [o["reason"] for o in body["suspended_organizations"]] and all(o["reason"] for o in body["suspended_organizations"])
    items = {o["slug"]: o for o in staff.boss.get("/api/admin/organizations").json()["items"]}
    assert items["fixture-aid-one"]["review_overdue"] is True
